---
name: azure-pipelines
description: >
  Crea, modifica, revisa, depura y audita en seguridad pipelines YAML de Azure DevOps,
  sobre todo en agentes self-hosted: stages, jobs, steps, templates, extends,
  expresiones ${{ }} $[ ] $( ), variables y variable groups, secretos, outputs entre
  jobs y stages, triggers, schedules, checkout multi-repo, artifacts, deployment jobs,
  environments, approvals y checks, logging commands ##vso, pools, demands y
  capabilities. Incluye revision de seguridad por capas (recursos protegidos,
  tokens, entradas no confiables, scripts bash y PowerShell, logs y lo que queda en
  el host del agente) y un comprobador estatico. Usala siempre que el usuario toque un .yml
  de pipelines o un template, pida revisar o endurecer un pipeline, investigue por que
  un build falla, se cuelga, no se dispara o tarda, pregunte por agentes, pools,
  secretos, variable groups o service connections, o mencione azure-pipelines.yml,
  ##vso, dev.azure.com o el nombre de un pool o de un agente, aunque no diga
  "pipeline" ni "skill".
compatibility: >
  Azure DevOps Services (dev.azure.com). Los scripts necesitan python3 con PyYAML;
  preview_pipeline.py necesita ADO_PAT (scope Build read) o az login. Las reglas valen
  para cualquier organizacion; lo propio de cada una va en su perfil (references/<org>.md
  y scripts/profiles/<org>.json).
metadata:
  verified: "2026-11-27"
  sources: >
    Microsoft Learn (azure/devops/pipelines) y 75 ejecuciones reales en Azure DevOps
    Services el 27 y el 28/11/2026 (agente de Microsoft y agente propio Linux)
---

# Azure Pipelines con seguridad estricta

Un pipeline en un agente self-hosted no es un proceso aislado: corre con un usuario de
servicio que comparten todos los pipelines de ese agente, en un workspace que persiste
entre runs y dentro de la red interna. Lo que un job deja en disco, en el HOME del agente,
en `/tmp`, en el log o en un artifact lo puede leer el siguiente job, sea del pipeline que
sea. Por eso esta skill trata cada pipeline como codigo que maneja credenciales de
produccion: primero que no filtre nada, despues que funcione, y despues que sea comodo.

## Que estas haciendo

| Tarea | Ve a |
|---|---|
| Crear un pipeline o template | [Crear](#crear-un-pipeline) y `assets/pipeline-skeleton.yml` |
| Cambiar uno existente | [Modificar](#modificar-un-pipeline) |
| Revisar un pipeline o una PR de pipelines | [Revisar](#revisar) |
| Auditar la seguridad de uno o de todos | [Revision de seguridad](#revision-de-seguridad) |
| Un run falla, se cuelga, no se dispara | [Depurar](#depurar-un-run) |

Referencias (lee solo la que toque):

| Necesitas... | Lee |
|---|---|
| Seguridad por capas, patrones seguros para scripts y checklist de auditoria | [references/security.md](references/security.md) |
| Sintaxis exacta: expresiones, outputs entre jobs y stages, templates, triggers, checkout, deployment jobs, checks | [references/yaml-syntax.md](references/yaml-syntax.md) |
| Agentes propios: capabilities y demands, PATH del servicio, workspace, proxy, certificados, shells, PowerShell 5.1, containers, timeouts, lo que persiste en el host | [references/self-hosted-agents.md](references/self-hosted-agents.md) |
| Fiabilidad y operacion: logging commands, artifacts, cache, tests, reintentos, validacion, retirada de tareas, aprobaciones | [references/operations.md](references/operations.md) |
| Convenciones de autoria: cabecera, scripts con tests, indice de iconos, y como es un perfil de organizacion | [references/conventions.md](references/conventions.md) |

### Perfil de organizacion

Las reglas de esta skill son genericas. Lo que solo vale para una organizacion (que pool
alcanza que, grupos de variables, plantillas del repo, gobierno, lecciones aprendidas) esta
en su perfil. **Si el repo es de una organizacion con perfil, lee su referencia antes de
decidir pools, grupos, plantillas o nombres**: sus convenciones mandan sobre los valores por
defecto de esta skill, nunca sobre las reglas de seguridad.

Un perfil instalado son dos ficheros: `references/<org>.md` (para quien escribe el pipeline)
y `scripts/profiles/<org>.json` (para el comprobador). La skill se distribuye sin ninguno:
mira en `scripts/profiles/` si la organizacion ha anadido el suyo.

Sin perfil, deduce las convenciones del propio repo (pools y grupos que ya se usan, como se
nombran los stages) y pregunta lo que no se pueda deducir; no inventes nombres de pools ni
de grupos. Como crear un perfil: `references/conventions.md` §4.

## Reglas de seguridad que no se negocian

Cada una tiene detras una forma concreta de filtrar un secreto o de ejecutar codigo
ajeno; el detalle, el porque y la fuente estan en `references/security.md`.

Las referencias dicen de donde sale cada afirmacion: de Microsoft Learn (con su enlace o
etiqueta), **[OBSERVADO]** en ejecuciones reales el 27 y el 28/11/2026, practica general de Linux
(**[PRACTICA GENERAL, no doc de MS]**), criterio propio o inferencia, o **NO CONFIRMADO**.
Al explicar o revisar, no presentes como documentado lo que solo esta observado o
inferido, ni como seguro lo no confirmado: una observacion es de un dia, una organizacion
y una version del agente.

1. **Secretos solo por `env:`**, nunca como `$(SECRETO)` dentro del texto de un script ni
   en los `arguments` de una tarea. La macro se pega antes de ejecutar: el valor acaba en
   argv (visible en `ps` para cualquier usuario del host), en el fichero temporal del
   script y, si se transforma, en el log. Lo mismo vale para `System.AccessToken`. Y del
   entorno no se vuelve a argv: nada de `curl -u "$U:$P"`, `--token "$PAT"` ni
   `-H "Authorization: Bearer $T"`; la cabecera va por fichero (`-H @fichero`, `-K`),
   `--netrc-file` o stdin.
2. **Ningun valor que controle otra persona se pega en un script.** Parametros de
   ejecucion `string` libres, payloads de webhook (`${{ parameters.<hook>.* }}`), titulos
   de work items, nombres de rama, mensajes de commit: van por `env:` y se tratan como
   datos. Mejor aun, restringe los parametros con `values:` o con tipos (`boolean`,
   `number`). Ojo: `env:` evita que el valor sea codigo, no que traiga una macro; el
   agente expande `$(SECRETO)` tambien ahi, asi que un parametro de texto libre se valida
   entero (`[[ =~ ]]`, no `echo | grep`) y se le quita el `$` al compilar
   (`${{ replace(parameters.x, '$', '') }}`).
3. **Variable groups en el stage o job que los usa**, no a nivel de pipeline: en la raiz,
   sus secretos estan al alcance de todos los stages y sus checks actuan ya en el
   primero (con Branch control, en una rama no permitida falla el stage que compila y los
   demas se omiten). Las
   credenciales de un entorno, solo en los agentes de ese entorno. Cada grupo autorizado
   pipeline a pipeline, sin "Open access", y con el check Branch control si da acceso a
   produccion (una `condition` del YAML no protege: la quita quien edita la rama). Si el
   check exige rama protegida, `main` necesita al menos una politica o falla tambien
   desde `main`.
4. **Nada de credenciales fuera de `$(Agent.TempDirectory)`.** Ni `~/.netrc`,
   `~/.npmrc`, `~/.docker/config.json`, `git config --global`, `az login`, `/tmp`: todo
   eso sobrevive al job y lo hereda el siguiente pipeline del agente. Ficheros con
   secretos: `umask 077`, `mktemp` dentro de `$AGENT_TEMPDIRECTORY`, `trap ... EXIT`.
5. **El log es publico para quien puede ver el build.** El enmascarado tapa el valor
   exacto y pocas codificaciones directas de el (observado: su base64, su URL-encode
   con `%20` y su JSON escapado). No tapa trozos, ni el valor mezclado con otro texto
   antes de codificar (una cabecera Basic es el base64 de `usuario:secreto`), ni
   hexadecimal, HTML/XML escapado, `+` por espacio, mayusculas o invertido. No cuentes
   con lo primero: registra los derivados con `##vso[task.setsecret]` antes de imprimir nada,
   no hagas `set -x` con secretos en el entorno, no vuelques `env`, no publiques
   artifacts con secretos y no fijes secretos con `task.setvariable` salvo que otro step
   lo necesite (Microsoft lo desaconseja).
6. **TLS siempre verificado.** Nada de `curl -k`, `NODE_TLS_REJECT_UNAUTHORIZED=0`,
   `verify=False`: se confia en la CA interna (`--cacert`, `NODE_EXTRA_CA_CERTS`,
   `REQUESTS_CA_BUNDLE`, truststore).
7. **Nada se descarga y ejecuta sin verificar**: ni `curl | bash`, ni `iex (iwr ...)`,
   ni `npx paquete` o `npm i -g` sin version fijada. Version exacta y, si es un binario,
   SHA-256 comprobado contra un valor del repo. Imagenes de contenedor con tag fijo.
8. **Minimo privilegio en identidades.** El token del job (`System.AccessToken`) o una
   service connection con workload identity federation antes que un PAT personal; si
   hace falta PAT, de organizacion, con el scope minimo y caducidad. Si un pipeline
   nuevo necesita un PAT o un permiso nuevo, dilo en la respuesta: es una decision del
   usuario, no un detalle.
9. **`persistCredentials: true` solo si el job hace git autenticado** y nada ajeno corre
   en el (una IA, codigo de una PR): si lo hay, la cabecera por `GIT_CONFIG_*` solo en
   el git que la necesita. `checkout: none` si el job no usa el repo.
10. **Texto ajeno nunca se imprime tal cual.** Un `##vso[...]` dentro de un mensaje de
    commit, un titulo o una respuesta HTTP lo ejecuta el agente (sube ficheros, fija
    variables). Neutraliza `##vso` y, en steps con secretos, `target: { commands:
    restricted, settableVariables: none }`.
11. **En steps con secretos, nada que un job anterior haya podido plantar**: `curl -q`
    (sin `~/.curlrc`), `/usr/bin/python3 -I` para codigo inline o temporal (un `json.py`
    en `/tmp` o en el cwd se importa), rutas absolutas, y borra al terminar lo que lleve
    secretos dentro (paquetes con configuracion inyectada, `settings.xml`, keystores).
12. **El agente que despliega a produccion no compila codigo de PR.** Un build ejecuta
    plugins y tests: el de una rama ajena, en el mismo agente y usuario, puede dejar las
    trampas anteriores para el siguiente deploy.

## Reglas de correccion que mas fallos evitan

- Escribe siempre `trigger:` en la raiz: sin el, y salvo que la organizacion tenga activo
  "Disable implied YAML CI trigger", el pipeline corre en cada push a cualquier rama.
  `trigger: none` si no es de CI. `pr:` solo existe para GitHub y Bitbucket; en Azure
  Repos la validacion de PR es la politica de rama Build validation.
- Los `cron` van en UTC y sin horario de verano: dos cron por meses si la hora local
  importa (los ultimos dias de marzo y de octubre quedan una hora desplazados). El
  schedule solo dispara en ramas que existen y cuyo YAML lo contiene.
- `condition:` sustituye al `succeeded()` implicito: escribe `and(succeeded(), ...)`.
  Sin funcion de estado, el stage se ejecuta aunque el anterior falle (un `Deploy`
  desplego con `Build` roto) y tambien despues de cancelar el run. Para notificar o
  limpiar, `not(canceled())` o `always()` segun quieras correr tras una cancelacion.
- Outputs: `isOutput=true`, el step con `name:` y la sintaxis segun destino
  (`dependencies.J.outputs['step.var']`, `stageDependencies.S.J.outputs['step.var']`,
  condicion de stage `dependencies.S.outputs['J.step.var']`). Solo los ve quien depende
  directamente del productor; a los demas les llega vacia, sin error. Sin `isOutput`,
  la variable no sale de su job. Tabla completa en `yaml-syntax.md` §3.6.
- `${{ }}` se resuelve al compilar y no ve variables de variable groups, de la UI ni de
  scripts; `$[ ]` no ve parametros; `$(x)` inexistente queda literal, y en bash eso es
  una sustitucion de comando: `x: command not found` y el step sigue en verde, con los
  argumentos descolocados. Quien consume un valor comprueba que no llega vacio.
- Declara siempre el `pool` y, si es de Microsoft, la imagen con version
  (`vmImage: ubuntu-24.04`): `ubuntu-latest` y el job sin `pool` cambian de sistema sin
  avisar (ya eran Ubuntu 26 cuando Learn aun decia 24.04). La version fija el sistema, no
  las herramientas preinstaladas, que cambian cada semana: fijalas aparte.
- Fija el JDK, Node o la herramienta que uses: el default del agente cambia sin aviso.
  Y no confies en el PATH del servicio: es una foto de cuando se arranco el agente.
- En bash empieza con `set -euo pipefail`: la tarea ejecuta `bash <fichero>` sin
  opciones y el step solo falla si el script termina con codigo distinto de cero, que
  es el de su ultimo comando. `-e` no cubre un comando en
  la condicion de un `if` ni seguido de `&&`/`||`. En PowerShell 5.1 comprueba
  `$LASTEXITCODE` tras cada binario nativo (solo cuenta el del ultimo).
- `timeoutInMinutes` explicito en cada job (el default es 60, tambien en jobs de
  servidor y en agentes propios; en un agente propio, `0` es sin limite).
- `lockBehavior` en el stage que despliega: sin el, dos runs entran a la vez.
  `sequential` los pone en cola por orden de llegada; `runLatest` cancela los que
  esperan y han sido superados por otro posterior de la misma rama. Es un bloqueo de ese pipeline: si varios pipelines
  despliegan en el mismo destino, job `deployment` con `environment:` y check Exclusive
  lock en el environment (creado antes y a mano: nombrarlo en el YAML lo crea sin
  checks, y el run espera a que alguien autorice el pipeline). El check tambien
  serializa pipelines si se pone en otro recurso comun, como un variable group. Un job `deployment` no clona el repo: `checkout: self` si lo necesita. Ningun
  bloqueo impide que un run antiguo que llega tarde pise al reciente (observado con
  `sequential`, con `runLatest` y con el check).
- Un horario definido en la interfaz anula todos los `cron` del YAML.
- Las tareas retiradas el 24/11/2026 siguen ejecutandose sin fallar (el 27/11/2026, en
  verde y con avisos) hasta que se eliminen el 15/03/2027: un run correcto no dice que
  sus tareas sigan vigentes.
- Entre stages, Pipeline Artifacts (`publish:` / `download:`), que es lo que recomienda
  Microsoft, salvo que el agente no alcance su almacenamiento (se cuelga al descargar):
  entonces `PublishBuildArtifacts@1` / `DownloadBuildArtifacts@1`. Lo dice el perfil.
- JSON o texto libre, por fichero, nunca por linea de comandos (PowerShell 5.1 se come
  argumentos vacios y comillas, Git Bash pasa por la pagina de codigos ANSI y MSYS
  expande llaves).

## Crear un pipeline

1. **Decide antes de escribir** y deja la decision en la cabecera del YAML
   (`conventions.md` §1):
   - Que hace, cuando se dispara (hora local y UTC), que necesita y que produce.
   - Donde corre cada stage segun lo que necesita alcanzar (red interna, correo, un
     servicio concreto, un navegador): lo dice el perfil. Un stage por agente distinto,
     no un stage que haga de todo.
   - Que secretos usa cada stage, de que grupo, y como llegan (`env:`).
   - Como pasan los datos entre stages (artifact, o output variables para valores
     cortos) y que se publica (adjunto, wiki, email, chat).
2. **Parte de `assets/pipeline-skeleton.yml`** (seguro por defecto) y de las plantillas
   que el repo ya tenga antes que escribir pasos a mano.
3. **La logica va en scripts versionados con tests**, no en YAML: modulos de logica pura
   y sus tests, que el propio pipeline ejecuta antes de nada. El YAML orquesta; el
   script decide.
4. **Nombra cada stage, job y step con el icono de su tarea** delante del texto,
   despues del `N. ` si lo hay (`"2. 🔨 Compilar"`). La coleccion es cerrada
   (`scripts/iconos.json`, tabla y criterios en `conventions.md` §3) y el mismo paso
   lleva el mismo icono en todo el repo: **antes de nombrar un paso, busca en el repo
   uno que haga lo mismo** (`grep -rn "displayName:.*<palabra>"` o la misma tarea) **y
   copia su icono**; si no hay, el de la tabla. No inventes iconos ni los repitas al
   final del texto.
5. **Valida** (ver [Validar](#validar)) y corrige todo error y aviso de seguridad.
6. **Lo que no esta en el YAML**: crear la definicion, autorizar grupos y conexiones en
   ese pipeline, checks del environment, documentacion y gobierno que pida el perfil.
   Dilo como pasos pendientes para el usuario: no se pueden hacer desde el YAML.

## Modificar un pipeline

Lee el YAML entero y los templates que usa antes de tocar nada: los nombres de stage,
job y step son contratos (outputs, `dependsOn`, condiciones, paneles que los buscan por
nombre). Al renombrar algo, busca quien lo referencia. Pasa el comprobador sobre el
fichero antes y despues para no confundir avisos viejos con nuevos, y sobre la carpeta
entera al terminar (ICON005 compara el mismo paso entre ficheros). Si cambiaste un
template, valida tambien los pipelines que lo usan. Los pasos que anadas llevan el icono
que ya usa el repo para ese mismo paso; en los que existen el icono se puede corregir,
pero el texto puede ser un contrato.

## Revisar

Lee el YAML, sus templates y los scripts a los que llama (la mitad de los fallos estan
en la frontera entre YAML y script: como llegan los valores). Ejecuta el comprobador y
despues revisa lo que no puede ver: semantica de condiciones, a que agente va cada
stage, que pasa si un paso falla o se cancela, idempotencia si se relanza, y si cada
icono es el de lo que hace el paso (el comprobador ve el icono, no si casa).

Formato del informe:

```
## Revision de <fichero>
Veredicto: <bloquea | aceptable con cambios | correcto>

### Seguridad
- [CRITICO|ALTO|MEDIO|BAJO] <fichero>:<linea> — <que pasa> → <arreglo concreto>

### Correccion
- ...

### Operacion y mantenimiento
- ...

### Fuera del YAML (comprobar en Azure DevOps)
- <permisos, checks, autorizaciones que el YAML no muestra>
```

Ordena por gravedad, cita linea, propone el cambio exacto (snippet) y no infles: un
aviso del comprobador que no aplica se descarta diciendo por que.

## Revision de seguridad

Cuando pidan revisar o endurecer la seguridad, o el cambio toque secretos, variable
groups, identidades, despliegues a produccion o webhooks, haz la auditoria por capas de
`references/security.md` §10 (checklist). Resumen del procedimiento:

1. `python <skill>/scripts/check_pipeline.py <ficheros> --only security --strict`
2. Recorre las capas: recursos protegidos y permisos (variable groups, service
   connections, environments, pools, repos), identidades y tokens, disparadores y
   entradas no confiables, comandos, logs y salidas, ficheros y estado en el host,
   cadena de suministro, aislamiento de agentes.
3. Para lo que no esta en el YAML (permisos de grupos, checks de environments,
   "Open access", alcance del token, settings de la organizacion), consulta Azure
   DevOps (MCP o REST) si tienes acceso; si no, listalo en "Fuera del YAML" como
   comprobacion pendiente, con donde se mira.
4. Clasifica: CRITICO (secreto expuesto o ejecucion de codigo no confiable con
   credenciales), ALTO (exposicion probable o privilegio excesivo), MEDIO (defensa en
   profundidad ausente), BAJO (higiene).
5. Un secreto que ya estuvo en un log, artifact o commit **esta comprometido**: el
   arreglo incluye rotarlo, no solo dejar de imprimirlo (`security.md` §11).

## Depurar un run

1. Lee el log del run desde el primer `##[error]`, no desde el ultimo: el ultimo suele
   ser consecuencia.
2. Clasifica el fallo: compilacion del YAML (no llega a encolarse), espera de agente
   (demands, agente offline, parallel jobs), entorno del agente (herramienta ausente,
   PATH, JDK, permisos, red, proxy, certificado), script, o recurso sin autorizar.
3. Para entorno del agente: compara con un run verde en el mismo agente y mira
   capabilities; recuerda que se capturan al arrancar el servicio
   (`self-hosted-agents.md` §2 y §9).
4. Si necesitas mas detalle, relanza con `System.Debug` desde el dialogo de ejecucion
   (nunca versionado) y sabiendo que el log resultante es mas sensible.

## Validar

```bash
# Estatico: YAML, estructura, seguridad, agentes propios, iconos (sale 1 si hay errores)
python <skill>/scripts/check_pipeline.py <fichero-o-carpeta> [--only security] [--strict]
    [--profile auto|none|<org>] [--skip ICON]

# En el servidor: expande templates y expresiones como al encolar, sin crear run
python <skill>/scripts/preview_pipeline.py --org <org> --project <proyecto> \
    --definition <id-o-nombre> --file <yaml> [--branch refs/heads/<rama>] [--out expandido.yml]
```

El comprobador aplica las reglas genericas (SEC*, correccion, agentes propios), las de
valores por defecto que cambian el resultado sin avisar, y las de iconos. Las segundas
salen de las pruebas reales: COND001 `condition:` sin funcion de estado, OUT002 macro de
una variable que solo fija otro job, POOL002 job sin `pool` o con imagen `*-latest`,
LOCK001 stage de despliegue sin `lockBehavior`, BASH001 bash de varias lineas sin
`set -e`, SEC021 parametro libre que llega a `env:` con su `$`, TASK002 tarea retirada u
obsoleta. Iconos: ICON001 sin icono, ICON002 fuera de la coleccion (o sin el selector de variante,
`⚙` en vez de `⚙️`), ICON003 mas de un icono, ICON004 una tarea con icono fijo (checkout
📌, artifacts 📦/📥, resultados de tests 🧪) con otro, ICON005 el mismo texto con iconos
distintos entre los ficheros revisados. Con `--profile auto` (por defecto) anade las
reglas del perfil cuyo remoto de git coincide con el del repo, y el resumen dice que
perfil se aplico; si no dice ninguno, las reglas de la organizacion no se han comprobado.

El comprobador no sabe de permisos ni de lo que haga un script externo, y algunas
reglas son heuristicas: lee cada aviso y decide. El preview es la prueba definitiva de
que el YAML compila (templates incluidos, leidos de la rama indicada, no de tu disco);
si no hay credenciales, dilo en vez de darlo por validado.
