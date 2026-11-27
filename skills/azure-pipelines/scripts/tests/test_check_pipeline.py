"""Tests de check_pipeline.py: cada regla salta en el fixture con fallos plantados
y el esqueleto seguro de assets/ sale limpio. python -m unittest discover -s tests"""
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
# check_pipeline sale con sys.exit(2) al importarse sin PyYAML (el Python de
# Ubuntu no lo trae): sin PyYAML los tests se saltan en vez de romper la
# ejecucion entera con un INTERNALERROR
try:
    import yaml  # noqa: F401
except ImportError:
    raise unittest.SkipTest("Falta PyYAML (pip install pyyaml): se saltan los tests del comprobador")
import check_pipeline as cp  # noqa: E402

SKILL = HERE.parent.parent
FIX = HERE / "fixtures"
# El perfil se pasa siempre explicito: 'auto' depende del remoto de git de donde corran los tests.
# Es un perfil de ejemplo (organizacion ficticia): la skill se distribuye sin perfiles reales.
PROFILE_FILE = FIX / "profiles" / "acme.json"
ACME = cp.load_profile(str(PROFILE_FILE))
ORG_RULES = {"NET001", "NET002", "POOL001", "ART001", "SEC014", "PY001"}


def rules(path, profile=ACME):
    return {(f.rule, f.line) for f in cp.check_file(Path(path), profile)}


def run_main(*args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cp.main([str(a) for a in args])
    return code, buf.getvalue()


class InsecureFixture(unittest.TestCase):
    """Fixture con los nombres del perfil de ejemplo, revisado con ese perfil."""

    @classmethod
    def setUpClass(cls):
        cls.found = rules(FIX / "insecure.yml")
        cls.ids = {r for r, _ in cls.found}

    def test_security_rules_fire(self):
        expected = {"SEC001", "SEC002", "SEC003", "SEC004", "SEC005", "SEC006", "SEC007",
                    "SEC008", "SEC009", "SEC010", "SEC013", "SEC014", "SEC015", "SEC016",
                    "SEC017", "SEC019"}
        self.assertEqual(expected - self.ids, set())

    def test_correctness_rules_fire(self):
        expected = {"TRG001", "TASK001", "TASK002", "DEP001", "MV001", "NET001", "NET002",
                    "PS001", "PS002", "PARAM001", "JOB001"}
        self.assertEqual(expected - self.ids, set())

    def test_powershell_comparison_is_not_an_empty_argument(self):
        # linea 'if ($x -eq "") { }' del fixture
        self.assertNotIn(("PS002", 49), self.found)

    def test_new_host_rules(self):
        for r in ("SEC012", "SEC018", "SEC020"):
            self.assertIn(r, self.ids)

    def test_continuation_lines_are_joined(self):
        # curl en una linea y --user en la siguiente
        self.assertIn(("SEC017", 74), self.found)

    def test_docker_login_password_in_argv(self):
        self.assertIn(("SEC017", 42), self.found)

    def test_without_profile_only_generic_rules(self):
        ids = {r for r, _ in rules(FIX / "insecure.yml", None)}
        self.assertEqual(ids & ORG_RULES, set())
        for r in ("SEC001", "SEC002", "SEC004", "SEC005", "SEC009", "SEC017", "TRG001", "DEP001"):
            self.assertIn(r, ids)


class GenericFixture(unittest.TestCase):
    """Sin perfil: pools que el comprobador no conoce y agentes hosted."""

    @classmethod
    def setUpClass(cls):
        cls.found = cp.check_file(FIX / "generic.yml", None)
        cls.at = {(f.rule, f.line) for f in cls.found}

    def test_group_at_pipeline_level_with_stages_in_different_pools(self):
        msg = [f.message for f in self.found if f.rule == "SEC013"]
        self.assertEqual(len(msg), 1, msg)
        self.assertIn("pool build-pool", msg[0])
        self.assertIn("HOSTED", msg[0])

    def test_secret_in_task_arguments(self):
        self.assertIn(("SEC002", 17), self.at)

    def test_setvariable_of_a_secret_is_seen_on_linux(self):
        # antes, en un pool Linux, todo lo que seguia al primer '#' se trataba como comentario
        self.assertIn(("SEC009", 33), self.at)

    def test_shell_comments_are_not_code(self):
        self.assertNotIn(("SEC005", 20), self.at)
        self.assertNotIn(("SEC005", 21), self.at)

    def test_script_on_windows_is_cmd(self):
        self.assertIn(("SEC005", 44), self.at)

    def test_no_org_rules(self):
        self.assertEqual({r for r, _ in self.at} & ORG_RULES, set())


class ShellComments(unittest.TestCase):
    def test_strip(self):
        s = cp.strip_sh_comment
        self.assertEqual(s("echo hola # adios"), "echo hola ")
        self.assertEqual(s("# todo comentario"), "")
        self.assertEqual(s('echo "##vso[task.setvariable variable=x]1"'), 'echo "##vso[task.setvariable variable=x]1"')
        self.assertEqual(s("echo '# no' # si"), "echo '# no' ")
        self.assertEqual(s('n=${#arr[@]}; m=$#'), 'n=${#arr[@]}; m=$#')
        self.assertEqual(s('curl "https://x/y#frag" -k'), 'curl "https://x/y#frag" -k')
        self.assertEqual(s('echo "a \\" # b" # c'), 'echo "a \\" # b" ')


class Profiles(unittest.TestCase):
    def test_none_and_named(self):
        self.assertIsNone(cp.load_profile("none"))
        self.assertIsNone(cp.load_profile(None))
        self.assertEqual(ACME["organizacion"], "acme")
        with self.assertRaises(SystemExit):
            cp.load_profile("no-existe")

    def test_named_profile_is_read_from_the_profiles_folder(self):
        real = cp.PROFILES_DIR
        try:
            cp.PROFILES_DIR = PROFILE_FILE.parent
            self.assertEqual(cp.load_profile("acme")["organizacion"], "acme")
        finally:
            cp.PROFILES_DIR = real

    def test_auto_follows_the_git_remote(self):
        real, real_dir = cp._git, cp.PROFILES_DIR
        try:
            cp.PROFILES_DIR = PROFILE_FILE.parent
            cp._git = lambda *a: "https://alguien@dev.azure.com/acme/Proyecto/_git/pipelines"
            self.assertEqual(cp.load_profile("auto", HERE)["organizacion"], "acme")
            cp._git = lambda *a: "https://github.com/otra-org/otro-repo.git"
            self.assertIsNone(cp.load_profile("auto", HERE))
            cp._git = lambda *a: None          # sin git o sin remoto
            self.assertIsNone(cp.load_profile("auto", HERE))
        finally:
            cp._git, cp.PROFILES_DIR = real, real_dir

    def test_pool_environment_and_os(self):
        pro = cp.pool_info({"name": "Default", "demands": ["Agent.Name -equals acme-agent-pro"]})
        self.assertEqual((cp.pool_env(pro, ACME), cp.pool_os(pro, ACME)), ("PRO", "linux"))
        self.assertEqual((cp.pool_env(pro, None), cp.pool_os(pro, None)), (None, None))
        dev = cp.pool_info({"name": "DEV"})
        self.assertEqual(cp.pool_os(dev, ACME), "windows")
        self.assertEqual(cp.pool_os(cp.pool_info({"vmImage": "windows-latest"}), None), "windows")
        self.assertEqual(cp.pool_os(cp.pool_info({"vmImage": "ubuntu-latest"}), None), "linux")
        self.assertEqual(cp.pool_identity(cp.pool_info({"name": "x"}), None), "pool x")

    def test_every_profile_is_well_formed(self):
        col = {cp._sin_vs(i["icono"]) for i in cp.ICONOS["coleccion"]}
        files = [*(SKILL / "scripts" / "profiles").glob("*.json"), *PROFILE_FILE.parent.glob("*.json")]
        for fp in sorted(files):
            prof = cp.read_profile(fp)
            self.assertTrue(prof.get("detecta", {}).get("remoto"), f"{fp.name}: sin detecta.remoto")
            envs = {p.get("entorno") for p in prof["_pools"].values()} | {"HOSTED", "SERVER"}
            for p in prof["_pools"].values():
                self.assertIn(p.get("so"), ("linux", "windows"), fp.name)
            for key in ("soloDesde", "comandosAusentes"):
                for r in prof.get(key) or []:
                    self.assertLessEqual(set(r["entornos"]), envs, f"{fp.name}: {key}")
            self.assertLessEqual(set((prof.get("sinDescargaDePipelineArtifacts") or {}).get("entornos") or []), envs)
            for r in prof.get("gruposPorEntorno") or []:
                self.assertLessEqual(set(r["prohibidoEn"]), envs, fp.name)
            extra = prof.get("iconos") or {}
            new = {cp._sin_vs(i["icono"]) for i in extra.get("coleccion") or []}
            for t, icon in (extra.get("por_tarea") or {}).items():
                self.assertIn(cp._sin_vs(icon), col | new, f"{fp.name}: {t}")
            ref = prof.get("referencia")
            if ref:
                self.assertTrue((SKILL / ref).is_file(), f"{fp.name}: no existe {ref}")

    def test_profile_can_add_icons(self):
        prof = {"organizacion": "x", "_pools": {}, "_agentes": {}, "_hosts": None,
                "iconos": {"coleccion": [{"icono": "🐳", "tarea": "Contenedores"}], "por_tarea": {"Docker": "🐳"}}}
        col, fixed = cp.icon_index(prof)
        self.assertIn("🐳", col)
        self.assertEqual(fixed["docker"], "🐳")
        self.assertNotIn("🐳", cp.icon_index(None)[0])


class GitPushCredentials(unittest.TestCase):
    def test_push_without_credentials_warns_and_env_header_does_not(self):
        found = cp.check_file(FIX / "git-push-auth.yml", ACME)
        jobs = [f.message for f in found if f.rule == "GIT001"]
        self.assertEqual(len(jobs), 1, jobs)
        self.assertIn("SinCredencial", jobs[0])


class SecretNames(unittest.TestCase):
    def test_secret_names(self):
        for n in ("ADO_PAT", "SONAR_TOKEN", "GF_ADMIN_PASS", "NVD_API_KEY", "TEAMS_WEBHOOK_URL",
                  "System.AccessToken", "ES_PASSWORD", "LITELLM_REPORTER_KEY", "MARKETPLACE_PAT"):
            self.assertTrue(cp.is_secret_name(n), n)

    def test_not_secret_names(self):
        for n in ("SECRET_SCAN_HIGH", "SONAR_PROJECT_KEY", "MODULE_PATH_UNIX", "PATH",
                  "Build.SourceVersion", "SCRIPTS_DIR", "PASS_COUNT"):
            self.assertFalse(cp.is_secret_name(n), n)


class Icons(unittest.TestCase):
    """Reglas ICON001-ICON005 y el indice generico de iconos.json: no dependen del perfil."""

    @classmethod
    def setUpClass(cls):
        cls.names = []
        a = cp.check_file(FIX / "icons.yml", None, cls.names)
        b = cp.check_file(FIX / "icons-b.yml", None, cls.names)
        cls.found = {(f.rule, f.line) for f in a if f.rule.startswith("ICON")}
        cls.found_b = {(f.rule, f.line) for f in b if f.rule.startswith("ICON")}
        cls.cross = {(Path(f.path).name, f.line) for f in cp.check_icon_consistency(cls.names)}

    def test_each_rule_fires_where_planted(self):
        self.assertEqual(self.found, {("ICON001", 23), ("ICON004", 31), ("ICON002", 33),
                                      ("ICON003", 35), ("ICON002", 37), ("ICON004", 39)})
        self.assertEqual(self.found_b, set())

    def test_same_step_same_icon_across_files(self):
        # 'Enviar email (PRO)' con 📧 y 'Enviar email (UAT)' con 📢: empate, se marcan los dos
        self.assertEqual(self.cross, {("icons.yml", 50), ("icons-b.yml", 12)})

    def test_majority_icon_is_the_reference(self):
        e = [("a.yml", 1, "📦", "publicar el email", "📦 Publicar el email"),
             ("b.yml", 2, "📦", "publicar el email", "📦 Publicar el email"),
             ("c.yml", 3, "📧", "publicar el email", "📧 Publicar el email")]
        self.assertEqual([(f.path, f.line) for f in cp.check_icon_consistency(e)], [("c.yml", 3)])

    def test_icon_parts(self):
        self.assertEqual(cp.icon_parts("2. 🔨 Compilar WAR(s)")[:2], ("🔨", "Compilar WAR(s)"))
        self.assertEqual(cp.icon_parts("12b. ⚙️ Preparar")[:2], ("⚙️", "Preparar"))
        self.assertIsNone(cp.icon_parts("Compilar")[0])
        self.assertEqual(cp.icon_parts("📊 Resumen 📋")[2], ["📋"])
        self.assertEqual(cp.norm_text("Deploy (${{ parameters.env }}) a $(ENV)"), "deploy a")

    def test_icon_ref_reports_only_the_checked_file(self):
        # Lo que hace un hook de edicion: un fichero revisado y el resto del repo solo como referencia
        _, out = run_main(FIX / "icons-b.yml", "--json", "--profile", "none", "--icon-ref", FIX)
        found = {(Path(f["path"]).name, f["rule"], f["line"]) for f in json.loads(out)
                 if f["rule"].startswith("ICON")}
        self.assertEqual(found, {("icons-b.yml", "ICON005", 12)})

    def test_same_result_with_and_without_profile(self):
        with_profile = {(f.rule, f.line) for f in cp.check_file(FIX / "icons.yml", ACME)
                        if f.rule.startswith("ICON")}
        self.assertEqual(with_profile, self.found)

    def test_icons_can_be_skipped(self):
        found = cp.check_file(FIX / "icons.yml", None, None, icons=False)
        self.assertFalse([f for f in found if f.rule.startswith("ICON")])
        _, out = run_main(FIX / "icons.yml", "--json", "--profile", "none", "--skip", "ICON")
        self.assertFalse([f for f in json.loads(out) if f["rule"].startswith("ICON")])

    def test_collection_is_closed_and_well_formed(self):
        col = [i["icono"] for i in cp.ICONOS["coleccion"]]
        self.assertEqual(len(col), len(set(col)), "iconos repetidos en la coleccion")
        for i in cp.ICONOS["coleccion"]:
            self.assertTrue(cp.EMOJI.fullmatch(i["icono"]), i)
            self.assertTrue(i["tarea"].strip())
        for t, icon in cp.ICONOS["por_tarea"].items():
            self.assertIn(icon, col, f"{t}: {icon} no esta en la coleccion")

    def _table(self, path, heading):
        """[(icono, tarea)] de la tabla de iconos que sigue a `heading`."""
        text = path.read_text(encoding="utf-8")
        sec = text[text.index(heading):]
        rows = [ln for ln in sec.splitlines() if ln.startswith("| ")]
        start = next(i for i, ln in enumerate(rows) if "Icono" in ln)
        out = []
        for ln in rows[start + 1:]:
            cells = [c.strip() for c in ln.split("|")]
            if not cp.EMOJI.match(cells[1]):
                break
            out.append((cells[1], cells[2]))
        return out

    def test_generic_table_matches_collection(self):
        col = [(i["icono"], i["tarea"]) for i in cp.ICONOS["coleccion"]]
        self.assertEqual(self._table(SKILL / "references" / "conventions.md", "## 3. Iconos"), col)

class Generic(unittest.TestCase):
    """La skill es generica: lo propio de una organizacion solo en su perfil."""

    def test_no_organization_names_outside_the_profile(self):
        import re
        names, allowed = set(), {"SKILL.md"}
        for fp in sorted((SKILL / "scripts" / "profiles").glob("*.json")):
            prof = cp.read_profile(fp)
            names.add(str(prof["organizacion"]))
            names.update(prof["_agentes"])
            if prof.get("referencia"):
                allowed.add(prof["referencia"])
        if not names:
            self.skipTest("La skill no trae ningun perfil de organizacion instalado")
        bad = re.compile("|".join(re.escape(n) for n in sorted(names)), re.I)
        hits = []
        for fp in sorted(SKILL.rglob("*")):
            rel = fp.relative_to(SKILL).as_posix()
            if not fp.is_file() or fp.suffix not in (".md", ".py", ".yml", ".json") or "__pycache__" in rel:
                continue
            if rel in allowed or rel.startswith(("scripts/profiles/", "scripts/tests/", "evals/")):
                continue
            for n, ln in enumerate(fp.read_text(encoding="utf-8").splitlines(), 1):
                if bad.search(ln):
                    hits.append(f"{rel}:{n}")
        self.assertEqual(hits, [])

    def test_summary_names_the_profile(self):
        _, out = run_main(FIX / "generic.yml", "--profile", "none")
        self.assertIn("(sin perfil de organizacion)", out)
        self.assertIn(" 0 error(es), ", out)       # formato que leen los hooks
        _, out = run_main(FIX / "generic.yml", "--profile", PROFILE_FILE)
        self.assertIn("(perfil acme)", out)


class Skeleton(unittest.TestCase):
    def test_skeleton_is_clean(self):
        for profile in (None, ACME):
            found = cp.check_file(SKILL / "assets" / "pipeline-skeleton.yml", profile)
            self.assertEqual([f"{f.rule}:{f.line}" for f in found if f.severity != "info"], [])


if __name__ == "__main__":
    unittest.main()


class SilentDefaults(unittest.TestCase):
    """Reglas nacidas de las pruebas reales (docs/resultados-empiricos-2026-11-27.md del repo)."""

    @classmethod
    def setUpClass(cls):
        cls.found = cp.check_file(FIX / "defaults.yml", None)
        cls.at = {(f.rule, f.line) for f in cls.found}
        cls.sev = {(f.rule, f.line): f.severity for f in cls.found}

    def lines(self, rule):
        return sorted(ln for r, ln in self.at if r == rule)

    def test_condition_without_status_function(self):
        # stage Deploy, job Release y un step; no and(succeeded()), ni .result, ni ${{ }} entera
        self.assertEqual(self.lines("COND001"), [25, 27, 30])
        self.assertEqual(self.sev[("COND001", 25)], "info")       # step
        self.assertEqual(self.sev[("COND001", 27)], "warning")    # stage
        self.assertEqual(self.sev[("COND001", 30)], "warning")    # job

    def test_macro_of_a_variable_set_in_another_job(self):
        # Release usa $(version), que solo fija Package; Release2 la declara en variables: del stage
        self.assertEqual(self.lines("OUT002"), [32])

    def test_free_parameter_reaches_env_with_its_dollar(self):
        # RAMA si; LIMPIA lleva replace y ENTORNO esta cerrado con values:
        self.assertEqual(self.lines("SEC021"), [35])

    def test_job_without_pool_and_moving_image_label(self):
        found = {(f.line, f.severity) for f in self.found if f.rule == "POOL002"}
        self.assertEqual(found, {(16, "warning"), (62, "info")})
        msg = next(f.message for f in self.found if f.rule == "POOL002" and f.severity == "warning")
        self.assertIn("Package, Release", msg)
        self.assertNotIn("Release2", msg)

    def test_deploy_stage_without_lock(self):
        # Deploy si; Correcto tiene lockBehavior
        self.assertEqual(self.lines("LOCK001"), [26])

    def test_group_at_pipeline_level_same_agents_is_info(self):
        self.assertEqual([f.severity for f in self.found if f.rule == "SEC013"], ["info"])

    def test_bash_without_errexit(self):
        # el script de dos lineas de Package; no el de una linea ni el que lleva set -euo pipefail
        self.assertEqual(self.lines("BASH001"), [18])

    def test_retired_and_deprecated_tasks_say_different_things(self):
        msgs = {f.line: f.message for f in self.found if f.rule == "TASK002"}
        self.assertIn("15/03/2027", msgs[66])
        self.assertIn("obsoleta", msgs[68])

    def test_lock_at_pipeline_level_covers_every_stage(self):
        import tempfile
        text = (FIX / "defaults.yml").read_text(encoding="utf-8").replace(
            "trigger: none", "trigger: none\nlockBehavior: sequential", 1)
        with tempfile.TemporaryDirectory() as d:
            fp = Path(d) / "con-lock.yml"
            fp.write_text(text, encoding="utf-8")
            self.assertFalse([f for f in cp.check_file(fp, None) if f.rule == "LOCK001"])

    def test_helpers(self):
        self.assertTrue(cp.whole_template_expr("${{ eq(parameters.x, true) }}"))
        self.assertFalse(cp.whole_template_expr("and(succeeded(), ${{ eq(parameters.x, true) }})"))
        self.assertTrue(cp.STATUS_FN.search("and(succeeded(), eq(1, 1))"))
        self.assertTrue(cp.STATUS_FN.search("eq(dependencies.A.result, 'Skipped')"))
        self.assertFalse(cp.STATUS_FN.search("eq(variables['succeeded'], 'x')"))
        free = {"rama"}
        self.assertEqual(cp.unsanitized_free_params("${{ parameters.rama }}", free), ["rama"])
        self.assertEqual(cp.unsanitized_free_params("${{ replace(parameters.rama, '$', '') }}", free), [])
        self.assertEqual(cp.unsanitized_free_params("${{ replace(parameters.rama, '$(', '') }}", free), ["rama"])
        self.assertEqual(cp.unsanitized_free_params("${{ parameters.otro }}", free), [])


class EdgeCases(unittest.TestCase):
    """Casos adversos de las reglas nuevas: ni falsos positivos ni huecos conocidos."""

    @classmethod
    def setUpClass(cls):
        cls.found = cp.check_file(FIX / "edge-cases.yml", None)

    def lines(self, rule):
        return sorted(f.line for f in self.found if f.rule == rule)

    def test_condition(self):
        # Succeeded('A') en mayusculas, condicion multilinea con not(canceled()) y failed() valen;
        # una condicion sobre un output, sin funcion de estado, no
        self.assertEqual(self.lines("COND001"), [68])

    def test_free_parameter_in_env(self):
        # valen el booleano eq(...), replace(lower(x), '$', '') y el replace anidado;
        # no valen lower(x), el parametro dentro de un texto ni un replace de otro caracter
        self.assertEqual(self.lines("SEC021"), [64, 65, 66])

    def test_macro_from_another_job(self):
        # $(VERSION) casa sin distinguir mayusculas; $(calc.Version) y $(date) (comando) no
        self.assertEqual(self.lines("OUT002"), [58])

    def test_bash_errexit(self):
        # sin set -e: if de varias lineas, 'set +e', 'unset -e' y Bash@3 inline;
        # con el: 'set -eo pipefail' y 'set -o errexit'; una linea continuada es un solo comando
        self.assertEqual(self.lines("BASH001"), [26, 34, 38, 44])

    def test_deploy_stage_by_words_not_substrings(self):
        # 'C' tiene un deployment; 'Reproducir' contiene 'prod' pero no es un despliegue
        self.assertEqual(self.lines("LOCK001"), [67])
        self.assertTrue(cp.is_deploy_name("DeployProd"))
        self.assertTrue(cp.is_deploy_name("Despliegue_PRO"))
        self.assertFalse(cp.is_deploy_name("Reproducir"))
        self.assertFalse(cp.is_deploy_name("Producto"))

    def test_pool(self):
        # pool de Microsoft sin vmImage: nota; pool propio en la raiz y 'pool: server': nada
        self.assertEqual([(f.line, f.severity) for f in self.found if f.rule == "POOL002"], [(75, "info")])


class SecondReview(unittest.TestCase):
    """Huecos y falsos positivos que encontro la segunda revision independiente."""

    @classmethod
    def setUpClass(cls):
        cls.found = cp.check_file(FIX / "second-review.yml", None)

    def lines(self, rule, sev=None):
        return sorted(f.line for f in self.found if f.rule == rule and (sev is None or f.severity == sev))

    def test_only_a_vm_resource_runs_without_pool(self):
        msg = [f.message for f in self.found if f.rule == "POOL002" and f.severity == "warning"]
        self.assertEqual(len(msg), 1, msg)
        self.assertIn("(K8s)", msg[0])                    # el de Kubernetes si; el de VM no

    def test_image_override_demand_fixes_the_image(self):
        self.assertEqual(self.lines("POOL002", "info"), [])

    def test_deploy_root_inside_another_word(self):
        self.assertEqual(self.lines("LOCK001"), [4])
        for n in ("predeploy", "deployprod", "Despliega", "Deploy_PRO"):
            self.assertTrue(cp.is_deploy_name(n), n)
        for n in ("Reproducir", "Producto", "Build"):
            self.assertFalse(cp.is_deploy_name(n), n)

    def test_retired_task_with_full_version_and_nuget_restore(self):
        self.assertEqual(self.lines("TASK002"), [36, 38])

    def test_commented_set_e_does_not_count(self):
        self.assertEqual(self.lines("BASH001"), [40])

    def test_uppercase_vso_does_not_set_a_variable(self):
        self.assertEqual(self.lines("OUT002"), [])
