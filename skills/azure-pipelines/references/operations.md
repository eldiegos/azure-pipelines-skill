# Fiabilidad y operacion

Verificado contra Microsoft Learn el 19/11/2026 y revisado de nuevo el 26/11/2026. ⚠️ = gotcha; NO CONFIRMADO = Learn no lo dice.
`L:` abrevia `https://learn.microsoft.com/azure/devops/pipelines`.
**[OBSERVADO]** = comprobado en ejecuciones reales el 27/11/2026 (detalle en `docs/resultados-empiricos-2026-11-27.md` del repositorio de la skill). Es de ese día, esa organización y esa versión del agente: confirma o desmiente, no sustituye a la documentación.

Contenido (la numeracion empieza en 2: la seccion 1, seguridad, es `security.md`): 2 Logging commands · 3 Artifacts (y red en agentes propios) · 4 Cache@2 ·
5 Tests y cobertura · 6 Fiabilidad (timeouts, reintentos, continueOnError, condiciones,
concurrencia, schedules) · 7 Validacion y depuracion · 8 Organizacion y mantenimiento (triggers, versiones y retirada de tareas,
runners de Node) · 9 Notificaciones y aprobaciones · 10 Checklist rapido.

> Pipeline Artifacts es lo que Microsoft recomienda ("the recommended way to work with artifacts"),
> pero un agente propio sin salida a `*.blob.core.windows.net` se cuelga al descargarlos: entre stages
> de esos agentes, `PublishBuildArtifacts@1` / `DownloadBuildArtifacts@1`. Por lo mismo, `Cache@2` aporta
> poco en agentes persistentes (su cache local ya persiste). Que agentes estan en ese caso lo dice el
> perfil de la organizacion, si lo hay.

## 2. Logging commands (`##vso[...]`) y formatting commands
Fuente: https://learn.microsoft.com/azure/devops/pipelines/scripts/logging-commands y `/process/set-variables-scripts`

### 2.1 Reglas de procesado
- El agente escanea **stdout** en tiempo real; cada comando en **una sola línea**; codificación **UTF-8**.
- ⚠️ No se procesan desde: ficheros subidos (`uploadlog`/`uploadfile`), ficheros de test results, herramientas que escriben a fichero, salida de contenedores/sidecars no capturada. Re-emitir por stdout (`tool 2>&1 | while read …; do echo "$line"; done`).
- ⚠️ stdout con buffer (Python: `python -u` o `PYTHONUNBUFFERED=1`).
- ⚠️ `set -x` corrompe los logging commands (añade comilla simple); desactivarlo antes del echo.
- Rutas de ficheros: absolutas.
- Formato: `##vso[area.action prop1=valor;prop2=valor]mensaje`.
- Escapado de valores (agente): `;`→`%3B`, `\n`→`%0A`, `\r`→`%0D`, `]`→`%5D`; `%`→`%AZP25` (controlado por la variable `DECODE_PERCENTS`).
  ```bash
  escape_data() { local d=$1; d="${d//'%'/'%AZP25'}"; d="${d//$'\n'/'%0A'}"; d="${d//$'\r'/'%0D'}"; echo "$d"; }
  echo "##vso[task.setvariable variable=v;isOutput=true]$(escape_data "$valor")"
  ```

### 2.2 task.setvariable
- Propiedades: `variable` (req.), `isSecret`, `isOutput`, `isReadOnly` (todas false por defecto). `isReadOnly=true` la hace inmutable para los steps siguientes ("enhances security"): úsalo en lo que decide un despliegue. `isSecret`: Learn pide no fijar secretos con logging commands (`security.md` §6).
- ⚠️ La variable **no está disponible en la misma tarea** que la fija; sí en las siguientes (como `$(var)` y como variable de entorno en mayúsculas, salvo secretas).
- Niveles:
  - Mismo job sin `isOutput`: `$(myVar)`.
  - Mismo job con `isOutput`: `$(stepName.myVar)` (el step necesita `name:`).
  - Otro job: `$[ dependencies.A.outputs['stepName.myVar'] ]` + `dependsOn: A`.
  - Otro stage: `$[ stageDependencies.StageA.JobA1.outputs['stepName.myVar'] ]` + `dependsOn: StageA`.
  - Deployment jobs usan otra sintaxis (incluye el nombre del lifecycle hook/strategy). L: `/process/deployment-jobs#support-for-output-variables`
- ⚠️ La salida solo llega a stages/jobs que dependen **directamente** (`dependsOn`) del productor.
- ⚠️ Con `matrix`, el nombre de la variable de salida cambia (incluye el nombre de la pierna); imprimirlo con `env`/`convertToJson(dependencies)` para depurar.
- ⚠️ Espacios extra alrededor de `isOutput=true` rompen el comando.
- ⚠️ La propia FAQ de Learn dice "Output variables set with isOutput aren't available in the same job", contradiciendo la sección que muestra `$(setOutput.myOutputJobVar)` en el mismo job. Lo correcto según los ejemplos: sí están disponibles en el mismo job con el prefijo del step.
- ⚠️ Secretas (`issecret=true`): no se exponen como variables de entorno; mapearlas con `env:` o como input.
- Depurar dependencias:
  ```yaml
  variables:
    deps: $[convertToJson(dependencies)]
  ```

### 2.3 Resto de task commands
- `##vso[task.prependpath]/ruta` — antepone al `PATH` para las **tareas siguientes**.
- `##vso[task.logissue type=error|warning;sourcepath=…;linenumber=…;columnnumber=…;code=…]msg` — anotación en el timeline de la tarea.
  - ⚠️ La doc es ambigua sobre si `logissue type=error` por sí solo hace fallar la tarea ("exit 1 is optional… As an alternative, you can also use task.logissue type=error"). Para fallar de forma fiable: `exit 1` o `task.complete result=Failed`. (Comportamiento exacto: NO CONFIRMADO.)
- `##vso[task.complete result=Succeeded|SucceededWithIssues|Failed;]msg` — fija el resultado de la tarea. `SucceededWithIssues` → build "partially succeeded at best". `Failed` con "Continue on error" → partially succeeded.
- `##vso[task.setprogress value=NN;]operación`.
- `##vso[task.setsecret]valor` — registra secreto derivado. ⚠️ "Previous occurrences of the secret value won't be masked" (regístralo antes de imprimir nada), no se enmascaran subcadenas y "Never pass secrets on the command line".
- `##vso[task.addattachment type=T;name=N;]/ruta` — adjunto del timeline; ⚠️ no se descarga con los logs; solo lo leen extensiones por `type`/`name`.
- `##vso[task.uploadsummary]/ruta/summary.md` — Markdown en la pestaña **Extensions** de la run (UTF-8/ASCII; render distinto del wiki). Equivale a `addattachment type=Distributedtask.Core.Summary`.
- `##vso[task.uploadfile]/ruta` — fichero descargable junto a los logs de la tarea.
- `##vso[task.setendpoint id=…;field=authParameter|dataParameter|url;key=…]valor` — modifica una service connection para el resto del job.
- `##vso[task.logdetail …]` — registros de timeline (uso interno).

### 2.4 Build / artifact / release commands
- `##vso[build.updatebuildnumber]nuevo-numero`.
- `##vso[build.addbuildtag]tag` — ⚠️ no admite `:` en el tag.
- `##vso[build.uploadlog]/ruta` — a la carpeta `logs\tool` del contenedor del build.
- `##vso[artifact.upload containerfolder=carpeta;artifactname=nombre]/ruta` — sube a un build artifact (contenedor).
- `##vso[artifact.associate type=container|filepath|versioncontrol|gitref|tfvclabel;artifactname=…]ubicación` — enlaza un artifact existente.
- ⚠️ Publicar artifacts no está soportado en Classic release.
- `##vso[release.updatereleasename]nombre` (Classic release).

### 2.5 Formatting commands
```
##[group]Título      ... ##[endgroup]   (bloque plegable)
##[warning]msg  ##[error]msg  ##[section]msg  ##[debug]msg  ##[command]msg
```
- ⚠️ Son solo formato del log: `##[error]` NO crea issue en el timeline ni falla la tarea (para eso `task.logissue`/`task.complete`). (Inferencia a partir de que la doc los describe como "messages to the log formatter".)
- `##[debug]` solo se muestra con `System.Debug=true` (inferencia, NO CONFIRMADO explícitamente en la página).

---

## 3. Artifacts

### 3.1 Pipeline Artifacts (recomendado en Services)
- Atajos: `publish:` = `PublishPipelineArtifact@1`; `download:` llama a Download Pipeline Artifact o a Download Build Artifacts según el tipo del artifact referenciado (`yaml-schema/steps-download`). ⚠️ El nombre de un Pipeline Artifact no admite `\ / " : < > | * ?`. L: https://learn.microsoft.com/azure/devops/pipelines/artifacts/pipeline-artifacts
  ```yaml
  - publish: $(Build.ArtifactStagingDirectory)/app
    artifact: app
  # job/stage posterior (con dependsOn)
  - download: current
    artifact: app          # → $(Pipeline.Workspace)/app
  ```
- Descarga: `current` → `$(Pipeline.Workspace)/<artifact>`; de un `resources.pipelines` → `$(Pipeline.Workspace)/<alias>/<artifact>`. ⚠️ `download:` no admite destino propio; para ello `DownloadPipelineArtifact@2` con `path:`. ⚠️ `target:` en `download` es el contexto de ejecución (host/contenedor), no la carpeta.
- ⚠️ La lista de artifacts publicados solo está disponible en jobs **dependientes**: usar `download: current` en otro job con `dependsOn` del que publica.
- Con nombre de artifact: patrones relativos a la raíz del artifact, y falla si no existe. Sin nombre: descarga todos, una subcarpeta por artifact, patrones empiezan por el nombre del artifact, y no falla si no hay ficheros.
- `.artifactignore` (sintaxis tipo `.gitignore`) dentro de `targetPath`; sin él se ignora `.git` automáticamente (un `.artifactignore` vacío lo desactiva).
- ⚠️ Nombres de fichero con `\` o `*` fallan al descargar en Windows. El `+` no se admite en rutas URL.
- ⚠️ Deployment jobs no son apropiados para **publicar** artifacts (no tienen contexto de rama); publicar desde un job normal. L: https://learn.microsoft.com/azure/devops/pipelines/tasks/reference/publish-pipeline-artifact-v1#remarks
- ⚠️ Publicar dos veces el mismo nombre en reintentos: Azure Artifacts (paquetes) es inmutable; rerun de jobs que publican paquetes falla con "package already exists". (La doc lo dice de paquetes; para Pipeline Artifacts con el mismo nombre en un rerun: NO CONFIRMADO.)
- Pipeline Artifacts y Pipeline Caching están exentos de facturación de almacenamiento.
- ⚠️ Borrar una run borra todos sus artifacts.

### 3.2 Descarga automática en deployment jobs; `download: none`
- Solo los **deployment jobs** descargan artifacts automáticamente (se inyecta la descarga en el hook `deploy`) a `$(Pipeline.Workspace)`. Para evitarlo:
  ```yaml
  steps:
  - download: none
  ```
- En jobs normales hay que descargar explícitamente. L: `/artifacts/pipeline-artifacts#artifacts-in-release-and-deployment-jobs`

### 3.3 Build Artifacts (legado)
- `PublishBuildArtifacts@1` (`PathtoPublish`, `ArtifactName` def. `drop`, `publishLocation: Container|FilePath`, `MaxArtifactSize`, `StoreAsTar` para preservar permisos UNIX, `Parallel` en FilePath) / `DownloadBuildArtifacts@1`. L: https://learn.microsoft.com/azure/devops/pipelines/tasks/reference/publish-build-artifacts-v1
- En Services se recomienda Pipeline Artifacts "for faster performance". ⚠️ Publicar a file share (`FilePath`) desde Linux/macOS no está soportado. ⚠️ `ArtifactName` no admite `+ % { }`; evitar nombres reservados de IIS (`Bin`, `App_Data`).
- Migración: los patrones de `DownloadBuildArtifacts` empiezan por el nombre del artifact; en `DownloadPipelineArtifact` no, si ya se indicó el nombre.
- Build artifacts publicados como Container se pueden descargar con `DownloadPipelineArtifact@2` (recomendado) o `DownloadBuildArtifacts@1`.

### 3.4 Red / dominios (clave para agentes on-premise)
- Pipeline Artifacts se almacenan en el servicio de Azure Artifacts (dedup + blob). Dominios documentados:
  - Lista de Azure Artifacts: `https://*.blob.core.windows.net`, `https://*.visualstudio.com`, `https://*.dedup.microsoft.com` + IPs de `Storage.{region}` del fichero de Service Tags (región = geografía de la org). L: https://learn.microsoft.com/azure/devops/organizations/security/allow-list-ip-url#azure-artifacts
  - Lista del agente self-hosted (FAQ Windows/Linux/macOS): `https://dev.azure.com`, `https://*.dev.azure.com`, `https://*.vsblob.visualstudio.com`, `https://*.vssps.visualstudio.com`, `https://*.vstmr.visualstudio.com`, `https://*.blob.core.windows.net`, `https://*.vsassets.io`, `https://login.microsoftonline.com`, `https://management.core.windows.net`, `https://download.agent.dev.azure.com` (paquete del agente; sustituye al CDN retirado `vstsagentpackage.azureedge.net`). L: https://learn.microsoft.com/azure/devops/pipelines/agents/linux-agent#faq
- ⚠️ Síntoma típico en on-prem: `PublishPipelineArtifact`/`download: current` se cuelga o falla mientras `PublishBuildArtifacts` (Container) funciona → revisar salida a `*.blob.core.windows.net`, `*.vsblob.visualstudio.com` y `*.dedup.microsoft.com` (y proxy). Esta correlación es diagnóstico propio; la doc solo lista los dominios.
- Proxy: `config --proxyurl …`; checkout y la descarga de artifacts integrada en el agente usan el `.proxy`; ⚠️ herramientas como `curl`/`dotnet` necesitan además `http_proxy`/`https_proxy`. L: https://learn.microsoft.com/azure/devops/pipelines/agents/proxy
- Detalle de diagnóstico de publicación: `System.Debug: true`. L: `publish-pipeline-artifact-v1#remarks`
- `PublishPipelineArtifact` no está soportado en Azure DevOps Server (error "Pipeline Artifact Task is not supported in on-premises") — irrelevante en Services pero útil si se comparten templates.

### 3.5 Retención
- Solo a nivel de **proyecto** (Project settings > Pipelines > Settings): días de artifacts/símbolos/adjuntos, días de runs, días de runs de PR, nº de runs recientes por pipeline. ⚠️ Ya no hay retención por pipeline. L: https://learn.microsoft.com/azure/devops/pipelines/policies/retention
- "Recent runs to keep" en Azure Repos: N últimas de la rama por defecto + N por cada rama protegida (con políticas) + N del pipeline global. ⚠️ Solo cuenta runs succeeded/partially succeeded.
- Una run se borra si supera los días, no está entre las recientes, no tiene retención indefinida y no la retiene una release. Proceso diario, horario no configurable.
- Borrar run elimina logs, artifacts (pipeline y build), símbolos, binarios, test results, metadatos y tags/labels creados por el task de Sources. ⚠️ No gobierna paquetes (Universal, NuGet, npm…).
- **Retention leases**: API `Build/Leases` (usable desde el pipeline con `runId`/`definitionId`) o "Retain" manual. ⚠️ En YAML multistage no se puede configurar retención por environment.
- Para conservar más allá: `CopyFiles@2` a almacenamiento propio (no `PublishBuildArtifacts`, que sigue sujeto a retención).
- Agentes con capability `Build.Cleanup=1` reciben los jobs de limpieza de artifacts de file share.

### 3.6 Universal Packages
- Para binarios versionados y duraderos fuera de la retención de runs: Azure Artifacts (tarea `UniversalPackages@0`). Versiones inmutables (no se puede reutilizar una versión aunque se borre). L: https://learn.microsoft.com/azure/devops/artifacts/troubleshooting
- Detalle de la tarea: no investigado en profundidad (NO CONFIRMADO más allá de lo anterior).

---

## 4. Caching (`Cache@2`)
Fuente: https://learn.microsoft.com/azure/devops/pipelines/release/caching y `tasks/reference/cache-v2`

- Inputs: `key` (req.), `path` (req., sin wildcards), `restoreKeys` (prefijos de respaldo, uno por línea, de arriba abajo; devuelve la entrada más reciente que encaja), `cacheHitVar` (`true` = hit exacto, `inexact` = hit por restoreKey, `false` = miss).
- Key: segmentos separados por `|`: cadenas, rutas de fichero (se hashea el contenido; debe existir) o patrones glob (deben casar ≥1 fichero). ⚠️ Un segmento con `.` puede tomarse por ruta → entrecomillar: `"my.key" | "$(Agent.OS)" | lockfile`.
- Guardado: paso automático **"Post-job: Cache"** al final del job, ⚠️ solo si todos los pasos del job terminaron bien.
- ⚠️ Caches **inmutables**: con una key fija, nunca se actualiza en esa rama → usar hash del lockfile o `restoreKeys`. No se pueden borrar: cambiar la key (`version2 | …`).
- Expiran tras **7 días sin actividad**. Sin límite de tamaño documentado. Gratis.
- Ámbito (scope) = proyecto + pipeline + rama; no incluir esos identificadores en la key.
  - CI/manual/schedule: lee rama origen + `main` + `master`; escribe solo en la rama origen.
  - PR: lee origen, destino, `main`, `master` y la rama intermedia `refs/pull/N/merge`; escribe solo en la intermedia.
  - ⚠️ Un pipeline no ve caches de otro pipeline.
- Self-hosted: necesita en `PATH` GNU tar (Windows y Linux; 7-Zip recomendado en Windows), BSD tar en macOS.
- Maven (oficial):
  ```yaml
  variables:
    MAVEN_CACHE_FOLDER: $(Pipeline.Workspace)/.m2/repository
    MAVEN_OPTS: '-Dmaven.repo.local=$(MAVEN_CACHE_FOLDER)'
  steps:
  - task: Cache@2
    inputs:
      key: 'maven | "$(Agent.OS)" | **/pom.xml'
      restoreKeys: |
        maven | "$(Agent.OS)"
        maven
      path: $(MAVEN_CACHE_FOLDER)
  - script: mvn install -B -e
  ```
  ⚠️ Con la tarea `Maven@4`, pasar `mavenOptions: '-Xmx3072m $(MAVEN_OPTS)'` porque si no se sobreescribe `MAVEN_OPTS`.
- npm: cachear el cache compartido, no `node_modules` (⚠️ `npm ci` borra `node_modules`):
  ```yaml
  variables:
    npm_config_cache: $(Pipeline.Workspace)/.npm
  steps:
  - task: Cache@2
    inputs:
      key: 'npm | "$(Agent.OS)" | package-lock.json'
      restoreKeys: |
        npm | "$(Agent.OS)"
      path: $(npm_config_cache)
  ```
- pnpm: Learn NO tiene ejemplo oficial (NO CONFIRMADO). Patrón análogo (propio): fijar el store con `pnpm config set store-dir $(Pipeline.Workspace)/.pnpm-store` y key `'pnpm | "$(Agent.OS)" | pnpm-lock.yaml'`, `path: $(Pipeline.Workspace)/.pnpm-store`.
- Cuándo NO usarla (doc + criterio):
  - Solo compensa si restaurar+guardar tarda menos que regenerar; puede empeorar tiempos (doc).
  - Para pasar ficheros entre jobs de la misma run → artifacts, no cache (doc).
  - En self-hosted persistentes, el `~/.m2` / cache npm local del agente ya persiste entre runs; añadir `Cache@2` suma subida/bajada a Azure sin ganancia y depende de la red a `*.blob.core.windows.net` (criterio propio; la doc no lo afirma explícitamente).
  - ⚠️ No cachear secretos ni artefactos que deban ser reproducibles/auditable.
- ⚠️ `CacheBeta@0` se retira el 24/11/2026 (eliminación 15/03/2027) → `Cache@2`. L: https://learn.microsoft.com/azure/devops/pipelines/tasks/task-retirement

---

## 5. Tests y cobertura

### 5.1 PublishTestResults@2
Fuente: https://learn.microsoft.com/azure/devops/pipelines/tasks/reference/publish-test-results-v2
- `testResultsFormat` (alias `testRunner`): `JUnit` (def.) | `NUnit` | `VSTest` (= TRX, también para Microsoft.Testing.Platform) | `XUnit` | `CTest`.
- `testResultsFiles` def. `**/TEST-*.xml` (minimatch, varias líneas); `searchFolder` def. `$(System.DefaultWorkingDirectory)`.
- `mergeTestResults` (def. false): false → un test run por fichero. ⚠️ Con >100 ficheros se fusionan siempre en uno. Fusionar solo ficheros del mismo framework.
- `failTaskOnFailedTests` (def. false: solo publica). `failTaskOnFailureToPublishResults`, `failTaskOnMissingResultsFile` (def. false) — en Services.
- `testRunTitle`, `buildPlatform`, `buildConfiguration`, `publishRunAttachments` (def. true).
- Ejecutar aunque fallen los tests:
  ```yaml
  - task: PublishTestResults@2
    condition: succeededOrFailed()
    inputs:
      testResultsFormat: JUnit
      testResultsFiles: '**/surefire-reports/TEST-*.xml'
      testRunTitle: 'Unit $(Agent.OS)'
      failTaskOnFailedTests: true
  ```
  (Patrón `succeededOrFailed()` documentado en https://learn.microsoft.com/azure/devops/pipelines/process/tasks#conditions)
- ⚠️ Windows self-hosted: requiere .NET Framework ≥ 4.6.2.
- Nombre de test ≤ 512 caracteres; prioridad > 255 da "Invalid Priority specified".
- ⚠️ `VSTest` y `DotNetCoreCLI` publican resultados solos; `Maven`, `Ant`, `Gulp`, `Grunt` y `Xcode` lo ofrecen como opción de la tarea: no duplicar con otra `PublishTestResults`.
- JUnit: adjuntos por test vía `[[ATTACHMENT|ruta]]` en `system-out`.

### 5.2 PublishCodeCoverageResults@2
Fuente: https://learn.microsoft.com/azure/devops/pipelines/tasks/reference/publish-code-coverage-results-v2
- Inputs: `summaryFileLocation` (req., minimatch; varios ficheros se fusionan), `pathToSources` (necesario cuando el XML no tiene rutas absolutas → JaCoCo: p.ej. `$(System.DefaultWorkingDirectory)/MyApp/src/main/java/`), `failIfCoverageEmpty`.
- ⚠️ v2 NO tiene `codeCoverageTool` (v1 sí: Cobertura|JaCoCo); detecta formato (Learn lista `.coverage`, `.covx`, `.covb`, `.cjson`, `.xml`, `.lcov` y `pycov`). Genera cjson + informe HTML como artifact. Soporta diff coverage multi-lenguaje.
- ⚠️ "Prerequisite": usar `UseDotNet@2` antes de la v2 (requiere .NET en el agente). Relevante en agentes Linux self-hosted sin .NET.
- v1 (`PublishCodeCoverageResults@1`) "will be deprecated". Solo en build pipelines, no release.
  ```yaml
  - task: PublishCodeCoverageResults@2
    condition: succeededOrFailed()
    inputs:
      summaryFileLocation: '$(System.DefaultWorkingDirectory)/**/site/jacoco/jacoco.xml'
      pathToSources: '$(System.DefaultWorkingDirectory)/modulo/src/main/java/'
  ```

### 5.3 Flaky tests
- Project settings > Pipelines > **Test management**: detección **System** (reruns de VSTest dentro de la tarea o "rerun failed jobs" en la run) o **Custom** (API `Result Meta Data - Update`). L: https://learn.microsoft.com/azure/devops/pipelines/test/flaky-test-management
- Opción de excluir flaky del resumen → no fallan el pipeline y salen como "Tests not reported". ⚠️ Solo actualiza el resumen para `VSTest` y `PublishTestResults`.
- Un test marcado flaky lo es para todos los pipelines de esa rama hasta desmarcarlo. ⚠️ Cambiar entre System/Custom borra el historial.

---

## 6. Fiabilidad

### 6.1 Timeouts
- Job `timeoutInMinutes`: def. **60**; `0` = máximo (self-hosted: infinito; hosted público: 360, caso en extinción porque ya no se pueden crear proyectos públicos; hosted privado: 60 salvo capacidad extra). Un job agentless (`pool: server`) dura como máximo 30 días. Cuenta desde que el job empieza (no la cola). L: https://learn.microsoft.com/azure/devops/pipelines/process/phases#timeouts
  - **[OBSERVADO]** Sin `timeoutInMinutes`: un job de agente (Microsoft, nivel gratuito) que dormía 70 min se canceló a los 60 con «The job running on agent … ran longer than the maximum time of 60 minutes»; un job agentless con `Delay@1` de 70 min terminó como **failed** a los 60 min exactos. El segundo es el que prueba el valor por defecto (en el nivel gratuito, 60 min es también el tope del job de agente).
- `cancelTimeoutInMinutes`: def. **5** (1–35790): tiempo que se concede a pasos "always" tras una cancelación.
- Task `timeoutInMinutes`: ⚠️ el timeout del job manda; si vence antes, mata la tarea aunque esta tenga más tiempo. L: `yaml-schema/steps-task`
- ⚠️ Pasos de limpieza con `always()` necesitan margen en `cancelTimeoutInMinutes`.
- Cuándo falla un step de script, **[OBSERVADO]**: con `exit 3` falla («Bash exited with code '3'»); escribir en stderr no lo hace fallar, salvo con `failOnStderr: true` («Bash wrote one or more lines to the standard error stream»).
  ```yaml
  jobs:
  - job: Build
    timeoutInMinutes: 90
    cancelTimeoutInMinutes: 10
  ```

### 6.2 retryCountOnTaskFailure
- Máx. 10 reintentos; backoff exponencial (1 s, 4 s, … 100 s el décimo). Agente ≥ 2.194.0. Retries de tareas server (agentless) soportados en Services. L: https://learn.microsoft.com/azure/devops/pipelines/process/tasks#retry-count-on-task-failure
- ⚠️ No aporta idempotencia: efectos parciales del primer intento pueden hacer fallar los siguientes. La tarea no sabe en qué intento está. Cada fallo deja un warning.

### 6.3 continueOnError y resultado
- Tarea con `continueOnError: true` que falla → los pasos/jobs posteriores la tratan como éxito; la run queda **partially succeeded** (SucceededWithIssues) "at best". L: `/process/tasks#continue-on-error`, `/scripts/logging-commands#complete-finish-timeline`
- ⚠️ Un job/stage con `continueOnError` que falla también deja la run en partially succeeded; los dependientes con `succeeded()` corren (a nivel job documentado como "if future jobs should run even if this deployment job fails"). L: https://learn.microsoft.com/azure/devops/server/release-notes/azuredevops2020#pipelines
- ⚠️ Retención: solo succeeded y partially succeeded cuentan para "recent runs to keep".

### 6.4 Condiciones para notificación/limpieza
- `succeeded()` (def.), `succeededOrFailed()` (aunque falle, salvo cancelación), `always()` (aunque se cancele), `failed()`, `canceled()`. L: https://learn.microsoft.com/azure/devops/pipelines/process/conditions
- ⚠️ Al poner `condition:` se sustituye la condición por defecto: una condición custom sin `succeeded()` corre aunque fallen o se cancelen las dependencias. Usar `and(succeeded(), …)`. [COND001 del comprobador]
  - **[OBSERVADO]** Con el stage anterior fallido, un stage con `condition: eq(variables['Build.SourceBranch'], 'refs/heads/main')` se ejecutó y desplegó. Al cancelar el run, ese mismo tipo de stage siguió adelante con el aviso «Stage '…' will continue running after cancellation was requested because its condition re-evaluated to true». Con `and(succeeded(), …)` quedó skipped en los dos casos.
- ⚠️ Un stage cuya condición es siempre true (p.ej. solo `eq(variables['Build.SourceBranchName'],'main')`) puede no poder cancelarse; desde Sprint 281 existe **force-cancel** (permisos *Manage stage run order*, *Stop builds*, *Abandon builds*; la run queda abandonada y no se puede re-ejecutar). L: https://learn.microsoft.com/azure/devops/release-notes/2026/sprint-281-update
- Recomendación:
  - Publicar tests/cobertura/logs: `succeededOrFailed()`.
  - Notificar fallo: `failed()`; notificar siempre salvo cancelación: `not(canceled())`.
  - Limpieza obligatoria (liberar locks, borrar temporales): `always()` + `cancelTimeoutInMinutes` suficiente.
- ⚠️ Las condiciones se evalúan al empezar el stage/job/step: lo calculado dentro del mismo stage/job no está disponible para su propia condición.
- ⚠️ Las condiciones solo aplican a dependencias del mismo pool; stages/jobs en pools distintos corren concurrentes (nota de la doc).

### 6.5 Idempotencia, exclusive lock y concurrencia
- **Exclusive lock** (check en el recurso, p.ej. environment) + `lockBehavior` (pipeline o stage): `runLatest` (def.; cancela runs antiguas) | `sequential` (todas en cola). Lock a nivel stage: `lockBehavior` en el stage crea el lock automáticamente; ahí `runLatest` solo cancela runs de la misma rama. L: `/process/approvals#exclusive-lock`, `yaml-schema/stages-stage`
  - **[OBSERVADO]** (tabla completa en `yaml-syntax.md` §9.4): sin `lockBehavior`, dos runs entran a la vez; `sequential` = uno a uno por orden de llegada; `runLatest` deja terminar al que está dentro, cancela al que esperaba en medio y solo dentro de la misma rama; el bloqueo de stage es **de cada pipeline** (dos pipelines sobre el mismo environment entran a la vez salvo que el environment tenga el check Exclusive lock); el check sin `lockBehavior` se comporta como `runLatest`.
  - ⚠️ **[OBSERVADO]** con `runLatest` y `sequential` de stage y con el check Exclusive lock: un run antiguo que llegó tarde desplegó después del reciente. Un bloqueo evita la simultaneidad, no el retroceso de versión. Si importa, el despliegue comprueba la versión instalada (idempotencia, abajo).
  - **[OBSERVADO]** El check Exclusive lock sobre un variable group serializó dos pipelines distintos (el segundo entró tres segundos después de salir el primero): el recurso común no tiene que ser un environment.
  ```yaml
  stages:
  - stage: DeployProd
    lockBehavior: sequential
  ```
- YAML no tiene "queuing policies": runs sucesivas corren en paralelo sin esperarse. L: https://learn.microsoft.com/azure/devops/pipelines/process/stages#specify-queuing-policies
- Schedules (`schedules.cron`): UTC, ⚠️ sin ajuste de horario de verano (**[OBSERVADO]** en agente de Microsoft y en agente propio con la máquina en otra zona horaria: la hora es la misma, ver `yaml-syntax.md` §7.3). `always` (def. false: solo si hay cambios desde la última run programada correcta). `batch` (def. false): con `true` no arranca si la anterior programada sigue en curso, ⚠️ salvo que `always: true` (entonces corre igualmente). L: https://learn.microsoft.com/azure/devops/pipelines/yaml-schema/schedules-cron
- **[OBSERVADO]** `always: false` saltó el run de cinco minutos después por no haber cambios; `always: true` no. Y con un horario en la UI, los `cron` del YAML no se ejecutaron ni antes ni después: solo salió el de la UI.
- ⚠️ Schedules definidos en la UI anulan los del YAML; tras quitarlos hace falta un push para reevaluar. Sin variables en schedules. Pipeline deshabilitado no refresca schedules. "Scheduled runs" muestra solo 7 días. L: `/process/scheduled-triggers`
- ⚠️ Una organización inactiva ("dormant", 5 min sin usuarios conectados) ejecuta cada nightly solo una vez hasta que alguien inicie sesión. L: https://learn.microsoft.com/azure/devops/pipelines/troubleshooting/troubleshoot-triggers
- Idempotencia (criterio): pasos que crean recursos externos deben comprobar existencia (reruns de jobs reutilizan el mismo número de run y versión de YAML/código).

---

## 7. Validación y depuración
- **System.Debug**: variable `system.debug: 'true'` (todas las runs) o checkbox **Enable system diagnostics** (una run). Activa también `Agent.Diagnostic` (agente ≥ 2.200.0) → logs de red del agente self-hosted. Añade métricas "Agent environment resources" (disco/memoria/CPU) por paso. ⚠️ "HTTP traces and trace files can contain passwords and other secrets" (`VSTS_AGENT_HTTPTRACE`): no los adjuntes a un ticket ni los publiques. L: https://learn.microsoft.com/azure/devops/pipelines/troubleshooting/review-logs
- Logs del agente (`_diag`): `agent_*.log` (config y run) y `worker_*.log` (por job); `environment.txt`, `capabilities.txt`. Excluir del antivirus el directorio del agente, `_work` y `_diag`. L: idem y `/troubleshooting/troubleshooting#common-issues`
- Editor YAML: **Validate** / **Validate and save** (detecta variables y condiciones incorrectas) y **Download full YAML** (YAML expandido con templates; requiere Read en todos los repos de templates). L: https://learn.microsoft.com/azure/devops/pipelines/get-started/yaml-pipeline-editor#validate
- REST para validar sin ejecutar:
  ```http
  POST https://dev.azure.com/{org}/{project}/_apis/pipelines/{pipelineId}/runs?api-version=7.1
  { "previewRun": true, "yamlOverride": "<yaml opcional>", "templateParameters": {...}, "resources": {"repositories": {"self": {"refName": "refs/heads/rama"}}} }
  ```
  Respuesta: `finalYaml`. También `POST …/pipelines/{id}/preview` (no requiere permiso "Queue builds"). Otros campos útiles del body: `stagesToSkip`, `variables`. Scope OAuth `vso.build_execute`. L: https://learn.microsoft.com/rest/api/azure/devops/pipelines/runs/run-pipeline , https://learn.microsoft.com/azure/devops/release-notes/2020/sprint-174-update
  - ⚠️ `yamlOverride` solo se usa con `previewRun: true`.
  - **[OBSERVADO]** `POST …/pipelines/{id}/preview` con `previewRun: true` y `yamlOverride` devolvió HTTP 200 con `finalYaml` (parámetros ya sustituidos); la definición tenía 0 runs antes y 0 después. Prueba que el YAML compila; no dice nada de lo que hará al ejecutarse.
- **Probar el comportamiento de la plataforma** (bloqueos, checks, horarios, condiciones) sin gastar agente — técnica **[OBSERVADO]**:
  - Jobs de servidor (`pool: server` con `Delay@1`): no esperan agente (y, según Learn, no consumen parallel job); un job `deployment` también admite `pool: server`.
  - `[skip ci]` en el mensaje del commit evita que los pushes de preparación disparen los pipelines sin `trigger:` (dos pushes, ningún run).
  - La API REST basta para todo el montaje: repositorio y push, definiciones, variable groups, pipeline permissions, checks (Branch control: `type.id fe1de3ee-a436-41b4-bb20-f6eb4cb879a7`, `definitionRef.id 86b05a0c-73e6-4f7d-b3cf-e38f3b39a75b`, entradas `allowedBranches` y `ensureProtectionOfBranch`; Exclusive lock: `type.id 2ef31ad6-baa0-403a-8b45-2cbc9b4e5563` sobre un recurso `environment`), runs con parámetros y rama, y lectura del timeline y de los logs.
  - El único parallel job gratuito asigna tres o cuatro jobs seguidos y luego pasa unos cinco minutos sin asignar: agrupa las pruebas con agente en pocos jobs.
  - Un secreto ficticio en un variable group de pruebas permite comprobar el enmascarado y las fugas sin riesgo.
- CLI: `az pipelines run --name|--id … --branch … --parameters a=1 b=2 --variables v=1`; `az pipelines runs list/show`; `az pipelines runs artifact download/upload`; `az pipelines variable update --allow-override`. L: https://learn.microsoft.com/cli/azure/pipelines , https://learn.microsoft.com/azure/devops/pipelines/get-started/manage-pipelines-with-azure-cli
- IntelliSense del editor web usa la API `Yamlschema - Get` (esquema específico de la org, con tareas instaladas). L: https://learn.microsoft.com/azure/devops/pipelines/tasks/reference/#faq
- Extensión "Azure Pipelines" de VS Code / JSON schema: Learn solo menciona en notas antiguas que existía (crear pipelines desde VS Code); estado actual y configuración del schema: NO CONFIRMADO en Learn.
- Re-ejecución:
  - **Retry/Rerun failed jobs** de un stage: reintenta los jobs fallidos y sus dependientes, con la misma versión de código y YAML y el mismo número de run. ⚠️ No se puede reintentar un stage cancelado explícitamente (limitación histórica). L: https://learn.microsoft.com/azure/devops/server/release-notes/azuredevops2020#pipelines , `/repos/github#status-updates`
  - Se puede re-ejecutar un stage exitoso, pero relanza también todos sus dependientes. L: https://learn.microsoft.com/azure/devops/release-notes/roadmap/2024/rerun-single-stage
  - Sprint 281: ejecución de stages fuera de orden ("Run stage", permiso *Manage stage run order*; no salta stages con `isSkippable: false`), **Abandon** de runs (solo lectura, irreversible) y force-cancel. L: https://learn.microsoft.com/azure/devops/release-notes/2026/sprint-281-update
  - Retry de stage cuando approvals/checks vencen. L: `/process/approvals`
  - ⚠️ Rerun usa el YAML de la run original: para probar un cambio de YAML hay que lanzar una run nueva.
- Error analysis: botón "View analysis" sobre la línea de error en el resumen de la run. L: `/troubleshooting/troubleshooting#error-analysis-page`

---

## 8. Organización y mantenimiento

### 8.1 Naming, carpetas, definiciones
- `az pipelines create --folder-path`, `az pipelines update --new-folder-path/--new-name`. L: https://learn.microsoft.com/cli/azure/pipelines
- `name:` en el YAML = formato del número de run (p.ej. `$(Date:yyyyMMdd).$(Rev:rrr)`); se puede cambiar en runtime con `build.updatebuildnumber`.
- ⚠️ Varias definiciones sobre el mismo YAML duplican triggers/schedules (cada definición evalúa el YAML). Recomendación propia: una definición por YAML; la doc no trata explícitamente este caso (NO CONFIRMADO como guía oficial).
- `Build.CronSchedule.DisplayName` para condicionar stages según qué cron disparó. L: `/process/scheduled-triggers`

### 8.2 Versionado de templates
- `resources.repositories[].ref: refs/tags/vX` (o rama de release) para no romper consumidores; el check Required template también fija `Ref`. L: `/security/templates`

### 8.3 Branch policies, build validation y path filters
- ⚠️ `pr:` en YAML **no funciona con Azure Repos** (solo GitHub/Bitbucket Cloud): usar branch policy **Build validation**. L: https://learn.microsoft.com/azure/devops/pipelines/yaml-schema/pr
- Build validation: Trigger automático/manual; **Required** u Optional; **Build expiration** (inmediata al actualizarse la rama destino / tras N horas / nunca; máx. 8784 h); path filter opcional; display name. L: https://learn.microsoft.com/azure/devops/repos/git/branch-policies#set-build-validation
  ```bash
  az repos policy build create --blocking true --branch main --build-definition-id <id> \
    --display-name "PR validation" --enabled true --manual-queue-only false \
    --queue-on-source-update-only true --repository-id <repoId> --valid-duration 0   # minutos (la UI, horas)
  ```
- Path filters en `trigger`/`pr`: relativos a la raíz, ⚠️ sensibles a mayúsculas, sin variables, wildcards soportados; un `exclude` sin `include` equivale a `include: '*'`. Excluir una ruta y luego incluir solo subcarpetas más profundas. L: `/repos/github#paths`
- ⚠️ La UI puede anular `trigger`/`pr` del YAML ("Override the YAML trigger from here"); revisarlo si un trigger no dispara. L: `/troubleshooting/troubleshoot-triggers`
- Para un pipeline solo programado: `trigger: none` y `pr: none`.

### 8.4 Versiones de tareas
- Se fija la **major** (`Task@N`); las minor se actualizan solas (normalmente compatibles, pero pueden romper). Se puede fijar la versión completa: `GoTool@0.3.1`. **[OBSERVADO]** con `CopyFiles`: `@2` y `@2.279.0` se aceptan y `@2.279` da un error de formato de la referencia; `CopyFiles@2.279.0` (la vigente) y `CopyFiles@2.198.1` (una antigua que sigue publicada) se resolvieron y se ejecutaron, la antigua con el aviso de Node sin soporte; una versión que no existe (`2.1.0`, `2.278.0`), probada en la vista previa, no compila (HTTP 400): «A task is missing… (Task version 2.1.0…)». Fijar la versión completa congela también los fallos y los avisos de esa versión. Una nueva major no se aplica hasta editar el YAML; los logs avisan. L: https://learn.microsoft.com/azure/devops/pipelines/process/tasks#task-versions
- ⚠️ La imagen del agente de Microsoft también es una versión que cambia sola. `*-latest` es una etiqueta móvil y un job sin `pool` usa el pool por defecto de la definición. **[OBSERVADO]** el 27/11/2026: un job sin `pool` y otro con `vmImage: ubuntu-latest` corrieron en `ImageOS=ubuntu26` (imagen `20261122.9.1`), mientras la tabla de Learn (`/agents/hosted`) asociaba ese día `ubuntu-latest` a Ubuntu 24.04; con `vmImage: ubuntu-24.04`, en `ubuntu24`. La documentación fue por detrás de la etiqueta: fija el sistema con su versión [POOL002 del comprobador]. Eso no fija el contenido: la imagen se regenera cada semana con otras versiones de las herramientas ("Images are typically updated weekly"; no se puede volver a una imagen anterior), así que las herramientas se fijan aparte. `ubuntu-latest` es además la imagen por defecto de un pipeline YAML que no indica ninguna. L: `/agents/hosted`
- ⚠️ Si una tarea custom se llama igual que una built-in, gana la built-in → referenciarla por GUID.

### 8.5 Retirada de tareas (Azure DevOps Services)
L: https://learn.microsoft.com/azure/devops/pipelines/tasks/task-retirement
- **24/11/2026** (ya pasado): retiradas; "The task is no longer supported" (sin soporte ni parches de seguridad). Learn: "Pipelines can continue to run temporarily, but a retirement error is shown. The error doesn't fail the task or pipeline."
  - **[OBSERVADO]** el 27/11/2026: `CmdLine@1`, `CopyFiles@1`, `CacheBeta@0` y `ArchiveFiles@1`, cada una en su pipeline, **se ejecutaron y terminaron en verde**, con avisos (`warning`) y sin el error de retirada que anuncia Learn: «Task '…' version 1 (…) is dependent on a Node version (6) that is end-of-life», «relies on an unsupported version of Node.js» o «is deprecated». Un pipeline en verde no dice que sus tareas sigan vigentes: búscalas con el comprobador [TASK002] antes del 15/03/2027.
  - Sin explicar: las tres últimas juntas en un mismo job dejaron el job abandonado con «Value cannot be null. Parameter name: securityNamespace». No se repitió ni se investigó; no lo tomes por un efecto de la retirada.
- **15/03/2027**: eliminación (las runs que las usen FALLARÁN).
- Relevantes: `CacheBeta@0`→`Cache@2`; `Maven@1`/`Maven@2`→`Maven@4`; `CmdLine@1`→`@2`; `PowerShell@1`→`@2`; `CopyFiles@1`→`@2`; `ArchiveFiles@1`→`@2`; `DownloadPipelineArtifact@0`→`@2`; `InvokeRESTAPI@0`→`@1`; `AzureCLI@0`→`AzureCLI@3`; `AzurePowerShell@1`→`@5`; `DotNetCoreCLI@0/1`→`@2`; `DotNetCoreInstaller@0/1`→`UseDotNet@2`; `Gradle@1`→`@4`; `NuGet@0`/`NuGetRestore@1`…→`NuGetCommand@2`; `NuGetInstaller@0`→`NuGetToolInstaller@1` y `NuGetCommand@2`; `GitHubRelease@0`→`@1`; `PublishSymbols@1`→`@2`; `SonarQubePreBuild@1`/`PostTest@1`→ extensión SonarQube del Marketplace; Xamarin y App Center → retirados.
- `NodeTool@0` está **deprecado** (usar `UseNode@1`), pero NO figura en la lista de retirada del 24/11/2026. L: https://learn.microsoft.com/azure/devops/pipelines/tasks/reference/node-tool-v0
  - `UseNode@1`: `version` (def. `10.x`, semver range), `versionSource: spec|fromFile` + `versionFilePath` (`.nvmrc`), `checkLatest` (dejar false en hosted), `nodejsMirror`, `retryCountOnDownloadFails` (5), `delayBetweenRetries` (1000 ms). ⚠️ Cambio de nombre del input: `versionSpec` (v0) → `version` (v1).
  ```yaml
  - task: UseNode@1
    inputs:
      version: '22.x'
  ```
- ⚠️ La doc "Task types and usage" aún muestra `NodeTool@0` en un ejemplo: no copiarlo.

### 8.6 Runners de Node.js del agente (handlers de tareas)
L: https://learn.microsoft.com/azure/devops/pipelines/agents/nodejs-runners
| Node | Fin de soporte en Pipelines | Eliminación |
|---|---|---|
| 24 | abril 2028 | octubre 2028 |
| 20 | abril 2026 | **1/02/2027** (adelantado por vulnerabilidades) |
| 16, 10, 6 | 2021/2021/2019 | **24/11/2026** |
- Paquete `pipelines-agent-*`: sin Node 6/10/16 y, desde la versión **283**, sin Node 20. `vsts-agent-*`: incluye los antiguos.
- Setting de organización **Restrict out of support Node.js versions in pipeline tasks** (Task restrictions; agente ≥ 4.278.0): fuerza tareas Node 6/10/16 a un runner nuevo. Agente ≥ 5.283.0: también las de Node 20 → intenta Node 24 y ⚠️ si no está disponible la tarea falla (sin fallback a 20).
- Temporal: `NodeTaskRunnerInstaller@0` (`runnerVersion: 16`) para instalar un runner viejo. ⚠️ Solo aplica a handlers de tareas; los scripts que usan `node` no se ven afectados.
- ⚠️ Ejecutar con Node más nuevo no hace compatible la tarea: actualizar tareas/extensiones (built-in → última major).

### 8.7 Otros
- Agentes: posibilidad de deshabilitar auto-update a nivel pool (no recomendado). L: https://learn.microsoft.com/azure/devops/release-notes/2020/sprint-165-update
- Firewall: añadir `https://download.agent.dev.azure.com` (nuevo CDN del paquete del agente). L: `/agents/windows-agent#faq`

---

## 9. Notificaciones y aprobaciones

### 9.1 ManualValidation@1
L: https://learn.microsoft.com/azure/devops/pipelines/tasks/reference/manual-validation-v1
- ⚠️ Solo en **agentless job** (`pool: server`) de YAML.
- Inputs: `notifyUsers` (**requerido**; vacío `''` permitido; grupos como `[org]\grupo`; admite variables), `approvers` (usuarios/grupos/equipos; si se omite, puede actuar cualquiera con permiso **Queue builds**), `allowApproversToApproveTheirOwnRuns` (def. **true** en Services), `instructions`, `onTimeout: reject|resume` (def. reject).
- Timeout = `timeoutInMinutes` común de la tarea; ⚠️ máximo efectivo **30 días**. ⚠️ El job (def. 60 min) debe tener `timeoutInMinutes` mayor que el de la tarea o se corta antes.
  ```yaml
  - job: waitForValidation
    pool: server
    timeoutInMinutes: 4320          # 3 días
    steps:
    - task: ManualValidation@1
      timeoutInMinutes: 1440        # 1 día
      inputs:
        notifyUsers: |
          equipo@contoso.com
        approvers: '[MiOrg]\Release Approvers'
        instructions: 'Revisar y reanudar'
        onTimeout: reject
  ```
- Rechazo/timeout con `reject` → la tarea falla; con `continueOnError: true` en el job/tarea la run queda partially succeeded (inferencia basada en §6.3; comportamiento exacto de la UI NO CONFIRMADO).
- Mientras espera, la run figura en curso. No es un check de recurso: lo puede quitar quien edite el YAML; para control real de producción usar Approvals en el environment.

### 9.2 Environments con approvals y checks
L: https://learn.microsoft.com/azure/devops/pipelines/process/approvals
- Approvals: usuarios/grupos (con un miembro del grupo basta), instrucciones, permitir/impedir aprobar la propia run, Timeout → ⚠️ al vencer, el stage queda **skipped** (no failed). La lista de aprobadores se fija al empezar la evaluación.
- **Deferred approvals**: aprobar y fijar la hora a partir de la cual es efectiva.
- **Business hours**: espera a la ventana; si el stage no arrancó al cerrar la ventana se reevalúa al día siguiente; si vence el Timeout del check → stage **failed**.
- **Invoke REST API / Invoke Azure Function**: llamadas periódicas ("Time between evaluations"); si no tiene éxito en el Timeout → stage skipped. Desde Sprint 215 acceden a variables de usuario; por defecto solo predefinidas (para outputs de stages previos, escribirlos en un variable group enlazado). Modo recomendado y reglas de cumplimiento: https://learn.microsoft.com/azure/devops/pipelines/process/invoke-checks
- Decisiones finales salvo Invoke REST/Function con evaluaciones periódicas y Exclusive lock.
- ⚠️ La evaluación de checks empieza cuando se cumplen las condiciones del stage y solo si el recurso se consume en ese stage.
- ⚠️ No crear environments de producción "al vuelo" desde el YAML: pre-crearlos con permisos y checks. L: https://learn.microsoft.com/azure/devops/server/release-notes/azuredevops2022#pipelines
- Checks en: environments, service connections, repositorios, variable groups, secure files, agent pools.

### 9.3 Notificaciones
- Más allá de approvals/ManualValidation (que envían email), el resto (Teams/Slack/email por suscripciones) no se investigó en esta pasada (NO CONFIRMADO). Las apps de Teams/Slack soportan eventos de YAML multistage: cambio de estado de run/stage, stage esperando aprobación, aprobación completada. L: https://learn.microsoft.com/azure/devops/release-notes/2019/pipelines/sprint-158-update

---

## 10. Checklist rápido para revisar un YAML (síntesis)
1. ¿Algún `$(var)` o `${{ parameters.x }}` dentro del texto de `script/bash/pwsh/powershell`? → moverlo a `env:` y entrecomillar.
2. ¿Parámetros `string` sin `values:` que acaban en comandos/rutas/pools? → restringir.
3. ¿Secretos en `variables:` del YAML, por argumentos de línea de comandos o en JSON? → Key Vault/variable group + `env:`.
4. ¿`System.AccessToken`/PAT usado? → preferir token del job (scope de proyecto) o Azure DevOps service connection; PAT de corta duración.
5. ¿Recursos protegidos con "Open access"? → permisos por pipeline + checks (Branch control, Required template, Approvals, Exclusive lock).
6. ¿`condition:` custom sin `succeeded()`/`not(canceled())`? → corre aunque lo anterior falle y aunque se cancele el run [COND001].
7. ¿Publish de tests/cobertura sin `succeededOrFailed()`?
8. ¿`timeoutInMinutes` del job < suma de tareas largas o de `ManualValidation`? ¿Script bash de varias líneas sin `set -euo pipefail` [BASH001]?
9. ¿`retryCountOnTaskFailure` en pasos no idempotentes?
10. ¿Tareas en la lista de retirada (24/11/2026 → eliminación 15/03/2027) o `NodeTool@0`? ¿Tareas Marketplace con handler Node 6/10/16/20?
11. ¿`download: current` en el mismo job que publica, o sin `dependsOn`? ¿Agente on-prem sin salida a blob/dedup?
12. ¿`Cache@2` con key fija sin `restoreKeys`, o cacheando `node_modules` con `npm ci`?
13. ¿Schedules en UTC teniendo en cuenta el horario de verano; `always`/`batch` correctos; ningún schedule definido en la UI (anula todos los del YAML)?
14. ¿PR trigger `pr:` en repo de Azure Repos? → usar Build validation.
15. ¿Macro `$(x)` de una variable que fija otro job con `setvariable`, o salida leída por un stage que no depende directamente del productor? → queda sin resolver o vacía, sin error [OUT002].
16. ¿Stage de despliegue sin `lockBehavior` [LOCK001]? ¿Varios pipelines sobre el mismo destino sin check Exclusive lock en el environment?
17. ¿Job sin `pool` o con `vmImage: *-latest` [POOL002]?
