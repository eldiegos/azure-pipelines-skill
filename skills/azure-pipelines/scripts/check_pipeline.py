#!/usr/bin/env python3
"""Comprobacion estatica de pipelines YAML de Azure DevOps.

Detecta lo que el editor de Azure DevOps no marca hasta que el pipeline se
ejecuta (o que no marca nunca), con especial atencion a la seguridad:

- Seguridad (reglas SEC*): secretos en la linea de comandos, en logs o en el
  YAML, inyeccion de parametros y de payloads de webhook en scripts, TLS
  desactivado, codigo remoto ejecutado sin verificar, credenciales que quedan
  en el HOME o en /tmp del agente, variable groups cargados donde no hacen
  falta, herramientas sin version fijada, System.Debug versionado...
- Correccion: YAML invalido, claves duplicadas, tareas sin version o
  retiradas, `dependsOn` a nombres inexistentes, outputs sin `isOutput`,
  pipelines sin `trigger:` que se disparan en cada push, schedules sobre
  ramas inexistentes.
- Valores por defecto que cambian el resultado sin avisar (comprobados en
  ejecuciones reales, docs/resultados-empiricos-2026-11-27.md del repo):
  `condition:` sin funcion de estado (COND001), macro de una variable que
  no sale de su job (OUT002), job sin `pool` o con imagen `*-latest`
  (POOL002), stage de despliegue sin `lockBehavior` (LOCK001), bash sin
  `set -e` (BASH001), parametro libre que llega a `env:` con su `$` (SEC021).
- Agentes propios: jobs sin timeout, /tmp y mktemp fuera del temporal del
  job, PowerShell 5.1, herramientas sin version fijada.
- Iconos de displayName (ICON*): de la coleccion cerrada de iconos.json, uno
  por nombre, el fijo de cada tarea y el mismo para el mismo texto en todos
  los ficheros revisados. Se desactivan con `--skip ICON`.
- Reglas de la organizacion, solo con un perfil (`scripts/profiles/<org>.json`):
  que pool es de que entorno y sistema operativo, pools que exigen la demand
  de su agente, hosts internos que un agente hosted no alcanza, recursos que
  solo se alcanzan desde ciertos entornos (un relay SMTP), entornos que no
  descargan Pipeline Artifacts, grupos de variables de un entorno cargados en
  otro, comandos que no existen en sus agentes, e iconos propios.

No sustituye a la validacion del servidor (expansion de templates, permisos):
para eso, `preview_pipeline.py`. Tampoco ve lo que no esta en el YAML
(permisos de variable groups, checks de environments): eso es la checklist de
references/security.md.

Uso:
    python check_pipeline.py <fichero-o-carpeta>... [--only security]
        [--profile auto|none|<nombre>|<ruta.json>] [--skip ICON,PS...]
        [--min-severity info|warning|error] [--strict] [--json]
        [--icon-ref <carpeta>...]

--profile auto (por defecto) aplica el perfil de scripts/profiles/ cuyo
`detecta.remoto` aparece en el remoto `origin` del repo revisado; si ninguno
casa, solo las reglas genericas. El resumen dice que perfil se aplico.
--skip quita las reglas cuyo id empieza por alguno de esos prefijos.
--strict trata los avisos de seguridad como errores (sale con 1).
--icon-ref compara los iconos de los ficheros revisados con los de esas
carpetas (ICON005) sin informar de nada mas sobre ellas: es lo que usa el hook
al editar un solo fichero.
Sale con 1 si hay algun error, 0 si no, 2 si falta PyYAML.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, asdict
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    sys.stderr.write("Falta PyYAML: pip install pyyaml\n")
    sys.exit(2)

SEVERITIES = {"info": 0, "warning": 1, "error": 2}


# ==========================================================================
# Carga con numeros de linea
# ==========================================================================
class S(str):
    """Escalar de texto con su linea (1-based) y estilo YAML."""

    line: int = 0
    style: str | None = None


class M(dict):
    line: int = 0

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.key_lines: dict[str, int] = {}


class L(list):
    line: int = 0


@dataclass
class Finding:
    path: str
    line: int
    severity: str
    rule: str
    message: str


def _scalar(node: yaml.ScalarNode):
    tag, val = node.tag, node.value
    if tag.endswith(":bool"):
        return val.lower() in ("true", "yes", "on", "y")
    if tag.endswith(":int"):
        try:
            return int(val, 0)
        except ValueError:
            pass
    if tag.endswith(":null"):
        return None
    s = S(val)
    s.line = node.start_mark.line + 1
    s.style = node.style
    return s


def to_obj(node, dups: list[tuple[str, int]]):
    if isinstance(node, yaml.MappingNode):
        m = M()
        m.line = node.start_mark.line + 1
        for k, v in node.value:
            key = str(k.value)
            if key in m:
                dups.append((key, k.start_mark.line + 1))
            m[key] = to_obj(v, dups)
            m.key_lines[key] = k.start_mark.line + 1
        return m
    if isinstance(node, yaml.SequenceNode):
        lst = L(to_obj(v, dups) for v in node.value)
        lst.line = node.start_mark.line + 1
        return lst
    if isinstance(node, yaml.ScalarNode):
        return _scalar(node)
    return None


def line_of(obj, default: int = 1) -> int:
    return getattr(obj, "line", default) or default


# ==========================================================================
# Perfil de organizacion (opcional): scripts/profiles/<org>.json
# ==========================================================================
PROFILES_DIR = Path(__file__).with_name("profiles")


def _git(cwd: Path, *args: str) -> str | None:
    try:
        out = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() if out.returncode == 0 else None


def read_profile(fp: Path) -> dict:
    prof = json.loads(fp.read_text(encoding="utf-8"))
    prof.setdefault("organizacion", fp.stem)
    prof["_pools"] = {str(k).lower(): v for k, v in (prof.get("pools") or {}).items()}
    prof["_agentes"] = {str(v["agente"]).lower(): v for v in prof["_pools"].values() if v.get("agente")}
    hosts = prof.get("hostsInternos") or []
    prof["_hosts"] = re.compile("|".join(f"(?:{h})" for h in hosts), re.I) if hosts else None
    return prof


def load_profile(spec: str | None, start: Path | None = None) -> dict | None:
    """'none'; 'auto' (el perfil cuyo `detecta.remoto` aparece en el remoto origin
    del repo de `start`); un nombre de scripts/profiles/ o la ruta de un JSON."""
    if not spec or spec == "none":
        return None
    if spec == "auto":
        if not PROFILES_DIR.is_dir():
            return None
        url = (_git(start or Path.cwd(), "remote", "get-url", "origin") or "").lower()
        if not url:
            return None
        for fp in sorted(PROFILES_DIR.glob("*.json")):
            prof = read_profile(fp)
            if any(str(x).lower() in url for x in (prof.get("detecta") or {}).get("remoto") or []):
                return prof
        return None
    fp = Path(spec)
    if not fp.is_file():
        fp = PROFILES_DIR / f"{spec}.json"
    if not fp.is_file():
        raise SystemExit(f"No existe el perfil '{spec}' (ni como ruta ni en {PROFILES_DIR}).")
    return read_profile(fp)


# ==========================================================================
# Recorrido stages -> jobs -> steps (con inserciones ${{ if/each }})
# ==========================================================================
def flatten(items):
    if not isinstance(items, list):
        return
    for it in items:
        if isinstance(it, dict) and len(it) == 1:
            (k, v), = it.items()
            if isinstance(k, str) and k.strip().startswith("${{"):
                yield from flatten(v if isinstance(v, list) else [v])
                continue
        yield it


@dataclass
class Job:
    name: str
    node: dict
    pool: object
    stage: str | None
    stage_node: dict | None
    steps: list
    kind: str  # job | deployment | template


def collect_steps(obj, out: list):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "steps" and isinstance(v, list):
                out.extend(s for s in flatten(v) if isinstance(s, dict))
            else:
                collect_steps(v, out)
    elif isinstance(obj, list):
        for v in obj:
            collect_steps(v, out)


def collect_jobs(root: dict):
    jobs: list[Job] = []
    stages: list[dict] = []
    root_pool = root.get("pool")

    def add_jobs(job_items, stage_name, stage_node, stage_pool):
        for j in flatten(job_items):
            if not isinstance(j, dict):
                continue
            if "template" in j and "job" not in j and "deployment" not in j:
                jobs.append(Job(str(j["template"]), j, stage_pool, stage_name, stage_node, [], "template"))
                continue
            name = j.get("job") or j.get("deployment") or "__default"
            steps: list = []
            collect_steps(j, steps)
            jobs.append(Job(str(name), j, j.get("pool", stage_pool), stage_name, stage_node, steps,
                            "deployment" if "deployment" in j else "job"))

    if "stages" in root:
        for st in flatten(root.get("stages")):
            if not isinstance(st, dict):
                continue
            stages.append(st)
            if "template" in st and "stage" not in st:
                continue
            add_jobs(st.get("jobs"), str(st.get("stage")), st, st.get("pool", root_pool))
    elif "jobs" in root:
        add_jobs(root.get("jobs"), None, None, root_pool)
    elif "steps" in root:
        steps: list = []
        collect_steps({"steps": root["steps"]}, steps)
        jobs.append(Job("__default", root, root_pool, None, None, steps, "job"))
    return jobs, stages


# ==========================================================================
# Iconos de displayName: indice generico de iconos.json (references/conventions.md)
# ==========================================================================
ICONOS = json.loads(Path(__file__).with_name("iconos.json").read_text(encoding="utf-8"))
_VS16 = "\ufe0f"


def _sin_vs(s: str) -> str:
    return s.replace(_VS16, "")


COLECCION = {_sin_vs(i["icono"]): i["icono"] for i in ICONOS["coleccion"]}
ICONO_TAREA = {k.lower(): v for k, v in ICONOS["por_tarea"].items()}


def icon_index(profile: dict | None):
    """(coleccion, icono fijo por tarea): el indice generico mas lo que anada el perfil."""
    extra = (profile or {}).get("iconos") or {}
    if not extra:
        return COLECCION, ICONO_TAREA
    col = dict(COLECCION)
    col.update({_sin_vs(i["icono"]): i["icono"] for i in extra.get("coleccion") or []})
    fixed = dict(ICONO_TAREA)
    fixed.update({str(k).lower(): v for k, v in (extra.get("por_tarea") or {}).items()})
    return col, fixed
EMOJI = re.compile("[\u2300-\u23ff\u2600-\u27bf\u2b00-\u2bff\U0001f000-\U0001faff]\ufe0f?")
NUM_PASO = re.compile(r"^\d+[a-z]?\.\s+")
STEP_KINDS = ("task", "bash", "script", "powershell", "pwsh", "checkout", "download", "publish")


def icon_parts(name: str):
    """(icono del principio o None, texto sin numero ni icono, iconos de mas)."""
    rest = NUM_PASO.sub("", name.strip(), count=1)
    m = EMOJI.match(rest)
    icon = m.group(0) if m else None
    text = rest[m.end():].strip() if m else rest
    return icon, text, EMOJI.findall(text)


def norm_text(text: str) -> str:
    t = re.sub(r"\$\{\{.*?\}\}|\$\[.*?\]|\$\([^)]*\)|\([^)]*\)", " ", text)
    t = EMOJI.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip(" .:-").lower()


def displayname_nodes(obj, top=True):
    """Stages, jobs y steps con displayName (no los parametros ni los schedules de la raiz)."""
    if isinstance(obj, dict):
        if "displayName" in obj and any(k in obj for k in ("stage", "job", "deployment") + STEP_KINDS):
            yield obj
        for k, v in obj.items():
            if top and k in ("parameters", "schedules"):
                continue
            yield from displayname_nodes(v, False)
    elif isinstance(obj, list):
        for v in obj:
            yield from displayname_nodes(v, False)


def check_icons(root, add, names: list | None, profile: dict | None = None):
    coleccion, icono_tarea = icon_index(profile)
    for n in displayname_nodes(root):
        dn = n["displayName"]
        if not isinstance(dn, str) or dn.strip().startswith(("${{", "$(", "$[")):
            continue  # el nombre lo pone quien llama a la plantilla
        ln = getattr(dn, "line", 0) or line_of(n)
        icon, text, extra = icon_parts(dn)
        if icon is None:
            add(ln, "warning", "ICON001",
                f"displayName sin icono: '{dn}'. Empieza por el icono de su tarea, despues del 'N. ' si lo "
                "hay (coleccion en scripts/iconos.json, criterios en references/conventions.md).")
            continue
        if _sin_vs(icon) not in coleccion:
            add(ln, "warning", "ICON002",
                f"Icono '{icon}' fuera de la coleccion en '{dn}': usa el de la tarea mas parecida de "
                "scripts/iconos.json; uno nuevo se anade al indice (o al perfil de la organizacion) y a "
                "su tabla en el mismo cambio.")
        elif icon != coleccion[_sin_vs(icon)]:
            add(ln, "warning", "ICON002",
                f"'{icon}' sin el selector de variante: escribe '{coleccion[_sin_vs(icon)]}' (se ve distinto "
                "segun la fuente y no casa con el resto del repo).")
        if extra:
            add(ln, "warning", "ICON003",
                f"Mas de un icono en '{dn}': solo el del principio (el texto no lleva iconos).")
        kind = next((k for k in STEP_KINDS if k in n), None)
        key = str(n["task"]).split("@")[0].strip() if kind == "task" else kind
        fixed = icono_tarea.get((key or "").lower())
        if fixed and _sin_vs(icon) != _sin_vs(fixed):
            add(ln, "warning", "ICON004",
                f"'{key}' lleva siempre {fixed} (es la misma tarea en todo el repo), no {icon}: '{dn}'.")
        if names is not None:
            t = norm_text(text)
            if len(t) >= 4:
                names.append((ln, _sin_vs(icon), t, dn))


def icon_names(path: Path, names: list, profile: dict | None = None) -> None:
    """Solo los nombres con icono de un fichero (referencia de ICON005), sin el resto de reglas."""
    try:
        node = yaml.compose(path.read_text(encoding="utf-8-sig", errors="replace"), Loader=yaml.SafeLoader)
    except yaml.YAMLError:
        return
    if node is None:
        return
    root = to_obj(node, [])
    if isinstance(root, dict):
        own: list = []
        check_icons(root, lambda *a: None, own, profile)
        names.extend((str(path),) + e for e in own)


def check_icon_consistency(entries) -> list[Finding]:
    """ICON005: el mismo texto con iconos distintos en los ficheros revisados.
    entries: (path, linea, icono, texto normalizado, displayName)."""
    by_text: dict[str, list] = {}
    for e in entries:
        by_text.setdefault(e[3], []).append(e)
    out = []
    for t, es in by_text.items():
        icons = [e[2] for e in es]
        if len(set(icons)) < 2:
            continue
        top = max(set(icons), key=icons.count)
        ref = next(e for e in es if e[2] == top)
        tie = icons.count(top) * 2 <= len(icons)
        for e in es:
            if e[2] != top or tie:
                if e is ref and not tie:
                    continue
                otros = sorted({f"{COLECCION.get(x[2], x[2])} en {Path(x[0]).as_posix()}:{x[1]}" for x in es if x[2] != e[2]})
                out.append(Finding(e[0], e[1], "warning", "ICON005",
                                   f"'{e[4]}' lleva {COLECCION.get(e[2], e[2])} y el mismo paso lleva "
                                   f"{'; '.join(otros[:3])}: el mismo paso, el mismo icono."))
    return out


# ==========================================================================
# Pools: tipo, y entorno y sistema operativo segun el perfil
# ==========================================================================
def pool_info(pool) -> dict:
    info = {"kind": "unknown", "name": None, "agent": None, "demands": [], "image": None}
    if pool is None:
        return info
    if isinstance(pool, str):
        p = pool.strip()
        if p == "server":
            info["kind"] = "server"
        elif "${{" in p or "$(" in p:
            info["kind"] = "param"
        else:
            info.update(kind="self", name=p)
        return info
    if isinstance(pool, dict):
        if "vmImage" in pool:
            info.update(kind="hosted", image=str(pool.get("vmImage") or ""))
            return info
        name = pool.get("name")
        if isinstance(name, str) and ("${{" in name or "$(" in name):
            info["kind"] = "param"
        elif name == "Azure Pipelines":
            info["kind"] = "hosted"
        elif name:
            info.update(kind="self", name=str(name))
        demands = pool.get("demands") or []
        if isinstance(demands, str):
            demands = [demands]
        info["demands"] = [str(d) for d in demands if isinstance(d, str)]
        for d in info["demands"]:
            m = re.match(r"\s*Agent\.Name\s+-equals\s+(\S+)", d, re.I)
            if m:
                info["agent"] = m.group(1)
    return info


def _profile_pool(info: dict, profile: dict | None) -> dict | None:
    if not profile or info["kind"] != "self":
        return None
    return profile["_agentes"].get((info["agent"] or "").lower()) or \
        profile["_pools"].get((info["name"] or "").lower())


def pool_env(info: dict, profile: dict | None) -> str | None:
    """HOSTED, SERVER o el entorno que el perfil da al pool o al agente (None si no lo conoce)."""
    if info["kind"] == "hosted":
        return "HOSTED"
    if info["kind"] == "server":
        return "SERVER"
    pp = _profile_pool(info, profile)
    return pp.get("entorno") if pp else None


def pool_os(info: dict, profile: dict | None) -> str | None:
    """'linux' | 'windows' | None (desconocido: pool propio sin perfil, o con expresion)."""
    if info["kind"] == "hosted":
        return "windows" if "windows" in (info["image"] or "").lower() else "linux"
    pp = _profile_pool(info, profile)
    return pp.get("so") if pp else None


def pool_identity(info: dict, profile: dict | None) -> str | None:
    """Para saber si dos jobs corren en agentes distintos: el entorno del perfil o el propio pool."""
    env = pool_env(info, profile)
    if env:
        return env
    if info["kind"] == "self":
        return f"pool {info['name']}" + (f" ({info['agent']})" if info["agent"] else "")
    return None


def strip_sh_comment(line: str) -> str:
    """Quita el comentario de una linea de shell: '#' al principio de palabra y fuera de
    comillas ('echo "##vso[...]"' y '${#x}' no son comentarios). No sigue comillas
    multilinea ni heredocs: ante la duda deja la linea entera."""
    quote = None
    i, n = 0, len(line)
    while i < n:
        c = line[i]
        if quote:
            if c == "\\" and quote == '"':
                i += 2
                continue
            if c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c == "\\":
            i += 2
            continue
        elif c == "#" and (i == 0 or line[i - 1] in " \t;&|("):
            return line[:i]
        i += 1
    return line


# ==========================================================================
# Secretos: nombres, literales y contexto
# ==========================================================================
_SECRET_TOKENS = {
    "TOKEN", "PAT", "PASSWORD", "PASSWD", "PWD", "PASS", "SECRET", "SECRETS",
    "CREDENTIAL", "CREDENTIALS", "APIKEY", "PRIVATEKEY", "CLIENTSECRET",
    "CONNECTIONSTRING", "SAS", "SIGNATURE", "COOKIE",
}
_SECRET_PAIRS = {("API", "KEY"), ("PRIVATE", "KEY"), ("ACCESS", "KEY"), ("SECRET", "KEY"),
                 ("CLIENT", "SECRET"), ("WEBHOOK", "URL"), ("CONNECTION", "STRING"),
                 ("ACCESS", "TOKEN"), ("AUTH", "TOKEN")}


def name_parts(name: str) -> list[str]:
    parts = []
    for chunk in re.split(r"[^A-Za-z0-9]+", name):
        parts.extend(re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", chunk))
    return [p.upper() for p in parts if p]


_NOT_SECRET_KEY = {"PROJECT", "CACHE", "SORT", "PRIMARY", "FOREIGN", "PARTITION", "ROUTING", "ISSUE",
                   "RULE", "COMPONENT", "LOOKUP", "MAP", "REGISTRY", "SONAR", "CONFIG", "PUBLIC", "IDEMPOTENCY"}


def is_secret_name(name: str) -> bool:
    """Decide por el final del nombre: ADO_PAT, SONAR_TOKEN, GF_ADMIN_PASS, NVD_API_KEY,
    TEAMS_WEBHOOK_URL, System.AccessToken... pero no SECRET_SCAN_HIGH ni SONAR_PROJECT_KEY."""
    up = name_parts(str(name))
    if not up:
        return False
    last = up[-1]
    if last in _SECRET_TOKENS or last.endswith(("TOKEN", "PASSWORD", "SECRET", "APIKEY")):
        return True
    if len(up) >= 2 and (up[-2], last) in _SECRET_PAIRS:
        return True
    return last == "KEY" and len(up) >= 2 and up[-2] not in _NOT_SECRET_KEY


MACRO = re.compile(r"\$\(([A-Za-z_][A-Za-z0-9_.]*)\)")
HARDCODED = [
    (re.compile(r"https?://[^\s/:@$'\"(){}]+:[^\s/@$'\"(){}]+@[\w.-]+"), "URL con usuario:contrasena literales"),
    (re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED )?PRIVATE KEY-----"), "clave privada"),
    (re.compile(r"\bghp_[A-Za-z0-9]{36}\b|\bgithub_pat_[A-Za-z0-9_]{60,}\b"), "token de GitHub"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "access key de AWS"),
    (re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}\b"), "token de Slack"),
    (re.compile(r"\bsqp_[a-f0-9]{40}\b|\bsq[au]_[a-f0-9]{40}\b"), "token de SonarQube"),
    (re.compile(r"logic\.azure\.com[^\s'\"]*sig=[A-Za-z0-9%_-]{20,}"), "URL de webhook de Teams/Logic Apps con firma"),
    (re.compile(r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key)\s*[:=]\s*['\"][^'\"$\s]{6,}['\"]"), "asignacion de secreto literal"),
]
TLS_OFF = re.compile(
    # -k (o -sk, -fsSLk...) en minuscula: -K es --config (credenciales por fichero), no TLS
    r"(\bcurl\b[^\n]*(?-i:\s-[a-zA-Z]*k[a-zA-Z]*\b|\s--insecure\b))|NODE_TLS_REJECT_UNAUTHORIZED\W+0|verify\s*=\s*False|"
    r"GIT_SSL_NO_VERIFY|http\.sslVerify\s+false|maven\.wagon\.http\.ssl\.(insecure|allowall)=true|"
    r"-SkipCertificateCheck|ServerCertificateValidationCallback\s*=\s*\{\s*\$true|"
    r"\bwget\b[^\n]*--no-check-certificate|PYTHONHTTPSVERIFY\W+0|strict-ssl\s+false|"
    r"ssl\._create_unverified_context|CERT_NONE",
    re.I,
)
PIPE_EXEC = re.compile(
    r"\b(curl|wget)\b[^\n|]*\|\s*(sudo\s+)?(ba|z|da)?sh\b|\b(curl|wget)\b[^\n|]*\|\s*python3?\b|"
    r"\b(iex|Invoke-Expression)\b[^\n]*(iwr|irm|Invoke-WebRequest|Invoke-RestMethod|DownloadString)|"
    r"(iwr|irm|Invoke-WebRequest|Invoke-RestMethod|DownloadString)[^\n]*\|\s*(iex|Invoke-Expression)\b",
    re.I,
)
DUMP_ENV = re.compile(
    r"^\s*(printenv|env|set|export\s+-p|declare\s+-p|Get-ChildItem\s+env:|gci\s+env:|dir\s+env:|ls\s+env:)\s*(\||$|>)",
    re.I,
)
HOME_CREDS = re.compile(
    r"(>>?\s*~?/?[\w./$-]*\.(netrc|git-credentials|npmrc|pypirc)\b)|"
    r"git\s+config\s+--global\s+[^\n]*(credential|extraheader|url\..*insteadOf)|"
    r"\bdocker\s+login\b|\bhelm\s+registry\s+login\b|\baz\s+login\b|\baz\s+devops\s+login\b|"
    r"npm\s+config\s+set\s+[^\n]*(_authToken|_auth|_password)|"
    r">\s*~?/?[\w./$-]*\.m2/settings(-security)?\.xml|>\s*~?/?[\w./$-]*\.kube/config",
    re.I,
)
UNPINNED = re.compile(
    r"\bnpm\s+(i|install)\s+(-g|--global)\s+(?P<a>[@\w/.-]+)|"
    r"\bpnpm\s+add\s+-g\s+(?P<b>[@\w/.-]+)|\bnpx\s+(-y\s+|--yes\s+)?(?P<c>[@\w/.-]+)|"
    r"\bpip3?\s+install\s+(--user\s+|-U\s+|--upgrade\s+)*(?P<d>[A-Za-z][\w.-]*)(\s|$)",
)


# ==========================================================================
# Scripts inline
# ==========================================================================
SCRIPT_KEYS = ("script", "bash", "powershell", "pwsh")
INLINE_INPUTS = ("script", "inlineScript", "Inline")


def step_scripts(step: dict):
    for k in SCRIPT_KEYS:
        v = step.get(k)
        if isinstance(v, str):
            yield k, v
    task, inputs = step.get("task"), step.get("inputs")
    if isinstance(task, str) and isinstance(inputs, dict):
        t = task.lower()
        kind = "bash"
        if t.startswith(("powershell", "azurepowershell")):
            kind = "pwsh" if str(inputs.get("pwsh", "")).lower() == "true" else "powershell"
        elif t.startswith("azurecli"):
            st = str(inputs.get("scriptType", "bash")).lower()
            kind = "bash" if st == "bash" else ("pwsh" if st == "pscore" else "powershell")
        for k in INLINE_INPUTS:
            v = inputs.get(k)
            if isinstance(v, str):
                yield kind, v


def body_lines(text: str):
    """(linea, contenido) de cada linea LOGICA: las continuaciones con `\\` (bash) o
    backtick (PowerShell) se unen a la linea siguiente, y se informa la primera."""
    base = getattr(text, "line", 1)
    if getattr(text, "style", None) in ("|", ">"):
        base += 1
    buf, start = "", None
    for i, ln in enumerate(str(text).splitlines()):
        if start is None:
            start = base + i
        stripped = ln.rstrip()
        if stripped.endswith("\\") or stripped.endswith("`"):
            buf += stripped[:-1] + " "
            continue
        yield start, buf + ln
        buf, start = "", None
    if start is not None:
        yield start, buf


# Texto que escribe otra persona y que, impreso por stdout, el agente interpreta como ##vso[...]
UNTRUSTED_MACROS = ("Build.SourceVersionMessage", "System.PullRequest.SourceBranch",
                    "Build.SourceBranchName", "Build.RequestedFor", "System.PullRequest.Title")


def step_secret_env(step: dict) -> list[str]:
    env = step.get("env")
    if not isinstance(env, dict):
        return []
    out = []
    for k, v in env.items():
        if is_secret_name(k) or (isinstance(v, str) and any(is_secret_name(m) for m in MACRO.findall(v))):
            out.append(str(k))
    return out


PS_OPERATORS = {
    "-eq", "-ne", "-gt", "-ge", "-lt", "-le", "-like", "-notlike", "-match", "-notmatch",
    "-contains", "-notcontains", "-in", "-notin", "-replace", "-split", "-join", "-f", "-is",
    "-isnot", "-as", "-ceq", "-cne", "-ieq", "-ine", "-and", "-or", "-not", "-xor", "-band", "-bor",
}

# Obsoletas o retiradas el 24/11/2026 (las retiradas hacen FALLAR el run desde el 15/03/2027).
# https://learn.microsoft.com/azure/devops/pipelines/tasks/task-retirement
# Observado el 27/11/2026: CmdLine@1, CopyFiles@1, CacheBeta@0 y ArchiveFiles@1 siguen
# ejecutandose y terminan en verde, con avisos (warning) en el log; ningun error de retirada.
# Versiones antiguas que NO figuran en la lista de retirada del 24/11/2026
DEPRECATED_ONLY = {"nodetool@0", "publishcodecoverageresults@1", "azurecli@1", "cachebeta@1",
                   "downloadpipelineartifact@1"}
DEPRECATED_TASKS = {
    "nodetool@0": "UseNode@1",
    "publishcodecoverageresults@1": "PublishCodeCoverageResults@2 (necesita .NET en el agente)",
    "cachebeta@0": "Cache@2", "cachebeta@1": "Cache@2",
    "maven@1": "Maven@4", "maven@2": "Maven@4",
    "cmdline@1": "CmdLine@2 (script:)", "powershell@1": "PowerShell@2 (powershell:/pwsh:)",
    "copyfiles@1": "CopyFiles@2", "archivefiles@1": "ArchiveFiles@2",
    "downloadpipelineartifact@0": "DownloadPipelineArtifact@2",
    "downloadpipelineartifact@1": "DownloadPipelineArtifact@2",
    "invokerestapi@0": "InvokeRESTAPI@1", "azurecli@0": "AzureCLI@3", "azurecli@1": "AzureCLI@3",
    "azurepowershell@1": "AzurePowerShell@5", "dotnetcorecli@0": "DotNetCoreCLI@2",
    "dotnetcorecli@1": "DotNetCoreCLI@2", "dotnetcoreinstaller@0": "UseDotNet@2",
    "dotnetcoreinstaller@1": "UseDotNet@2", "gradle@1": "Gradle@4", "nuget@0": "NuGetCommand@2",
    "nugetinstaller@0": "NuGetToolInstaller@1 y NuGetCommand@2", "nugetrestore@1": "NuGetCommand@2", "githubrelease@0": "GitHubRelease@1",
    "publishsymbols@1": "PublishSymbols@2",
}

# Secreto que llega por env: pero se vuelve a poner en argv (visible en `ps` para todo el host)
ARGV_SECRET = re.compile(
    r"\bcurl\b[^\n]*\s(-u|--user)\s+\S*\$|"
    r"\s--(token|password|passwd|pat|secret|api-?key|client-secret)[= ]+[\"']?\$|"
    r"\b(sshpass|mysql|psql)\b[^\n]*\s-p\s*[\"']?\$|"
    r"\b(docker|podman|helm|oras)\s+(registry\s+)?login\b[^\n]*\s(-p|--password)[= ]|"
    r"https?://[^\s/:@]*:\$[^\s@]+@|"
    r"-H\s+[\"']Authorization:[^\"'\n]*\$",
    re.I,
)


# Una condition sin ninguna de estas ya no comprueba como acabo lo anterior
STATUS_FN = re.compile(r"\b(succeeded|failed|always|canceled|succeededOrFailed)\s*\(|\.result\b", re.I)
# Sin re.I: el agente no interpreto '##VSO[' ni '##Vso[Task.SetVariable' en las pruebas
SETVAR = re.compile(r"##vso\[task\.setvariable\s+[^\]]*?variable=([A-Za-z_][\w.]*)")
DEPLOY_WORDS = {"DEPLOY", "DEPLOYMENT", "DESPLIEGUE", "DESPLEGAR", "RELEASE", "PROD", "PRO",
                "PRODUCCION", "PRODUCTION"}
# Funciones cuyo resultado no es el texto del parametro: un valor de env: asi no lleva macro
BOOL_FN = re.compile(r"^\s*(eq|ne|in|notIn|contains|containsValue|startsWith|endsWith|and|or|not|xor|"
                     r"gt|ge|lt|le|length)\s*\(", re.I)
# $(date) en bash es el comando, aunque otro job fije una variable con ese nombre
SHELL_COMMANDS = {"date", "pwd", "whoami", "hostname", "id", "uname", "basename", "dirname", "cat",
                  "echo", "git", "ls", "mktemp", "nproc", "which", "printf", "jq", "curl", "az"}


def is_deploy_name(name: str) -> bool:
    """Por palabras ('Deploy_PRO', 'ReleaseProd') o por la raiz 'deploy'/'despleg'/'desplieg' pegada
    a otra ('predeploy', 'deployprod'); 'Reproducir' o 'Producto' no son despliegues."""
    return bool(DEPLOY_WORDS & set(name_parts(name))) or bool(re.search(r"deploy|desplieg|despleg", name, re.I))
ERREXIT = re.compile(r"\bset\s+-[a-zA-Z]*e[a-zA-Z]*\b|\bset\s+-o\s+errexit\b")
TPL_EXPR = re.compile(r"\$\{\{(.*?)\}\}")


def whole_template_expr(s: str) -> bool:
    t = s.strip()
    return t.startswith("${{") and t.endswith("}}") and t.count("${{") == 1


def declared_vars(vs) -> tuple[set[str], bool]:
    """(nombres en minuscula declarados en un bloque variables:, si incluye una plantilla)."""
    names: set[str] = set()
    tpl = False
    if isinstance(vs, dict):
        names.update(str(k).lower() for k in vs)
    elif isinstance(vs, list):
        for v in flatten(vs):
            if isinstance(v, dict):
                if "name" in v:
                    names.add(str(v["name"]).lower())
                if "template" in v:
                    tpl = True
    return names, tpl


def unsanitized_free_params(value: str, free: set[str]) -> list[str]:
    """Parametros de texto libre que un valor de env: recibe sin replace(parameters.x, '$', '')."""
    out = []
    for pm in TPL_EXPR.finditer(value):
        expr = pm.group(1)
        if BOOL_FN.match(expr):
            continue
        for n in re.findall(r"parameters\.([A-Za-z0-9_]+)", expr):
            limpio = re.search(r"replace\(.*parameters\.%s\b.*,\s*'\$'\s*,\s*''\s*\)" % re.escape(n), expr)
            if n in free and not limpio and n not in out:
                out.append(n)
    return out


# ==========================================================================
# Reglas
# ==========================================================================
def git_branches(path: Path) -> set[str] | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(path.parent), "for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes"],
            capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    names = set()
    for ref in out.stdout.split():
        if ref.startswith("refs/heads/"):
            names.add(ref[len("refs/heads/"):])
        elif ref.startswith("refs/remotes/"):
            names.add(ref.split("/", 3)[-1])
    return names or None


def is_template(path: Path) -> bool:
    if "templates" in {p.lower() for p in path.parts}:
        return True
    return bool(re.search(r"-(steps|jobs|stages|vars|variables)\.ya?ml$", path.name, re.I))


def group_names(vs) -> list[tuple[str, int]]:
    out = []
    if isinstance(vs, list):
        for v in flatten(vs):
            if isinstance(v, dict) and "group" in v:
                out.append((str(v["group"]), line_of(v)))
    return out


def check_file(path: Path, profile: dict | None = None, names: list | None = None,
               icons: bool = True) -> list[Finding]:
    """profile: perfil de organizacion de load_profile() o None (solo reglas genericas).
    names: si se pasa, recibe (path, linea, icono, texto, displayName) de cada
    nombre con icono, para comparar entre ficheros (ICON005)."""
    internal_host = profile["_hosts"] if profile else None
    f: list[Finding] = []
    p = str(path)

    def add(line, sev, rule, msg):
        f.append(Finding(p, int(line or 1), sev, rule, msg))

    text = path.read_text(encoding="utf-8-sig", errors="replace")
    lines = text.splitlines()

    # ---- Secretos literales en cualquier parte del fichero (incluidos comentarios)
    for i, ln in enumerate(lines, 1):
        for rx, what in HARDCODED:
            m = rx.search(ln)
            if m and "$(" not in m.group(0) and "${{" not in m.group(0) and "<" not in m.group(0):
                add(i, "error", "SEC011",
                    f"Posible {what} en el YAML. Un secreto en el repo esta comprometido aunque se borre "
                    "despues (historial de git): revocalo, rotalo y muevelo a un variable group secreto o Key Vault.")
                break

    try:
        node = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        add(mark.line + 1 if mark else 1, "error", "YAML001",
            f"YAML invalido: {getattr(e, 'problem', e)}. Azure DevOps rechazara el fichero.")
        return f
    if node is None:
        return f
    dups: list[tuple[str, int]] = []
    root = to_obj(node, dups)
    for key, ln in dups:
        add(ln, "error", "YAML002", f"Clave duplicada '{key}': Azure DevOps la rechaza ('already defined').")
    if not isinstance(root, dict):
        return f

    template = is_template(path)
    jobs, stages = collect_jobs(root)

    # ---- Iconos de displayName ------------------------------------------
    if icons:
        own: list = []
        check_icons(root, add, own, profile)
        if names is not None:
            names.extend((p,) + e for e in own)

    # ---- Triggers --------------------------------------------------------
    if not template and "trigger" not in root and any(k in root for k in ("stages", "jobs", "steps", "extends")):
        add(1, "warning", "TRG001",
            "Sin 'trigger:' en la raiz: Azure DevOps lanza CI en cada push a cualquier rama del repo. "
            "Pon 'trigger: none' si es manual, programado o lo dispara un recurso.")

    scheds = root.get("schedules")
    if isinstance(scheds, list) and scheds:
        branches = git_branches(path)
        for s in scheds:
            if not isinstance(s, dict) or not isinstance(s.get("branches"), dict):
                continue
            for b in s["branches"].get("include") or []:
                short = str(b).replace("refs/heads/", "")
                if branches is not None and "*" not in short and short not in branches:
                    add(line_of(b, line_of(s)), "warning", "SCH001",
                        f"El schedule filtra la rama '{short}', que no existe en este repo: no se disparara nunca.")
        if "UTC" not in text:
            add(line_of(scheds), "info", "SCH002",
                "Los cron de 'schedules' van en UTC. Documenta la hora local y el cambio de hora.")

    name = root.get("name")
    if isinstance(name, str) and "$(Rev:r)" in name and "Date:" in name:
        add(line_of(name), "info", "NAME001",
            "'$(Rev:r)' sin relleno: '20260928.10' < '20260928.9' como cadena. Usa '$(Rev:rrr)' si es version.")

    # ---- Parametros de ejecucion (entrada de quien lanza el run) ---------
    runtime_free: set[str] = set()
    params = root.get("parameters")
    if isinstance(params, list):
        for prm in params:
            if not isinstance(prm, dict) or "name" not in prm:
                continue
            ptype = str(prm.get("type", "string"))
            if ptype == "string" and "values" not in prm and not template:
                runtime_free.add(str(prm["name"]))
                if prm.get("default") == "":
                    add(line_of(prm), "info", "PARAM001",
                        f"Parametro '{prm['name']}' string con default '': el dialogo lo marca obligatorio. "
                        "Usa un centinela ('AUTO', 'none').")

    webhooks = set()
    res = root.get("resources")
    if isinstance(res, dict):
        for w in res.get("webhooks") or []:
            if isinstance(w, dict) and w.get("webhook"):
                webhooks.add(str(w["webhook"]))

    # ---- Variables y variable groups -------------------------------------
    def check_vars(vs):
        if isinstance(vs, dict):
            items = [(k, v, vs.key_lines.get(k, vs.line) if isinstance(vs, M) else 1) for k, v in vs.items()]
        elif isinstance(vs, list):
            items = [(v.get("name"), v.get("value"), line_of(v)) for v in flatten(vs)
                     if isinstance(v, dict) and "name" in v]
        else:
            return
        for k, v, ln in items:
            if not k:
                continue
            if str(k).lower() in ("system.debug", "agent.diagnostic") and str(v).lower() == "true":
                add(ln, "warning", "SEC019",
                    f"'{k}: true' versionado: cada run vuelca variables, comandos y respuestas al log. "
                    "Activalo solo al relanzar un run concreto ('Enable system diagnostics').")
            if isinstance(v, str) and v and is_secret_name(k) and not re.search(r"\$\(|\$\{\{|\$\[", v):
                add(ln, "warning", "SEC003",
                    f"'{k}' parece un secreto con valor literal en el YAML (lo lee cualquiera con acceso al repo). "
                    "Muevelo a un variable group secreto o Key Vault.")

    check_vars(root.get("variables"))
    for st in stages:
        check_vars(st.get("variables"))
    for j in jobs:
        check_vars(j.node.get("variables"))

    root_groups = group_names(root.get("variables"))
    if root_groups and len(stages) > 1:
        envs = {pool_identity(pool_info(j.pool), profile) for j in jobs if j.kind != "template"}
        gnames = ", ".join(g for g, _ in root_groups)
        if len(envs - {None, "SERVER"}) > 1:
            add(root_groups[0][1], "warning", "SEC013",
                f"Variable group(s) a nivel de pipeline ({gnames}) en un pipeline con stages en varios agentes "
                f"({', '.join(sorted(e for e in envs if e and e != 'SERVER'))}): sus secretos llegan a todos los jobs. "
                "Declara cada grupo en el stage o job que lo usa.")
        else:
            add(root_groups[0][1], "info", "SEC013",
                f"Variable group(s) a nivel de pipeline ({gnames}) en un pipeline con {len(stages)} stages: sus "
                "variables estan disponibles en todos, y un check sobre el grupo actua ya en el primero (con "
                "Branch control, en una rama no permitida falla el stage que solo compila y los demas se "
                "omiten). Si no lo usan todos, declaralo en el stage o job que lo usa.")
    for rule in (profile or {}).get("gruposPorEntorno") or []:
        for j in jobs:
            env = pool_env(pool_info(j.pool), profile)
            if env not in (rule.get("prohibidoEn") or []):
                continue
            scoped = group_names(j.node.get("variables")) + group_names((j.stage_node or {}).get("variables"))
            scoped += root_groups
            for g, ln in scoped:
                m = re.search(rule["patron"], g)
                if m:
                    de = f" (credenciales de {m.group(m.lastindex).upper()})" if m.lastindex else ""
                    add(ln, "error", "SEC014",
                        f"'{g}'{de} cargado en un job de {env}: los secretos "
                        "de un entorno solo en los agentes de ese entorno.")

    # ---- dependsOn (en templates los nombres pueden ser del llamante) ----
    if not template:
        stage_names = {str(s.get("stage")) for s in stages if s.get("stage")}
        has_stage_tpl = any("template" in s for s in stages)
        for s in stages:
            dep = s.get("dependsOn")
            for d in ([dep] if isinstance(dep, str) else dep or []):
                if isinstance(d, str) and "${{" not in d and d not in stage_names and not has_stage_tpl:
                    add(line_of(d, line_of(s)), "error", "DEP001", f"dependsOn '{d}' no es ningun stage de este fichero.")
        by_stage: dict[str | None, set[str]] = {}
        for j in jobs:
            by_stage.setdefault(j.stage, set()).add(j.name)
        for j in jobs:
            if j.kind == "template" or any(x.kind == "template" and x.stage == j.stage for x in jobs):
                continue
            dep = j.node.get("dependsOn")
            for d in ([dep] if isinstance(dep, str) else dep or []):
                if isinstance(d, str) and "${{" not in d and d not in by_stage.get(j.stage, set()):
                    add(line_of(d, line_of(j.node)), "error", "DEP001",
                        f"El job '{j.name}' depende de '{d}', que no es un job de su stage.")

    m = re.search(r"(stageDependencies|dependencies)\.[\w.]+\.outputs\[", text)
    if m and "isoutput=true" not in text.lower():
        add(text[: m.start()].count("\n") + 1, "info", "OUT001",
            "Se leen outputs de otro job/stage y este fichero no emite ninguno con 'isOutput=true': "
            "comprueba que lo haga el script o template que los genera.")

    uses_other_repo = any(
        isinstance(s.get("checkout"), str) and s.get("checkout") not in ("self", "none")
        for j in jobs for s in j.steps
    )

    # ---- condition: sin funcion de estado --------------------------------
    def check_condition(node, what, sev):
        c = node.get("condition")
        if not isinstance(c, str) or whole_template_expr(c) or STATUS_FN.search(c):
            return
        add(line_of(c, line_of(node)), sev, "COND001",
            f"'condition:' de {what} sin funcion de estado: sustituye al succeeded() implicito, asi que se "
            "ejecuta aunque lo anterior falle y tambien tras cancelar el run. Escribe "
            "'and(succeeded(), ...)' (o always() / not(canceled()) si es lo que quieres).")

    for st in stages:
        if st.get("stage"):
            check_condition(st, f"el stage '{st['stage']}'", "warning")
    for j in jobs:
        if j.kind != "template":
            if j.node is not root:
                check_condition(j.node, f"el job '{j.name}'", "warning")
            for s in j.steps:
                check_condition(s, "un step", "info")

    # ---- Stage de despliegue sin lockBehavior ----------------------------
    if "lockBehavior" not in root:
        for st in stages:
            sname = st.get("stage")
            if not sname or "lockBehavior" in st:
                continue
            deploys = any(j.kind == "deployment" and j.stage_node is st for j in jobs)
            if deploys or is_deploy_name(str(sname)):
                add(line_of(st), "info", "LOCK001",
                    f"El stage '{sname}' parece un despliegue y no tiene 'lockBehavior': dos runs del mismo "
                    "pipeline entran a la vez. 'lockBehavior: sequential' los pone en cola por orden de "
                    "llegada; 'runLatest' cancela los que esperan y han sido superados por un run posterior "
                    "de la misma rama. Entre pipelines distintos hace falta ademas el check Exclusive lock "
                    "en un recurso comun (lo habitual, el environment).")

    # ---- Macro de una variable que solo fija otro job con setvariable ----
    real_jobs = [j for j in jobs if j.kind != "template"]
    set_in: dict[int, set[str]] = {}
    for j in real_jobs:
        got: set[str] = set()
        for s in j.steps:
            for _, b in step_scripts(s):
                got.update(n.lower() for n in SETVAR.findall(str(b)))
        set_in[id(j)] = got
    root_declared, root_tpl = declared_vars(root.get("variables"))
    for j in real_jobs:
        if len(real_jobs) < 2:
            break
        st_declared, st_tpl = declared_vars((j.stage_node or {}).get("variables"))
        job_declared, job_tpl = declared_vars(j.node.get("variables")) if j.node is not root else (set(), False)
        if root_tpl or st_tpl or job_tpl:
            continue        # las variables pueden venir de una plantilla
        strategy = j.node.get("strategy")
        matrix = strategy.get("matrix") if isinstance(strategy, dict) else None
        legs: set[str] = set()
        if isinstance(matrix, dict):
            for leg in matrix.values():
                if isinstance(leg, dict):
                    legs.update(str(k).lower() for k in leg)
        own = set_in[id(j)] | root_declared | st_declared | job_declared | legs
        foreign = {n: k.name for k in real_jobs if k is not j for n in set_in[id(k)] if n not in own}
        if not foreign:
            continue
        seen: set[str] = set()

        def macro_use(ln, texto, j=j, foreign=foreign, seen=seen):
            for mm in MACRO.finditer(texto):
                n = mm.group(1).lower()
                if n in foreign and n not in seen and n not in SHELL_COMMANDS:
                    seen.add(n)
                    add(ln, "warning", "OUT002",
                        f"'$({mm.group(1)})' se usa en el job '{j.name}', pero esa variable solo la fija "
                        f"task.setvariable en el job '{foreign[n]}', y una variable asi no sale de su job. "
                        "La macro queda sin resolver: bash la ejecuta como comando ('command not found') y "
                        "el step puede terminar en verde. Emitela con 'isOutput=true' y mapeala en "
                        "'variables:' con $[ dependencies... ] o $[ stageDependencies... ].")

        for s in j.steps:
            for _, b in step_scripts(s):
                for ln, content in body_lines(b):
                    macro_use(ln, content)
            for blk in (s.get("env"), s.get("inputs")):
                if isinstance(blk, dict):
                    for v in blk.values():
                        if isinstance(v, str) and getattr(v, "style", None) not in ("|", ">"):
                            macro_use(line_of(v, line_of(s)), v)

    # ---- Por job y step --------------------------------------------------
    no_pool: list[Job] = []
    latest_seen: set[int] = set()
    for j in jobs:
        if j.kind == "template":
            continue
        info = pool_info(j.pool)
        env = pool_env(info, profile)
        os_ = pool_os(info, profile)
        jline = line_of(j.node)
        maybe_linux = os_ != "windows"       # desconocido (templates de steps, pool sin perfil): puede serlo
        pp = _profile_pool(info, profile)

        if info["kind"] == "self" and "timeoutInMinutes" not in j.node:
            add(jline, "info", "JOB001",
                f"Job '{j.name}' en agente propio sin 'timeoutInMinutes' (60 min por defecto): fijalo a lo que "
                "tarda de verdad + margen, para que un cuelgue no retenga el agente.")
        if j.pool is None and not template:
            envn = j.node.get("environment")
            vm = isinstance(envn, dict) and str(envn.get("resourceType", "")).lower() == "virtualmachine"
            if not vm:                       # solo con un recurso VM los steps corren en la VM, sin pool
                no_pool.append(j)
        img = info["image"] or ""
        pline = line_of(j.pool, jline)
        override = any(d.strip().lower().startswith("imageoverride") for d in info["demands"])
        if info["kind"] == "hosted" and not img and not override and pline not in latest_seen:
            latest_seen.add(pline)
            add(pline, "info", "POOL002",
                "Pool de Microsoft sin 'vmImage': se usa la imagen por defecto ('ubuntu-latest' segun "
                "Learn), una etiqueta que cambia de sistema sin tocar tu YAML. Fija el sistema "
                "(ubuntu-24.04, windows-2025...).")
        if info["kind"] == "hosted" and img.lower().endswith("-latest") and pline not in latest_seen:
            latest_seen.add(pline)
            add(pline, "info", "POOL002",
                f"vmImage '{img}' es una etiqueta movil: Microsoft la pasa a la version siguiente del "
                "sistema sin tocar tu YAML (el 27/11/2026 'ubuntu-latest' ya era Ubuntu 26 "
                "mientras la tabla de Learn decia 24.04). Fija el sistema (ubuntu-24.04, windows-2025...) y "
                "decide tu cuando saltar; las herramientas preinstaladas cambian igualmente: fijalas aparte.")
        if pp and pp.get("exigeDemandDeAgente") and pp.get("agente") and not info["agent"]:
            add(line_of(j.pool, jline), "warning", "POOL001",
                f"Pool {info['name']} sin demand 'Agent.Name -equals {pp['agente']}': puede caer en otro "
                "agente del pool.")

        scripts_all = [(s, k, b) for s in j.steps for k, b in step_scripts(s)]
        git_push = any("git push" in b for _, _, b in scripts_all)
        checkouts = [s for s in j.steps if "checkout" in s]
        persist = any(s.get("persistCredentials") is True for s in checkouts)
        # La alternativa buena a persistCredentials: la cabecera por GIT_CONFIG_* en el
        # entorno del git que la necesita (security.md), sin tocar .git/config
        env_auth = any("GIT_CONFIG_" in b and "extraheader" in b for _, _, b in scripts_all)
        if git_push and not persist and not env_auth:
            add(jline, "warning", "GIT001",
                f"El job '{j.name}' hace 'git push' sin 'persistCredentials: true' ni cabecera por GIT_CONFIG_*: "
                "el push dependera de credenciales cacheadas en el agente (que ademas no deberian existir).")
        if persist and not re.search(r"git\s+(push|fetch|pull|ls-remote|tag)", " ".join(b for _, _, b in scripts_all)):
            for s in checkouts:
                if s.get("persistCredentials") is True:
                    add(line_of(s, jline), "info", "SEC015",
                        "persistCredentials: true y ningun script inline del job usa git autenticado: si tampoco "
                        "lo hacen los scripts que llama, quitalo (deja el token en .git/config para todos los steps).")

        for s in j.steps:
            sline = line_of(s, jline)
            task = s.get("task")
            if isinstance(task, str):
                tl = task.lower()
                tk = re.sub(r"^([^@]+@\d+)\..*$", r"\1", tl)     # CopyFiles@1.1.4 -> copyfiles@1
                if "@" not in task:
                    add(sline, "error", "TASK001", f"Tarea '{task}' sin version mayor (@N).")
                elif tk in DEPRECATED_TASKS:
                    if tk in DEPRECATED_ONLY:
                        add(sline, "warning", "TASK002",
                            f"'{task}' es una version antigua u obsoleta (no esta en la lista de retirada "
                            f"del 24/11/2026): usa {DEPRECATED_TASKS[tk]}.")
                    else:
                        add(sline, "warning", "TASK002",
                            f"'{task}' esta retirada desde el 24/11/2026 (sin soporte ni parches): por ahora "
                            "se ejecuta sin fallar (Learn anuncia un error de retirada que no falla el run; en "
                            "las cuatro tareas probadas el 27/11/2026 solo habia avisos), pero se elimina el "
                            f"15/03/2027 y ese dia el run fallara. Usa {DEPRECATED_TASKS[tk]}.")
                if tl.startswith("manualvalidation@") and env != "SERVER":
                    add(sline, "error", "MV001", "ManualValidation solo funciona en un job agentless ('pool: server').")

            is_dl = (isinstance(s.get("download"), str) and s.get("download") != "none") or \
                    (isinstance(task, str) and task.lower().startswith("downloadpipelineartifact"))
            no_pa = (profile or {}).get("sinDescargaDePipelineArtifacts") or {}
            if is_dl and env and env in (no_pa.get("entornos") or []):
                add(sline, "warning", "ART001",
                    f"Descarga de Pipeline Artifacts en {env}: {no_pa.get('motivo', 'ese entorno no los descarga')}. "
                    "En esos pools usa PublishBuildArtifacts@1 / DownloadBuildArtifacts@1.")

            # Secretos en los argumentos de una tarea: acaban en argv igual que dentro del script
            if isinstance(task, str) and isinstance(s.get("inputs"), dict):
                for ik, iv in s["inputs"].items():
                    if isinstance(iv, str) and re.search(r"(?i)arguments|options$|^args$", str(ik)):
                        for mm in MACRO.finditer(iv):
                            if is_secret_name(mm.group(1)):
                                add(line_of(iv, sline), "warning", "SEC002",
                                    f"'$({mm.group(1)})' en '{ik}' de {task}: el valor llega al proceso como "
                                    "argumento (visible en 'ps' para cualquier usuario del host). Mapealo en "
                                    "'env:' y que el script lo lea del entorno.")

            env_secrets = step_secret_env(s)
            bash_body = s.get("bash")
            if bash_body is None and isinstance(task, str) and task.lower().startswith("bash@") \
                    and isinstance(s.get("inputs"), dict):
                bash_body = s["inputs"].get("script")
            if isinstance(bash_body, str):
                cmds = [strip_sh_comment(c) for _, c in body_lines(bash_body)]
                cmds = [c for c in cmds if c.strip()]            # sin comentarios: '# set -e' no cuenta
                if len(cmds) > 1 and not ERREXIT.search("\n".join(cmds)):
                    add(line_of(bash_body, sline), "info", "BASH001",
                        "Script bash de varias lineas sin 'set -e': la tarea ejecuta 'bash <fichero>' sin "
                        "opciones, bash sigue tras un comando fallido y el step solo falla si el script "
                        "termina con codigo distinto de cero (el de su ultimo comando). Empieza con "
                        "'set -euo pipefail'.")
            if isinstance(s.get("env"), dict):
                for k, v in s["env"].items():
                    libres = unsanitized_free_params(v, runtime_free | webhooks) if isinstance(v, str) else []
                    if libres:
                        add(line_of(v, sline), "warning", "SEC021",
                            f"'{k}' recibe por env: el texto libre de 'parameters.{libres[0]}' con su '$': el "
                            "agente expande las macros tambien en los valores de env:, asi que quien lanza el "
                            "run puede escribir '$(SECRETO)' y el script recibe el secreto. Quita el '$' al "
                            f"compilar: ${{{{ replace(parameters.{libres[0]}, '$', '') }}}} (o cierra el "
                            "parametro con 'values:').")
                    if isinstance(v, str) and TLS_OFF.search(f"{k}={v}"):
                        add(line_of(v, sline), "warning", "SEC005",
                            f"'{k}={v}' desactiva la verificacion TLS: cualquiera en la red puede suplantar al "
                            "servidor y leer las credenciales. Confia en la CA (NODE_EXTRA_CA_CERTS, truststore).")
                    if internal_host and env == "HOSTED" and isinstance(v, str) and internal_host.search(v):
                        add(line_of(v, sline), "error", "NET001",
                            f"'{internal_host.search(v).group(0)}' desde un agente hosted: no alcanza la red interna.")

            for kind, body in step_scripts(s):
                has_xtrace = False
                for ln, content in body_lines(body):
                    # bash es bash en cualquier agente; 'script:' solo es sh en Linux/macOS (en Windows es cmd)
                    code = strip_sh_comment(content) if kind == "bash" or (kind == "script" and os_ == "linux") \
                        else content
                    if re.search(r"\bset\s+-[a-wyz]*x|\bset\s+-o\s+xtrace|Set-PSDebug\s+-Trace\s+[12]", code):
                        has_xtrace = True
                        if env_secrets:
                            add(ln, "warning", "SEC007",
                                f"xtrace en un step con secretos en el entorno ({', '.join(env_secrets)}): cada "
                                "comando sale expandido en el log y el enmascarado solo tapa el valor exacto y "
                                "pocas codificaciones directas (no trozos, ni el valor mezclado con otro texto, "
                                "como una cabecera Basic).")

                    # Inyeccion: parametros de ejecucion y payloads de webhook
                    for pm in re.finditer(r"\$\{\{\s*parameters\.([A-Za-z0-9_]+)((?:\.[\w\[\]'\"]+)*)\s*\}\}", code):
                        pname = pm.group(1)
                        if pname in webhooks:
                            add(ln, "error", "SEC004",
                                f"Payload del webhook '{pname}' pegado en el script: el contenido lo controla quien "
                                "dispara el evento (p.ej. el titulo de un work item) y se ejecuta como codigo. "
                                "Pasa solo ids por 'env:' y relee el resto por REST.")
                        elif pname in runtime_free:
                            add(ln, "warning", "SEC001",
                                f"'${{{{ parameters.{pname} }}}}' (string libre del dialogo de ejecucion) se pega en "
                                "el script antes de ejecutarlo: comillas, ';' o '$(...)' cambian el comando. "
                                "Pasalo por 'env:' o restringelo con 'values:'.")
                    for mm in MACRO.finditer(code):
                        if is_secret_name(mm.group(1)):
                            add(ln, "warning", "SEC002",
                                f"'$({mm.group(1)})' dentro del script: el valor se pega en el texto del comando "
                                "(visible en 'ps' para cualquier usuario del host, en ficheros temporales del "
                                "script y en el log si se transforma). Mapealo en 'env:' y usa la variable de entorno.")
                    if ARGV_SECRET.search(code) and not MACRO.search(ARGV_SECRET.search(code).group(0)):
                        add(ln, "warning", "SEC017",
                            "Credencial en la linea de comandos (via variable de shell): el proceso la expone en "
                            "argv, visible con 'ps' para cualquier usuario del host mientras corre. Pasala por "
                            "fichero (curl -H @f, --netrc-file, -K), stdin (--password-stdin) o entorno.")
                    if TLS_OFF.search(code):
                        add(ln, "warning", "SEC005",
                            "Verificacion TLS desactivada: un atacante en la red puede suplantar al servidor y "
                            "llevarse las credenciales. Importa la CA interna en vez de desactivarla.")
                    if PIPE_EXEC.search(code):
                        add(ln, "warning", "SEC006",
                            "Codigo descargado y ejecutado sin verificar (curl|bash, iex(iwr...)): descarga a "
                            "fichero, comprueba su SHA-256 contra un valor fijado en el repo y ejecutalo despues.")
                    if DUMP_ENV.search(code):
                        add(ln, "warning", "SEC008",
                            "Vuelca todas las variables de entorno al log: incluidos secretos transformados que "
                            "el enmascarado no reconoce. Imprime solo las que necesites.")
                    sv = re.search(r"##vso\[task\.setvariable\s+([^\]]*)\]", code)
                    if sv:
                        props = sv.group(1)
                        vname = re.search(r"variable=([^;\]\s]+)", props)
                        if vname and is_secret_name(vname.group(1)) and "issecret=true" not in props.lower():
                            add(ln, "warning", "SEC009",
                                f"setvariable de '{vname.group(1)}' sin 'issecret=true': el valor no se enmascara "
                                "en los logs de los steps siguientes.")
                    if HOME_CREDS.search(code):
                        add(ln, "warning", "SEC010",
                            "Escribe credenciales en el HOME del usuario del agente (~/.netrc, ~/.npmrc, "
                            "~/.docker/config.json, git config --global, az login...): persisten y las leen los "
                            "siguientes jobs de cualquier pipeline en ese agente. Usa config local al workspace "
                            "o variables de entorno, y borra en un step con 'condition: always()'.")
                    if maybe_linux and kind in ("bash", "script") and re.search(r"\bmktemp\b(?![^\n]*(-p\s|--tmpdir|AGENT_TEMPDIRECTORY|Agent\.TempDirectory|\$\{?TMPDIR))", code) \
                            and "TMPDIR=" not in str(body):
                        add(ln, "warning" if env_secrets else "info", "SEC012",
                            "mktemp sin directorio crea el fichero en /tmp (compartido y persistente). Usa "
                            "'mktemp -p \"$AGENT_TEMPDIRECTORY\"' o exporta TMPDIR=$AGENT_TEMPDIRECTORY.")
                    tmp_vars = set(re.findall(r"(\w+)=\$\(mktemp", str(body)))
                    py = re.search(r"(?:^|[\s;&|(])(?:/usr/bin/)?python3?((?:\s+-[A-Za-z]+)*)\s+(\S+)", code)
                    if env_secrets and py and "I" not in py.group(1).replace("-", ""):
                        target = py.group(2).strip("\"'")
                        risky = target in ("-c", "-") or re.search(r"-\w*c\b", py.group(1)) or "/tmp/" in target or \
                            any(target in (f"${v}", f"${{{v}}}") for v in tmp_vars)
                        if risky:
                            add(ln, "warning", "SEC018",
                                "python3 sin -I ejecutando codigo de -c, stdin o un fichero de /tmp en un step con "
                                "secretos: sys.path[0] es el directorio actual o /tmp, y un json.py plantado alli se "
                                "ejecuta con los secretos en el entorno. Usa '/usr/bin/python3 -I' (o el script "
                                "versionado del checkout, que importa de su propia carpeta).")
                    for um_ in UNTRUSTED_MACROS:
                        if f"$({um_})" in code:
                            add(ln, "warning", "SEC020",
                                f"'$({um_})' pegado en el script: lo escribe otra persona. Como codigo, inyecta "
                                "comandos; impreso, un '##vso[...]' en el texto lo ejecuta el agente (subir "
                                "ficheros, fijar variables, cambiar el PATH). Pasalo por env: y neutraliza '##vso'.")
                            break
                    if maybe_linux and re.search(r"(?<![\w$])/tmp/", code) and kind in ("bash", "script"):
                        add(ln, "warning" if env_secrets else "info", "SEC012",
                            "Ruta en /tmp: es compartido, persiste entre jobs y con umask 022 es legible por otros "
                            "usuarios. Usa $(Agent.TempDirectory) (se vacia al acabar el job) con "
                            "'umask 077; f=$(mktemp -p \"$AGENT_TEMPDIRECTORY\")' y 'trap \"rm -f $f\" EXIT'.")
                    um = UNPINNED.search(code)
                    if um:
                        pkg = next(g for g in (um.group("a"), um.group("b"), um.group("c"), um.group("d")) if g)
                        if pkg.startswith("-") or pkg in ("-r", "requirements.txt", "."):
                            pass
                        elif "@latest" in pkg:
                            add(ln, "warning", "SEC016",
                                f"'{pkg}': '@latest' instala lo que se publique manana. Fija la version.")
                        elif not re.search(r"(@\d|==\d)", pkg):
                            add(ln, "info", "SEC016",
                                f"'{pkg}' sin version fijada: un paquete comprometido o un cambio mayor entra solo "
                                "en el siguiente run. Fija la version (pkg@X.Y.Z / pkg==X.Y.Z).")

                    # --- no seguridad -------------------------------------
                    if kind == "powershell" and re.search(r"(Set-Content|Out-File|Add-Content)[^\n]*-Encoding\s+UTF8\b", code, re.I):
                        add(ln, "warning", "PS001",
                            "Windows PowerShell 5.1 escribe UTF-8 CON BOM (jq y json de Python lo rechazan). Usa "
                            "[IO.File]::WriteAllText($p, $t, (New-Object Text.UTF8Encoding $false)).")
                    if kind == "powershell":
                        for am in re.finditer(r"(?<![\w$-])(--?[A-Za-z][\w-]*)\s+(\"\"|'')(?=\s|$|`)", code):
                            if am.group(1).lower() not in PS_OPERATORS:
                                add(ln, "warning", "PS002",
                                    "Argumento vacio a un binario nativo: Windows PowerShell 5.1 lo descarta y el flag "
                                    "se queda sin valor. Construye un array de argumentos sin el flag si esta vacio.")
                                break
                    if re.search(r"\bcurl\b[^\n]*\s(-d|--data|--data-raw)\s+['\"]\{", code):
                        add(ln, "warning", "CURL001",
                            "JSON inline en la linea de comandos de curl: con texto libre se rompe (comillas, pagina "
                            "de codigos de Git Bash, expansion de llaves de MSYS). Escribelo a fichero y usa "
                            "--data-binary @fichero.")
                    if internal_host and env == "HOSTED" and internal_host.search(code):
                        add(ln, "error", "NET001",
                            f"'{internal_host.search(code).group(0)}' desde un agente hosted: no alcanza la red interna.")
                    for rule in (profile or {}).get("soloDesde") or []:
                        if env and env not in rule["entornos"] and re.search(rule["patron"], code, re.I):
                            add(ln, "warning", "NET002",
                                f"{rule.get('que', rule['patron'])} desde {env}: solo se alcanza desde "
                                f"{', '.join(rule['entornos'])}. {rule.get('arreglo', '')}".rstrip())
                    for rule in (profile or {}).get("comandosAusentes") or []:
                        if kind in ("bash", "script") and env in rule["entornos"] and \
                                re.search(rf"(^|[\s;&|(]){re.escape(rule['comando'])}\s", code):
                            add(ln, "info", "PY001",
                                f"'{rule['comando']}' no existe en los agentes de {env}: usa '{rule['usa']}'.")
                    if "Build.SourceVersion" in code and uses_other_repo:
                        add(ln, "warning", "SRC001",
                            "Build.SourceVersion es el commit de 'self' (pipelines) en runs manuales o programados, "
                            "y el del repo que disparo en runs por trigger de recurso: no identifica de forma fiable "
                            "el codigo compilado. Usa 'git -C <carpeta> rev-parse HEAD'.")
    if no_pool:
        nombres = ", ".join(sorted({x.name for x in no_pool if x.name != "__default"})) or "el job implicito"
        add(line_of(no_pool[0].node), "warning", "POOL002",
            f"Sin 'pool' en ningun nivel ({nombres}): el job va al pool por defecto de la definicion; en las "
            "pruebas del 27/11/2026 fue un agente de Microsoft con la imagen de 'ubuntu-latest' (Ubuntu 26, "
            "no la 24.04 que decia Learn). Declara el pool: 'vmImage' con version o el pool propio. (Un "
            "deployment sobre un recurso VM del environment no lo necesita: sus steps corren en la VM.)")
    return f


def iter_files(paths):
    for p in paths:
        p = Path(p)
        if p.is_dir():
            for q in sorted(p.rglob("*")):
                if q.suffix.lower() in (".yml", ".yaml") and not {"node_modules", ".git"} & set(q.parts):
                    yield q
        elif p.exists():
            yield p
        else:
            sys.stderr.write(f"No existe: {p}\n")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--profile", default="auto",
                    help="auto (por el remoto de git), none, un nombre de scripts/profiles/ o una ruta .json")
    ap.add_argument("--skip", default="", help="prefijos de regla a omitir, separados por comas (ICON,PS)")
    ap.add_argument("--only", choices=["all", "security"], default="all")
    ap.add_argument("--min-severity", choices=list(SEVERITIES), default="info")
    ap.add_argument("--strict", action="store_true", help="avisos de seguridad = errores")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--icon-ref", nargs="*", default=[],
                    help="carpetas de referencia para ICON005 (no se informa de ellas)")
    a = ap.parse_args(argv)

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    first = next((Path(x) for x in a.paths if Path(x).exists()), Path.cwd())
    profile = load_profile(a.profile, first if first.is_dir() else first.parent)
    skip = tuple(x.strip().upper() for x in a.skip.split(",") if x.strip())
    icons = not any("ICON".startswith(x) or x.startswith("ICON") for x in skip)
    findings: list[Finding] = []
    names: list = []
    n = 0
    checked: set[str] = set()
    for fp in iter_files(a.paths):
        n += 1
        checked.add(str(fp))
        findings.extend(check_file(fp, profile, names, icons))
    if icons:
        seen = {Path(c).resolve() for c in checked}
        for fp in iter_files(a.icon_ref):
            if fp.resolve() not in seen:
                icon_names(fp, names, profile)  # solo sus nombres, para ICON005
        findings.extend(x for x in check_icon_consistency(names) if x.path in checked)
    if skip:
        findings = [x for x in findings if not x.rule.upper().startswith(skip)]
    if a.only == "security":
        findings = [x for x in findings if x.rule.startswith("SEC") or x.rule == "NET001"]
    if a.strict:
        for x in findings:
            if x.rule.startswith("SEC") and x.severity == "warning":
                x.severity = "error"
    findings = [x for x in findings if SEVERITIES[x.severity] >= SEVERITIES[a.min_severity]]
    findings.sort(key=lambda x: (x.path, x.line, -SEVERITIES[x.severity], x.rule))

    if a.json:
        print(json.dumps([asdict(x) for x in findings], ensure_ascii=False, indent=2))
    else:
        for x in findings:
            print(f"{x.path}:{x.line}: {x.severity.upper()} [{x.rule}] {x.message}")
        c = {s: sum(1 for x in findings if x.severity == s) for s in SEVERITIES}
        perfil = f"perfil {profile['organizacion']}" if profile else "sin perfil de organizacion"
        print(f"\n{n} fichero(s): {c['error']} error(es), {c['warning']} aviso(s), {c['info']} info. ({perfil})")
    return 1 if any(x.severity == "error" for x in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
