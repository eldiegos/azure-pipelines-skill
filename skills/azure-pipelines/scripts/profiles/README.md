# Perfiles de organizacion

Aqui va un fichero `<org>.json` por organizacion: lo que `check_pipeline.py` no puede saber
leyendo solo el YAML (que pool es de que entorno, que hosts son internos, que grupos de
variables no pueden cargarse donde).

La skill se distribuye sin ningun perfil. Para crear el tuyo:

- Esquema y pasos: `references/conventions.md`, seccion 4.
- Ejemplo completo, con una organizacion ficticia: `scripts/tests/fixtures/profiles/acme.json`.

Con `--profile auto` (por defecto) el comprobador aplica el perfil cuyo `detecta.remoto`
aparece en el remoto `origin` del repo revisado.
