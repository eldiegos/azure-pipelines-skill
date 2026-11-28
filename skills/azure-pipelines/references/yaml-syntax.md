# Sintaxis y semántica del YAML de Azure Pipelines

Verificado el 19/11/2026 contra Microsoft Learn (páginas completas) y revisado de nuevo el 26/11/2026. Ámbito: Azure DevOps Services (dev.azure.com). Cuando una
afirmación no está en la documentación se marca como **[no confirmado]** o **[inferido]**.

Leyenda: ⚠️ = gotcha frecuente. Las etiquetas entre corchetes ([VARS], [TPL]...) son la página de
la tabla siguiente. **[OBSERVADO]** = comprobado en ejecuciones reales el 27/11/2026 (detalle en `docs/resultados-empiricos-2026-11-27.md` del repositorio de la skill). Es de ese día, esa organización y esa versión del agente: confirma o desmiente, no sustituye a la documentación.

Contenido: 1 Estructura: pipeline > stages > jobs > steps (timeouts, `name`) · 2 Las tres sintaxis de variables · 3 Variables (ámbitos, secretos,
`setvariable`, **3.6 outputs entre steps, jobs y stages**, predefinidas) · 4 Expresiones (funciones, condiciones) · 5 Templates · 6 Runtime parameters ·
7 Triggers (CI, PR, schedules, repos, pipelines, webhooks) · 8 Checkout · 9 Deployment jobs,
environments (checks, exclusive lock, ManualValidation) · 10 Lo que la documentación no confirma.

URLs base (todas bajo `https://learn.microsoft.com/en-us/azure/devops/pipelines/`):

| Alias | Página |
|---|---|
| JOBS | `process/phases` |
| STAGES | `process/stages` |
| VARS | `process/variables` |
| SETVARS | `process/set-variables-scripts` |
| SECRETS | `process/set-secret-variables` |
| EXPR | `process/expressions` |
| COND | `process/conditions` |
| TPL | `process/templates` |
| TPLPARAM | `process/template-parameters` |
| TPLEXPR | `process/template-expressions` |
| RTPARAM | `process/runtime-parameters` |
| RUNNUM | `process/run-number` |
| SCHED | `process/scheduled-triggers` |
| AZREPOS | `repos/azure-repos-git` |
| MULTIREPO | `repos/multi-repo-checkout` |
| CHECKOUT | `yaml-schema/steps-checkout` |
| TASKS | `process/tasks` |
| RES | `process/resources` |
| WEBHOOK | `yaml-schema/resources-webhooks-webhook` |
| PIPERES | `yaml-schema/resources-pipelines-pipeline` |
| PRSCHEMA | `yaml-schema/pr` |
| PIPESCHEMA | `yaml-schema/pipeline` |
| DEPLOY | `process/deployment-jobs` |
| CHECKS | `process/approvals` |
| MANVAL | `tasks/reference/manual-validation-v1` |
| PREDEF | `build/variables` |
| LOGCMD | `scripts/logging-commands` |
| VARGROUP | `library/variable-groups` |
| HOSTED | `agents/hosted` |
| PARJOBS | `licensing/concurrent-jobs` |

---

## 1. Estructura: pipeline > stages > jobs > steps

### 1.1 Jerarquía y formas abreviadas
- Un pipeline tiene al menos un stage y un job aunque no se declaren: con solo `steps:` hay un job
  implícito; con solo `jobs:` hay un stage implícito. [JOBS, STAGES]
- El esquema raíz admite cuatro formas excluyentes: `stages:`, `jobs:`, `steps:` o `extends:`. Las
  propiedades comunes de raíz: `name`, `appendCommitMessageToRunName` (default `true`), `trigger`,
  `parameters`, `pr`, `schedules`, `resources`, `variables`, `pool`, `lockBehavior`. [PIPESCHEMA]
- `appendCommitMessageToRunName: false` hace que el título del run sea solo el número de build (útil
  cuando el YAML vive en un repo distinto del código). [PIPESCHEMA; release notes Sprint 209]
- Un stage admite hasta **256 jobs**. [STAGES]
- Nombres de job: `A-Z`, `a-z`, `0-9` y `_`. Nombre de step (`name:`): `[-_A-Za-z0-9]*`. [JOBS, CHECKOUT]
- ⚠️ Nombres de job/stage no pueden chocar con palabras reservadas (p. ej. `deployment`) y cada job
  de un stage debe tener nombre único; si no, el job puede quedarse en "Job is pending...". [DEPLOY]
- `pool` a nivel de stage lo heredan los jobs que no declaren el suyo. [STAGES]

### 1.2 Tipos de job
- **Agent job** (`- job:`): corre en un agente de un pool. Con hosted, cada job recibe un agente
  nuevo. Con self-hosted puedes obtener el mismo agente en jobs consecutivos, pero no está
  garantizado salvo que solo uno cumpla las demands. [JOBS]
- **Server / agentless job** (`pool: server`): lo ejecuta el servidor de Azure DevOps, sin agente.
  Tareas soportadas de serie: `Delay`, `AzureFunction`, `InvokeRESTAPI`, `ManualValidation`,
  `PublishToAzureServiceBus`, `AzureMonitor` (alertas), `QueryWorkItems`. Timeout por defecto
  60 min; **máximo 30 días**. [JOBS] **[OBSERVADO]**: sin `timeoutInMinutes`, un `Delay@1` de
  70 min terminó como **failed** a los 60 min exactos, y un job `deployment` admitió
  `pool: server`. Como no espera agente (y, según Learn, no consume parallel job), sirve para
  probar bloqueos, checks y horarios sin gastar agente.
  ```yaml
  jobs:
  - job: Esperar
    pool: server   # palabra reservada
    timeoutInMinutes: 4320
    steps:
    - task: ManualValidation@1
      inputs: { notifyUsers: '' }
  ```
- **Container job**: un agent job dentro de un contenedor (`container:`). [JOBS]
- **Deployment job** (`- deployment:`): ver §9. Puede convivir con jobs normales en el mismo stage.
  [DEPLOY]

### 1.3 `dependsOn` y paralelismo por defecto
- ⚠️ **Stages: secuenciales por defecto** (cada uno depende del anterior en el YAML). Para
  paralelizar: `dependsOn: []`. [STAGES]
- ⚠️ **Jobs dentro de un stage: paralelos por defecto** salvo que pongas `dependsOn`. [JOBS]
- Debe existir al menos un stage y un job sin dependencias. [STAGES, JOBS]
- Paralelismo real limitado por agentes y por "parallel jobs" comprados: cada agente ejecuta un job
  a la vez. [JOBS]
- Fan-out / fan-in: `dependsOn: [A, B]`. [STAGES, JOBS]
- YAML **no tiene queuing policies**: dos commits seguidos lanzan dos runs que avanzan en paralelo
  por los mismos stages (salvo exclusive lock, §9.4). [STAGES] **[OBSERVADO]**: dos runs
  lanzados con tres segundos de diferencia estuvieron dentro del mismo stage a la vez.
- `trigger: manual` en un stage: ese stage no arranca solo, se lanza a mano desde el run. Solo
  Services. [STAGES]
- `isSkippable: false` en un stage impide desmarcarlo en "Stages to run". [STAGES]

### 1.4 `strategy`: matrix, parallel, maxParallel
```yaml
jobs:
- job: Test
  strategy:
    maxParallel: 2
    matrix:
      US_IE:     { Location: US, Browser: IE }
      EU_Chrome: { Location: Europe, Browser: Chrome }
```
- `matrix` y `parallel` son **mutuamente excluyentes**; `maxParallel` solo es válido con `matrix`
  (según el comentario del esquema de job). [JOBS]
- Nombres de pierna de matrix: solo letras latinas básicas, dígitos y `_`, empezando por letra,
  ≤100 caracteres. [JOBS]
- Una multi-configuración genera siempre al menos un job aunque la variable esté vacía. [JOBS]
- `matrix` acepta una **runtime expression** con un JSON en string generado por otro job:
  `matrix: $[ dependencies.generator.outputs['mtrx.legs'] ]`. [JOBS]
- `parallel: N` duplica el job N veces y añade `System.JobPositionInPhase` y
  `System.TotalJobsInPhase` (slicing). [JOBS]
- ⚠️ Las variables se expanden al inicio del job, así que **no** sirven dentro de `strategy`:
  `some_variable: $(a)` en una pierna de matrix no funciona. Sí puedes usar una output variable de un
  job anterior mapeada con `$[ dependencies... ]`. [VARS "Expansion of variables"]

### 1.5 Timeouts
- `timeoutInMinutes` (job): **default 60**. `0` = "máximo permitido": infinito en self-hosted;
  en hosted el límite del tier. [JOBS] **[OBSERVADO]**: al vencer, el job queda cancelado con
  «The job running on agent … ran longer than the maximum time of N minutes» (visto con 1 y,
  sin declarar nada, con 60).
- Límites hosted: free tier = 60 min por job (y 1.800 min/mes); paid parallel job = **360 min** por
  job, sin límite mensual. ⚠️ Poner un timeout mayor que el límite hosted no tiene efecto. [JOBS,
  HOSTED, PARJOBS]
- ⚠️ El tiempo de cola o de espera de agente **no cuenta** para el timeout. [JOBS]
- `cancelTimeoutInMinutes`: tiempo que se da a los pasos "run always" tras cancelar. **Default 5**,
  rango **1–35790** min. [JOBS]
- Timeout por task (`timeoutInMinutes` del step): si vence el del job antes, el job muere aunque el
  del step sea mayor. [JOBS, CHECKOUT]
- Si tus condiciones permiten ejecutar pasos tras cancelar, sube `cancelTimeoutInMinutes`. [COND]

### 1.6 `workspace: clean`
- Solo afecta a **self-hosted** (hosted siempre estrena agente). [JOBS]
- `outputs` borra `Build.BinariesDirectory`; `resources` borra `Build.SourcesDirectory`; `all` borra
  todo `Pipeline.Workspace` (= `Agent.BuildDirectory`). [JOBS, AZREPOS]
- `Build.ArtifactStagingDirectory` y `Common.TestResultsDirectory` se borran **siempre** antes de
  cada build. El resto de subcarpetas de un self-hosted **persisten** entre runs por defecto. [JOBS]
- ⚠️ No limpiar no garantiza que el siguiente job/run vea los ficheros: puede caer en otro agente.
  [JOBS]

### 1.7 `continueOnError`, `retryCountOnTaskFailure`, `enabled`
- `continueOnError: true` en un **step**: el fallo se ignora y los pasos/jobs posteriores lo tratan
  como éxito al decidir si corren. [TASKS]
- `continueOnError: true` en un **job**: los jobs futuros corren aunque este falle (default
  `false`). [JOBS]
- `retryCountOnTaskFailure`: default 0, **máximo 10**; backoff exponencial (1 s, 4 s, …, 100 s en el
  décimo); requiere agente ≥ 2.194.0; no da idempotencia; todos los intentos salen en el mismo nodo
  del UI. En Services también vale para tareas de servidor (Sprint 240), **excepto
  `ManualValidation`** y tareas sin llamadas externas. [TASKS; release notes Sprint 240]
- `enabled: false` desactiva un step. [TASKS]

### 1.8 `condition` y `displayName`
- `condition` existe en stage, job y step (detalle en §4.3).
- ⚠️ Las macro `$(var)` **no** se expanden en el nombre del job "inline" (`- job: $(x)`): usa
  `displayName`. En `displayName` sí funcionan macros (con expansión recursiva) y `${{ }}`. [VARS]

### 1.9 `name`: número de build/run
- Default: `$(Date:yyyyMMdd).$(Rev:r)` (la misma página dice antes que sin `name` cada run recibe "a unique integer": Learn se contradice; si el número importa, declara `name`). Solo a nivel raíz: **no se admite en templates ni en
  stages**. [RUNNUM]
- `$(Rev:r)`: posición del run; se resetea a 1 cuando cambia **cualquier otra parte** del número
  (fecha, versión fija `1.0.` → `1.1.`). `$(Rev:rr)` rellena con ceros (`01`); ⚠️ NuGet y otras
  herramientas quitan esos ceros y descuadran versiones. [RUNNUM]
- Tokens válidos solo en `name`: `$(Build.DefinitionName)`, `$(Build.BuildId)`, `$(Date:fmt)`,
  `$(DayOfMonth)`, `$(DayOfYear)`, `$(Hours)`, `$(Minutes)`, `$(Month)`, `$(Rev:r)`, `$(Seconds)`,
  `$(SourceBranchName)`, `$(TeamProject)`, `$(Year:yy)`, `$(Year:yyyy)`. [RUNNUM]
- ⚠️ **Zona horaria: UTC** en Services (en Server, la del SO del application tier). [RUNNUM]
- ⚠️ Si el número usa una expresión, no puedes usar `$(Build.BuildId)`, `$(Build.BuildUri)` ni
  `$(Build.BuildNumber)`: aún no existen cuando se evalúan las expresiones. [RUNNUM]
- Máximo 255 caracteres; prohibidos `" / \ : < > ' | ? @ *`; no puede acabar en `.`. En
  `Build.SourceBranch` dentro del número, las `/` pasan a `_`. [RUNNUM, PREDEF]
- Puedes usar variables propias, incluso condicionales con `${{ if }}`:
  ```yaml
  variables:
  - name: why
    ${{ if eq(variables['Build.Reason'], 'PullRequest') }}:
      value: pr
    ${{ else }}:
      value: other
  name: $(SourceBranchName)_$(why)_$(Date:yyyyMMdd).$(Rev:r)
  ```
  [RUNNUM]
- Las variables "agent-scoped" (`Build.SourcesDirectory`, `System.AccessToken`, etc.) **no** se
  pueden usar en el número de build. [PREDEF]

---

## 2. Las tres sintaxis de variables

| Sintaxis | Ejemplo | Cuándo se evalúa | Dónde | Si no existe |
|---|---|---|---|---|
| Macro | `$(var)` | runtime, justo antes de cada task | solo valores (lado derecho) | ⚠️ queda **literal** `$(var)` |
| Template expression | `${{ variables.var }}` | **compilación** (antes de que empiece el run) | claves **y** valores | cadena vacía |
| Runtime expression | `$[ variables.var ]` | runtime (antes de job/stage) | solo valores, y debe ocupar **todo** el lado derecho | cadena vacía |

[VARS "Understand variable syntax"]

### 2.1 Macro `$(var)`
- Se sustituye antes de ejecutar cada task. Si no existe, se deja tal cual (porque `$()` puede
  significar algo en bash). [VARS] **[OBSERVADO]** también en `env:`: la macro de una variable
  que el job no tiene llega al script como texto literal (`$(mayus)`, `$(DEPLOY_PASSWORD)`).
- ⚠️ Una macro sin resolver **no da error**, y en bash es peor que un literal: `$(version)` es una
  sustitución de comando. **[OBSERVADO]**: `./deploy.sh --version $(version) --password …`, con
  `version` fijada por `setvariable` en otro stage, produjo `version: command not found`,
  `deploy.sh` recibió los argumentos descolocados (`--version --password ***`) y el step
  **terminó en verde**. Lo mismo con una macro de un variable group que el job no carga
  (`DEPLOY_PASSWORD: command not found`, verde). `set -e` no lo detiene cuando la macro va como
  argumento de otro comando. Detección estática: [OUT002]. Defensa en el script: pasar el valor
  por `env:` y comprobar que no llega vacío ni con forma de macro.
- ⚠️ Solo se expande en **inputs de tasks** dentro de `stages/jobs/steps`. **No** en palabras
  clave que se resuelven en compilación: `resources`, `trigger`, ni el valor de `checkout:`
  (`checkout: git://P/R@$(rama)` intenta un ref literal `$(rama)`). [VARS, MULTIREPO]
- ⚠️ No vale como clave: `$(key): value` es inválido. [VARS]
- Expansión recursiva en el agente: `myOuter: $(myInner)` → `$(myOuter)` da el valor de `myInner`.
  [VARS]
- ⚠️ Expansión "una vez al empezar el job y otra antes de cada step": dentro del mismo script,
  tras un `##vso[task.setvariable]`, `$(a)` sigue valiendo el valor viejo; el nuevo se ve en el
  step siguiente. [VARS]
- ⚠️ Rutas en bash sobre Windows: las variables predefinidas de ruta se traducen según el shell; en
  bash-sobre-Windows usa la forma de entorno (`$BUILD_SOURCESDIRECTORY`), no `$(...)`. [VARS]

### 2.2 Template expression `${{ }}`
- Se resuelve en compilación; el valor queda "incrustado" en el YAML expandido (visible en logs:
  ⚠️ no usarla para secretos). [VARS]
- Contexto disponible: `parameters` + `variables` **definidas literalmente en el YAML** + las
  predefinidas marcadas "Available in templates". **No** ve variables "de runtime": las de la UI
  del pipeline ni las dadas al lanzar el run. [TPLEXPR "Context"]
- ⚠️ Las variables de un **variable group**: la doc no lo dice de forma explícita para `${{ }}`;
  dado que el contexto solo incluye "variables especificadas en el YAML" y predefinidas,
  **[inferido]** no están disponibles en compilación. Para leerlas usa `$(x)` o `$[variables.x]`
  (la doc de variable groups solo muestra esas dos formas). [TPLEXPR, VARGROUP]
- ⚠️ El valor que ve `${{ variables.x }}` es el **inicial**: un `setvariable` posterior no lo cambia.
  [VARS]
- Solo se expanden en `stages`, `jobs`, `steps` y `containers` (dentro de `resources`): **no** en
  `trigger` ni en `resources.repositories` **[nota]**: la doc de multi-repo sí muestra
  `ref: ${{ parameters.branch }}` en un repository resource, que contradice la frase general de
  TPLEXPR; la página específica (MULTIREPO) es más reciente y concreta. [TPLEXPR, MULTIREPO]

### 2.3 Runtime expression `$[ ]`
- Se usa para definir variables (`variables:`) y en condiciones; tiene acceso a más variables que
  `${{ }}` pero **no** a `parameters`. [EXPR]
- Debe ocupar todo el valor: `key: $[variables.v] foo` es inválido. [VARS]
- Uso típico: mapear outputs de otros jobs/stages (`$[ dependencies... ]`), `counter`, contexto
  `resources.repositories['alias'].ref`. [VARS, MULTIREPO]
- ⚠️ Nombres con punto: `variables['Build.SourceBranch']` (índice) — `variables.Build.SourceBranch`
  no funciona. Vale igual para `${{ }}`. [VARS]
- ⚠️ El doc avisa de que variables definidas en la UI como expresión que dependen de otra variable
  expresión no tienen orden garantizado; en YAML se procesan en el orden escrito. [EXPR]

### 2.4 `${{ if }}` sobre variables vs parameters
- `${{ if eq(parameters.x, true) }}` es lo fiable: los parámetros tienen tipo y existen en
  compilación. [RTPARAM, TPL]
- `${{ if eq(variables['Build.SourceBranch'], 'refs/heads/main') }}` funciona porque
  `Build.SourceBranch` es "available in templates"; también `Build.Reason`. [TPL FAQ, PREDEF]
- ⚠️ `${{ if }}` sobre una variable puesta en la UI, al encolar, por script o de un variable
  group no ve su valor (cadena vacía) → la rama `if` nunca se inserta. [TPLEXPR]
- ⚠️ Parámetro **sin `type`** = string: `eq(true, parameters['p'])` da `true` aunque `p` sea la
  palabra `false` (string no vacío → true). Declara `type: boolean` o compara con `'true'`. [TPL]

---

## 3. Variables

### 3.1 Scopes, precedencia y formas
- Niveles en YAML: raíz, stage, job. Más local gana: job > stage > raíz > valor dado al encolar >
  variable de la UI del pipeline. Mismo scope y mismo nombre: gana la **última**. [VARS]
- Dos sintaxis: mapping (`variables: { a: 1 }`) o lista (`- name/value`, `- group`, `- template`).
  ⚠️ **No se pueden mezclar** en la misma sección; para groups/templates hace falta la lista.
  [yaml-schema/variables]
- `readonly: true` en una variable de lista la hace inmutable. [yaml-schema/variables]
- Todo es **string** y mutable. Para tipos, usa parameters. [VARS, EXPR]
- Nombres: letras, dígitos, `.` y `_`. ⚠️ Prefijos reservados (sin importar mayúsculas):
  `endpoint`, `input`, `secret`, `path`, `securefile` → la variable no llega a tasks ni scripts.
  [VARS]
- Variables como entorno: MAYÚSCULAS y `.` → `_` (`any.variable` → `$ANY_VARIABLE`). [VARS]
- Las globales del YAML no se ven en la pestaña Variables de la UI. [VARS]
- `target.settableVariables` en un step limita qué variables puede fijar (`none` = ninguna). [VARS]

### 3.2 Queue-time ("settable at queue time") vs parámetros
- ⚠️ Una variable que aparece en el bloque `variables:` del YAML **no** se puede sobrescribir al
  encolar. Para hacerlo: definirla solo en la UI con "Let users override this value when running
  this pipeline" (requiere permiso *Edit queue build configuration*). Si está en ambos sitios,
  gana el YAML. [VARS "Allow at queue time"]
- Recomendación oficial: si no es secreto, usa **runtime parameters** en su lugar. [VARS]

### 3.3 Variable groups
- `- group: nombre` (lista). Hay que **autorizar** el pipeline en Library > Pipeline permissions (o
  "Open access"); si no, el run da error de autorización de recurso. [VARGROUP]
- Si varios groups definen la misma variable, gana el **último** referenciado. [VARGROUP]
- Se pueden referenciar dentro de templates de variables. [VARGROUP]

### 3.4 Secretos
- ⚠️ **No** se mapean solos al entorno. Hay que pasarlos con `env:` en cada step. Tampoco funciona
  copiarlos a una variable global (`GLOBAL: $(mySecret)` → vacío en el entorno). [VARS]
  ```yaml
  - bash: ./deploy.sh
    env:
      MY_TOKEN: $(token)   # token secreto del variable group
  ```
- `$(secreto)` en un input sí funciona y sale enmascarado (`***`). ⚠️ Nunca pasarlos por línea de
  comandos (los SO los registran). [VARS]
- ⚠️ No se enmascaran **subcadenas**: no metas JSON estructurado como secreto. [VARS]
- No definirlos en el YAML; se ponen en la UI del pipeline, en un variable group o desde Key Vault.
  Cifrados con RSA 2048. [VARS]
- PRs de forks (GitHub) no acceden a secretos por defecto. [VARS]
- `##vso[task.setsecret]valor` registra un valor derivado como secreto para el resto del job (lo ya
  impreso antes no se enmascara). [LOGCMD]
- Runtime parameters **no** admiten secretos. [RTPARAM]

### 3.5 `##vso[task.setvariable]`
Propiedades: `variable` (obligatoria), `isSecret`, `isOutput`, `isReadOnly` (todas default
`false`). [LOGCMD]
```bash
echo "##vso[task.setvariable variable=ver;isOutput=true]1.2.3"
```
- ⚠️ El valor nuevo **no** está disponible en el mismo step; sí en los siguientes (como macro y como
  variable de entorno `VER`). [VARS, SETVARS]
- ⚠️ Con `isOutput=true`, en el **mismo job** hay que referenciar con el nombre del step:
  `$(miStep.ver)`; `$(ver)` no vale. Sin `isOutput`, se usa `$(ver)`. [SETVARS]
- `isreadonly=true`: tareas posteriores no pueden sobrescribirla. [SETVARS]
- ⚠️ No uses `set -x` antes de un logging command (ensucia la línea y la variable sale con comilla
  extra). [LOGCMD]
- ⚠️ Espacios sobrantes alrededor de `isOutput=true` hacen que no se registre. [SETVARS FAQ]
- ⚠️ El step que produce la variable **necesita `name:`** para poder referenciarla. [VARS]
- Valores multilínea: escapa `%0A` (LF), `%0D` (CR) y `%AZP25` (el propio `%`); el agente los
  desescapa al leer el comando. [SETVARS]

### 3.6 Outputs entre steps, jobs y stages
Niveles [SETVARS "Levels of output variables"; la condición de stage, de EXPR]:

| Desde → hacia | Sintaxis |
|---|---|
| Step → step (sin `isOutput`) | `$(var)` |
| Step → step (con `isOutput`) | `$(stepName.var)` |
| Job → job, mismo stage | `$[ dependencies.<job>.outputs['<step>.<var>'] ]` |
| Job → job de otro stage (variable de job o stage) | `$[ stageDependencies.<stage>.<job>.outputs['<step>.<var>'] ]` |
| Condición de **stage** sobre output de otro stage | `dependencies.<stage>.outputs['<job>.<step>.<var>']` |

```yaml
stages:
- stage: A
  jobs:
  - job: A1
    steps:
    - bash: echo "##vso[task.setvariable variable=run;isOutput=true]true"
      name: printvar
- stage: B
  dependsOn: A
  condition: and(succeeded(), eq(dependencies.A.outputs['A1.printvar.run'], 'true'))
  variables:
    runFromA: $[ stageDependencies.A.A1.outputs['printvar.run'] ]
  jobs:
  - job: B1
    condition: eq(stageDependencies.A.A1.outputs['printvar.run'], 'true')
    steps:
    - script: echo $(runFromA)
```
[EXPR "Dependencies", VARS]

- ⚠️ La forma cambia según dónde estés: en la **condición de un stage** es
  `dependencies.<stage>.outputs['<job>.<step>.<var>']` (job dentro de la clave); en las
  **variables o condición de un job** es `stageDependencies.<stage>.<job>.outputs['<step>.<var>']`.
  [EXPR, DEPLOY]
- ⚠️ Solo están disponibles para quien **depende directamente** del productor. Por defecto un stage
  depende solo del anterior: si el stage 3 necesita outputs del 1, pon `dependsOn: [uno, dos]`.
  Lo mismo para jobs. [VARS, SETVARS] **[OBSERVADO]**: el stage siguiente lee la salida aunque
  no escriba `dependsOn` (basta la dependencia implícita: `version=[1.4.2]`); un tercer stage,
  que solo depende del segundo, la recibe **vacía y sin ningún error** (`version=[]`). Quien
  consume una salida comprueba que no llega vacía.
- ⚠️ Sin `isOutput=true`, la variable no sale de su job: en otro job u otro stage, `$(var)` queda
  sin resolver (§2.1). [SETVARS] [OUT002 del comprobador]
- ⚠️ "Multi-job output variables only work for jobs in the same stage": entre stages hay que usar
  `stageDependencies`. [VARS]
- Matrix: la clave lleva el nombre de la pierna: `dependencies.A.outputs['debugJob.setvarStep.v']`.
  En slicing (`parallel: N`) los ejemplos de Learn no coinciden entre sí: compruébalo imprimiendo
  `dependencies` (abajo). [VARS]
- **Deployment jobs** (ver §9.5): el nombre del job aparece **dos veces** o se sustituye por
  `Deploy_<recurso>` / `<hook>_<increment>`:
  - job → job: `dependencies.A.outputs['A.setvarStep.v']` (runOnce)
  - stage → stage (condición): `dependencies.build.outputs['build_job.build_job.setRunTests.runTests']`
  - con recurso: `dependencies.build.outputs['build_job.Deploy_winVM2.setRunTests.runTests']`
  - job de otro stage: `stageDependencies.build.build_job.outputs['build_job.setRunTests.runTests']`
  [EXPR, DEPLOY, VARS]
- Depuración: define en el job consumidor `deps: $[convertToJson(dependencies)]` e imprímela
  (ejemplo literal de la FAQ). También `- script: env` lista las variables del entorno, pero
  nunca en un step con secretos mapeados.
  [SETVARS FAQ]
- ⚠️ Una variable calculada con `$[ ]` en las variables de un job **no** se puede usar en la
  `condition` de ese mismo job (las condiciones se evalúan antes de arrancarlo). [COND]

### 3.7 Variables predefinidas útiles
Columna "¿disponible en templates (`${{ }}`)?" según PREDEF.

| Variable | Qué es / gotcha | `${{ }}` |
|---|---|---|
| `Build.Reason` | `Manual`, `IndividualCI`, `BatchedCI`, `Schedule`, `ValidateShelveset`, `CheckInShelveset`, `PullRequest`, `BuildCompletion`, `ResourceTrigger` | Sí |
| `Build.SourceBranch` | `refs/heads/main`, `refs/pull/1/merge`, `refs/tags/x` — del repo **que dispara** | Sí |
| `Build.SourceBranchName` | último segmento de la rama | Sí |
| `Build.SourceVersion` | commit del repo **que dispara** | Sí |
| `Build.SourceVersionMessage` | mensaje del commit (primera línea o 200 caracteres); solo a nivel de step, no en variables ni condiciones de job o stage | **No** |
| `Build.Repository.Name/ID/Uri` | repo que dispara | Sí |
| `Build.Repository.Provider` | | No |
| `Build.Repository.LocalPath` | ver multi-checkout abajo | No |
| `Build.SourcesDirectory` | `…/s`; ver multi-checkout | No |
| `Build.ArtifactStagingDirectory` (= `Build.StagingDirectory`) | `…/a`, se purga en cada build | No |
| `Build.BinariesDirectory` | `…/b` | No |
| `Build.BuildId`, `Build.BuildNumber` | | **No** |
| `Build.DefinitionName`, `Build.RequestedFor(Email/Id)`, `Build.QueuedBy` | | Sí |
| `Build.CronSchedule.DisplayName` | `displayName` del cron que disparó | Sí |
| `Build.TriggeredBy.*` | pipeline que disparó (completion trigger) | No |
| `System.AccessToken` | token OAuth del job; ⚠️ hay que mapearlo con `env:` | Sí (según la tabla) |
| `System.DefaultWorkingDirectory` | `…/s` | Sí |
| `System.TeamProject`, `System.CollectionUri`, `System.DefinitionId` | | Sí |
| `System.JobAttempt`, `System.StageAttempt` | 1 la primera vez; sube en reintentos | No |
| `System.PullRequest.*` (TargetBranch, PullRequestId…) | solo en runs de PR | No (salvo `IsFork`) |
| `System.Debug` | `true` = logs verbosos (también `Agent.Diagnostic`) | — |
| `Agent.BuildDirectory` = `Pipeline.Workspace` | p. ej. `/home/vsts/work/1` | — |
| `Agent.TempDirectory` | `_temp`; **se limpia tras cada job** | — |
| `Agent.ToolsDirectory` | caché de los tool installers (`UseNode`, `UsePythonVersion`…) que añaden al PATH | — |
| `Agent.JobStatus` | `Canceled`, `Failed`, `Succeeded`, `SucceededWithIssues`, `Skipped`; env `AGENT_JOBSTATUS` | — |
| `Agent.OS` | `Windows_NT`, `Darwin`, `Linux` | — |

[PREDEF; SCHED para CronSchedule]

- ⚠️ Una variable no marcada "available in templates" usada en `${{ }}` simplemente **no se
  renderiza** (vacío). [PREDEF]
- ⚠️ **Multi-checkout**: `Build.SourcesDirectory` vuelve a `$(Pipeline.Workspace)/s` en cuanto hay
  más de un checkout, **aunque** `self` tenga `path` propio. `Build.Repository.LocalPath`, en
  cambio, apunta al `path` propio de `self` si no es el default `s/<RepoName>`. [PREDEF]
- ⚠️ **Disparo por otro repo** (repository resource trigger): `Build.Repository.ID/Name/Provider/Uri`,
  `Build.SourceBranch(Name)`, `Build.SourceVersion` y `Build.SourceVersionMessage` describen el
  repo **que disparó**, no `self`. Para el ref de otro repo: `$[ resources.repositories['alias'].ref ]`.
  [MULTIREPO]
- ⚠️ Cuando el YAML vive en un repo (`self`) y el código llega por `resources.repositories`,
  `Build.SourceVersion` es el commit de `self` salvo que el disparo venga del otro repo: para el
  código compilado usa `git -C <carpeta> rev-parse HEAD`.
  [inferido de MULTIREPO]
- Webhook: `Build.Reason` **[no confirmado explícitamente]**; la doc define `ResourceTrigger` como
  "A resource trigger … triggers the build" y los webhooks son resources. [PREDEF]
- Completion trigger: `Build.Reason = ResourceTrigger`, `Resources.TriggeringAlias`,
  `Resources.TriggeringCategory = pipeline`. ⚠️ Las variables `resources.pipeline.<alias>.*` solo
  existen en runtime, no en `${{ }}`. [PIPERES]

### 3.8 `System.AccessToken`
- Siempre disponible en YAML pero **hay que mapearlo**:
  ```yaml
  - bash: |
      set -euo pipefail
      umask 077
      hdr="$(mktemp -p "$AGENT_TEMPDIRECTORY")"; trap 'rm -f "$hdr"' EXIT
      printf 'Authorization: Bearer %s\n' "$SYSTEM_ACCESSTOKEN" > "$hdr"   # por fichero, no en argv
      curl --fail --silent --show-error -H @"$hdr" "${SYSTEM_COLLECTIONURI}_apis/projects?api-version=7.1"
    env:
      SYSTEM_ACCESSTOKEN: $(System.AccessToken)
  ```
  [JOBS "Access to OAuth token", PREDEF]
- Alcance según "Limit job authorization scope to current project" (proyecto vs colección). [PREDEF,
  AZREPOS]

---

## 4. Expresiones

### 4.1 Literales y acceso
- Literales: boolean (`True/False`, sin distinguir mayúsculas), null (no se puede escribir, sale de
  un `variables['noExiste']`), number, string **entre comillas simples** (escapar `'` con `''`),
  version (`1.2.3`). [EXPR]
- Acceso: `variables['X']` o `variables.X` (solo identificadores válidos). [EXPR]
- Arrays filtrados: `foo.*.id`. [EXPR]
- ⚠️ No existe literal de array en YAML; `containsValue` está pensado sobre parámetros `object` o
  arrays del sistema. [EXPR]

### 4.2 Funciones
Comparaciones de strings: **ordinal ignore-case** en todas. [EXPR]

| Función | Notas clave |
|---|---|
| `and`, `or` | 2..N args, cast a bool, cortocircuito |
| `not`, `xor` | `xor` exactamente 2 |
| `eq`, `ne` | ⚠️ convierte el **derecho al tipo del izquierdo**; si falla, `eq`=False y `ne`=True |
| `gt`, `ge`, `lt`, `le` | igual conversión; si falla, **error** |
| `in(x, a, b…)`, `notIn` | conversión al tipo de `x` |
| `contains`, `startsWith`, `endsWith` | cast a string |
| `containsValue(array/obj, v)` | busca en elementos / valores de propiedades |
| `coalesce(a, b, …)` | primer valor no null y no vacío |
| `format('{0} {1}', a, b)` | fechas con especificadores .NET; `{{`/`}}` para llaves |
| `counter(prefix, seed)` | ⚠️ **solo** al definir una variable, nunca en `condition`; contador por pipeline y por prefijo; volver a un prefijo antiguo reanuda donde lo dejó |
| `convertToJson(obj)` | objeto → JSON |
| `join(sep, array)` | objetos complejos → `''` |
| `split(str, sep)` | devuelve array; incluye vacíos |
| `replace(a, b, c)` | todas las apariciones |
| `iif(cond, a, b)` | **solo Services** |
| `trim` | **solo Services** |
| `length`, `lower`, `upper` | |

[EXPR]

- `pipeline.startTime` solo existe dentro de expresiones (UTC por defecto):
  `$[counter(format('{0:yyyyMMdd}', pipeline.startTime), 100)]` → contador que se reinicia cada
  día. [EXPR]

### 4.3 Funciones de estado y condiciones
- `succeeded()`: step → `Agent.JobStatus` in (`Succeeded`, `SucceededWithIssues`). Job/stage sin
  args → todos los anteriores en el grafo de dependencias acabaron bien o "partially"; con nombres
  → esos. **False si se canceló**. [EXPR]
- `failed()`: algún anterior del grafo falló (o los nombrados). [EXPR]
- `succeededOrFailed()`: como `always()` pero **False si se cancela**. ⚠️ Si los anteriores se
  **saltaron**, mejor `not(canceled())`. [EXPR]
- `always()`: True incluso cancelado (un fallo crítico, p. ej. del checkout, puede impedirlo). [EXPR]
- `canceled()`: True si se canceló. [EXPR]
- ⚠️ Las funciones de estado solo valen en `condition`, **no** en definiciones de variables. [EXPR]
- Default implícito: stage/job corre si no depende de nada o si todas sus dependencias (directas e
  indirectas, recursivas) acabaron bien; step corre si nada falló en el job y el anterior terminó.
  [COND]
- ⚠️ **Poner `condition` reemplaza el `succeeded()` implícito**: `condition: eq(variables.x, 'y')`
  corre aunque lo anterior falle **o se cancele**. Escribe `and(succeeded(), …)`. [COND, STAGES]
  [COND001 del comprobador] Vale igual para steps y jobs. **[OBSERVADO]**: tras fallar el
  primer step, un step con `condition: eq(variables['Build.Reason'], 'Manual')` se ejecutó, y
  se omitieron el step sin condición y el que llevaba `and(succeeded(), …)`; tras fallar el
  job A, el job B con esa condición propia se ejecutó y el job C sin condición se omitió.
  En stages, las dos mitades:
  - Con `Build` fallido, un `Deploy` con `condition: eq(variables['Build.SourceBranch'],
    'refs/heads/main')` **se ejecutó y terminó bien** (el run queda failed, pero el despliegue
    se hizo). Con `and(succeeded(), …)`, `Deploy` quedó **skipped**.
  - Al cancelar el run durante el primer stage, el stage con condición propia se ejecutó
    igualmente, con el aviso «Stage '…' will continue running after cancellation was requested
    because its condition re-evaluated to true»; el stage con `and(succeeded(), …)` se omitió.
- ⚠️ Si el **padre** (stage/job) se salta, sus hijos no corren aunque su condición sea true. Si
  cancelas mientras el stage 1 corre, un stage 2 con condición sin función de estado **sí** corre;
  un job con esa condición dentro de un stage que se salta, no. [COND]
- Cancelar un run aún en cola cancela todo. [COND]
- `dependencies.<X>.result` ∈ `Succeeded|SucceededWithIssues|Skipped|Failed|Canceled`:
  `condition: in(dependencies.A.result, 'Succeeded', 'SucceededWithIssues', 'Skipped')` → B corre
  aunque A se salte. [EXPR]
- `condition: eq(dependencies.A.result, 'SucceededWithIssues')` para reaccionar a "warnings". [COND]
- Parámetros en condiciones: `condition: and(succeeded(), ${{ eq(parameters.doThing, true) }})`
  (el `${{ }}` se sustituye antes). [COND]
- Nota de la doc: "Conditions apply to all previous direct and indirect dependencies with the same
  agent pool. Stages or jobs in different agent pools run concurrently." [COND]
- Ejemplos útiles: `in(variables['Build.Reason'], 'IndividualCI', 'BatchedCI')`;
  `eq(variables['Build.CronSchedule.DisplayName'], 'Nightly')`;
  `ne(variables['Build.Reason'], 'PullRequest')`. [COND, SCHED, AZREPOS]

### 4.4 Conversión de tipos
- Al evaluar, los valores se convierten y el resultado vuelve a string. [EXPR]
- Boolean → number: `False`=0, `True`=1; → string `'False'`/`'True'`. [EXPR]
- Null → bool False, number 0, string `''`. [EXPR]
- String → bool: `''` = False, **cualquier otra (incluida `'false'`) = True**. String → number: `''`
  = 0; si no, `Int32.TryParse` invariante. [EXPR]
- ⚠️ `eq('true', true)` → True y `eq('false', true)` → False (ambos lados a número). Variables son
  strings: `eq(variables.isMain, true)` funciona porque `'True'` vs `True` se compara bien. [EXPR,
  COND]
- ⚠️ `$[lt(False, True)]` = True (0<1). [EXPR]
- Variable vacía == null a efectos de `eq(variables.x, '')`. [COND]

### 4.5 Inserción condicional e iterativa (solo `${{ }}`)
```yaml
steps:
- ${{ if eq(parameters.toolset, 'dotnet') }}:
  - task: UseDotNet@2
- ${{ elseif eq(parameters.toolset, 'msbuild') }}:
  - task: VSBuild@1
- ${{ else }}:
  - script: echo nada
- ${{ each r in parameters.regions }}:
  - script: ./deploy ${{ r }}
```
- `if/elseif/else` funcionan dentro de secuencias, mapas (inputs, `env`, `variables`) y para el
  `value` de una variable. [EXPR, TPLEXPR]
- `each` sobre arrays u objetos; sobre un objeto/step cada elemento tiene `.key` y `.value`
  (`${{ each pair in job }}`). [TPLEXPR]
- Insertar un array en un array lo **aplana**. Para mezclar un mapa: `${{ insert }}: ${{ parameters.extra }}`.
  [TPLEXPR]
- Escapar un literal `${{`: `${{ 'my${{value' }}`. [TPLEXPR]

---

## 5. Templates

### 5.1 Tipos
- **Includes**: insertan contenido (step, job, stage o variables). **Extends**: el pipeline hereda
  de un template que define la estructura (control de seguridad). [TPL]
- Referencia: `- template: ruta.yml` (+ `parameters:`) en `steps`, `jobs`, `stages`, `variables`.
  [TPL]
- ⚠️ Un template de **variables** solo puede definir variables. [TPL]
- ⚠️ `trigger`, `pr` y `schedules` solo en el YAML principal, nunca en templates. [AZREPOS, SCHED]
- ⚠️ `name` (número de build) no se admite en templates. [RUNNUM]
- Al reutilizar un template de jobs varias veces, deja los jobs sin nombre o parametriza el nombre
  para evitar colisiones. [TPL]

### 5.2 Parámetros de template
```yaml
parameters:
- name: steps
  type: stepList
  default: []
- name: pool
  type: object
  default: {}
```
- Tipos: `string`, `number`, `boolean`, `object`, `step`, `stepList`, `job`, `jobList`,
  `deployment`, `deploymentList`, `stage`, `stageList`, y `stringList` (⚠️ **no** disponible en
  templates; usar `object`). [TPLPARAM]
- `values:` restringe valores; `number` sin `values` acepta cualquier cosa numérica. [TPLPARAM]
  **[OBSERVADO]** (runtime parameter): un valor fuera de `values:` se rechaza al encolar, antes
  de crear el run (§6).
- ⚠️ `default:` solo admite **literales** (nada de `${{ variables.x }}`). [TPLPARAM]
- Declara siempre `name` y `type` (el esquema los da por obligatorios; en un template, un escalar sin
  `type` se trata como string, ver §2.4). Pasar un valor del tipo equivocado (p. ej. `apples` a un
  boolean) hace
  fallar el run. [TPLPARAM]
- `${{ parameters.x }}` vale en cualquier sitio de stages/jobs/steps, incluidos `displayName` y
  nombres de job/stage. [TPL]
- Seleccionar un template distinto según parámetro: `- ${{ if … }}: - template: a.yml`. [TPLPARAM]
- `${{ if eq(length(parameters.foo), 0) }}` para detectar objeto o lista vacía. [RTPARAM]

### 5.3 `templateContext` (solo Services)
- Propiedad extra en elementos de `jobList`, `deploymentList` o `stageList` para pasar datos al
  template junto al job/stage: `testJob.templateContext.expectedHTTPResponseCode`. [TPLPARAM]

### 5.4 Rutas y repos externos
- Ruta absoluta (empieza por `/`, raíz del repo) o relativa **al fichero que incluye**. [TPL]
- Otro repo: declararlo en `resources.repositories` y usar `template: common.yml@alias`. Para
  `type: git` el `name` es `Proyecto/Repo`; otra organización requiere service connection. [TPL]
- ⚠️ Sin `ref`, TPL dice que se usa `refs/heads/main` y MULTIREPO que se usa la rama por defecto del
  repo: no dependas de ello. Fija `ref` (rama, tag o SHA de 40
  caracteres) si quieres versión estable. [TPL]
- ⚠️ Los repos de templates se resuelven **una vez al arrancar**; solo se usan los ficheros de
  template. **No** puedes ejecutar scripts del repo de templates sin hacer `checkout` de él. [TPL]
- `@self` dentro de un template de otro repo apunta al repo del pipeline que lo extiende. [TPL]
- ⚠️ Los templates deben existir en el sistema de ficheros al iniciar el run: no pueden venir de un
  artifact. [TPL]

### 5.5 Límites
- Máx. **100 ficheros YAML** incluidos (directa o indirectamente), **100 niveles** de anidamiento y
  **20 MB** de memoria al parsear (en la práctica, 600 KB–2 MB de YAML en disco). [TPL]
- Límite de **tiempo** de expansión: **[no confirmado]**, no aparece en la página de templates.

### 5.6 `extends` y required template
```yaml
extends:
  template: secure.yml@templates
  parameters:
    buildSteps:
    - bash: echo hola
```
- El template puede recorrer `stepList` con `${{ each }}` y rechazar steps (p. ej. `CmdLine@2`)
  provocando un error de sintaxis a propósito. [TPL]
- **Required template check**: se configura en un recurso (p. ej. service connection o environment)
  → el pipeline falla si no extiende de ese template (repo, ref y ruta). [CHECKS]
- `extends` puede declarar `resources` dentro del template. [TPL]

---

## 6. Runtime parameters (raíz del pipeline)
```yaml
parameters:
- name: image
  displayName: Pool Image
  type: string
  default: ubuntu-24.04
  values: [windows-2025, ubuntu-24.04]
- name: runTests
  type: boolean
  default: false
```
- Se resuelven en **compilación** ("template parsing"), son inmutables tras encolar y aparecen en
  el diálogo "Run pipeline". [RTPARAM]
- Siempre llevan nombre y tipo; **no pueden ser opcionales**: necesitan default o valor al lanzar.
  Si no hay default (o es `false`), se usa el primer valor disponible (frase literal de la doc).
  [RTPARAM]
- ⚠️ `string` con `default: ''`: desde el editor YAML se respeta el vacío, pero en el panel **Run
  pipeline** Azure DevOps **obliga** a poner un valor no vacío (el `coalesce` de respaldo nunca
  actúa). Usa un centinela (`AUTO`, `none`) en su lugar. [TPLEXPR nota de `coalesce`]
- ⚠️ Desde el editor YAML no se pueden elegir valores (solo desde el panel de runs). [RTPARAM]
- `stringList` (multi-selección) solo en el pipeline raíz. [RTPARAM]
- Parámetros vs variables: parámetros = tipados, compilación, sin secretos; variables = strings,
  runtime, pueden ser secretas, settable at queue time solo si se definen en la UI. [RTPARAM, VARS]
- ⚠️ No pases secretos como parámetro: el valor queda expandido y visible. [RTPARAM]
- **[OBSERVADO]** Lanzar por la API con un valor fuera de `values:` devuelve **HTTP 400** («The
  'entorno' parameter value 'produccion' is not a valid value.») y no crea el run: `values:` es
  una validación del servidor, no solo un desplegable.
- ⚠️ Un parámetro `string` sin `values:` es texto de quien lanza el run. Pegado en un script con
  `${{ }}` es código (**[OBSERVADO]**: `main; echo …; id -un` ejecutó las tres órdenes); pasado
  por `env:` deja de ser código, pero el agente **expande las macros también ahí**
  (**[OBSERVADO]**: `$(Build.BuildId)` llegó convertido en el número de build, y
  `$(DEPLOY_PASSWORD)`, en el secreto). Por `env:` y con `${{ replace(parameters.x, '$', '') }}`.
  Detalle en `security.md` §5. [SEC001, SEC021 del comprobador]
- Para parametrizar cosas que se resuelven en compilación (ref de checkout, pool, inclusión de
  stages) usa parámetros, no variables. [MULTIREPO, VARS]

---

## 7. Triggers

### 7.1 CI (`trigger`)
- ⚠️ **Sin sección `trigger` = CI en todas las ramas**, salvo que la org/proyecto active "Disable
  implied YAML CI trigger" (Sprint 227, desactivado por defecto). [AZREPOS]
- `trigger: none` desactiva CI. Lista simple `trigger: [main, releases/*]`; para `exclude`, `batch`,
  `paths` o `tags` hace falta la forma completa. [AZREPOS]
  ```yaml
  trigger:
    batch: true
    branches:
      include: [main, 'releases/*']
      exclude: ['releases/old*']
    paths:
      exclude: ['docs/*', '*.md']   # ⚠️ patrón que empieza por * entre comillas
  ```
- `exclude` sin `include` = `include: ['*']`. Includes primero, excludes después. [AZREPOS]
- Paths: relativos a la raíz, ⚠️ **sensibles a mayúsculas**, wildcards `*`, `**`, `?` en Services;
  sin path filters se incluye la raíz; no puedes reincluir algo excluido salvo una subcarpeta más
  profunda. [AZREPOS]
- Tags: no disparan salvo que se declaren (`trigger.tags.include`). ⚠️ Branches y tags se combinan
  con **OR**: un tag que case con el filtro de ramas dispara aunque el filtro de tags lo excluya.
  [AZREPOS]
- `batch: true`: mientras hay un run en curso, los pushes se acumulan y se lanza un solo run al
  acabar. ⚠️ En multi-stage con aprobaciones el run debe llegar a estado terminal antes del
  siguiente; ⚠️ `batch` no está soportado en triggers de repository resources. [AZREPOS]
- ⚠️ **No se pueden usar variables** en triggers ni paths (se evalúan después del disparo). [AZREPOS]
- ⚠️ El YAML que decide el CI es el de la **rama empujada**. [AZREPOS]
- Saltar CI: `[skip ci]`, `[ci skip]`, `skip-checks: true`, `[skip azurepipelines]`,
  `[skip azpipelines]`, `[skip azp]`, `***NO_CI***` en el mensaje de cualquier commit del push. Un
  tag nuevo sobre ese commit sí dispara. [AZREPOS]
- Rama nueva empujada: con path filters solo dispara si trae cambios en esas rutas; sin ellos
  dispara siempre; si el último commit tiene `[skip ci]`, no. [AZREPOS]
- ⚠️ La UI puede **sobrescribir** los triggers del YAML ("Override the YAML … trigger from here");
  entonces se ignora el YAML. Pipeline pausado/deshabilitado = sin triggers. [AZREPOS]

### 7.2 PR (`pr`)
- ⚠️ **`pr:` en YAML solo funciona con GitHub y Bitbucket Cloud.** En Azure Repos Git se usa la
  **branch policy de Build Validation** de la rama destino (requiere ser project admin). [PRSCHEMA,
  AZREPOS]
- Azure Repos: el pipeline de validación corre sobre el **merge commit** (aunque haya `[skip ci]`);
  los **draft PR no disparan** aunque haya policy. Tras el merge, el CI de la rama destino corre
  igualmente. [AZREPOS]
- En PR, el YAML que se usa es el resultado de fusionar origen y destino. [AZREPOS]
- GitHub/Bitbucket: `autoCancel` (default true), `drafts` (default true, solo GitHub). [PRSCHEMA]

### 7.3 Schedules
```yaml
schedules:
- cron: '0 0 * 4-10 *'        # 02:00 hora local en horario de verano (UTC+2)
  displayName: Nightly verano
  branches: { include: [main] }
  always: true
- cron: '0 1 * 1-3,11-12 *'   # 02:00 hora local en horario de invierno (UTC+1)
  displayName: Nightly invierno
  branches: { include: [main] }
  always: true
```
- ⚠️ **Cron en UTC y sin horario de verano**: para una hora local fija hacen falta dos crons por
  meses (como arriba, para una zona UTC+1/UTC+2; el cambio de hora cae a final de marzo y de octubre, así que esos últimos días quedan una hora desplazados). [SCHED]
  **[OBSERVADO]** el 28/11/2026 (invierno, Madrid en UTC+1): `cron: "48 15 * * *"` lanzó la
  ejecución a las 15:48 UTC (16:48 en Madrid), con el mismo YAML en un agente de Microsoft (máquina
  en `Etc/UTC`, en cola a las 15:48:05) y en un agente propio (máquina en `Europe/Madrid`, en cola a
  las 15:48:24). La hora no depende del agente ni de su zona horaria: planifica el servicio. Un
  segundo horario `48 16`, lo que escribiría quien pensara en hora local, no se lanzó a las 16:48 de
  Madrid. `Build.Reason` vale `Schedule` y `Build.CronSchedule.DisplayName` trae el nombre del
  horario que la lanzó.
- Formato `mm HH DD MM DW`; días 0–6 desde domingo, nombres en inglés (`Mon`, `Sun`); rangos,
  listas e intervalos (`*/6`, `1-5/2`). Pasar a UTC puede cambiar el día de la semana. [SCHED]
- ⚠️ `always` default **false**: solo corre si hubo cambios desde el último run programado
  **completamente** exitoso (uno "partially succeeded" no cuenta, así que volverá a correr), o si cambió el pipeline o la service connection del repo.
  [SCHED] **[OBSERVADO]**: con `cron: "*/5 * * * *"` y `always: false`, el run de las 16:20 UTC
  salió y el de las 16:25 **no** (sin cambios); el mismo cron con `always: true` salió las dos
  veces. Las horas coinciden con el cron leído en UTC.
- `batch` (default false): con `true` no arranca si el anterior programado sigue en curso; con
  `always: true` se ignora `batch`. [SCHED]
- ⚠️ **Los schedules de la UI anulan los del YAML**. Tras borrarlos de la UI hay que hacer un push
  para que se reevalúen los del YAML. [SCHED] **[OBSERVADO]**: con un `cron` cada cinco minutos
  (`always: true`) en el YAML y un horario en la definición para las 18:23 UTC, no hubo run a
  las 18:20 ni a las 18:25; solo el de las 18:23. Anular es total: no se suman.
- ⚠️ Se evalúan por rama: el run para la rama X solo existe si el YAML **de la rama X** tiene el
  cron y la rama X en su `branches.include`. Se reevalúan al crear el pipeline, al cambiar el YAML
  (push o editor), al cambiar la ruta del YAML (solo rama por defecto) o al crear una rama. [SCHED]
- ⚠️ No admiten variables; solo en el YAML principal; si el pipeline está deshabilitado, editar el
  YAML no refresca los schedules. [SCHED]
- `exclude` sin `include` equivale a `include: ['*']` (igual en `trigger` y `pr`). [SCHED, TRIGGER]
- Límites: ~1.000 runs/semana por pipeline y 10 cada 15 min. La vista "Scheduled runs" solo
  muestra 7 días. [SCHED]
- Si no puede contactar con el repo, crea un "informational run". [SCHED]
- `Build.Reason = Schedule`; `Build.CronSchedule.DisplayName` = `displayName` del cron. [PREDEF,
  SCHED]
- Para que solo corra por schedule: `trigger: none` y `pr: none`. [SCHED]

### 7.4 Repository resource triggers (otro repo de Azure Repos)
```yaml
resources:
  repositories:
  - repository: app            # alias
    type: git
    name: MiProyecto/app
    ref: main
    trigger:
      branches: { include: [main] }
      paths: { include: ['src/modulo-x'] }
```
- ⚠️ Solo Azure Repos Git **de la misma organización** y con `self` también en Azure Repos. No
  sirve para GitHub/Bitbucket. Sin `batch`. [MULTIREPO]
- Sin sección `trigger` en el resource → cambios en ese repo **no** disparan. [MULTIREPO]
- ⚠️ Si dispara otro repo, el YAML se toma de la **rama por defecto de `self`** (última versión),
  no de una rama equivalente. [MULTIREPO]
- El repo que dispara se descarga en el commit que disparó; los demás en su `ref`. [MULTIREPO]
- Las PR de ese repo pueden lanzar el pipeline configurando una branch policy en él. [MULTIREPO]

### 7.5 Pipeline completion (`resources.pipelines`)
```yaml
resources:
  pipelines:
  - pipeline: ci            # alias
    source: Mi-Pipeline-CI  # nombre de la definición
    trigger:
      branches: { include: [main] }
      stages: [Build]       # AND
      tags: [Signed]        # AND
```
- `trigger: true` (cualquier run exitoso), `none`, o filtros `branches`/`tags`/`stages` (todos deben
  cumplirse). [RES, PIPERES]
- ⚠️ Si el pipeline origen está en otro repo, el disparado corre en la rama de "Default branch for
  manual and scheduled builds", y los filtros que se evalúan son los del YAML de esa rama. [PIPERES]
- ⚠️ Mismo repo: el disparado corre en la misma rama y commit que el origen, pero los filtros se
  evalúan con el YAML de esa "Default branch for manual and scheduled builds". Si no casan, prueba
  con el prefijo `refs/heads/`. [PIPERES]
- ⚠️ No se puede declarar en templates; con CI y completion trigger sobre el mismo repo salen dos
  runs por push (pon `trigger: none`). Si hay definiciones con el mismo nombre, `source` lleva la
  carpeta (`\carpeta\nombre`). [PIPERES]
- `tags` del resource (no del trigger) sirven para elegir de qué run bajar artifacts en runs
  manuales/programados. [RES]
- Artifacts: `- download: ci` → `$(Pipeline.Workspace)/<alias>/<artifact>`. [RES]
- `download: current` deja los artifacts del propio run en `$(Pipeline.Workspace)/<artifact>`.
  [`yaml-schema/steps-download`]

### 7.6 Webhooks (`resources.webhooks`)
```yaml
resources:
  webhooks:
  - webhook: MiHook             # alias
    connection: MiIncomingWH    # service connection "Incoming WebHook"
    filters:
    - path: resource.workItemType
      value: Bug
steps:
- bash: echo "work item $WORK_ITEM_ID"
  env:   # el payload lo escribe quien dispara el evento: por env: y sin '$', nunca pegado en el script
    WORK_ITEM_ID: ${{ replace(parameters.MiHook.resource.id, '$', '') }}
```
- El evento se envía con `POST https://dev.azure.com/<org>/_apis/public/distributedtask/webhooks/<WebHookName>?api-version=6.0-preview`;
  el endpoint es **público, sin autenticación**. `<WebHookName>` es el *WebHook Name* de la service connection Incoming WebHook, y el `webhook:` del YAML tiene que coincidir con él. [RES, WEBHOOK]
- Seguridad: secreto en la service connection + cabecera con el HMAC-SHA1 del body (p. ej.
  `X-Hub-Signature`). Sin secreto, cualquiera que conozca org y nombre puede lanzarlo. [WEBHOOK]
- El payload se lee como **parámetro de compilación**: `${{ parameters.<alias>.<jsonPath> }}`. [RES]
- ⚠️ Si insertas un objeto entero (`${{ parameters.MiHook.resource.message }}`) el YAML generado es
  inválido y **no se encola ningún run**. Inserta solo escalares (o `convertToJson(...)`: **[inferido]**, la página no lo dice). [WEBHOOK]
- Cada evento recibido lanza un run en **todos** los pipelines suscritos a esa conexión cuyos
  filtros casen. [RES]
- El esquema dice: "For Azure DevOps webhook, `webhook` must always be a `WebHook`". [WEBHOOK]

---

## 8. Checkout

### 8.1 Combinaciones
- Sin `checkout` en un job normal = `checkout: self`. ⚠️ En un **deployment job** el default es
  `none`. [CHECKOUT, DEPLOY]
- `checkout: none` = no se sincroniza nada (y no se ejecutan los comandos de limpieza de git). [AZREPOS]
- Un solo `checkout: <otro>` → se descarga ese en lugar de `self`. Varios → cada uno en
  `s/<nombre-del-repo>`. [MULTIREPO]
- Inline (solo Azure Repos de la misma org): `- checkout: git://Proyecto/Repo@refs/heads/rama`.
  Otros tipos/organizaciones requieren repository resource con `endpoint`. [MULTIREPO]

### 8.2 Rutas
- Un repo: `$(Agent.BuildDirectory)/s`. Varios: `$(Agent.BuildDirectory)/s/<RepoName>` — ⚠️ el
  **nombre del repo** (`name`), no el alias `repository:`. [MULTIREPO]
- ⚠️ Añadir un segundo checkout **mueve** el primero de `s/` a `s/<repo>`: rompe pasos que asumían
  `s/`. [MULTIREPO]
- `path:` es relativo a `$(Agent.BuildDirectory)` (= `Pipeline.Workspace`); no puede salir de él
  salvo `AZP_AGENT_ALLOW_WORK_DIRECTORY_REPOSITORIES=true` y prefijo `../` (agente ≥ 3.230.0).
  [CHECKOUT, AZREPOS]
- `workspaceRepo: true` → ese repo pasa a ser el directorio de trabajo por defecto. [MULTIREPO]
- Ver §3.7 para `Build.SourcesDirectory` vs `Build.Repository.LocalPath`.

### 8.3 Opciones del step
```yaml
- checkout: self
  clean: true               # git clean -ffdx + git reset --hard HEAD antes del fetch
  fetchDepth: 0             # 0 = historia completa
  fetchTags: false
  fetchFilter: blob:none    # o tree:0 (partial clone)
  lfs: false
  submodules: false         # true | recursive
  persistCredentials: false
  sparseCheckoutDirectories: src tools   # cone mode
  path: s/app
```
- ⚠️ **Shallow fetch**: en "algunas organizaciones" los pipelines creados tras Sprint 209 (sept.
  2022) tienen shallow fetch activo con **profundidad 1**. `fetchDepth` en YAML gana a la UI;
  `fetchDepth: 0` = todo. Con profundidad pequeña y una rama que avanza rápido, el commit puede no
  estar al hacer checkout. [AZREPOS, CHECKOUT]
- `fetchTags`: default `false` en pipelines creados tras Sprint 209 (`true` en los anteriores). El
  YAML gana a la UI ("Sync tags"). [AZREPOS, CHECKOUT]
- Comando por defecto documentado:
  `git -c fetch --force --tags --prune --prune-tags --progress --no-recurse-submodules origin --depth=1`.
  [AZREPOS]
- `clean` sin valor → lo decide el ajuste **Clean** de la UI (default `true`). No tiene efecto en
  hosted. [CHECKOUT, AZREPOS]
- ⚠️ `persistCredentials` default **false**: el token se elimina del `.git/config` tras el fetch;
  sin él, `git push` / `git fetch` posteriores del script no tienen credenciales. [CHECKOUT]
- `submodules`: solo se resuelven sin credenciales extra los públicos o los del mismo proyecto/org
  añadidos con **URL relativa**; con URL absoluta `https://…@dev.azure.com/…` no. [AZREPOS]
- `sparseCheckoutDirectories` (cone, prioridad) / `sparseCheckoutPatterns` (non-cone): agente
  ≥ 3.253.0/4.253.0 y Git ≥ 2.25. [CHECKOUT]
- `System.PreferGitFromPath=true` para usar el Git del sistema en Windows (en Linux/macOS siempre).
  [AZREPOS]
- ⚠️ El `ref` inline o del resource se resuelve en compilación: usa `${{ parameters.rama }}`, no
  `$(rama)`. `${{ variables.x }}` solo vale para variables literales del YAML. [MULTIREPO]

### 8.4 Permisos
- "Limit job authorization scope to current project": con él activo, para otro proyecto hay que dar
  permisos al build service en ese proyecto. [AZREPOS]
- ⚠️ "Protect access to repositories in YAML pipelines" (activo por defecto en orgs/proyectos
  creados desde mayo 2020): un script no puede clonar un repo de Azure Repos salvo que el job lo
  referencie con `checkout` o con `uses: repositories: [alias]`. [AZREPOS]
- La primera vez que un pipeline usa otro repo puede pedir "Authorize resources" en el run. [MULTIREPO]
- Error `TF401019 … does not exist or you do not have permissions` + exit 128 = permisos del build
  service o protect access. [AZREPOS]

---

## 9. Deployment jobs y environments

### 9.1 Básico
```yaml
- deployment: DeployWeb
  pool: { vmImage: ubuntu-24.04 }
  environment: smarthotel-dev.bookings   # environment.resource
  strategy:
    runOnce:
      deploy:
        steps:
        - checkout: self                 # ⚠️ no hay checkout automático
        - script: echo deploy
```
- Ventajas: historial de despliegues por environment/recurso y estrategias. [DEPLOY]
- ⚠️ **No clona el repo** automáticamente: añade `checkout: self` si lo necesitas. [DEPLOY]
- ⚠️ **Descarga automática de artifacts** (del run actual y de sus pipeline resources) **solo en el
  hook `deploy`**; `- download: none` para evitarlo o `- download: <alias>` para elegir. En jobs
  normales no se descargan solos. [DEPLOY, RES]
- ⚠️ **[OBSERVADO]** El environment se crea ya **al crear la definición** cuyo YAML lo nombra
  (antes del primer run), y nace **sin checks y sin ningún pipeline autorizado**. El primer run
  se queda esperando en `Checkpoint.Authorization` hasta que alguien autoriza el pipeline, y
  entonces continúa solo y despliega: no hay aprobación, ni Branch control, ni bloqueo. Un
  environment de producción se crea antes y a mano, con sus checks; si lo estrena un YAML, el
  único control es ese permiso, que se concede con un clic.
- ⚠️ **[OBSERVADO]** Sin `checkout: self`, la carpeta de fuentes de un job `deployment` está
  vacía: `./deploy.sh` dio «No such file or directory» (código 127). Con `checkout: self`, el
  repositorio está y el script se ejecuta.
- `environment: nombre` crea el environment si no existe; `nombre.recurso` registra el historial
  sobre ese recurso y los steps heredan su conexión (p. ej. namespace de Kubernetes). Forma larga:
  `environment: { name, resourceName, resourceType }`. [DEPLOY]
- Con recursos VM no hace falta `pool`; los steps corren en la VM. [DEPLOY]
- `workspace: clean` también aplica. [DEPLOY]

### 9.2 Estrategias y hooks
- Hooks: `preDeploy`, `deploy`, `routeTraffic`, `postRouteTraffic`, `on: failure` / `on: success`.
  Cada hook es un agent job o un server job según su `pool` (heredan el del deployment). [DEPLOY]
- **runOnce**: cada hook una vez, luego success o failure. [DEPLOY]
- **rolling**: solo recursos VM; `maxParallel` (número o `%`); los hooks se repiten por lote. Reintentar
  un stage redespliega en todas las VM. [DEPLOY]
- **canary**: `increments: [10, 20]`; `preDeploy` una vez, el resto por incremento. Variables
  `strategy.name`, `strategy.action`, `strategy.increment`. [DEPLOY]

### 9.3 Approvals & checks
- ⚠️ **No se definen en el YAML**: los configura el dueño del recurso en la UI. Recursos con checks:
  environments, service connections, repositorios, variable groups, secure files y agent pools.
  [CHECKS]
- Se evalúan **antes de empezar el stage** que usa el recurso (todos los de todos los recursos del
  stage), una vez satisfechas las condiciones del stage. [CHECKS]
- Orden: 1) estáticos (Branch control, Required template, Evaluate artifact) → 2) pre-check
  approvals → 3) dinámicos (Approval, Invoke Azure Function, Invoke REST API, Business hours,
  Query Azure Monitor alerts) → 4) post-check approvals → 5) Exclusive lock. [CHECKS]
- **Approval**: usuarios o grupos (basta **uno** del grupo); opción de impedir aprobar tu propio
  run; ⚠️ si vence el timeout el stage queda **skipped**. La lista de aprobadores se fija cuando
  empiezan los checks. Se puede aplazar ("Defer approval"). [CHECKS]
- **Branch control**: ramas permitidas en formato completo `refs/heads/<rama>`; puede exigir rama
  protegida; si falla, el stage falla. [CHECKS] **[OBSERVADO]**: el stage queda **failed** con
  «Branch protection check failed», y el mensaje es el mismo si el motivo es que la rama
  (aunque sea la permitida) no tiene ninguna política. Sobre un variable group declarado en la
  raíz, falla ya el **primer** stage y los demás se omiten; declarado en un stage, solo falla
  ese (`security.md` §2 y §3).
- **[OBSERVADO]** Recurso sin autorizar para el pipeline: el run (o el stage que usa el
  recurso) queda esperando en `Checkpoint.Authorization`. Con un variable group y con un
  environment, al autorizar el pipeline por la API de permisos lo que esperaba continuó solo;
  con un pool solo consta que no arranca hasta que se autoriza.
- **Business hours**: espera a la ventana; si el stage no ha empezado al cerrarse, se reevalúa al
  día siguiente. [CHECKS]
- **Invoke Azure Function / REST API**: reevaluación periódica ("Time between evaluations"); si no
  pasa antes del timeout, el stage (y los dependientes) se salta. Variables de usuario accesibles
  desde Sprint 215. [CHECKS]
- ⚠️ A los checks solo llegan variables predefinidas (más un variable group enlazado); para pasar un
  output de un stage anterior hay que escribirlo en un variable group. [CHECKS FAQ]
- **Required template**: ver §5.6.
- **Bypass**: solo administradores del recurso (approval, business hours, function, REST). [CHECKS]
- Todas las decisiones son finales salvo function/REST (si se reevalúan) y exclusive lock. [CHECKS]

### 9.4 Exclusive lock y `lockBehavior`
- El check "Exclusive lock" deja pasar un solo stage a la vez que use el recurso. [CHECKS]
- `lockBehavior` a nivel de pipeline o de stage: `runLatest` (**default**; solo el run más reciente
  obtiene el lock y los anteriores se **cancelan**; a nivel de stage solo cancela los `runLatest` de la
  misma rama) o `sequential` (todos, en orden). Poner
  `lockBehavior` en un stage crea un lock para ese stage. [CHECKS, PIPESCHEMA]

Hay **dos bloqueos distintos**, y lo que hace cada uno está **[OBSERVADO]** (stage con un job
de servidor que espera uno o dos minutos; runs lanzados con segundos de diferencia):

| Situación | Resultado |
|---|---|
| Sin `lockBehavior` ni check | Dos runs dentro del stage a la vez |
| `lockBehavior: sequential` en el stage, sin environment ni check | De uno en uno y **por orden de llegada**; ninguno se cancela |
| `lockBehavior: runLatest` en el stage, tres runs | El que ya estaba dentro **termina** (no se cancela); el que esperaba en medio queda **cancelado**; el último entra al salir el primero |
| `runLatest`, y el último run es de **otra rama** | El intermedio **no** se cancela: entra al salir el primero, y el de la otra rama después. Solo cancela dentro de la misma rama |
| `runLatest`, y el run antiguo llega al stage cuando el reciente ya salió | **El antiguo despliega igualmente**. El bloqueo evita la simultaneidad, no que una versión vieja pise a una nueva |
| Dos **pipelines distintos**, ambos con `lockBehavior: sequential` y un job `deployment` sobre el mismo environment, **sin** check | Entran **a la vez**: el bloqueo de stage es de cada pipeline |
| Lo mismo, con el check Exclusive lock en el environment | El segundo **espera** a que salga el primero |
| Check Exclusive lock en el environment, **sin** `lockBehavior` en el YAML, tres runs | El intermedio queda cancelado: el check se comporta como `runLatest` |
| Check Exclusive lock en un **variable group** (no en un environment), dos pipelines distintos con `lockBehavior: sequential` | El segundo **espera**: entra tres segundos después de salir el primero |
| `lockBehavior: sequential` de stage, y el run antiguo llega cuando el reciente ya salió | **El antiguo despliega igualmente** |
| Check Exclusive lock en el environment con `sequential`, y el run antiguo llega tarde | **El antiguo despliega igualmente** |
| Check Exclusive lock en el environment con `runLatest`, y el run antiguo llega tarde | **El antiguo despliega igualmente** |

El check Exclusive lock se puede poner en cualquier recurso protegido, no solo en un environment
(«on the environment (or another protected resource)», `yaml-schema/stages-stage`): está
probado en un environment y en un variable group.

Reglas que salen de ahí:
- `lockBehavior` en el stage que despliega, siempre [LOCK001 del comprobador]. `sequential` si
  cada run debe desplegarse; `runLatest` solo si desplegar el último incluye lo de los anteriores
  (cancela los runs que esperan y han sido superados por otro posterior de la misma rama; el
  último que espera entra).
- Si más de un pipeline despliega en el mismo destino: job `deployment` con `environment:` y el
  check Exclusive lock en ese environment. El `lockBehavior` del YAML no cruza de pipeline.
- Escribe `lockBehavior` aunque haya check: sin él, el check cancela los runs que esperan.
- Ningún bloqueo protege del run antiguo que llega tarde: observado con `runLatest` y con
  `sequential` de stage, y con el check Exclusive lock (un bloqueo solo ordena a los que
  coinciden).
- La restricción de rama de `runLatest` es del bloqueo de stage («it only cancels `runLatest`
  builds for the same branch», `yaml-schema/stages-stage`). Con el check Exclusive lock no se
  probó qué ocurre entre ramas. Si importa, el
  propio despliegue compara la versión que va a instalar con la instalada.

### 9.5 Output variables de deployment jobs
- runOnce: `$[dependencies.<job>.outputs['<job>.<step>.<var>']]`.
- runOnce con recurso: `$[dependencies.<job>.outputs['Deploy_<recurso>.<step>.<var>']]`.
- canary: `…outputs['<hook>_<increment>.<step>.<var>']` (p. ej. `deploy_10.setvarStep.v`).
- rolling: `…outputs['<hook>_<recurso>.<step>.<var>']`.
- Hacia el stage siguiente: `$[stageDependencies.<stage>.<job>.outputs['Deploy_<recurso>.<step>.<var>']]`
  o, sin recurso, `…outputs['<job>.<step>.<var>']`; en la condición del stage,
  `dependencies.<stage>.outputs['<job>.<job>.<step>.<var>']`. [DEPLOY, EXPR]

### 9.6 `ManualValidation@1`
```yaml
- job: Aprobar
  pool: server
  timeoutInMinutes: 4320          # ⚠️ el job (default 60) debe superar al task
  steps:
  - task: ManualValidation@1
    timeoutInMinutes: 1440
    inputs:
      notifyUsers: ''             # obligatorio, puede ser vacío
      approvers: 'equipo@x.com'   # sin él, cualquiera con "Queue builds"
      instructions: 'Revisar y continuar'
      onTimeout: reject           # reject (default) | resume
```
- ⚠️ **Solo en un agentless job** (`pool: server`) y solo YAML. [MANVAL]
- `allowApproversToApproveTheirOwnRuns` default **true** en Services. [MANVAL]
- Timeout: el del task o 30 días, lo que ocurra antes; ⚠️ si el job sigue con el default de 60 min,
  corta antes. [MANVAL]
- ⚠️ No admite `retryCountOnTaskFailure`. [release notes Sprint 240]
- Diferencia con un approval check: ManualValidation pausa **dentro** de un stage y lo define el
  autor del YAML; el approval lo define el dueño del recurso y bloquea **antes** del stage. [MANVAL,
  CHECKS]

---

## 10. Lo que la documentación no confirma
- Límite de **tiempo de expansión** de templates (solo hay límites de ficheros, anidamiento y
  memoria).
- Valor exacto de `Build.Reason` en runs lanzados por **webhook** (lo más probable `ResourceTrigger`).
- Si las variables de un **variable group** están disponibles en `${{ }}` (la doc lo implica en
  negativo, sin decirlo explícitamente).
- Contradicción menor: TPLEXPR dice que las expresiones no se expanden en `resources.repositories`,
  pero MULTIREPO documenta `ref: ${{ parameters.branch }}` en un repository resource.
