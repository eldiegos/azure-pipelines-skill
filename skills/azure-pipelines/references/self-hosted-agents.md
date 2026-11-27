# Agentes self-hosted on-premise: hechos y gotchas

Verificado contra Microsoft Learn el 19/11/2026 y revisado de nuevo el 26/11/2026. Ámbito: Azure DevOps Services
(`dev.azure.com`), agentes Linux como servicio systemd con un usuario de servicio
dedicado, y agentes Windows (también en PCs de desarrollo, con PowerShell 5.1 y Git Bash).

Contenido: 1 Versiones, instalacion, servicio, .env/.path (administracion del agente) · 2 Capabilities y demands · 3 Pools ·
4 Workspace y limpieza · 5 Red, proxy y certificados · 6 Tareas, shells y cuando falla un step ·
7 Containers · 8 Escalado y aislamiento · 9 Diagnostico · 10 Timeouts · 11 Seguridad en el host
(lo que persiste, temporales, procesos, permisos; la checklist de seguridad completa esta en
security.md).
Para escribir un pipeline bastan 2, 4, 6, 10 y 11; 1, 3, 5 y 8 son de quien administra el agente.

Leyenda: ⚠️ = gotcha. **[NO CONFIRMADO]** = lo que no aparece en la documentación de
Learn consultada; se indica para no inventarlo.
**[OBSERVADO]** = comprobado en ejecuciones reales el 27/11/2026 (detalle en `docs/resultados-empiricos-2026-11-27.md` del repositorio de la skill). Es de ese día, esa organización y esa versión del agente: confirma o desmiente, no sustituye a la documentación. El agente propio de las pruebas: Ubuntu 24.04, agente
5.282.0, instalado como servicio; dos tandas (tres pipelines distintos uno tras otro, y después
dos pipelines y tres ejecuciones). Las pruebas con un secreto real del variable group y con
Docker se hicieron en agentes de Microsoft.

URLs base usadas (todas con `?view=azure-devops` o `?view=azure-pipelines`):

- AGENTS = https://learn.microsoft.com/azure/devops/pipelines/agents/agents
- LINUX = https://learn.microsoft.com/azure/devops/pipelines/agents/linux-agent
- WIN = https://learn.microsoft.com/azure/devops/pipelines/agents/windows-agent
- V4 = https://learn.microsoft.com/azure/devops/pipelines/agents/v4-agent
- V5 = https://learn.microsoft.com/azure/devops/pipelines/agents/v5-agent
- NODE = https://learn.microsoft.com/azure/devops/pipelines/agents/nodejs-runners
- POOLS = https://learn.microsoft.com/azure/devops/pipelines/agents/pools-queues
- DEMANDS = https://learn.microsoft.com/azure/devops/pipelines/yaml-schema/pool-demands
- AUTH = https://learn.microsoft.com/azure/devops/pipelines/agents/agent-authentication-options
- PROXY = https://learn.microsoft.com/azure/devops/pipelines/agents/proxy
- CERT = https://learn.microsoft.com/azure/devops/pipelines/agents/certificate
- JOBS = https://learn.microsoft.com/azure/devops/pipelines/process/phases
- CHECKOUT = https://learn.microsoft.com/azure/devops/pipelines/yaml-schema/steps-checkout
- SCRIPT = https://learn.microsoft.com/azure/devops/pipelines/yaml-schema/steps-script
- BASHSTEP = https://learn.microsoft.com/azure/devops/pipelines/yaml-schema/steps-bash
- BASH3 = https://learn.microsoft.com/azure/devops/pipelines/tasks/reference/bash-v3
- CMD2 = https://learn.microsoft.com/azure/devops/pipelines/tasks/reference/cmd-line-v2
- PS2 = https://learn.microsoft.com/azure/devops/pipelines/tasks/reference/powershell-v2
- XPLAT = https://learn.microsoft.com/azure/devops/pipelines/scripts/cross-platform-scripting
- USENODE = https://learn.microsoft.com/azure/devops/pipelines/tasks/reference/use-node-v1
- CONTAINER = https://learn.microsoft.com/azure/devops/pipelines/process/container-phases
- SERVICES = https://learn.microsoft.com/azure/devops/pipelines/process/service-containers
- VARS = https://learn.microsoft.com/azure/devops/pipelines/build/variables
- PARALLEL = https://learn.microsoft.com/azure/devops/pipelines/licensing/concurrent-jobs
- SECMISC = https://learn.microsoft.com/azure/devops/pipelines/security/misc
- SECOVR = https://learn.microsoft.com/azure/devops/pipelines/security/overview
- START = https://learn.microsoft.com/azure/devops/pipelines/troubleshooting/troubleshoot-start
- LOGS = https://learn.microsoft.com/azure/devops/pipelines/troubleshooting/review-logs
- ALLOW = https://learn.microsoft.com/azure/devops/organizations/security/allow-list-ip-url

---

## 1. Agentes: versiones, SO, instalación, servicio, autenticación y actualizaciones

### 1.1 Versiones del agente (v3 / v4 / v5)

- **v3** = .NET 6; **v4** = .NET 8 (publicado en octubre de 2024); **v5** = .NET 10 (se
  publica "en 2026"). La propia página de v4 ya dice: *"New versions of the v4 agent aren't
  published. Upgrade to the v5 agent"*. [V4] [V5]
- ⚠️ **La documentación de los agentes Linux y Windows sigue hablando de "4.x"**, pero
  la página V4 avisa de que ya no salen versiones nuevas de v4 y V5 dice "Only the 5.x agents get
  patches": en Services el vigente es v5 (v4 queda para Azure DevOps Server). Comprueba `Agent.Version`
  en Capabilities. [LINUX] [V4] [V5]
- El agente es autocontenido: **no hace falta instalar .NET**, y el .NET del agente **no**
  es el que compila tu código. [V4] [V5]
- Solo se soporta la versión más reciente del agente; las antiguas no reciben parches
  (salvo revisión caso a caso por clientes de Azure DevOps Server). [AGENTS] [V5]
- No se puede "quedar" en una versión antigua: algunas funciones nuevas exigen agente más
  nuevo y, si no hay agente compatible, el pipeline falla. [V4] [V5]

### 1.2 SO soportados

- **Linux (v5)**: Debian 13/12, RHEL 10/9/8, Ubuntu 25.10/24.04/22.04, Azure Linux 3.0, Oracle Linux 9/8.
  Ubuntu 20.04, Debian 11 y Azure Linux 2.0 solo los cubre v4. systemd: "Ubuntu 16 LTS or newer" y
  "Red Hat 7.1 or newer"; `svc.sh` es un script de ejemplo que Learn pide revisar. [V4] [V5] [LINUX]
- **Windows 10** 21H2/1809/1607 y **Windows 11** (v4: 23H2/22H2/21H2; v5: 26H1, 25H2,
  24H2, 23H2). ⚠️ **Windows 11 22H2 y 21H2 NO soportan v5** (.NET 10): un equipo
  en 22H2 se quedará atrás. [V4] [V5]
- ⚠️ **La autoactualización a v5 no comprueba si el SO soporta .NET 10**: en un SO no
  soportado la actualización puede fallar o el agente no arrancar después. Revisar el SO
  antes. Hay un script `FindAgentsNotCompatibleWithAgent` en el repo del agente. [V5]
- Requisitos comunes: **Git ≥ 2.9.0** (Linux; recomendada la última). En Linux,
  `./bin/installdependencies.sh` instala dependencias de .NET (⚠️ algunas vienen de
  terceros como `packages.efficios.com`, que deben ser alcanzables). [LINUX]
- Windows: PowerShell 3.0+ como prerequisito; Visual Studio Build Tools recomendado. [WIN]

### 1.3 Instalación como servicio en Linux (systemd)

```bash
cd /home/<usuario>/agent          # carpeta donde se descomprimió el agente
./config.sh                      # como el usuario que configura (no root)
sudo ./svc.sh install <usuario>   # usuario con el que correrá el servicio
sudo ./svc.sh start
sudo ./svc.sh status
sudo ./svc.sh stop && sudo ./svc.sh uninstall   # parar antes de desinstalar
```

- `svc.sh install [username]`: si no se pasa usuario, toma `$SUDO_USER` (el que lanzó
  `sudo`). Crea `/etc/systemd/system/vsts.agent.{org}.{agent-name}.service` desde la
  plantilla `./bin/vsts.agent.service.template`; el fichero `.service` del directorio del
  agente guarda el nombre de la unidad. [LINUX]
- ⚠️ **No se puede correr el servicio como `root`.** [LINUX]
- ⚠️ SELinux no es configuración soportada oficialmente; `svc.sh` da problemas. [LINUX]
- `svc.sh` usa `systemctl`, por eso exige `sudo`. Se puede usar otro mecanismo de servicio
  partiendo de la plantilla. [LINUX]
- Se pueden añadir comandos previos al arranque editando `runsvc.sh` (línea
  `# insert anything to setup env when running as a service`). [LINUX]
- Recomendado: **cgroups + `oom_score_adj` bajo** para que, con presión de memoria, Linux
  mate procesos del job antes que el del agente (si muere el agente no puede reportar
  estado ni logs). [LINUX]

### 1.4 Instalación como servicio en Windows

- Configurar desde **PowerShell elevado** (obligatorio si es servicio); **no** desde
  PowerShell ISE. ⚠️ **No configurar desde Git Bash / mintty** (incompatible con la E/S
  nativa de consola; el setup puede fallar). [WIN]
- ⚠️ Descomprimir en una ruta **sin espacios** (p. ej. `C:\agents`); descomprimir en
  Descargas u otras carpetas de usuario da problemas de permisos. Que la carpeta del agente
  solo la puedan editar administradores. [WIN]
- ⚠️ Si es servicio, el nombre de usuario de la cuenta debe tener **≤ 20 caracteres**. [WIN]
- Servicio visible en `services.msc` como "Azure Pipelines Agent (nombre)", "VSTS Agent
  (nombre)" o `vstsagent.(org).(nombre)`. ⚠️ **No cambiar la cuenta de inicio de sesión
  desde services.msc**: hay que reconfigurar el agente. [WIN]
- Cuenta recomendada en Windows: **Network Service o Local Service** (permisos
  restringidos, contraseña que no caduca) o **gMSA**. Una cuenta de dominio solo si los
  jobs necesitan autenticación Windows contra servicios externos (el agente corre con esa
  identidad). [AGENTS] [SECMISC]
- Flags desatendidos Windows: `--runAsService`, `--runAsAutoLogon`,
  `--windowsLogonAccount`, `--windowsLogonPassword` (no necesaria para gMSA ni cuentas
  integradas como `NT AUTHORITY\NETWORK SERVICE`), `--enableservicesidtypeunrestricted`,
  `--overwriteAutoLogon`, `--noRestart`. [WIN]
- SID de servicio por defecto `SERVICE_SID_TYPE_NONE`; opcional `UNRESTRICTED`. [WIN]
- **[NO CONFIRMADO en Learn]** que el valor por defecto del prompt de cuenta del servicio
  sea `NT AUTHORITY\NETWORK SERVICE` (es lo que propone `config.cmd`, pero la página no lo
  dice literalmente).

```powershell
$env:VSTS_AGENT_INPUT_TOKEN = $pat   # por entorno, no en argv: cualquier parametro admite VSTS_AGENT_INPUT_<NOMBRE>
.\config.cmd --unattended --url https://dev.azure.com/<org> --auth pat `
  --pool <pool> --agent <nombre> --runAsService `
  --windowsLogonAccount "NT AUTHORITY\NETWORK SERVICE"
```

### 1.5 Interactivo vs servicio (UI tests, navegadores)

- Recomendación: probar primero interactivo; en producción, **servicio** o **interactivo
  con autologon** (para que arranque solo tras reinicio). La autoactualización funciona
  mejor como servicio. [AGENTS]
- Los **tests de UI** (Selenium, Coded UI, Playwright con navegador visible) necesitan
  **sesión interactiva**: el navegador se abre en el contexto de la cuenta del agente.
  [AGENTS]
- Autologon: desactiva el salvapantallas; ⚠️ riesgo de seguridad (cualquiera con acceso
  físico usa esa cuenta) y algunas políticas de dominio lo impiden. [AGENTS]
- ⚠️ **Cerrar una sesión RDP bloquea la máquina** y los tests de UI fallan; desconectar con
  `%windir%\System32\tscon.exe 1 /dest:console`. [AGENTS]
- `run.cmd` / `run.sh` para interactivo; `--once` acepta un solo job y sale. [LINUX] [WIN]
- Troubleshooting de autologon: clave `VSTSAgent` en
  `HKEY_USERS\<sid>\SOFTWARE\Microsoft\Windows\CurrentVersion\Run`. [WIN]

### 1.6 Autenticación (solo para registrar)

| Método | Azure DevOps Services |
|---|---|
| PAT (scope **Agent Pools (read, manage)**) | Soportado |
| Service Principal (`--auth SP`, agente ≥ 3.227.1) | Soportado |
| Device code flow (`--auth AAD`) | Soportado |
| Integrated / Negotiate / Alternate | **No** soportados (solo Azure DevOps Server) |

- La credencial se usa **solo en el registro**; no se persiste ni se usa después. Tras
  registrarse, el agente descarga un *listener OAuth token* y, por job, un *job-specific
  OAuth token* de vida corta que descarta al terminar. [AUTH] [AGENTS]
- Para registrar hay que ser **Administrator** del pool (y administrador local de la
  máquina). [AGENTS]
- ⚠️ Buena práctica: la identidad que **registra** y la que **ejecuta** el agente deben ser
  distintas. [LINUX] [WIN]
- Comunicación: el agente **siempre inicia** la conexión (HTTPS long poll); no hace falta
  abrir puertos de entrada. Payload cifrado con par de claves asimétricas del agente.
  [AGENTS]
- ⚠️ Una variable de entorno puede sustituir cualquier parámetro: `VSTS_AGENT_INPUT_<NOMBRE>`
  (p. ej. `VSTS_AGENT_INPUT_TOKEN`). [LINUX] [WIN]

### 1.7 Reconfigurar, reemplazar, eliminar

- Eliminar: parar/desinstalar servicio → `./config.sh remove` (`.\config remove`) →
  reconfigurar. [LINUX] [WIN]
- ⚠️ Registrar con el **mismo nombre** pregunta si reemplazar; si dices `Y` y no retiras el
  viejo, *"after a few minutes of conflicts, one of the agents will shut down"*. `--replace`
  en desatendido. [LINUX] [WIN]
- ⚠️ `--work`: el directorio de trabajo **no debe compartirse** entre agentes. [LINUX]
- `--disableloguploads`: no sube logs de consola al servidor (quedan en disco). [LINUX]

### 1.8 Actualizaciones automáticas del agente

- Si la nueva versión solo cambia el **minor**, Azure Pipelines puede autoactualizar el
  agente; **activado por defecto**; se desactiva en **Agent pools → (pool) → Settings**
  ("Allow agents in this pool to automatically update"; en la API, `TaskAgentPool.autoUpdate`).
  [AGENTS]
- La actualización se solicita cuando una función de la plataforma o **una tarea del
  pipeline exige versión más nueva**. Se encola y corre al terminar el job en curso;
  descarga ~200 MB, descomprime y reinicia. [AGENTS]
- ⚠️ Con agente **interactivo** o con cambio de **major** puede hacer falta actualizar a
  mano: **Update all agents** en el pool, o `POST
  https://dev.azure.com/{org}/_apis/distributedtask/pools/{poolId}/messages?agentId={id}&api-version=6.0`
  (cuerpo vacío). [AGENTS]
- ⚠️ Si se desactiva la autoactualización y un pipeline necesita versión más nueva, *"that
  agent can't be used to schedule the pipeline"* → si no hay otro agente válido, el job
  falla. [V4] [V5]
- ⚠️ El agente Windows trae **su propio Git**; un `git config --system` se pierde porque
  el Git empaquetado se reemplaza en cada actualización. Usar `--global` del usuario del
  agente. [CERT]

### 1.9 `.env`, `.path` y variables del servicio

- **Linux**: al instalar el servicio se toma una **instantánea** de variables del usuario
  (PATH, LANG, JAVA_HOME, ANT_HOME, MYSQL_PATH...). Se guardan en **`.env`** y el PATH en
  **`.path`** en la raíz del agente. Para refrescar tras instalar software: [LINUX]

```bash
./env.sh              # regenera .env/.path con el entorno actual del shell
sudo ./svc.sh stop
sudo ./svc.sh start
```

- También se pueden editar `.env` / `.path` a mano. [LINUX]
- **Windows**: `.env` en la raíz del agente con líneas `NOMBRE=valor` y reiniciar el
  agente; sirve también para knobs como `System.PreferGitFromPath=true`. [WIN]
- ⚠️ **El PATH del servicio NO es el de tu shell interactivo**: es la foto de `.path` del
  momento de `svc.sh install` / `env.sh`. Instalar algo con `apt`/`sdkman`/`nvm` en
  `~/.bashrc` no lo pone en el PATH del servicio hasta regenerar `.path` y reiniciar.
  (Conclusión derivada de [LINUX].)

---

## 2. Capabilities y demands

- Capabilities = pares nombre/valor: **system** (detectadas por el agente: nombre de
  máquina, SO, software, **y todas las variables de entorno**) y **user** (añadidas a mano
  en la UI). [AGENTS]
- ⚠️ **Se capturan al arrancar el agente**: si cambia una variable de entorno o se instala
  software, **hay que reiniciar el agente** para que aparezca la capability; las tareas
  tampoco ven el cambio de entorno hasta entonces. [AGENTS] [LINUX] [WIN] [DEMANDS]
- ⚠️ Los valores almacenados como capabilities **se usan para fijar las variables de
  entorno** cuando corre el agente. `VSO_AGENT_IGNORE=VAR1,VAR2` excluye variables (Learn
  pone `PATH` como ejemplo a ignorar si instalas software). [AGENTS]
- Capabilities "de agente" sin sintaxis de variable: `Agent.Name`, `Agent.Version`,
  `Agent.ComputerName`, `Agent.HomeDirectory`, `Agent.OS`, `Agent.OSArchitecture`,
  `Agent.OSVersion` (solo Windows). [DEMANDS]
- Escaneo Linux (`NixCapabilitiesProvider`): `git`, `docker`, `java`, `JDK`, `maven`,
  `node.js`, `npm`, `python3`, `sh`, `curl`, `make`... Windows: scripts
  `Add-*Capabilities.ps1` (`java_{major}`, `jdk_{major}_x64`, `maven`, `MSBuild`,
  `VisualStudio_*`, `npm`, `docker`...). [DEMANDS]
- Ver capabilities: **Organization settings → Agent pools → pool → Agents → agente →
  Capabilities**; o `az pipelines agent show --include-capabilities`. [AGENTS]

### Sintaxis de demands

- Solo dos operaciones: **exists** y **equals** (`-equals`). Comparaciones **no sensibles a
  mayúsculas**. [DEMANDS]

```yaml
pool:
  name: Default
  demands:
  - docker                                 # exists
  - Agent.Name -equals <nombre-del-agente> # equals
  - Agent.OS -equals Linux                 # Linux | Windows_NT | Darwin
```

- Las tareas añaden demands implícitas (p. ej. VSBuild exige `msbuild` y `visualstudio`).
  Algunas tool installers **satisfacen** demands para tareas siguientes (UseNode@1 →
  `Node`, `npm`, `node.js`). [DEMANDS] [USENODE]
- ⚠️ Si ninguna capability casa, **el pipeline no arranca** (queda en cola); si solo casan
  agentes ocupados, se queda esperando hasta que uno quede libre. [START]
- ⚠️ No hay `-notequals`, ni comodines, ni comparación de versiones: solo exists/equals.
  [DEMANDS]
- ⚠️ **[NO CONFIRMADO]** un límite de tiempo documentado para un job que espera agente: Learn
  solo dice que el timeout del job **no cuenta** el tiempo en cola. Ver §10.

---

## 3. Pools y colas

- Pools **de organización** (registran agentes; los ven todos los proyectos que los
  referencien) vs **project agent pools** (la "cola" del proyecto que apunta a un pool de
  organización). [POOLS]
- **Auto-provision this agent pool in all projects** al crear el pool para que todos los
  proyectos tengan acceso. [POOLS]
- Roles en pool de **organización**: **Reader**, **Service Account** (puede crear project
  pools desde él), **Administrator** (registra/da de baja agentes, gestiona roles). Nodo
  **All agent pools** hereda a todos. [POOLS]
- Roles en pool de **proyecto**: **Reader**, **User** (usarlo al crear pipelines),
  **Administrator**. Por defecto Build Administrators, Release Administrators y Project
  Administrators son Administrator de "All agent pools". [POOLS]
- **Pipeline permissions** (solo YAML): abrir a todos los pipelines o restringir a
  pipelines concretos; si un YAML no autorizado lo referencia, se levanta una petición de
  autorización que aprueba un Administrator del pool. ⚠️ **No restringe pipelines
  clásicos.** [POOLS]
- **Maintenance job**: limpia directorios de trabajo y repos obsoletos por pool; se
  configura en **Organization settings → Agent pools → pool → Settings** (requiere
  permiso *Manage build queues*). ⚠️ **Si no programas ventana, no se ejecuta nunca.**
  ⚠️ Es **por pool, no por máquina**. ⚠️ Un maintenance job en cola espera **7 días**
  y luego falla (no configurable); distinto del *maintenance job timeout*. Historial en
  **Maintenance History**. [POOLS]
- **[NO CONFIRMADO]** en Learn el detalle de los campos del maintenance job (días a
  conservar, etc.): la página solo muestra una captura.
- **`pool: server`** = job agentless: no consume agente ni parallel job; solo tareas
  agentless (Delay, InvokeRESTAPI, ManualValidation, AzureFunction, Query Work Items...);
  **timeout por defecto 60 min, máximo 30 días**. [JOBS] [START]

```yaml
- job: Approve
  pool: server
  timeoutInMinutes: 4320
  steps:
  - task: ManualValidation@1
    inputs: { notifyUsers: '', instructions: 'Revisar' }
```

- Agente **offline**: el pool lo muestra en Agents (online/offline/en uso). Deshabilitar el
  agente en el pool antes de reiniciar la máquina y dejar que termine el job. [START]

---

## 4. Workspace y limpieza

- Estructura: `_work/<n>/` = `Pipeline.Workspace` / `Agent.BuildDirectory`, con
  `s` (fuentes, `Build.SourcesDirectory`), `b` (`Build.BinariesDirectory`), `a`
  (`Build.ArtifactStagingDirectory`), `TestResults` (`Common.TestResultsDirectory`).
  Con varios `checkout`, cada repo en una subcarpeta de `s/` con su nombre. [AGENTS]
- ⚠️ **En self-hosted solo `a` y `TestResults` se borran entre ejecuciones**; `s` y `b`
  persisten (builds incrementales, pero riesgo de suciedad: `target/`, `node_modules`,
  ficheros generados de un run anterior). [AGENTS] [JOBS]

```yaml
jobs:
- job: Build
  workspace:
    clean: all        # outputs = borra b | resources = borra s | all = borra Pipeline.Workspace
  steps:
  - checkout: self
    clean: true       # git clean -ffdx + git reset --hard HEAD antes del fetch
```

- `workspace.clean` **solo aplica a self-hosted**. [JOBS]
- `checkout.clean` sin fijar → toma el ajuste **Clean** de la UI del pipeline (Triggers →
  YAML → Get sources), que **por defecto es true**. [CHECKOUT] [JOBS]
- ⚠️ No limpiar **no garantiza** reencontrar las salidas: con varios agentes en el pool el
  siguiente job/run puede ir a otro agente. Solo hay garantía si un único agente cumple las
  demands. [JOBS]
- `Agent.TempDirectory` (`_work/_temp`) **se limpia tras cada job**. [VARS]
- `Agent.ToolsDirectory` (`_work/_tool`) lo usan las tool installer tasks (UseNode, Use
  Python Version...) para cambiar entre versiones y añadirlas al PATH; **persiste** entre
  runs en self-hosted (de ahí la "caché"). Learn remite a la *tool cache* de
  `azure-pipelines-tool-lib` para gestionarlo. [VARS] [USENODE]
- UseNode@1: *find, download, and cache* la versión pedida; `checkLatest: false`
  recomendado (si `true`, descarga cada vez). `nodejsMirror` para un mirror interno. [USENODE]
- `checkout.path`: raíz `$(Pipeline.Workspace)`; fuera del `_work` solo con la variable
  `AZP_AGENT_ALLOW_WORK_DIRECTORY_REPOSITORIES=true` y prefijo `../` (agente ≥ 3.230.0).
  [CHECKOUT]
- Shallow fetch: pipelines nuevos desde sprint 209 (sept. 2022) pueden tener **fetchDepth 1
  por defecto**; `fetchDepth: 0` = historia completa. **Sync tags** por defecto `false` en
  pipelines nuevos. [CHECKOUT]
- Disco: el maintenance job es la limpieza oficial; ⚠️ con varios pools en la misma
  máquina puede no bastar. [POOLS]

---

## 5. Red, proxy y certificados

### 5.1 Dominios/IPs de salida (organización `dev.azure.com`)

Mínimo para el agente (FAQ de [LINUX]/[WIN]):

```
https://dev.azure.com            https://*.dev.azure.com
https://login.microsoftonline.com https://management.core.windows.net
https://download.agent.dev.azure.com   (paquete del agente; sustituye al CDN de Edgio)
https://vssps.dev.azure.com      https://*.vssps.visualstudio.com
https://*.vsblob.visualstudio.com https://*.vstmr.visualstudio.com
https://*.blob.core.windows.net  https://*.vsassets.io
```

- IPv4 a permitir: `13.107.6.0/24`, `13.107.9.0/24`, `13.107.42.0/24`, `13.107.43.0/24`,
  `150.171.22.0/24`, `150.171.23.0/24`, `150.171.73.0/24`–`150.171.76.0/24`. [LINUX] [ALLOW]
- **Azure Artifacts** (feeds Maven/npm, y también el almacenamiento de artifacts):
  `https://*.blob.core.windows.net`, `https://*.visualstudio.com`,
  `https://*.dedup.microsoft.com`, más las IPs `Storage.{region}` del JSON de service
  tags. [ALLOW]
- ⚠️ El dominio antiguo de descarga del agente cambió (retirada de Edgio): permitir
  `*.dev.azure.com` o `download.agent.dev.azure.com`; si no, falla la autoactualización.
  [LINUX] [ALLOW]
- TFVC: `https://vstsagenttools.blob.core.windows.net/` para el plugin TEE. [LINUX]
- ⚠️ **[NO CONFIRMADO en Learn]** la lista exacta de dominios que usan Pipeline Artifacts
  y Pipeline Caching (dedup). Learn solo da `*.vsblob.visualstudio.com`,
  `*.blob.core.windows.net` y `*.dedup.microsoft.com`; un agente que se cuelga al descargar Pipeline
  Artifacts (`download: current`) suele tener bloqueado uno de esos.
- Puertos: **443** salida; **22** solo para Git por SSH (`ssh.dev.azure.com`). El agente no
  necesita puertos de entrada. [ALLOW] [AGENTS]

### 5.2 Proxy

```bash
read -rs VSTS_AGENT_INPUT_PROXYPASSWORD; export VSTS_AGENT_INPUT_PROXYPASSWORD   # no en argv ni en el historial
./config.sh --proxyurl http://proxy:8080 --proxyusername u
#           --usebasicauthforproxy   (si el proxy NTLM da 407 y admite Basic)
```

- La URL se guarda en **`.proxy`**; las credenciales cifradas (Linux: clave simétrica
  basada en machine ID; Windows: Credential Store). Exclusiones en **`.proxybypass`**
  (regex ECMAScript, una por línea, p. ej. `github\.com`). [PROXY]
- ⚠️ Windows: el Credential Store es **por usuario**: configurar el agente con el **mismo
  usuario** con el que correrá el servicio (nota histórica de la v2.122, sigue siendo la
  causa típica). [PROXY]
- El agente usa el proxy para hablar con Azure DevOps y para **checkout** y **Download
  Artifact** (embebidos en el agente). Expone el proxy a las tareas por variables de
  entorno, pero **cada tarea debe leerlo con `azure-pipelines-task-lib`**. [PROXY]
- ⚠️ **Muchas herramientas NO heredan el proxy del agente**: Learn cita `curl` y
  `dotnet`, que necesitan `http_proxy` etc. en la máquina. Por extensión (no lo cita Learn,
  pero aplica igual): `git` de tus scripts, `mvn` (`settings.xml`), `npm`, Python
  `urllib`/`requests` (en Windows `urllib` lee además el proxy de WinINET), Node. [PROXY]
- Bypass del proxy solo para el agente: aun así *"Your build pipeline and scripts must
  still handle bypassing your web proxy for each task and tool"*. [LINUX]
- Depuración HTTP: `VSTS_HTTP_PROXY=http://127.0.0.1:8888` (Fiddler/Charles) y
  `VSTS_AGENT_HTTPTRACE=true` (traza de cabeceras en el log de diagnóstico). Como servicio,
  ponerlas en `.env`. [LOGS]

### 5.3 Certificados TLS (CA interna / autofirmados)

- ⚠️ La página de certificados está etiquetada **solo para Azure DevOps Server**
  (servidor con certificado propio). Contra `dev.azure.com` (cert público) no hace falta
  nada; el problema aparece con **servicios internos** (análisis de código, repositorio de artefactos, APIs propias...) que
  llaman tus scripts. [CERT] [WIN]
- SO: instalar la CA en el almacén del SO (Linux: OpenSSL; Windows: almacén de
  certificados). `--sslcacert`, `--sslclientcert*` para certificados cliente;
  `--sslskipcertvalidation` existe pero **no recomendado**. [CERT]
- **Node.js** (el que usan las tareas) tiene **su propio almacén** (raíces Mozilla) → errores
  `unable to get local issuer certificate`, `SELF_SIGNED_CERT_IN_CHAIN`. Solución:
  `NODE_EXTRA_CA_CERTS=/ruta/ca.pem` (PEM Base64, no DER; varias CA concatenadas) como
  variable de entorno del SO / `.env`. [CERT]
- **Git del agente Windows**: `git config --global http."https://host/".sslCAInfo ca.pem`
  con el usuario del agente, o `--gituseschannel` al configurar (usa SChannel, ⚠️ más
  estricto con certs autofirmados). [CERT]
- **[NO CONFIRMADO en Learn]** (no aparece en las páginas de agentes): Java/Maven necesitan
  la CA en el truststore del JDK (`keytool -importcert -cacerts`); Python `requests` usa
  `REQUESTS_CA_BUNDLE` / certifi; `curl` de Git Bash trae su propio bundle. Son hechos de
  cada herramienta, no de Azure Pipelines.

---

## 6. Tareas y runtime de scripts

### 6.1 Node de las tareas

- El agente trae varias versiones de Node para los **handlers** de las tareas. ⚠️ **Node 6,
  10 y 16 se quitan de las versiones nuevas del agente desde el 24/11/2026** (un agente ya instalado
  los conserva hasta actualizarse); **Node 20** fin de soporte abril 2026,
  eliminación **1/2/2027**, y el paquete `pipelines-agent` **ya no incluye Node 20 desde la
  versión 283**; **Node 24** soportado hasta abril 2028. [NODE]
- Ajuste de organización **Restrict out of support Node.js versions in pipeline tasks**
  (Organization settings → Pipelines → Settings; requiere agente ≥ 4.278.0): fuerza
  tareas de Node 6/10/16 a correr con Node 24. Viene desactivado. En agente ≥ 5.283.0 aplica también a
  Node 20 y no hay fallback (si Node 24 no sirve, la tarea falla); en versiones anteriores cae a Node 20.
  Una ruta de Node configurada a mano manda sobre la selección del agente. [NODE]
- Afecta solo a tareas (`execution handler`), no a scripts que usan Node. Para tareas
  antiguas: `NodeTaskRunnerInstaller@0` o paquetes `vsts-agent-*` (con Node 6/10). [NODE]
- ⚠️ **El Node interno del agente no está en el PATH de tus scripts**: si un `script:`
  llama a `node`/`npm`, hay que instalarlo en la máquina o usar `UseNode@1` (lo descarga a
  `Agent.ToolsDirectory` y lo pone en el PATH). Learn lo deja implícito: UseNode@1 *"add it
  to the PATH"* y satisface la demand `node.js`. [USENODE]

```yaml
- task: UseNode@1
  inputs:
    version: '22.x'
    # nodejsMirror: 'https://mirror.interno/node/dist'
```

- `JavaToolInstaller@0/1`: JDK desde Azure Blob, **directorio local** (`LocalDirectory` con
  `.zip`/`.tar.gz`) o `PreInstalled` (⚠️ este último es para Microsoft-hosted); fija
  `JAVA_HOME`. [https://learn.microsoft.com/azure/devops/pipelines/tasks/reference/java-tool-installer-v0]

### 6.2 Qué shell usa cada keyword

| Keyword / tarea | Windows | Linux |
|---|---|---|
| `script:` (CmdLine@2) | **cmd.exe** | bash |
| `bash:` (Bash@3) | bash (ver ⚠️) | bash |
| `powershell:` (PowerShell@2) | **Windows PowerShell 5.1** (`powershell.exe`) | pwsh |
| `pwsh:` / `PowerShell@2` + `pwsh: true` | `pwsh.exe` del PATH | pwsh |

Fuentes: [SCRIPT] [CMD2] [BASHSTEP] [BASH3] [PS2]

- ⚠️ **`bash:` en Windows**: Bash@3 dice *"On a Windows host this runs bash from the WSL
  default distribution. WSL must be installed and the user that the agent runs as must
  have a distribution setup"* (y que en clásicos usa Git Bash), pero la misma página dice
  *"The Bash task will find the first Bash implementation on your system. Running ... `where
  bash` on Windows will give you an idea of which one it will select"*, y [XPLAT] dice que
  Windows puede usar **Git Bash o WSL**. Conclusión práctica: gana el primer `bash.exe` del
  PATH del agente; si `C:\Windows\System32\bash.exe` (lanzador de WSL) va antes que Git
  Bash, se ejecuta en WSL. Verificar con `where bash` desde la cuenta del agente.
- ⚠️ **`script:` en Windows es un `.cmd` temporal**: llamar a otro batch sin `call`
  termina el script ahí. `npm` y todo lo instalado con `npm install -g` son batch →
  **`call npm ...`**. [CMD2]
- ⚠️ Windows PowerShell lanzado desde un agente que corre bajo PowerShell Core hereda
  `PSModulePath` y falla con `Error in TypeData "System.Security.AccessControl.ObjectSecurity"`;
  arreglo: variable `AZP_AGENT_CLEANUP_PSMODULES_IN_POWERSHELL: "true"`. [WIN]
- Git en Windows: el agente usa **su Git empaquetado**; para el del sistema,
  `System.PreferGitFromPath=true` (variable del pipeline o `.env`). [WIN]

### 6.3 Cuándo falla un step

- **PowerShell@2**:
  - `errorActionPreference` por defecto **`stop`** (antepone `$ErrorActionPreference =
    'stop'`): un error de cmdlet no terminante pasa a terminante y falla el step. [PS2]
  - `ignoreLASTEXITCODE` por defecto **false** → se **añade al final** del script
    `if ((Test-Path -LiteralPath variable:\LASTEXITCODE)) { exit $LASTEXITCODE }`. [PS2]
  - ⚠️ Consecuencia: **solo el `$LASTEXITCODE` del ÚLTIMO binario nativo** decide; un
    `mvn` o `git` que falla a mitad de script **no** para el step si después corre otro
    nativo que sale con 0 (`ErrorActionPreference=Stop` no afecta a exit codes nativos en
    PowerShell 5.1). Comprobar `$LASTEXITCODE` tras cada nativo:

```powershell
mvn -B verify
if ($LASTEXITCODE -ne 0) { Write-Host "##vso[task.logissue type=error]mvn fallo"; exit $LASTEXITCODE }
```

  - `failOnStderr` false por defecto: con `true` falla si algo escribe en stderr (⚠️ muchas
    herramientas escriben progreso en stderr). [PS2]
  - Script inline máx. **20.000 caracteres**. [PS2]
  - ⚠️ PowerShell recorta mensajes de error y puede **exponer parte de un secreto** que
    aparezca en una línea de código del error. [PS2]
- **Bash@3 / `bash:` / `script:` (Linux)**: `failOnStderr` false por defecto; el resto
  depende del código de salida. ⚠️ El script **no** se ejecuta con `set -e`. Learn no lo
  dice (ni Bash@3, ni `steps.bash`, ni CmdLine@2), pero sí el código de la tarea
  (`BashV3/bash.ts`: escribe el script en `Agent.TempDirectory` y lanza `bash <fichero>`
  sin opciones). **[OBSERVADO]**: `./compilar.sh` (falla) seguido de `./publicar.sh`
  imprimió `PUBLICADO` y el step terminó en verde; con `set -euo pipefail` se detuvo con
  «Bash exited with code '1'». El step falla solo si el script termina con código ≠ 0, que
  sin `set -e` es el de su **último** comando (o si `failOnStderr` es `true` y algo escribe
  en stderr). **[OBSERVADO]**: `exit 3` → «Bash exited with code '3'»; stderr sin
  `failOnStderr` → verde; con él → «Bash wrote one or more lines to the standard error stream».
  Poner `set -euo pipefail` explícito [BASH001 del comprobador]. Límites de `-e`: ignora
  el fallo de un comando usado como condición de `if`/`while` o seguido de `&&`/`||`, y
  no detecta una macro `$(x)` sin resolver usada como argumento (bash dice `x: command
  not found` y sigue: el fallo de una sustitución de comando dentro de los argumentos de
  otro comando no cuenta; en una asignación `V=$(x)` sí detiene el script, con 127). [BASH3] [CMD2]
- Bash@3 invoca bash **no interactivo y no login**: no lee `~/.bashrc` ni `~/.profile`
  salvo que se fije `BASH_ENV` (variable, `env:` o input `bashEnvValue`). ⚠️ Por eso lo
  que añade `nvm`/`sdkman` en `.bashrc` no existe en los steps. [BASH3]
- Scripts `.sh` del repo deben ser ejecutables (`chmod +x`); si no, la tarea avisa y los
  ejecuta con `source`. [BASH3]
- ⚠️ `set -x` + `echo "##vso[task.setvariable ...]"` → el agente ve el comando dos veces y
  el valor queda con una `'` al final; usar `set +x` alrededor. [https://learn.microsoft.com/azure/devops/pipelines/troubleshooting/troubleshooting#common-issues]
- Secretos: **no se mapean automáticamente** como variables de entorno; pasarlos con
  `env:`. [BASH3]

---

## 7. Containers en self-hosted

- Requisitos de **container jobs**: pipeline YAML; agente **Windows o Ubuntu** (macOS no);
  **Docker instalado con permiso del usuario del agente sobre el daemon**; agente
  corriendo en el host (⚠️ **no** dentro de un contenedor: no hay contenedores anidados).
  [CONTAINER]
- Contenedor Linux: con bash, basado en **glibc** (Alpine/musl requiere Node propio y la
  etiqueta `com.azure.dev.pipelines.agent.handler.node.path`), **sin `ENTRYPOINT`**,
  `USER` con acceso a `groupadd` sin `sudo`; el agente inyecta su Node. [CONTAINER]
- Windows: Windows Server ≥ 1803 y **kernel de host y contenedor iguales**. [CONTAINER]
- ⚠️ **Desde el agente 5.279.0 el socket `/var/run/docker.sock` ya NO se monta** en el
  contenedor del job por defecto; `mapDockerSocket: true` en el recurso container para
  docker-in-container (⚠️ equivale a root en el host). Mitigación temporal en el host:
  `AZP_AGENT_DEFAULT_MAP_DOCKER_SOCKET_TO_FALSE=false`. [CONTAINER]
- ⚠️ Varios agentes en el mismo host con container jobs: comparten el config de Docker y un
  job puede hacer *logout* del registro que usa otro → `export DOCKER_CONFIG=./.docker` en
  el `runsvc.sh` de cada agente. [CONTAINER]
- **Service containers**: deben definir `CMD` o `ENTRYPOINT`; en jobs no-container se
  accede por `localhost` y hay que publicar `ports` (puerto aleatorio en
  `agent.services.<svc>.ports.<port>`). Learn los documenta con pools hosted; en
  self-hosted requieren igualmente Docker en el agente. [SERVICES]
- Docker build en self-hosted: Docker instalado y daemon corriendo (o `DockerInstaller@0`).
  [https://learn.microsoft.com/azure/devops/pipelines/ecosystems/containers/build-image]

---

## 8. Escalado, coste y aislamiento

- **Un agente ejecuta un job a la vez.** Para paralelo: más agentes + parallel jobs
  suficientes. [AGENTS] [JOBS]
- Varios agentes por máquina: posible, pero ⚠️ Microsoft *"strongly recommend"* uno por
  máquina; riesgos: disco/IO, herramientas "singleton" compartidas (p. ej. caché npm/`.m2`
  actualizada por un build mientras otro la usa). [AGENTS]
- **Parallel jobs self-hosted** (proyectos privados): **1 gratis** + **1 por cada
  suscriptor Visual Studio Enterprise activo** miembro de la organización; **sin límite de
  tiempo**; se paga por jobs simultáneos, no por agentes registrados (registrar agentes es
  gratis). [PARALLEL]
- Mensaje de cola por concurrencia: *"The agent request is not running because all
  potential agents are running other requests. Current position in queue: N"*. Ver en
  Project settings → Parallel jobs → View in-progress jobs. [START]
- Server jobs y esperas de aprobación **no** consumen parallel job. [START]
- Alternativas (solo comparación): **VMSS agents** (autoescalado; muestrea cada 5 minutos y Learn pide
  contar 20 minutos por paso de escalado) y **Managed DevOps Pools** (evolución de VMSS, servicio gestionado en Azure;
  sus agentes cuentan como **self-hosted parallel jobs**). [AGENTS]
  [https://learn.microsoft.com/azure/devops/managed-devops-pools/pricing]

### Seguridad

- El agente *"is a software product designed to execute code it downloads from external
  sources"* → objetivo de RCE. Restringir la carpeta del agente a admins de DevOps y al
  usuario del agente (contiene secretos y logs). [LINUX] [WIN]
- **Cuenta de baja privilegio**: Windows → Network Service / Local Service / gMSA; Linux →
  usuario dedicado no root **sin sudo**. ⚠️ No ejecutar el agente con una identidad Entra
  con acceso directo a Azure DevOps (podría usar la API sin el token del job); ojo con
  *Project Collection Service Accounts*, que hereda *Project Collection Administrators*.
  [SECMISC] [SECOVR]
- Pools separados por proyecto (evitar movimiento lateral) y pools separados para
  producción / cargas sensibles. Firewalls restrictivos y agentes actualizados. [SECOVR]
- ⚠️ **PRs de forks**: no compilarlos en self-hosted (código externo dentro de la red
  corporativa); no dar secretos a builds de forks. Para Azure Repos interno aplica lo mismo
  a ramas de usuarios: quien tiene *Create Branch* puede introducir YAML que corre en tus
  agentes. [SECMISC]
- ⚠️ **`persistCredentials: true`** deja el OAuth token del job en el `.git/config` tras el
  checkout (necesario para `git push` en el job). Por defecto **no** se deja. En
  self-hosted el workspace persiste: limpiar o confiar en que el token es de vida corta.
  [CHECKOUT] [AGENTS]
- El token del job (`System.AccessToken`) hay que mapearlo explícitamente con `env:`. [JOBS]

---

## 9. Diagnóstico

- **Logs en `_diag`** del agente: `agent_<fecha>-utc.log` (dos tipos: el de `config` —
  con `Adding Command: configure` — y el de `run`, que ⚠️ no se puede abrir hasta que el
  proceso termina) y `worker_<fecha>-utc_<pid>.log` (uno por job). Ambos muestran cómo se
  detectaron las capabilities. [LOGS]
- Dentro de los logs de diagnóstico del run: **`environment.txt`** y **`capabilities.txt`**.
  [LOGS]
- **`System.Debug: true`** (o "Enable system diagnostics" al lanzar): logs verbosos +
  métricas `Agent environment resources - Disk ... Memory ... CPU` por step; activa
  también `Agent.Diagnostic` (diagnóstico de red en self-hosted: `Agent.*`,
  `environment.txt`, `BrokenPackages.*`...). [LOGS]
- `./run.sh --diagnostics` / `.\run --diagnostics`: batería de diagnóstico (agente ≥
  2.165.0). [LINUX] [WIN]
- Capabilities visibles en **Organization settings → Agent pools → pool → Agents → agente
  → Capabilities**. [AGENTS]
- **Job en cola que no arranca** (checklist de Learn): parallel jobs agotados; todos los
  agentes ocupados; **demands sin agente que las cumpla**; esperando aprobación; incidencia
  del servicio (status.dev.azure.com). [START]
- **"No agent found in pool ... which satisfies the specified demands"**: el texto exacto
  **[NO CONFIRMADO]** en Learn, pero la causa documentada es demands ≠ capabilities
  (revisar mayúsculas no importa; sí el nombre exacto y que el agente se reiniciara tras
  instalar el software). [START] [DEMANDS]
- **Agente pierde comunicación**: *"The job has been abandoned because agent did not renew
  the lock. Ensure agent is running, not sleeping, and has not lost communication with the
  service."* → desactivar actualizaciones automáticas del SO / reinicios, suspensión, live
  migration de VMs; vigilar recursos; comprobar proxy. ⚠️ **Muy relevante para agentes en
  PCs de desarrollo** (suspensión, apagado, Windows Update). [START]
- **"The agent did not connect within the alloted time"**: **[NO CONFIRMADO]**, no aparece
  en Learn (los resultados lo asocian a Managed DevOps Pools / VMSS, `ProvisioningTimeOut`).
- **Disco lleno**: maintenance job programado + `workspace.clean`; métricas de disco con
  `System.Debug`. [POOLS] [LOGS]
- **Procesos huérfanos / cancelación**: al cancelar, el agente envía SIGINT → (7,5 s)
  SIGTERM → (2,5 s) SIGKILL en Linux; Ctrl+C → Ctrl+Break → `Process.Kill` en Windows;
  ~10 s en total. ⚠️ Procesos en segundo plano lanzados por un step (daemons, `nohup`,
  Gradle/Maven daemons): Learn no dice que se maten. **[OBSERVADO]** (agente 5.282.0):
  al acabar el job, el agente termina los procesos que conservan en su entorno la variable
  `VSTS_PROCESS_LOOKUP_ID`, también los desligados con `setsid`; uno lanzado **sin** esa
  variable sobrevivió y seguía vivo en el job de otro pipeline (detalle en §11.4). Mata
  explícitamente con `condition: always()` lo que no la hereda: contenedores
  (`docker run -d`), servicios y lo que arranque otro demonio. [AGENTS]
- Logs propios: `##vso[task.uploadfile]<ruta>` o `PublishPipelineArtifact@1`. [LOGS]

---

## 10. Timeouts

- `timeoutInMinutes` del job: **por defecto 60 min si no se especifica** (⚠️ también en
  self-hosted). **[OBSERVADO]**: un job de agente sin `timeoutInMinutes` que dormía 70 min
  se canceló a los 60 («The job running on agent … ran longer than the maximum time of 60
  minutes»); era un agente de Microsoft del nivel gratuito, donde 60 min es además el tope,
  así que esa prueba no separa el valor por defecto del tope. La que sí lo separa: un job
  agentless (tope de 30 días) sin `timeoutInMinutes` terminó como **failed** a los 60 min
  exactos. Con `timeoutInMinutes: 1`, cancelado al minuto con el mismo mensaje. `0` = máximo: **"Forever on self-hosted agents"**; 360 min hosted
  público (caso en extinción: ya no se pueden crear proyectos públicos, [HOSTED]); 60 min hosted privado sin pagar (360 si es parallel job de pago). [JOBS]
  [PARALLEL]
- ⚠️ El timeout **empieza cuando el job empieza a correr**: *"It doesn't include the time
  the job is queued or is waiting for an agent."* [JOBS]
- `cancelTimeoutInMinutes`: por defecto 5, rango 1–35790. [JOBS]
- `timeoutInMinutes` por step existe, pero gana el del job si vence antes. [SCRIPT]
- Agentless (`pool: server`): por defecto 60 min, máximo 30 días. [JOBS]
- Maintenance job en cola: 7 días fijos. [POOLS]
- ⚠️ **[NO CONFIRMADO en Learn]** cuánto puede esperar en cola un job sin agente antes de
  cancelarse: la documentación no da cifra. En la práctica queda "queued" mucho tiempo
  (hasta que aparece un agente o alguien lo cancela).

```yaml
jobs:
- job: NightlyBuild
  timeoutInMinutes: 0          # self-hosted: sin límite (cuidado: un cuelgue bloquea el agente)
  cancelTimeoutInMinutes: 10
  pool:
    name: <pool>
    demands: Agent.Name -equals <agente>
```

---

## 11. Seguridad en el host del agente (usuario de servicio compartido)

Contexto: un único usuario de servicio para **todos** los pipelines que caen en
el agente, con workspace persistente. Todo lo que un job escriba fuera de `_work/<n>` con
ese usuario lo puede leer y modificar el siguiente job, **de cualquier pipeline y proyecto**
que use el pool.

URLs adicionales de esta sección:

- GITCMD = https://learn.microsoft.com/azure/devops/pipelines/scripts/git-commands
- SECFILE = https://learn.microsoft.com/azure/devops/pipelines/tasks/reference/download-secure-file-v1
- SECVARS = https://learn.microsoft.com/azure/devops/pipelines/process/set-secret-variables
- SECRETS = https://learn.microsoft.com/azure/devops/pipelines/security/secrets
- VMSS = https://learn.microsoft.com/azure/devops/pipelines/agents/scale-set-agents
- MDPSCALE = https://learn.microsoft.com/azure/devops/managed-devops-pools/configure-scaling

Etiqueta extra: **[PRÁCTICA GENERAL, no doc de MS]** = práctica estándar de Linux que
Microsoft Learn no cubre.

### 11.1 Qué persiste entre jobs y pipelines

| Ubicación | ¿Persiste? | Fuente |
|---|---|---|
| `_work/<n>/s` (fuentes) y `_work/<n>/b` (binarios) | **Sí**, salvo `workspace.clean` / `checkout.clean` | [AGENTS] [JOBS] |
| `_work/<n>/a` y `_work/<n>/TestResults` | No: se borran y recrean antes de cada build | [JOBS]. **[OBSERVADO]**: una marca dejada en `a` y en `TestResults` no estaba en la ejecución siguiente del mismo pipeline; la dejada en `b` y en `s` sí (con `checkout: none`) |
| `_work/_temp` (`Agent.TempDirectory`) | No: *"cleaned after each pipeline job"* | [VARS] |
| `_work/_tool` (`Agent.ToolsDirectory`) | **Sí** (caché de tool installers) | [VARS] |
| Fichero de `DownloadSecureFile@1` (en `Agent.TempDirectory`) | No: borrado al acabar el job, *"whether it succeeds, fails, or is canceled"* | [SECFILE] |
| `.git/config` del repo en `s/` (cambios locales de `git config`, ramas locales) | **Sí**: *"The build pipeline doesn't automatically clean up ... undoing local `git config` changes"* | [GITCMD] |
| HOME del usuario del agente: `~/.m2`, `~/.npmrc`, `~/.gitconfig`, `~/.git-credentials`, `~/.netrc`, `~/.docker/config.json`, `~/.azure`, `~/.config`, `~/.cache` | **Sí**: el agente no los toca | Learn solo dice que *"machine-level caches and configuration persist from run to run"* [AGENTS]. **[OBSERVADO]**: un fichero de marca escrito por un pipeline en el HOME seguía allí para otro pipeline distinto. Con Docker solo se probó en un agente de Microsoft: un `docker login` real dejó la credencial en `~/.docker/config.json`, y seguía allí en el step siguiente |
| `/tmp`, `/var/tmp` | **Sí** (hasta reinicio / `systemd-tmpfiles`) | **[OBSERVADO]** en `/tmp`: seguía allí para otro pipeline. `/var/tmp`: **[PRÁCTICA GENERAL, no doc de MS]** |
| Procesos lanzados en segundo plano por un step | **No**, si conservan `VSTS_PROCESS_LOOKUP_ID` en su entorno (`nohup … &`, `setsid …`); **sí**, si se lanzan sin ella (ver 11.4) | **[OBSERVADO]**; sin documentar |

- **[OBSERVADO]** Las filas de `_work/_temp` y `_work/<n>`: lo que un pipeline dejó en
  `Agent.TempDirectory` no estaba para el pipeline siguiente; lo que dejó en su `_work/<n>`
  lo reencontró en su siguiente run, y **otro pipeline pudo ver y leer esa carpeta de trabajo
  ajena** (mismo usuario del servicio). Un workspace con secretos o con el código de otro
  equipo es legible por cualquier pipeline del agente.
- **[OBSERVADO]** Un pipeline nuevo que nombra el pool no arranca hasta que se autoriza en
  ese pool (`Checkpoint.Authorization`): los *pipeline permissions* del pool son la barrera
  que decide quién comparte usuario y disco con quién.

- ⚠️ **`Agent.TempDirectory` al cancelar**: Learn dice que se limpia "after each pipeline
  job" sin precisar el caso de cancelación ni de caída del agente; solo `DownloadSecureFile`
  promete explícitamente el borrado también al cancelar. **[NO CONFIRMADO]** para el resto
  de ficheros de `_temp` (p. ej. si el agente muere o la máquina se apaga a mitad de job).
  [VARS] [SECFILE]
- ⚠️ **`DownloadSecureFile@1` se ejecuta al principio de su stage**, esté donde esté en el
  job; el fichero vive en `$(Agent.TempDirectory)` y su ruta en
  `$(<name>.secureFilePath)`. Durante todo el job está en disco, legible por el usuario del agente.
  [SECFILE]
- ⚠️ El ejemplo oficial de `DownloadSecureFile@1` en Linux hace `sudo chmod a+r` y un
  enlace en `/etc/ssl/certs` → **requiere sudo** (choca con la recomendación de no darlo) y
  el enlace queda colgando cuando se borra el fichero. [SECFILE]
- **`persistCredentials`**: `true` deja el OAuth token del job en el Git config tras el
  fetch; por defecto **no** se deja. [CHECKOUT] Que el checkout lo guarda como
  `http.<url>.extraheader` y que el *post-job* lo retira: **[NO CONFIRMADO en Learn]**
  (Learn usa `extraheader` en otros ejemplos de autenticación, pero no describe el
  mecanismo del checkout ni su limpieza). Mitigación razonable: el token es de vida corta
  (expira con el job [AUTH, nota sobre OAuth por build]); aun así, un proceso del mismo
  usuario puede leer `.git/config` mientras el job corre.
- ⚠️ Un script que haga `git config --global ...` o `git credential approve` escribe en
  `~/.gitconfig` / `~/.git-credentials` del usuario del agente y **lo hereda el siguiente pipeline**.
  Preferir la cabecera por comando frente a la configuración global, y por **entorno**, no
  con `git -c http.<url>.extraheader="AUTHORIZATION: bearer $TOKEN"`, que deja el token en
  argv: `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.extraheader
  GIT_CONFIG_VALUE_0="AUTHORIZATION: bearer $TOKEN" git fetch ...` (`security.md` §8).
  [GITCMD] + **[PRÁCTICA GENERAL, no doc de MS]**
- ⚠️ Mismo patrón con `docker login` (`~/.docker/config.json`), `az login` (`~/.azure`),
  `npm login` (`~/.npmrc`), `mvn` (`~/.m2/settings.xml`): credenciales que sobreviven al
  job y que lee cualquier otro pipeline del agente. Usar ficheros de config por job bajo
  `$(Agent.TempDirectory)` (`DOCKER_CONFIG`, `AZURE_CONFIG_DIR`, `NPM_CONFIG_USERCONFIG`,
  `mvn -s`) y borrarlos. **[PRÁCTICA GENERAL, no doc de MS]** (la variable `DOCKER_CONFIG`
  por agente sí aparece en [CONTAINER] para otro fin).
- ⚠️ `~/.m2/repository` compartido: un pipeline puede **envenenar** artefactos (p. ej. un
  `SNAPSHOT` instalado con `mvn install`) que luego consume otro pipeline. Learn solo
  advierte de herramientas "singleton" compartidas entre agentes de la misma máquina
  [AGENTS]; el riesgo de envenenamiento es **[PRÁCTICA GENERAL, no doc de MS]**.

### 11.2 Ficheros temporales y secretos en procesos

- Learn: **"Never pass secrets on the command line"** (*"Some operating systems log command
  line arguments"*); mapearlos a **variables de entorno** con `env:`. Los secretos **no** se
  exportan solos al entorno. El enmascarado de logs es *best effort*: no enmascara
  subcadenas ni partes de datos estructurados (JSON); `##vso[task.setsecret]` para valores
  derivados (p. ej. base64), solo de ahí en adelante. [SECVARS] [SECRETS]
  [https://learn.microsoft.com/azure/devops/pipelines/scripts/logging-commands]
- Learn: *"Avoid echoing secrets to the console, using them in command line parameters, or
  logging them to files."* [SECMISC]
- ⚠️ `$(miSecreto)` dentro de un `script:`/`bash:` inline se **sustituye en el texto del
  script antes de ejecutarlo** (macro syntax se procesa antes de la tarea [XPLAT]); como el
  script inline se escribe a un fichero temporal (Learn lo dice de CmdLine en Windows:
  *"puts your inline script contents into a temporary batch file"* [CMD2]), el secreto queda
  **en claro en disco** mientras corre el step. Usar `env:` y `$VAR` dentro del script.
  En Linux no lo dice Learn, pero sí el código de `BashV3` y la prueba. **[OBSERVADO]**:
  en un agente de Microsoft, `grep` del secreto en `$AGENT_TEMPDIRECTORY/*.sh` encontró el
  script temporal de la tarea (`/home/vsts/work/_temp/<uuid>.sh`) con la contraseña ya
  sustituida, y `ps -eo args` mostró el proceso con la contraseña en sus argumentos.
- Linux — **[PRÁCTICA GENERAL, no doc de MS]**:
  - `/proc/<pid>/cmdline` (y por tanto `ps aux`) lo puede leer **cualquier usuario** de la
    máquina, salvo `/proc` montado con `hidepid=2`. Un secreto en argv lo ve todo el mundo.
  - `/proc/<pid>/environ` solo lo leen el **mismo usuario** y root. Las
    variables de entorno protegen frente a otros usuarios, **no** frente a otros jobs del
    mismo usuario (p. ej. un proceso huérfano de otro pipeline).
  - `/tmp` es común a todos los usuarios; con `umask 022` (por defecto) los ficheros se
    crean `644`, legibles por todos. Nombres fijos en `/tmp` permiten ataques de symlink.
  - Patrón seguro para ficheros con secretos:

```bash
set -euo pipefail
umask 077                                    # ficheros 600, directorios 700
tmpdir="$(mktemp -d "${AGENT_TEMPDIRECTORY}/sec.XXXXXX")"
trap 'rm -rf "$tmpdir"' EXIT                 # se ejecuta también si falla el script
printf 'Authorization: Bearer %s\n' "$MI_TOKEN" > "$tmpdir/header"   # MI_TOKEN viene de env:, no de argv
curl --fail -H @"$tmpdir/header" https://interno/...   # cabecera desde fichero, no en argv
```

  - ⚠️ `trap EXIT` no corre si el proceso recibe **SIGKILL** (la cancelación acaba en
    SIGKILL a los ~10 s [AGENTS]); por eso el fichero debe ir bajo `Agent.TempDirectory`,
    que el agente limpia al acabar el job, y no en `/tmp`.
  - `curl -u user:pass`, `mysql -pXXX`, `sshpass -p`, `git clone https://user:${TOKEN}@...`
    exponen el secreto en argv; usar `--config`/ficheros, `-H @fichero`, `MYSQL_PWD`,
    `extraheader` vía `GIT_CONFIG_*` env, etc.

### 11.3 `.env`, capabilities y logs `_diag`

- ⚠️ **No poner secretos en el `.env` del agente**: Learn dice que **todas las variables de
  entorno se convierten en capabilities del sistema** [AGENTS], y las capabilities se
  muestran en **Organization settings → Agent pools → Agents → Capabilities** (y por API
  `az pipelines agent show --include-capabilities`) a cualquiera con rol Reader en el pool.
  Para excluir una variable: `VSO_AGENT_IGNORE=VAR1,VAR2`. [AGENTS] (Que el `.env` se vea
  como capability es inferencia directa de que se carga como entorno del agente [LINUX].)
- Además los valores de capabilities **se reinyectan como entorno** en todos los jobs:
  cualquier variable del `.env` la ve **cualquier pipeline** del agente. [AGENTS]
- `.proxy` guarda URL; las credenciales del proxy van cifradas con clave derivada del
  machine ID (Linux), no en claro. [PROXY] ⚠️ Esa clave es local: quien sea el usuario del agente o root
  en la máquina puede, en principio, descifrarlas (**[PRÁCTICA GENERAL, no doc de MS]**).
  Por eso Learn insiste en restringir la carpeta del agente: *"contain secrets that could
  be decrypted or exfiltrated"*. [LINUX]
- Logs `_diag`: `Agent_*.log` y `Worker_*.log` registran configuración, capabilities,
  ejecución de jobs; Learn advierte que las **trazas HTTP** (`VSTS_AGENT_HTTPTRACE`)
  *"can contain passwords and other secrets"*. [LOGS] Que los `Worker_*.log` normales
  contengan valores de variables/secretos: **[NO CONFIRMADO]** (el agente enmascara secretos,
  pero best effort). Tratar `_diag` como sensible: permisos 700 para el usuario del agente, y no
  subirlo a tickets públicos.
- Retención de `_diag`: **[NO CONFIRMADO]** en Learn (no documenta rotación ni retención).
  Rotación con `logrotate` o un cron que borre logs de > N días es **[PRÁCTICA GENERAL, no
  doc de MS]**. Excluir `_diag`, `_work` y la carpeta del agente del antivirus/escáneres en
  tiempo real lo recomienda Learn por rendimiento
  [https://learn.microsoft.com/azure/devops/pipelines/troubleshooting/troubleshooting#common-issues].
- `--disableloguploads` evita subir la consola al servidor (queda solo en disco del
  agente): útil para logs sensibles, pero concentra el riesgo en el host. [LINUX]

### 11.4 Aislamiento

- **Varios agentes en una máquina**: Learn lo desaconseja (*"strongly recommend ... only one
  agent per machine"*) por rendimiento y herramientas compartidas [AGENTS]. Si comparten
  usuario, comparten `~` y todo lo de 11.1. Si se hace: **un usuario Linux por agente** y
  `--work` propio (el work dir *"should not be shared between multiple agents"* [LINUX]).
  El usuario por agente es **[PRÁCTICA GENERAL, no doc de MS]**.
- **Procesos huérfanos**: Learn solo documenta la secuencia de cancelación del **proceso del
  step** (SIGINT → 7,5 s → SIGTERM → 2,5 s → SIGKILL) [AGENTS] y que MSBuild deja nodos vivos
  si no se pasa `/nodeReuse:false`
  [https://learn.microsoft.com/azure/devops/pipelines/troubleshooting/troubleshooting#common-issues].
  Si el agente mata el **árbol completo** o los procesos desacoplados (`nohup`, `setsid`,
  daemons de Gradle/Maven, `docker run -d`) al final del job: no está en Learn.
  **[OBSERVADO]** en el agente 5.282.0 (Ubuntu 24.04), tres procesos lanzados por un step y
  comprobados desde el job de **otro** pipeline:

  | Cómo se lanzó | En el job siguiente |
  |---|---|
  | `nohup sleep … &` | Ya no existe |
  | `setsid nohup sleep … &` (sesión propia) | Ya no existe |
  | `env -u VSTS_PROCESS_LOOKUP_ID setsid nohup sleep … &` | **Sigue vivo** |

  El step tiene `VSTS_PROCESS_LOOKUP_ID` en su entorno y el agente localiza por ella lo que
  debe terminar: desligarse del terminal o de la sesión no basta para sobrevivir, pero perder
  la variable sí. Coincide con lo que describe el repo del agente en GitHub (limpieza por
  `VSTS_PROCESS_LOOKUP_ID`, variable `process.clean`); no está en Learn. No se probó con
  contenedores (el agente de la prueba no tenía Docker): un `docker run -d` lo arranca el
  demonio de Docker, que no hereda el entorno del step. Práctica: matar explícitamente en un step `condition: always()`, y
  poner el servicio en un cgroup (systemd `KillMode=control-group` mata todo al parar el
  servicio, no al acabar cada job) — **[PRÁCTICA GENERAL, no doc de MS]**.
- **Contenedores para aislar**: container jobs ejecutan los steps dentro de un contenedor
  efímero; Learn recomienda montar como solo lectura `externals`, `tasks` y `tools`
  (`mountReadOnly`) y dejar `work` en lectura/escritura. [SECMISC] [CONTAINER]
  ⚠️ El workspace (`_work`) sigue montado del host y persiste.
- ⚠️ Docker socket: desde el agente 5.279.0 no se monta por defecto; montarlo
  (`mapDockerSocket: true`) da al contenedor control del daemon = *"can run as root on your
  Docker host"*. [CONTAINER]
- **Agentes efímeros como alternativa**: VMSS con **"Automatically tear down virtual
  machines after every use"** (reimagen tras cada job; ⚠️ solo Windows Server y Linux
  soportados, no Windows cliente) [VMSS]; **Managed DevOps Pools** con agentes
  **stateless / "Fresh agent every time"** (valor por defecto; Microsoft lo recomienda
  *"as a defense against supply chain attacks"*; stateful reutiliza agentes hasta 7 días
  por defecto) [MDPSCALE]. Para PRs de forks Learn pide *"ensure that agents don't persist
  their state between jobs"*. [SECMISC]
- **Código no confiable**: no construir PRs de forks ni ramas no revisadas en agentes con
  acceso a producción; pools separados por proyecto y para producción; quien tenga *Create Branch*
  puede introducir YAML que corre en el agente. [SECMISC] [SECOVR]
- ⚠️ **No confiar en el PATH del agente** en scripts sensibles: *"It might not point where
  you think it does, since a previous script or tool potentially altered it"*; usar rutas
  absolutas. Con workspace y `~` persistentes, un job previo puede haber dejado binarios
  "trampa" (p. ej. en `~/.local/bin`). [SECMISC]
- Restringir tareas: se puede desactivar Marketplace y tareas in-the-box (salvo Checkout)
  a nivel de organización. Revisar el Auditing log (`https://dev.azure.com/ORG/_settings/audit`).
  [SECMISC]
- Proyectos creados antes de agosto de 2019: revisar **Limit job authorization scope**
  (Organization settings → Pipelines → Settings) para que el token del job no acceda a
  otros proyectos. [SECMISC]

### 11.5 Permisos del usuario del servicio

- Learn (Linux): *"Create a dedicated non-root user account (for example,
  `svc_azuredevops`). This account shouldn't have sudo or sudoers access"*. Y el servicio
  **no puede correr como root**. [SECMISC] [LINUX]
- La identidad que **registra** el agente (admin del pool) debe ser distinta de la que lo
  **ejecuta**; el usuario que ejecuta no necesita permisos de pool. Carpeta del agente
  accesible solo por admins de DevOps y el usuario del agente. [LINUX]
- ⚠️ **No ejecutar con una identidad Entra/AD con acceso a Azure DevOps**: podría usar la API
  sin el token del job y *"gain control over the entire Azure DevOps organization"*. [SECMISC]
- ⚠️ **Grupo `docker`**: Learn exige para container jobs *"Docker installed on the agent,
  with permission to access the Docker daemon"* [CONTAINER] y para builds *"Docker
  engine/daemon ... running with elevated privileges"*
  [https://learn.microsoft.com/azure/devops/pipelines/ecosystems/containers/build-image],
  pero **no** advierte que pertenecer al grupo `docker` equivale a root en el host. Eso es
  documentación de Docker (*"The docker group grants root-level privileges"*) →
  **[PRÁCTICA GENERAL, no doc de MS]**. Alternativas: Docker rootless, Podman, o agentes
  con Docker en máquinas sin acceso a producción.
- ⚠️ El ejemplo de `DownloadSecureFile@1` y el de captura de red con `tcpdump` en [LOGS]
  usan `sudo`: si se aplica la recomendación "sin sudo", esos patrones no funcionan y hay
  que resolverlos fuera del pipeline (CA instalada por el administrador). [SECFILE] [LOGS]
- **Propietario de las herramientas**: que el usuario del agente **no** sea propietario de los
  binarios del sistema (JDK, Maven, Node, git en `/usr`, `/opt`), para que un job no pueda
  sustituirlos para el siguiente; lo que sí escribe es `_work/_tool` (tool installers).
  **[PRÁCTICA GENERAL, no doc de MS]**; Learn solo dice que se instale en la máquina lo que
  usen los jobs [LINUX] y que no se confíe en el PATH [SECMISC].
- ⚠️ **Autoactualización del agente**: el agente se reescribe a sí mismo (descarga ~200 MB y
  reinicia) [AGENTS], así que ese usuario **necesita escritura en la carpeta del agente**
  (`bin.<versión>`, `externals.<versión>`). Consecuencia: un job, que corre como ese usuario,
  también puede modificar los binarios del agente → otra razón para no ejecutar código no
  confiable. (Que la autoactualización requiera esa escritura es inferencia; Learn no
  detalla permisos de la carpeta.) Learn sí recomienda mantener los agentes actualizados.
  [SECOVR]
- `/proc` con `hidepid=2`, `noexec` en `/tmp`, reglas de salida en el firewall del host,
  auditd sobre `~/.ssh`, `~/.gitconfig`, etc.: **[PRÁCTICA GENERAL, no doc de MS]**.
  Learn solo pide *"restrictive firewalls for self-hosted agents"*. [SECOVR]

### 11.6 Checklist mínima para un pipeline en un agente compartido

```yaml
jobs:
- job: Build
  pool:
    name: <pool>
    demands: Agent.Name -equals <agente>
  workspace:
    clean: all                       # no heredar s/ ni b/ de otro run
  steps:
  - checkout: self
    clean: true
    persistCredentials: false        # por defecto; true solo si el job hace git push
  - bash: |
      set -euo pipefail
      umask 077
      export DOCKER_CONFIG="$AGENT_TEMPDIRECTORY/docker"   # credenciales por job, no en el HOME
      export AZURE_CONFIG_DIR="$AGENT_TEMPDIRECTORY/azure"
      /usr/bin/curl -q --fail -K <(printf 'header = "Authorization: Bearer %s"\n' "$FEED_TOKEN") "$FEED_URL"
    env:
      FEED_TOKEN: $(feedToken)       # secreto por env:, nunca en argv ni con $(...) inline
      FEED_URL: $(feedUrl)
  - bash: pkill -u "$(id -u)" -f 'mi-daemon' || true
    condition: always()              # matar lo que el job dejara en segundo plano
```

---

## Resumen de gotchas

1. v4 ya no recibe versiones; el vigente en Services es v5 (.NET 10) y **la autoactualización no
   comprueba el SO** (Windows 11 22H2/21H2 no valen).
2. Capabilities y entorno se fijan **al arrancar** el agente; en Linux el PATH del servicio
   es `.path` (regenerar con `./env.sh` + reiniciar).
3. Workspace persistente: solo `a/` y `TestResults/` se limpian; usar `workspace.clean` o
   `checkout.clean`.
4. `timeoutInMinutes` por defecto **60** incluso en self-hosted; `0` = sin límite; la cola
   no cuenta.
5. PowerShell@2: solo el `$LASTEXITCODE` final cuenta; comprobar tras cada nativo.
6. `script:` = cmd.exe en Windows (`call npm`); `powershell:` = 5.1 en Windows; `bash:` en
   Windows = primer bash del PATH (posible WSL).
7. Proxy del agente (`.proxy`) **no** lo heredan curl, git de scripts, Maven, Python, Node.
8. Node de tareas: 6/10/16 fuera de los agentes nuevos desde el 24/11/2026; Node 20 fuera del paquete desde v283.
9. Docker socket ya no se monta por defecto (agente ≥ 5.279.0).
10. PCs de desarrollo como agentes: suspensión/reinicios → "agent did not renew the lock";
    UI tests necesitan sesión interactiva/autologon y RDP desconectado con `tscon`.
11. Host compartido: todo lo escrito en el HOME del usuario del agente (`.gitconfig`, `.docker`, `.azure`,
    `.m2`, `.npmrc`) y en `_work/_tool` lo hereda cualquier pipeline; `_temp` y los secure
    files sí se borran al acabar el job. Secretos por `env:`, nunca en argv (`ps` lo ve
    todo usuario) ni en `.env` del agente (se publica como capability).
12. Usuario del servicio sin sudo y sin grupo `docker` (= root, dato de Docker, no de MS);
    agentes efímeros (MDP stateless / VMSS tear down) para código no confiable.
