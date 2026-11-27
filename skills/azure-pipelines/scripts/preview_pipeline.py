#!/usr/bin/env python3
"""Valida un YAML en el servidor de Azure DevOps sin ejecutarlo (preview run).

Llama a POST {org}/{project}/_apis/pipelines/{id}/preview con `yamlOverride`:
Azure DevOps expande templates, parametros y expresiones `${{ }}` igual que
al encolar, y devuelve el YAML final o el error exacto (template que no
existe, parametro de tipo incorrecto, clave desconocida, expresion invalida,
recurso sin autorizar...). No crea ningun run y no necesita permiso de
"Queue builds".

    python preview_pipeline.py --org <org> --project <proyecto> --definition 53 \
        --file ci/nightly-full-build.yml [--branch refs/heads/mi-rama] \
        [--param emailOnSuccess=true] [--out expanded.yml]

`--definition` acepta el id o el nombre exacto de la definicion. Para un
pipeline que aun no tiene definicion, usa una existente del MISMO repo y con
el YAML en la MISMA carpeta: las rutas relativas de los templates se
resuelven desde la ruta del YAML de esa definicion, y los templates se leen
de la rama `--branch` (por defecto la rama por defecto), no de tu disco.
Sube antes la rama si cambiaste templates.

Autenticacion, por variable de entorno (nunca por argumento, para que el
token no quede en el historial ni en `ps`):
  ADO_PAT                    PAT con scope Build (read)
  SYSTEM_ACCESSTOKEN         token del job, si corre dentro de un pipeline
  (ninguna)                  `az account get-access-token` de Azure CLI
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

ADO_RESOURCE = "499b84ac-1321-427f-aa17-267ca6975798"  # app id de Azure DevOps en Entra ID
API = "7.1"


def auth_header() -> str:
    pat = os.environ.get("ADO_PAT") or os.environ.get("AZURE_DEVOPS_EXT_PAT")
    if pat:
        return "Basic " + base64.b64encode(f":{pat}".encode()).decode()
    tok = os.environ.get("SYSTEM_ACCESSTOKEN")
    if tok:
        return "Bearer " + tok
    az = shutil.which("az") or shutil.which("az.cmd")
    if az:
        r = subprocess.run([az, "account", "get-access-token", "--resource", ADO_RESOURCE,
                            "--query", "accessToken", "-o", "tsv"], capture_output=True, text=True)
        if r.returncode == 0 and r.stdout.strip():
            return "Bearer " + r.stdout.strip()
    sys.exit("Sin credenciales: define ADO_PAT (scope Build read) o haz 'az login'.")


def call(method: str, url: str, auth: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": auth, "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            msg = json.loads(raw).get("message", raw)
        except json.JSONDecodeError:
            msg = raw[:500] if not raw.lstrip().startswith("<") else "(pagina HTML: token invalido o sin permiso)"
        sys.stderr.write(f"HTTP {e.code}: {msg}\n")
        sys.exit(1)


def resolve_definition(base: str, auth: str, ref: str) -> int:
    if ref.isdigit():
        return int(ref)
    url = f"{base}/_apis/pipelines?api-version={API}&$top=1000"
    for p in call("GET", url, auth).get("value", []):
        if p.get("name") == ref:
            return int(p["id"])
    sys.exit(f"No hay ninguna definicion llamada '{ref}' en el proyecto.")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--org", required=True, help="organizacion de dev.azure.com")
    ap.add_argument("--project", required=True)
    ap.add_argument("--definition", required=True, help="id o nombre de una definicion existente")
    ap.add_argument("--file", required=True, help="YAML local que se previsualiza")
    ap.add_argument("--branch", help="rama de la que se leen los templates (refs/heads/...)")
    ap.add_argument("--param", action="append", default=[], help="parametro de ejecucion nombre=valor")
    ap.add_argument("--out", help="fichero donde guardar el YAML expandido")
    a = ap.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    base = f"https://dev.azure.com/{urllib.parse.quote(a.org)}/{urllib.parse.quote(a.project)}"
    auth = auth_header()
    pid = resolve_definition(base, auth, a.definition)

    with open(a.file, encoding="utf-8-sig") as fh:
        yaml_text = fh.read()
    body: dict = {"previewRun": True, "yamlOverride": yaml_text}
    if a.param:
        body["templateParameters"] = dict(p.split("=", 1) for p in a.param)
    if a.branch:
        ref = a.branch if a.branch.startswith("refs/") else f"refs/heads/{a.branch}"
        body["resources"] = {"repositories": {"self": {"refName": ref}}}

    res = call("POST", f"{base}/_apis/pipelines/{pid}/preview?api-version={API}", auth, body)
    final = res.get("finalYaml")
    if not final:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 1
    if a.out:
        with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(final)
        print(f"OK: YAML expandido ({len(final.splitlines())} lineas) en {a.out}")
    else:
        print(final)
    return 0


if __name__ == "__main__":
    sys.exit(main())
