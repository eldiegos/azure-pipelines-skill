# Resultados empíricos en Azure DevOps (2026-11-27)

Pruebas reales para el artículo «Buenas prácticas en Azure Pipelines: diez decisiones que no debes dejar al valor por defecto» y para la skill
`azure-pipelines`. Todo lo de este fichero se observó en ejecuciones reales; nada es deducción.

## Entorno

- Una organización personal de pruebas, proyecto privado, Azure DevOps Services.
- Repositorio creado para la prueba: `pruebas-articulo-pipelines` (ramas `main` y `prueba/logs`).
- Pipelines en la carpeta `\pruebas-articulo`. En total, 43 definiciones y 67 ejecuciones en esta organización, en cuatro tandas y una prueba de cron, más 8 ejecuciones en un agente propio de otra organización (4, 3 y 1): 75. Las tres primeras tandas y la primera del agente propio suman 59. Definiciones por tanda: 20, 6, 8 y 8, más una de la prueba de cron. Primera tanda: 31 ejecuciones, entre las 16:10 y las 16:32 UTC.
- Agente: el único trabajo paralelo gratuito de Microsoft (`Azure Pipelines 1`). Los jobs de espera usan `pool: server` (tarea `Delay@1`), que no consume agente.
- Variable group `prod-credentials` con un secreto ficticio `DEPLOY_PASSWORD` (20 caracteres), autorizado pipeline a pipeline.
- Ajustes del proyecto al empezar: trigger implícito activo (*Disable implied YAML CI trigger* desactivado); token limitado al proyecto en pipelines que no son de release (activado); *Protect access to repositories in YAML pipelines* **desactivado**.
- Todo se creó por la API REST con la sesión del navegador. Los YAML exactos están en el repositorio de pruebas.

## Resultados por caso del artículo

### 1. Trigger y horarios

| Prueba | Resultado |
|---|---|
| Push a `main` con un pipeline sin sección `trigger` (`p1-inicial`) | Se lanzó solo: ejecución 16, motivo `individualCI` |
| Push a una rama nueva `prueba/logs` | Se lanzó solo: ejecución 27, motivo `individualCI`, rama `prueba/logs` |
| Commit con `[skip ci]` en el mensaje | No lanzó nada (dos pushes) |
| `cron: "*/5 * * * *"` con `always: false` (`p8a`) | Se ejecutó a las 16:20:06 UTC; a las 16:25 **no** se ejecutó (sin cambios desde la anterior) |
| El mismo cron con `always: true` (`p8b`) | Se ejecutó a las 16:20:06 y a las 16:25:08 UTC |

Las horas de ejecución coinciden con el cron leído en UTC.

### 2. Variable group en la raíz o en el stage

| Prueba | Resultado |
|---|---|
| Grupo solo en `Deploy`; un paso de `Build` usa `$(DEPLOY_PASSWORD)` (`p3`) | La macro no se sustituye. Log: `DEPLOY_PASSWORD: command not found`; el paso recibe `deploy:` y **termina en verde** (código 0) |
| Grupo en la raíz + check *Branch control* (`refs/heads/main`) + ejecución desde `prueba/logs` (`p5a`, y también `p1-inicial`) | **Falla `Build`** («Branch protection check failed») y `Deploy` se omite. El check actúa ya en `Build`, que no usa ningún secreto |
| Grupo solo en `Deploy` + el mismo check + rama `prueba/logs` (`p5b`) | `Build` termina bien; **falla `Deploy`** con el mismo mensaje |
| El mismo pipeline desde `main` | Pasa el check y termina bien |

### 3. Secretos en argumentos y en el log

| Prueba | Resultado |
|---|---|
| `./deploy.sh --password $(DEPLOY_PASSWORD)` | El log muestra `--password ***`; el secreto **no** está en el entorno del script |
| `ps -eo args` mientras corre un proceso con `--password <secreto>` (`p9`) | 1 proceso con la contraseña visible en sus argumentos |
| `grep` del secreto en `$AGENT_TEMPDIRECTORY/*.sh` (`p9`) | 1 fichero: el script temporal de la tarea Bash lleva la contraseña escrita |
| `echo "$DEPLOY_PASSWORD"` | `***` |
| `echo` del base64 de `deploy:<secreto>` | **Visible en claro** |
| `echo "${DEPLOY_PASSWORD:0:4}"` | **Visible en claro** (`S3cr`): no se enmascaran trozos |
| El mismo base64 después de `##vso[task.setsecret]` | `***` |
| Secreto mapeado con `env:` (`p2`) | Llega al script (longitud 20) |

La ruta del script temporal observada: `/home/runner/work/_temp/<uuid>.sh` y `/home/vsts/work/_temp/<uuid>.sh`.

### 4. Entradas ajenas

| Prueba | Resultado |
|---|---|
| Parámetro libre `rama` = `main; echo ORDEN_INYECTADA_EJECUTADA; id -un` pegado con `${{ }}` en el script (`p10`) | Se ejecutan las tres órdenes: imprime `ORDEN_INYECTADA_EJECUTADA` y `vsts` |
| El mismo valor por `env:` sin validar | Llega como un único argumento; no se ejecuta nada más |
| El mismo valor por `env:` con la expresión regular del artículo (`^[A-Za-z0-9._/][A-Za-z0-9._/-]*$`) | Rechazado: «Nombre de rama no admitido», código 1 |
| Parámetro `rama` = `$(Build.BuildId)` | **El agente expande la macro también dentro de `env:`**: los tres pasos (el que lo pega con `${{ }}` y los dos que lo reciben por `env:`) reciben `20`. La expresión regular lo acepta |
| Parámetro libre = `$(DEPLOY_PASSWORD)` en un job con el grupo cargado (`p14`) | **El script recibe el secreto** en la variable de entorno (longitud 20) |
| Lo mismo con `${{ replace(parameters.texto, '$', '') }}` | Llega el texto `(DEPLOY_PASSWORD)`: sin `$` no hay macro |
| Lanzar con un valor fuera de `values:` (`p6`, por API) | HTTP 400: «The 'entorno' parameter value 'produccion' is not a valid value.» No se crea la ejecución |

### 5. Condiciones y outputs

| Prueba | Resultado |
|---|---|
| Pipeline inicial en `main` (`p1`) | `version: command not found`; `deploy.sh` recibe 3 argumentos (`--version`, `--password`, `***`); paso en verde |
| Pipeline inicial con `Build` roto (`p1b`); la condición de `Deploy` es `eq(variables['Build.SourceBranch'], 'refs/heads/main')` | `Build` falla y **`Deploy` se ejecuta y termina bien**. La ejecución queda como fallida, pero el despliegue se hizo |
| Pipeline corregido (`p2`) | `deploy.sh` recibe `--version 1.4.2`: el output cruza de stage con `isOutput=true` y `stageDependencies` |
| Pipeline corregido con `Build` roto | `Deploy` queda **omitido** (`skipped`) |

### 6. Timeout y bash

| Prueba | Resultado |
|---|---|
| `./compilar.sh` (falla) y `./publicar.sh` sin `set -e` (`p11`) | Imprime `PUBLICADO`; paso en verde |
| Lo mismo con `set -euo pipefail` | Se detiene; «Bash exited with code '1'» |
| `timeoutInMinutes: 1` con `sleep 180` | Cancelado: «The job running on agent Azure Pipelines 1 ran longer than the maximum time of 1 minutes» |

### 7. Bloqueo de despliegues

Stage `Deploy` con un job de servidor que espera dos minutos (uno en `p4d`); ejecuciones lanzadas con tres segundos de diferencia. No hay ningún *environment* ni check de *Exclusive lock*.

| Prueba | Resultado |
|---|---|
| Sin `lockBehavior` (2 ejecuciones) | Las dos dentro de `Deploy` a la vez (16:10:13–16:12:14 y 16:10:19–16:12:19) |
| `lockBehavior: sequential` (3 ejecuciones) | De una en una y **por orden de llegada**: 16:10:21–16:12:22, 16:12:24–16:14:26, 16:14:29–16:16:30. Ninguna cancelada |
| `lockBehavior: runLatest` (3 ejecuciones) | La primera, que ya estaba dentro, **termina** (no se cancela). La segunda, que esperaba, queda **cancelada**. La tercera entra al salir la primera |
| `runLatest` cuando la antigua llega tarde (`p4d`): B, la reciente, despliega 16:14:30–16:15:31; A, la antigua, llega a las 16:17 | **A despliega igualmente** (16:17:26–16:18:27). El bloqueo no impide que una versión antigua pise a una nueva si no coinciden |

### 8. Agente

En esta tanda solo hay agente de Microsoft; la persistencia entre jobs de un agente propio se probó después (apartado «Agente propio»).

| Prueba | Resultado |
|---|---|
| `docker login` real contra un registro local (`p12`) | La credencial queda en `~/.docker/config.json` y sigue ahí en el paso siguiente |
| Bloque del artículo con `DOCKER_CONFIG` en `Agent.TempDirectory` | «Login Succeeded»; credencial en la carpeta temporal, no en la personal; al acabar el paso no queda ninguna carpeta `docker.*` |

### 9. Versiones

| Prueba | Resultado |
|---|---|
| Job sin `pool` (`p11`) | Se ejecuta en un agente de Microsoft con `ImageOS=ubuntu26`, versión de imagen `20261122.9.1`. La tabla de Learn consultada ese día asociaba `ubuntu-latest` a Ubuntu 24.04 |
| `CmdLine@1`, retirada el 24/11/2026 (`p7`) | **Funciona y termina en verde**, con dos avisos (`warning`), no errores: «Task 'Command Line' version 1 (CmdLine@1) is dependent on a Node version (6) that is end-of-life» y «Unsupported Node versions (6, 10, and 16) are being retired» |

### 10. Recursos protegidos

| Prueba | Resultado |
|---|---|
| Pipeline que nombra el grupo sin estar autorizado (`p9`) | La ejecución no arranca: queda en `Checkpoint.Authorization` hasta que se autoriza el pipeline. Al autorizarlo por la API de permisos, la ejecución que esperaba continuó sola, sin relanzarla |
| Check *Branch control* y rama no permitida | El stage que usa el grupo queda **fallido** («Branch protection check failed»), no omitido |
| Token del job, con *Protect access to repositories* desactivado (`p13`) | Lee el contenido de un repositorio del proyecto que el job no referencia: HTTP 200. Ve 3 repositorios del proyecto |

### Validación

| Prueba | Resultado |
|---|---|
| `POST …/pipelines/{id}/preview` con `previewRun: true` y `yamlOverride` | HTTP 200, devuelve `finalYaml` con el parámetro ya sustituido. Ejecuciones de esa definición antes y después: 0 |

## Segunda tanda (17:52–17:59 UTC, ejecuciones 32 a 39)

Pruebas pedidas por la cuarta revisión. Seis definiciones más (`q1` a `q5b`) y un *environment* `pruebas-prod`.

| Prueba | Resultado |
|---|---|
| Tres jobs idénticos que imprimen `ImageOS` (`q1`) | Sin `pool`: `ubuntu26` (imagen `20261122.9.1`). Con `vmImage: ubuntu-latest`: `ubuntu26` (la misma). Con `vmImage: ubuntu-24.04`: `ubuntu24` (imagen `20261122.23.1`) |
| Pipeline final del artículo, con una línea `chmod` añadida (`q2`) | Termina bien: `deploy.sh` recibe `--version 1.4.2` y encuentra `DEPLOY_PASSWORD` en el entorno |
| Leer una salida de `Build` desde el stage siguiente **sin escribir `dependsOn`** (`q3`) | Funciona: `version=[1.4.2]`. Cada stage depende por defecto del anterior |
| Leerla desde un tercer stage, que solo depende del segundo | Llega vacía: `version=[]`. La comprobación del script lo detecta y el paso falla |
| Cancelar una ejecución mientras corre el primer stage (`q4`) | El stage con `condition:` propia **se ejecuta igualmente**, con el aviso «Stage 'ConCondicionPropia' will continue running after cancellation was requested because its condition re-evaluated to true». El stage con `and(succeeded(), …)` queda omitido |
| Dos pipelines distintos, ambos con `lockBehavior: sequential` y un job `deployment` sobre el mismo *environment*, sin check (`q5a`, `q5b`) | Entran **a la vez** (17:52:29 y 17:52:30): el bloqueo de stage es de cada pipeline |
| Lo mismo con el check *Exclusive lock* activado en el *environment* | **El segundo espera**: uno despliega 17:54:44–17:56:45 y el otro entra a las 17:56:48 |
| Crear una definición cuyo YAML nombra un *environment* inexistente | Azure DevOps **crea el environment** al crear la definición, sin checks ni permisos configurados |

La API acepta crear el check de bloqueo exclusivo con `type.id 2ef31ad6-baa0-403a-8b45-2cbc9b4e5563` (`ExclusiveLock`) sobre un recurso `environment`. Un job `deployment` admite `pool: server`.

## Tercera tanda (lanzada entre las 18:15 y las 18:26 UTC, ejecuciones 40 a 55; las dos de 60 minutos terminaron a las 19:15 y 19:26)

Pruebas pendientes, casi todas con jobs de servidor.

| Prueba | Resultado |
|---|---|
| `runLatest` en un bloqueo de stage, con ejecuciones de dos ramas: dos de `main` y, la última, de `prueba/logs` | La segunda de `main` **no se canceló** aunque había una ejecución posterior de otra rama: entró al salir la primera (18:17:56) y la de la otra rama entró después (18:19:59). `runLatest` solo cancela dentro de la misma rama |
| Check *Exclusive lock* en el *environment* **sin** `lockBehavior` en el YAML, tres ejecuciones | La primera termina, la intermedia queda **cancelada**, la última entra después: se comporta como `runLatest` |
| Pipeline con `cron: "*/5 * * * *"` (`always: true`) y, además, un horario definido en la definición (interfaz) para las 18:23 UTC | A las 18:20 y a las 18:25 **no** hubo ejecución; a las 18:23:11 sí. El horario de la interfaz anula el del YAML |
| `CopyFiles@1`, `CacheBeta@0` y `ArchiveFiles@1`, cada una en su pipeline | Las tres **terminan en verde** con avisos (`warning`): «relies on an unsupported version of Node.js» o «is deprecated». Ninguna muestra un «retirement error» |
| Las tres tareas juntas en un mismo job | El job no arrancó: quedó abandonado con «Value cannot be null. Parameter name: securityNamespace». No se repitió ni se investigó |
| Job de agente **sin** `timeoutInMinutes` que duerme 70 minutos | Cancelado a los 60 minutos (18:25:52–19:26:03): «The job running on agent Azure Pipelines 1 ran longer than the maximum time of 60 minutes» |
| Job de servidor (`pool: server`) sin `timeoutInMinutes` con `Delay@1` de 70 minutos | Termina como fallido a los 60 minutos exactos (18:15:52–19:15:52) |
| Check *Branch control* con «exigir rama protegida», sobre un grupo, lanzando desde `main` sin políticas de rama | Stage fallido: «Branch protection check failed» |
| Lo mismo tras añadir a `main` una política de revisores mínimos | El check pasa y el stage termina bien |

## Cuarta tanda (22:25–22:35 UTC, ejecuciones 56 a 66)

Pruebas de verificación tras la revisión técnica: lo que hasta entonces era solo documentación,
inferencia o duda. Ocho definiciones más (`t1` a `t6`), dos variable groups (`grupo-lock`, con un
check *Exclusive lock*, y `grupo-especial`, con un secreto ficticio de 14 caracteres que incluye
espacio, `@`, `"`, `/`, `&` y `+`) y un *environment* `pruebas-r1`.

### Agente (`t1`, `t5`, `t6`)

| Prueba | Resultado |
|---|---|
| Job `deployment` **sin** `checkout: self` que ejecuta `./deploy.sh` | La carpeta de fuentes está vacía: «./deploy.sh: No such file or directory», código 127 |
| El mismo job **con** `checkout: self` | El repositorio está (`.git README.md VERSION deploy.sh …`) y el script se ejecuta, código 0 |
| Parámetro libre con valor `$(DEPLOY_PASSWORD)` por `env:` en un job que **no** carga el grupo | Llega el texto literal `$(DEPLOY_PASSWORD)` (18 caracteres): la macro no se expande |
| `echo "##VSO[task.setvariable variable=mayus]…"` y `echo "##Vso[Task.SetVariable Variable=mixto]…"` | No se interpretan: se imprimen tal cual y la variable no existe en el paso siguiente (mapeadas por `env:`, llegan los textos literales `$(mayus)` y `$(mixto)`). La forma en minúsculas sí fija la variable |
| Secreto mapeado por `env:`; `grep` del secreto en `$AGENT_TEMPDIRECTORY/*.sh` | 0 ficheros de 4: el script temporal no contiene el secreto |
| Step que escribe en stderr, sin `failOnStderr` | Termina bien |
| El mismo con `failOnStderr: true` | Falla: «Bash wrote one or more lines to the standard error stream.» |
| Step con `exit 3` a mitad | Falla: «Bash exited with code '3'.» |
| `vmImage: ubuntu-latest` | `ImageOS=ubuntu26`, imagen `20261122.9.1`. Con `ubuntu-24.04`: `ubuntu24`, imagen `20261122.23.1` (igual que en la segunda tanda) |
| `CopyFiles@2.279.0` (versión completa vigente) | Se resuelve y se ejecuta: «Version : 2.279.0» |
| `CopyFiles@2.198.1` (versión completa antigua, aún publicada) | Se resuelve y se ejecuta: «Version : 2.198.1», con el aviso «relies on an unsupported version of Node.js» |
| Vista previa con `CopyFiles@2.1.0`, `@2.0.0` y `@2.278.0` (versiones que no existen) | HTTP 400: «A task is missing. The pipeline references a task called 'CopyFiles'… (Task version 2.1.0…)» |
| Vista previa con `CopyFiles@2.279` | HTTP 400: «Task reference must be in the format <NAME>@<MAJOR_VERSION> or <NAME>@<MAJOR_VERSION.M…» |
| Tras fallar el primer step: step con `condition: eq(variables['Build.Reason'], 'Manual')` | **Se ejecuta**. El step sin condición y el que lleva `and(succeeded(), …)` quedan omitidos |
| Tras fallar el job A: job B con esa misma condición propia y job C sin condición, ambos con `dependsOn: A` | B **se ejecuta**; C se omite |

La API de tareas (`distributedtask/tasks/{id}?allversions=true`) listaba 34 versiones publicadas de
`CopyFiles`, de la 1.1.4 a la 2.279.0.

### Enmascarado de variantes de un secreto

Con dos secretos. Las filas del valor exacto, el texto mayor, el hexadecimal, el invertido, las
mayúsculas y el espaciado son de `DEPLOY_PASSWORD` (20 caracteres alfanuméricos y guiones). Las de
base64, URL-encode, JSON, HTML y `printf '%q'` son del secreto de caracteres especiales; con el
primero, el URL-encode y el JSON son idénticos al valor y salieron como `***`.

| Lo que se imprime | En el log |
|---|---|
| El valor exacto | `***` |
| El valor dentro de un texto mayor (`xx<secreto>yy`) | `xx***yy` |
| Su base64 (del secreto solo) | `***` |
| Su URL-encode con `%20` (`urllib.parse.quote`) | `***` |
| Su JSON escapado, con comillas y sin ellas | `***` |
| URL-encode con `+` por espacio (`quote_plus`) | En claro |
| HTML/XML escapado (`&quot;`, `&amp;`) | En claro |
| `printf '%q'` (escapado de shell) | En claro |
| Hexadecimal, invertido, en mayúsculas, con un espacio entre caracteres | En claro |

Junto con la primera tanda (el base64 de `deploy:<secreto>` y un trozo de cuatro caracteres salen
en claro): el agente tapa el valor y unas pocas codificaciones directas de él, no lo que mezcla el
secreto con otro texto antes de codificar.

### Bloqueos (`t2`, `t3a`, `t3b`, `t4a`, `t4b`)

Jobs de servidor. En las pruebas del run antiguo, A se lanza primero con un stage previo que espera
tres minutos y B, cuatro segundos después, sin espera; el despliegue dura un minuto.

| Prueba | Resultado |
|---|---|
| `lockBehavior: sequential` de stage; el run antiguo llega tarde | B despliega 22:25:59–22:27:00. A llega y **despliega** 22:28:58–22:29:58 |
| Check *Exclusive lock* en el *environment* con `lockBehavior: sequential`; el antiguo llega tarde | B 22:26:05–22:27:07. A **despliega** 22:29:04– |
| Check *Exclusive lock* en el *environment* con `lockBehavior: runLatest`; el antiguo llega tarde | B 22:30:31–22:31:32. A **despliega** desde las 22:33:30 |
| Check *Exclusive lock* en un **variable group**; dos pipelines distintos con `lockBehavior: sequential`, lanzados con tres segundos de diferencia | El primero ocupa el stage 22:26:07–22:28:07; el segundo queda pendiente y entra a las 22:28:10 |

### Environment creado por el YAML

| Prueba | Resultado |
|---|---|
| Crear por API una definición cuyo YAML nombra un *environment* inexistente (`pruebas-r1`) | El *environment* se crea al momento, sin checks y **sin ningún pipeline autorizado** |
| Primer run de ese pipeline | El stage con el job `deployment` queda pendiente en `Checkpoint.Authorization` |
| Autorizar el pipeline en el *environment* por la API de permisos | El run que esperaba **continúa solo** y despliega (22:28:39) |

## Agente propio (18:17–18:20 UTC)

Un agente propio con Ubuntu 24.04, instalado como servicio en `/opt/azureAgent`, de otra organización del autor. Tres pipelines distintos ejecutados uno tras otro en ese agente, con `checkout: none`. Solo escribieron ficheros de marca; todo lo creado se borró al terminar.

| Prueba | Resultado |
|---|---|
| Un pipeline escribe un fichero en la carpeta personal del usuario del agente y otro pipeline distinto lo busca después | **Sigue ahí** |
| Lo mismo en `/tmp` | **Sigue ahí** |
| Lo mismo en `Agent.TempDirectory` (`_work/_temp`) | No está: se limpió al acabar el job |
| El segundo pipeline busca la carpeta de trabajo del primero (`_work/<n>/…`) | La ve y puede leerla |
| El primer pipeline se ejecuta otra vez y busca lo que dejó en su carpeta de trabajo | **Sigue ahí** |
| Proceso lanzado en segundo plano con `nohup … &`, con una clave ficticia en sus argumentos | Durante el job se ve en `ps`. Al acabar el job **ya no existe**: el siguiente pipeline no lo encuentra. El agente terminó ese proceso (el caso que sobrevive está en la segunda tanda) |
| Un pipeline nuevo que nombra el pool | No arranca hasta que se autoriza ese pipeline en el pool (`Checkpoint.Authorization`) |

No se probó con Docker real en este agente, para no tocar su configuración: la persistencia se demostró con ficheros de marca. En esta tanda no se pudo probar que un pipeline lea los argumentos de un proceso de otro, porque el agente ejecuta un job a la vez y terminó el proceso de prueba.

## Agente propio, segunda tanda (22:45–22:50 UTC)

El mismo agente propio (Ubuntu 24.04.5, agente 5.282.0, instalado como servicio en
`/opt/azureAgent`). Dos pipelines distintos y tres ejecuciones, con `checkout: none`. Todo lo creado
se borró al terminar.

| Prueba | Resultado |
|---|---|
| Un pipeline deja una marca en las cuatro carpetas de su workspace y se ejecuta otra vez | En `a` (`Build.ArtifactStagingDirectory`) y en `TestResults` (`Common.TestResultsDirectory`) la marca **no está**; en `b` y en `s` **sigue** |
| `env \| grep VSTS_PROCESS_LOOKUP_ID` dentro de un step | La variable está en el entorno del step |
| `nohup sleep … &` lanzado por un step; lo busca el job de **otro** pipeline | Ya no existe |
| `setsid nohup sleep … &` (sesión propia; `ps` lo muestra con su propio identificador de sesión) | Ya no existe |
| `env -u VSTS_PROCESS_LOOKUP_ID setsid nohup sleep … &` | **Sigue vivo** en el job del otro pipeline. Se eliminó a mano al terminar la prueba |
| `docker info` | Docker no está instalado en ese agente: la prueba del `docker login` entre pipelines no se pudo hacer |

## Cron en UTC, en agente de Microsoft y en agente propio (28/11/2026, 15:42–15:49 UTC)

El mismo YAML en dos definiciones, creadas a las 15:42 UTC: una con `vmImage: ubuntu-24.04` y otra en
el agente propio. Dos horarios, los dos con `always: true`: `cron: "48 15 * * *"` y
`cron: "48 16 * * *"`. El navegador desde el que se lanzó la prueba estaba en la zona `Europe/Madrid`
(UTC+1 ese día: horario de invierno).

| | Agente de Microsoft | Agente propio |
|---|---|---|
| Ejecuciones antes de las 15:48 UTC (consultado a las 15:42, 15:45 y 15:47) | Ninguna | Ninguna |
| Ejecución lanzada | Sí, motivo `schedule` (`Build.Reason` = `Schedule`) | Sí, motivo `schedule` |
| Entrada en cola (UTC) | 15:48:05 | 15:48:24 |
| `Build.CronSchedule.DisplayName` | El del horario `48 15` | El del horario `48 15` |
| Zona horaria de la máquina | `Etc/UTC` | `Europe/Madrid` |
| Reloj del agente, hora local | 15:48:18 UTC | 16:48:45 CET (UTC+0100) |
| Reloj del agente, hora UTC | 15:48:18 | 15:48:45 |
| `System.PipelineStartTime` | `2026-11-28 16:48:13+01:00` | `2026-11-28 16:48:27+01:00` |

Lo que se observa:

- El `cron` se interpreta en UTC: `48 15` lanzó las dos ejecuciones a las 15:48 UTC, que eran las
  16:48 en Madrid.
- No depende del agente: se lanzó a la misma hora UTC en una máquina con zona `Etc/UTC` y en otra con
  zona `Europe/Madrid`. La planificación la hace el servicio, no el agente.
- El horario `48 16`, que es lo que escribiría quien pensara en las 16:48 de Madrid, **no** se lanzó a
  las 16:48 de Madrid. No se esperó a las 16:48 UTC para verlo lanzarse: las definiciones se
  desactivaron o borraron antes.
- `System.PipelineStartTime` muestra la hora con desfase `+01:00` en las dos organizaciones, también
  en el agente cuya máquina está en UTC: esa variable no usa la zona del agente.

Coincide con la documentación (`process/scheduled-triggers`): «The time zone for cron schedules is
UTC.» y «The UTC time zones in YAML scheduled triggers don't account for daylight saving time.» La
página no dice en ningún sitio que la hora dependa del agente, del pool o de la zona horaria de la
máquina; lo único que menciona de zona local es que la vista *Scheduled runs* muestra las horas en la
zona del equipo desde el que se abre el portal.

En la organización del agente propio se borró todo lo creado (repositorio, también de la papelera,
definición, carpeta y autorización del pool, que volvió a los mismos 46 pipelines). En la organización
personal queda la definición `u1-cron-utc`, desactivada.

## Otras observaciones

- El agente gratuito asigna tres o cuatro trabajos seguidos y luego pasa unos cinco minutos sin asignar ninguno. Una cola de diez jobs de diez segundos tardó veinte minutos.
- Un job de servidor (`pool: server`) no espera agente: sirve para probar bloqueos, checks y horarios sin gastar minutos.
- La API de checks acepta crear un *Branch control* con `type.id fe1de3ee-a436-41b4-bb20-f6eb4cb879a7` y `definitionRef.id 86b05a0c-73e6-4f7d-b3cf-e38f3b39a75b` (`evaluatebranchProtection`), entradas `allowedBranches` y `ensureProtectionOfBranch`.

## Sin probar

- Que un pipeline lea con `ps` un secreto en los argumentos de un proceso de otro pipeline. En la segunda tanda del agente propio, el proceso superviviente sí se encontró desde otro pipeline por sus argumentos, pero no llevaba ningún secreto.
- `docker login` real entre pipelines de un agente propio, y si un contenedor lanzado con `docker run -d` sobrevive al job (el agente propio de las pruebas no tiene Docker).
- El desfase del cron en los días de cambio de hora, y el cron en horario de verano (la prueba se hizo en invierno, con UTC+1).
- Cancelar una ejecución mientras está en cola (la documentación dice que se cancela entera).
- El «retirement error» que la documentación anuncia para las tareas retiradas: el 27/11 solo había avisos.

## Qué queda creado en la organización

Repositorio `pruebas-articulo-pipelines`, 43 pipelines en `\pruebas-articulo` (los tres programados, desactivados), los grupos `prod-credentials` y `grupo-protegido` con sus checks de rama, `grupo-lock` con su check de bloqueo exclusivo y `grupo-especial`, los *environments* `pruebas-prod` (con check de bloqueo exclusivo) y `pruebas-r1`, y 67 ejecuciones. Todos los secretos son ficticios. La política de rama que se añadió a `main` para una prueba está retirada.

En la organización del agente propio no queda nada, tampoco tras la segunda tanda: los repositorios (también de la papelera), los pipelines, su carpeta y la autorización del pool se borraron al terminar, y los ficheros de marca y los procesos de prueba del agente también. Los permisos del pool quedaron con los mismos 46 pipelines que antes. Se puede borrar todo sin afectar al resto del proyecto.
