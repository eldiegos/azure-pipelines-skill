# azure-pipelines-skill

Skill de [Claude Code](https://claude.com/claude-code) para crear, modificar, revisar, depurar y
auditar en seguridad pipelines YAML de Azure DevOps, con especial atención a los agentes
*self-hosted*.

Trata cada pipeline como código que maneja credenciales de producción: primero que no filtre
nada, después que funcione y después que sea cómodo.

## Qué incluye

- `skills/azure-pipelines/SKILL.md`: las reglas de seguridad y de corrección, y el
  procedimiento para crear, modificar, revisar, auditar y depurar.
- `skills/azure-pipelines/references/`: seguridad por capas, sintaxis del YAML, agentes
  propios, operación y convenciones de autoría. Cada afirmación lleva su fuente de Microsoft
  Learn, se marca como **[OBSERVADO]** si se comprobó en ejecuciones reales, o se etiqueta
  como práctica general, criterio propio, inferencia o no confirmada.
- `skills/azure-pipelines/assets/pipeline-skeleton.yml`: esqueleto seguro por defecto.
- `skills/azure-pipelines/scripts/check_pipeline.py`: comprobador estático (seguridad,
  corrección, valores por defecto que cambian el resultado sin avisar, agentes propios e
  iconos de `displayName`).
- `skills/azure-pipelines/scripts/preview_pipeline.py`: valida el YAML en el servidor sin
  crear ningún run.

## Pruebas reales

Las afirmaciones marcadas como **[OBSERVADO]** salen de 75 ejecuciones en Azure DevOps
Services el 27 y el 28/11/2026, con un agente de Microsoft y un agente propio Linux:

- [`docs/resultados-empiricos-2026-11-27.md`](docs/resultados-empiricos-2026-11-27.md): qué
  se probó y qué pasó, caso por caso.
- [`docs/mejoras-a-partir-de-las-pruebas.md`](docs/mejoras-a-partir-de-las-pruebas.md): qué
  cambió en la skill a partir de esas pruebas.

Una observación es de ese día, esa organización y esa versión del agente: confirma o
desmiente una afirmación, no sustituye a la documentación.

## Instalación

Copia la carpeta `skills/azure-pipelines` en `~/.claude/skills/` (para todos tus proyectos) o
en `.claude/skills/` del repositorio de pipelines.

Los scripts necesitan Python 3 con PyYAML:

```bash
pip install pyyaml
```

## Uso de los scripts

```bash
# Comprobación estática: sale con 1 si hay errores
python skills/azure-pipelines/scripts/check_pipeline.py <fichero-o-carpeta> [--only security] [--strict]

# Vista previa en el servidor: expande plantillas y expresiones sin crear run
python skills/azure-pipelines/scripts/preview_pipeline.py --org <org> --project <proyecto> \
    --definition <id-o-nombre> --file <yaml>
```

`preview_pipeline.py` lee las credenciales del entorno (`ADO_PAT` con scope *Build (read)*) o
de `az login`, nunca de un argumento.

## Perfil de organización

Las reglas son genéricas. Lo propio de una organización (qué pool alcanza qué, grupos de
variables, hosts internos) va en un perfil que la skill no trae: cómo crearlo está en
`skills/azure-pipelines/scripts/profiles/README.md`.

## Tests

```bash
cd skills/azure-pipelines/scripts
python -m unittest discover -s tests
```

## Licencia

[Apache License 2.0](LICENSE).
