# Seguridad de pipelines por capas

Verificado contra Microsoft Learn el 19/11/2026 y revisado de nuevo el 26/11/2026 (serie
"Secure Azure Pipelines", Library,
access tokens, logging commands, auditing, PATs). Donde Learn no lo dice se marca
**NO CONFIRMADO** o "criterio propio"; ⚠️ = gotcha. `L:` abrevia
`https://learn.microsoft.com/azure/devops/pipelines` (`/security/<pagina>`, `/process/...`).

**[OBSERVADO]** = comprobado en ejecuciones reales el 27/11/2026 (73 runs en Azure DevOps
Services, agente de Microsoft y un agente propio Linux; el detalle esta en
`docs/resultados-empiricos-2026-11-27.md` del repositorio de la skill). Una observacion es de
ese dia, esa organizacion y esa version del agente: confirma o desmiente una afirmacion, no
sustituye a la documentacion como contrato.


Contenido:

1. Modelo de amenaza
2. Recursos protegidos, templates y settings: permisos por pipeline y checks · `extends` y
   Required template · settings de organizacion y proyecto · enfoque incremental
3. Variable groups, Key Vault y secure files: secretos y no secretos · cargar el grupo al
   nivel mas bajo · checks · roles de Library · Key Vault · secure files · variables de cola ·
   auditoria
4. Identidades y tokens: token del job · cuenta de build service · PATs · service connections ·
   managed identities
5. Entradas no confiables e inyeccion: scripts · webhooks · reexpansion de macros · logging
   commands
6. Secretos en comandos: lo documentado · fuera de argv · valores derivados · `set -x`
7. Logs, salidas y fugas: enmascarado · System.Debug · quien lee que
8. El host del agente: que persiste · ficheros con secretos · trampas de un job anterior
9. Cadena de suministro y aislamiento
10. Checklist de auditoria: 10.1 en el YAML · 10.2 fuera del YAML · 10.3 formato del hallazgo
11. Respuesta a una fuga

---

## 1. Modelo de amenaza

Quien puede hacer daño con un pipeline, de mas a menos probable:

1. **Un error propio**: un secreto en un `echo`, en `set -x`, en una cabecera Basic de
   `curl -v`, en un artifact o en un fichero de `/tmp`. Es lo que mas ocurre y lo que esta
   skill mas vigila.
2. **Quien puede crear una rama**: el YAML que se ejecuta es el de la rama. Sin Branch
   control en los recursos, empujar una rama con un YAML modificado y lanzar el pipeline
   basta para leer los secretos de todo lo que el pipeline tenga autorizado (cita literal de
   Learn en §3). Una `condition` en el YAML no protege: la quita quien edita la rama.
3. **Quien controla una entrada**: el texto de un work item que llega por webhook, un
   parametro libre del dialogo de ejecucion, un nombre de rama o un mensaje de commit que se
   pega en un script se ejecuta como codigo.
4. **Otro pipeline del mismo agente**: comparte el usuario del servicio del agente, su HOME, `_work/_tool`,
   `~/.m2` y `/tmp`. Lo que este job deje, el siguiente lo lee o lo sustituye.
5. **Otro usuario del host**: ve la linea de comandos de cualquier proceso (`ps`) y los
   ficheros legibles de `/tmp`.
6. **Una dependencia o herramienta**: un `npx paquete` sin version, un `curl | bash`, una
   tarea del Marketplace o una imagen `latest` ejecutan codigo de terceros con las
   credenciales del job.
7. **Quien puede ver el build**: lee el log, los artifacts, los adjuntos y los resultados
   de tests (por defecto, todos los Readers del proyecto).

Principios que se derivan: minimo privilegio en cada identidad, cada secreto solo donde se
usa (stage/job/step), entradas siempre como datos (`env:`), nada persistente fuera del
directorio temporal del job, y todo lo publicado tratado como publico para el proyecto.

---

## 2. Recursos protegidos, templates y settings

### Recursos protegidos y permisos por pipeline ("Permit")
- Protegidos: **repositorios, environments, service connections, agent pools, secure files, variables secretas de variable groups**. Admiten permisos de usuario, permisos por pipeline y checks/approvals. L: `/security/resources`
- **Pipeline permissions** evitan "copiar" un recurso protegido a otro pipeline: autorizar explícitamente solo los pipelines de confianza. ⚠️ No activar **Open access** (todos los pipelines del proyecto); requiere rol Project Administrator. L: `/security/resources#permissions`
- El rol **User** de un recurso permite gestionar approvals y checks → darlo solo a quien lo necesite.
- Primera ejecución que usa un recurso no autorizado → la run queda esperando y aparece el botón **Permit** (aplica también a repos con "Protect access to repositories"). L: `/security/secure-access-to-repos`
  - **[OBSERVADO]** Variable group: la run no arranca y su timeline queda en `Checkpoint.Authorization`; al autorizar el pipeline por la API de pipeline permissions, la run que esperaba continuó sola. Environment recién creado por el YAML: lo que espera es el stage que lo usa, y continuó solo al autorizar. Agent pool: la run no arranca hasta que se autoriza el pipeline en el pool.
- Añadir un repositorio a un pipeline requiere autorización de un usuario con **Contribute** en ese repo. L: `/security/resources#repository-resources`
- Checks disponibles (L: `/process/approvals`), en este orden de evaluación:
  1. Estáticos: Branch control, Required template, Evaluate artifact
  2. Pre-check approvals
  3. Dinámicos: Approval, Invoke Azure Function, Invoke REST API, Business Hours, Query Azure Monitor alerts
  4. Post-check approvals
  5. Exclusive lock
- ⚠️ Los checks NO están en el YAML: los gestiona el dueño del recurso en la UI; un autor del YAML no puede saltárselos. ⚠️ "Service connections cannot be specified by variable" (para que el check se evalúe antes del stage, el recurso debe conocerse al compilar). L: `/process/approvals`
- **Branch control**: lista de ramas permitidas en formato completo `refs/heads/<rama>`; opcionalmente exigir que la rama esté protegida (≥1 política). Se valida para todos los recursos enlazados de la run. L: `/process/approvals#branch-control`
  - **[OBSERVADO]** Rama no permitida → el stage que usa el recurso queda **failed** (no skipped) con «Branch protection check failed»; los stages que dependen de él se omiten. (Los checks se evalúan antes de empezar el stage: no llega a ejecutarse ningún step, según Learn.)
  - **[OBSERVADO]** El mensaje es el mismo si lo que falla es «exigir rama protegida»: con esa opción, el check falla **también desde la rama permitida** si esa rama no tiene ninguna política, y pasa en cuanto tiene una (bastó una de revisores mínimos). El texto del error no distingue los dos motivos.
  - **[OBSERVADO]** Actúa en el **primer stage que tiene el recurso a su alcance**, no en el que de verdad lo usa: con el variable group en la raíz del YAML falla ya el primer stage (el que compila) y el de despliegue se omite; con el grupo declarado solo en el stage de despliegue, el de compilación termina bien en cualquier rama y solo falla ese.
- Bypass de check (hotfix): solo administradores del recurso y solo para Approvals, Business hours, Invoke Azure Function e Invoke REST API; Branch control y Required template no se saltan, solo se deshabilitan y rehabilitan. Queda registrado quién lo hizo. L: `/process/approvals#bypass-a-check`

### Templates `extends` + check "Required template"
- `includes` (`- template: x.yml`) inserta contenido; `extends` define la estructura exterior y deja puntos de personalización concretos (≈ herencia). Para máxima seguridad, empezar por `extends`. L: `/security/templates`
- Anclar el template a rama/tag para que cambios rompedores no afecten a pipelines existentes:
  ```yaml
  resources:
    repositories:
    - repository: templates
      type: git
      name: MyProject/MyTemplates
      ref: refs/tags/v1
  extends:
    template: template.yml@templates
    parameters:
      usersteps:
      - script: echo paso 1
  ```
- Lo que un `extends` template puede imponer (L: `/security/templates`):
  - **Step targets**: ejecutar pasos de usuario en un contenedor (`target: builder`) → no pueden tocar el host ni dejar código para después.
  - **Parámetros tipados** con `values:` (p.ej. restringir el `pool` a una lista).
  - **Restricción de logging commands**: `target: { commands: restricted }` → en modo restricted la mayoría de servicios (subir artifacts, adjuntar test results…) no están disponibles para logging commands. Learn marca el step target (`target`, `commands`, `settableVariables`) como *public preview* (`yaml-schema/target`).
  - ⚠️ `setvariable` SIGUE permitido en `restricted`; limitarlo con `settableVariables` (lista vacía = ninguno; admite prefijo `ok*`):
    ```yaml
    - task: PowerShell@2
      target:
        commands: restricted
        settableVariables:
        - expectedVar
        - ok*
    ```
    Sin `settableVariables`, un autor puede declarar variables ilimitadas con `setvariable`. L: `/security/overview` y `yaml-schema/target-settable-variables`
  - **Inserción condicional** de jobs/stages solo para ciertas ramas.
    - ⚠️ El ejemplo oficial compara `variables['Build.SourceBranchName']` con `'refs/heads/main'`; eso es incorrecto (`SourceBranchName` es `main`). Usar `eq(variables['Build.SourceBranch'], 'refs/heads/main')`.
  - **Reescritura de sintaxis**: iterar `stepList` y quitar/neutralizar `script`/`bash`/`powershell`/`pwsh`/`CmdLine`/`Bash`/`PowerShell` (y opcionalmente `BatchScript`, `ShellScript`).
  - **Pasos impuestos** antes/después de los del usuario (p.ej. CredScan, telemetría con `condition: always()`).
- **Enforcement**: un template solo protege si se impone. Punto de control = **recursos protegidos** con el check **Required template** (Approvals and checks del recurso: repo type, repo, ref, ruta del template; se admiten varios). El check solo aplica si el pipeline usa `extends`; si no extiende del template requerido, el check falla y el stage no corre. L: `/security/templates#required-templates`, `/process/approvals#required-template`

### Settings de organización/proyecto recomendados (Pipelines > Settings)
| Setting | Efecto | Fuente |
|---|---|---|
| Disable creation of classic build pipelines / … release pipelines | Con ambos: no se pueden crear classic build/release, task groups ni deployment groups (UI ni REST). Por defecto deshabilitado para orgs nuevas desde Sprint 226 | `/security/approach` |
| Limit job authorization scope (non-release / release) | Token con ámbito de proyecto | `/process/access-tokens` |
| Protect access to repositories in YAML pipelines | Token solo para repos referenciados | idem |
| Limit variables that can be set at queue time | Solo variables marcadas "Settable at queue time"/"Let users override…" se pueden fijar al encolar (UI y REST `Builds-Queue`/`Runs-Run Pipeline` fallan con `PipelineValidationException`). Desaparece el botón "Add variable" | `/security/inputs` |
| Enable shell tasks arguments validation | Valida el input `arguments` de tareas de shell (PowerShell, BatchScript, Bash, Ssh, AzureFileCopy, WindowsMachineFileCopy, PowerShellOnTargetMachines, SqlAzureDacpacDeployment, SqlDacpacDeploymentOnMachineGroup, AzureCLI, AzurePowerShell, ServiceFabricPowerShell). Error: "Detected characters in arguments that may not be executed correctly by the shell…" → escapar con backtick | `/security/inputs` |
| Task restrictions: disable Marketplace tasks (y/o built-in) | Más control del código ejecutado; tareas instaladas con `tfx` siempre disponibles. No deshabilitar built-in normalmente | `/security/misc#control-available-tasks` |
| Restrict out of support Node.js versions in pipeline tasks | Prueba el efecto de quitar Node 6/10/16 (ver operations.md §8) | `/agents/nodejs-runners` |
| Triggers: Limit/Disable building PRs from forked GitHub repos | Activados por defecto. "Securely build pull requests from forked repositories": sin secretos, sin permisos normales y requiere comentario de un miembro | `/security/secure-access-to-repos#forked-github-repositories` |
| Disable implied YAML CI trigger | Desactivado por defecto: un YAML sin `trigger:` lanza CI en cada push a cualquier rama. Activado, solo hay CI si el YAML lo declara. Aun así, escribe siempre `trigger:` (el YAML no sabe cómo está el ajuste) | `/yaml-schema/trigger`, `/troubleshooting/troubleshoot-triggers` |
| Disable anonymous access to badges; no publicar metadatos del pipeline | `statusBadgesArePrivate: true` y `publishPipelineMetadata: false` en la tabla "secure by default" de Learn | `/security/project-security-script` |

- ⚠️ "Enable shell tasks arguments validation" solo cubre el input `arguments` de esas tareas; NO protege el texto inline de `script:`/`bash:`/`powershell:` (la doc solo menciona `arguments`). Conclusión propia: la inyección en scripts inline se evita con el patrón `env:` (§5).
- Queue-time variables: requieren permiso *Edit queue build configuration*. Si una variable está en el bloque `variables:` del YAML, el valor del YAML gana y no se puede sobreescribir en cola. Para valores no secretos, preferir **runtime parameters**. L: https://learn.microsoft.com/azure/devops/pipelines/process/variables#allow-at-queue-time

### Plan / enfoque incremental
- Las recomendaciones son interdependientes; prioriza las áreas críticas. Ej.: si un `extends` template obliga a que todo corra en contenedores, puede que no necesites un pool por proyecto. L: `/security/approach`
- Empieza con un template "casi vacío" (extends) y ve añadiendo restricciones: punto central que cubre todos los pipelines. L: `/security/approach`
- Recomendaciones de alto nivel de la serie (L: `/security/overview`):
  - Proyectos separados por producto/equipo (los recursos "abiertos" —artifacts, pipelines, test plans, work items— son accesibles por cualquier pipeline del proyecto, y por defecto de otros proyectos). L: `/security/misc#protect-projects`
  - Identidad de build a nivel de proyecto, no de colección.
  - YAML en lugar de Classic; deshabilitar creación de Classic.
  - Microsoft-hosted mejor que self-hosted; si self-hosted: pools separados por proyecto, cuenta con mínimos privilegios, firewall restrictivo, actualizar agentes.
  - Parámetros tipados en vez de variables; limitar variables en cola; validación de argumentos de shell.
  - Auditoría: `https://dev.azure.com/ORG/_settings/audit` registra eventos de pipelines; revisarlo periódicamente. L: `/security/misc#use-the-auditing-service`


---

## 3. Variable groups, Key Vault y secure files

**Variable groups: secretos vs no secretos**
- Las variables **secretas** de un variable group son recurso protegido (approvals, checks y pipeline permissions). ⚠️ Las **no secretas NO** están limitadas por approvals, checks ni pipeline permissions. L: https://learn.microsoft.com/azure/devops/pipelines/library/variable-groups
- ⚠️ Cita literal: "If you only name the variable group in YAML pipelines, anyone who can push code to your repository could extract the contents of secrets in the variable group". Por eso un YAML necesita **autorización** del pipeline sobre el grupo (Library > grupo > **Pipeline permissions** > `+` pipeline, o Open access). Alternativa: lanzar a mano y autorizar desde el error de recurso. L: idem
- **Open access** "might be a good option if you don't have any secrets in the group" (por CLI: `az pipelines variable-group create --authorize true`). Con secretos: autorizar pipeline a pipeline. L: idem
- ⚠️ Classic pipelines usan variable groups **sin autorización separada**, y todos los classic pueden usar secure files. Otro motivo para deshabilitar Classic (§2). L: idem y https://learn.microsoft.com/azure/devops/pipelines/library/secure-files
- ⚠️ Variables con el mismo nombre en varios grupos: en YAML gana el último grupo que aparece en el fichero; la doc (Classic) avisa de que al mismo nivel "collide and the result may be unpredictable" → nombres únicos. L: variable-groups
- Precedencia documentada (Classic): cola > pipeline > variable group. En YAML, una variable del bloque `variables:` gana a la definida en la UI. L: variable-groups, `/process/variables#allow-at-queue-time`
- ⚠️ Los secretos del grupo no se pueden usar "directly in scripts. You must pass these variables as arguments to a task" (en la práctica: mapeo `env:`, §6). L: variable-groups
- ⚠️ Mapear un secreto a una variable **global** del pipeline (bloque `variables:` raíz, p.ej. `GLOBAL_MYSECRET: $(mySecret)`) NO lo expone como variable de entorno; solo funciona el `env:` del propio step. L: https://learn.microsoft.com/azure/devops/pipelines/process/variables#set-secret-variables

**Cargar el grupo al nivel más bajo posible**
- La doc muestra el grupo declarado a nivel **job** junto con una condición de rama (`and(succeeded(), eq(variables['Build.SourceBranch'], 'refs/heads/main'))`) para que solo los pushes a `main` lo referencien. L: `/security/secrets#limit-secrets-with-branch-policies-and-variable-group-permissions`
  ```yaml
  stages:
  - stage: DeployProd
    condition: and(succeeded(), eq(variables['Build.SourceBranch'], 'refs/heads/main'))
    jobs:
    - deployment: Deploy
      environment: produccion
      variables:
      - group: deploy-credentials-prod    # solo en este job
  ```
- Declararlo en stage/job no es una recomendación textual de Learn, pero su efecto está comprobado. **[OBSERVADO]**:
  - Con el grupo solo en `Deploy`, un `$(DEPLOY_PASSWORD)` en un step de `Build` **no se sustituye**: bash lo toma por una sustitución de comando, el log muestra `DEPLOY_PASSWORD: command not found` y el step **termina en verde** (el secreto no llega, pero tampoco hay error: ver `yaml-syntax.md` §2.1).
  - Con el grupo en la raíz, un check Branch control sobre él hace fallar ya el **primer** stage en una rama no permitida y los demás se omiten (nadie compila fuera de `main`); con el grupo en el stage, solo falla ese.
  - Una macro `$(SECRETO)` colada en un parámetro libre (§5) solo se expande en los jobs que cargan el grupo: en un job sin el grupo, el parámetro llegó por `env:` como el texto literal `$(DEPLOY_PASSWORD)` (18 caracteres).
- ⚠️ Una condición en YAML NO es un control de seguridad: quien edita el YAML en su rama puede quitarla. El control real es el **check Branch control** sobre el variable group (ver abajo).

**Approvals & checks en variable groups**
- "Checks can be configured on environments, service connections, repositories, variable groups, secure files, and agent pools": Approvals, Branch control, Business hours, Required template, Invoke REST/Function, Exclusive lock. L: https://learn.microsoft.com/azure/devops/pipelines/process/approvals
- Por qué Branch control importa: la autorización es por **pipeline**, no por rama. Quien puede crear una rama puede modificar el YAML en ella y lanzar la run; si el pipeline está autorizado, la run obtiene los secretos. L: `/security/misc#user-branches` (Create Branch permite introducir código sin Contribute; el YAML de la rama es el que se ejecuta) + cita de variable-groups. Mitigación: Branch control (`refs/heads/main`, exigir rama protegida) en variable groups, service connections, secure files, environments y pools sensibles; Required template para forzar la estructura.
- El check bloquea el stage que **consume** el recurso, y «consumir» es tenerlo a su alcance: un grupo de la raíz lo consume ya el primer stage (**[OBSERVADO]**, §2). ⚠️ Solo protege las variables **secretas** (cita de variable-groups).

**Roles de Library (variable groups y secure files)**
L: https://learn.microsoft.com/azure/devops/pipelines/library/
| Rol | Permite |
|---|---|
| Reader | Ver el ítem |
| User | Usar el ítem en pipelines (p.ej. en release pipelines) |
| Creator | Crear ítems; ⚠️ no incluye Reader/User ni gestionar permisos |
| Administrator | Reader+User+Creator y gestionar roles. El creador de un ítem es su Administrator. Por defecto Build Administrators, Release Administrators y Project Administrators son Administrator de Library |
- Los roles por ítem se heredan de los de Library. Por defecto Readers y Contributors pueden **ver** library items; usar/gestionar: Build/Project/Release Admins. L: https://learn.microsoft.com/azure/devops/organizations/security/permissions-access#azure-pipelines
- ⚠️ "Ver" un grupo muestra los valores **no secretos**; los secretos no (el CLI devuelve `value: null` para secretas). L: variable-groups

**Key Vault enlazado**
- Solo se mapean **nombres**; los valores se obtienen "from the vault at runtime". Cambios de valor de secretos existentes se ven automáticamente; ⚠️ secretos **nuevos o borrados** en el vault NO se reflejan hasta editar el grupo. ⚠️ Solo secretos (no keys ni certificados). L: https://learn.microsoft.com/azure/devops/pipelines/library/link-variable-groups-to-key-vaults
- Momento exacto de la descarga (inicio de run vs inicio de cada job): NO CONFIRMADO en Learn (solo dice "at runtime"). No asumir que un secreto rotado a mitad de run llegue a jobs posteriores.
- Permisos: la service connection ARM necesita **Get** y **List** sobre secretos (access policy) o rol RBAC *Key Vault Secrets User* (u *Officer*). ⚠️ Vault con modelo **RBAC detrás de private endpoint NO soportado** (Azure DevOps no es "trusted service"): usar *Vault access policy*. Crear el grupo requiere rol **User** en la service connection y **Creator** en Library. ⚠️ Un grupo `AzureKeyVault` no se puede actualizar con `az pipelines variable-group`. L: idem y variable-groups
- Alternativa en YAML: `AzureKeyVault@2` (`SecretsFilter` lista separada por comas, def. `*`; `RunAsPreJob: true` expone a todo el job). Recomendación propia: `SecretsFilter` explícito en vez de `*`. L: https://learn.microsoft.com/azure/devops/pipelines/tasks/reference/azure-key-vault-v2
- ⚠️ El tutorial oficial copia un secreto a un fichero y lo publica como artifact "for demonstration purposes only. Don't use it in a production environment" → nunca escribir secretos en artifacts. L: https://learn.microsoft.com/azure/devops/pipelines/release/azure-key-vault

**Secure files**
- Para certificados, keystores, perfiles de aprovisionamiento, claves SSH; ≤ **10 MB**; cifrados en servidor; solo usables desde una tarea; recurso protegido (pipeline permissions, approvals/checks, roles de Library). ⚠️ No editables: borrar y volver a subir. L: https://learn.microsoft.com/azure/devops/pipelines/library/secure-files
- `DownloadSecureFile@1` (L: https://learn.microsoft.com/azure/devops/pipelines/tasks/reference/download-secure-file-v1):
  - `secureFile` = nombre con el que se subió (o GUID), no el nombre real; `retryCount` (def. 8), `socketTimeout`.
  - Salida `secureFilePath` → `$(<name>.secureFilePath)`; el fichero cae en `$(Agent.TempDirectory)`.
  - Se **borra al terminar el job** (éxito, fallo o cancelación).
  - ⚠️ Literal: "This task runs at the beginning of its stage, regardless of where it is located within its job".
  - Corre con `commands: restricted` y solo puede fijar `secureFilePath`. Agente ≥ 2.182.1.
  - ⚠️ Si un script copia el fichero a otra ruta o lo importa a un almacén del sistema (como en los ejemplos de la doc), esa copia NO se borra sola → limpiar en un paso `condition: always()` (inferencia: la doc solo garantiza el borrado de la ruta de descarga).
  ```yaml
  - task: DownloadSecureFile@1
    name: sshKey
    inputs:
      secureFile: 'deploy_key'
  - bash: |
      chmod 600 "$KEY"
      ssh -i "$KEY" -o StrictHostKeyChecking=yes deploy@host 'systemctl restart app'
    env:
      KEY: $(sshKey.secureFilePath)
  ```

**Variables settable at queue time** (ver §2, settings)
- Solo se definen en la UI ("Let users override this value when running this pipeline"); requieren *Edit queue build configuration*. Con **Limit variables that can be set at queue time** (org/proyecto) nadie crea variables nuevas en cola ni sobrescribe variables de sistema; la API devuelve `PipelineValidationException`. L: `/security/inputs`
- ⚠️ Sin ese setting, quien encole puede inyectar variables arbitrarias (p.ej. una que luego se interpole con `$(var)` en un script → §5). Para valores no secretos: runtime parameters con `values:` ("use a predefined set of values… and safe types such as booleans and integers"). L: `/process/variables#allow-at-queue-time`

**Auditoría**
- ⚠️ Auditing está **desactivado por defecto**; se activa en Organization settings > Policies > **Log Audit Events**. Solo organizaciones respaldadas por Microsoft Entra ID. L: https://learn.microsoft.com/azure/devops/organizations/audit/azure-devops-auditing
- Retención **90 días** no configurable → exportar CSV/JSON o **audit streaming** (Splunk, Azure Monitor Logs —tabla `AzureDevOpsAuditing`—, Event Grid; máx. 2 streams por tipo; envío cada ≤30 min). L: idem y https://learn.microsoft.com/azure/devops/organizations/audit/auditing-streaming
- Eventos relevantes: Library (crear/modificar/borrar y **uso** de service connections, variable groups, secure files, agent pools), Pipelines (checks y approvals de recursos protegidos, solo YAML), cambios de permisos y de grupos, políticas de rama y bypass de políticas de PR, **"Log access and downloads"**, eventos de PAT (`Token.PatCreateEvent`, `Token.PatPublicDiscoveryEvent`, `Token.PatSystemRevokeEvent`…). ⚠️ El **uso** de un PAT no se registra. L: https://learn.microsoft.com/azure/devops/organizations/audit/auditing-events , https://learn.microsoft.com/azure/devops/organizations/accounts/use-personal-access-tokens-to-authenticate#review-pat-audit-events
- Permisos: Project Collection Administrators o *View audit log* / *Manage audit streams*.


---

## 4. Identidades y tokens

### Ámbito del token del job (job access token)
- Cada job recibe un token dinámico; sus permisos = **job authorization scope** + permisos de la cuenta de build service. L: `/process/access-tokens`
- Identidades:
  - Colección: `Project Collection Build Service ({Org})` — acceso a todos los proyectos.
  - Proyecto: `{Project} Build Service ({Org})` — solo su proyecto. Esta cuenta solo aparece en la UI de permisos tras la primera ejecución.
  - ⚠️ Por defecto se usa la de COLECCIÓN salvo que se active la limitación.
- Settings (Org o Project settings > Pipelines > Settings):
  - **Limit job authorization scope to current project for non-release pipelines** (YAML + Classic build).
  - **Limit job authorization scope to current project for release pipelines** (Classic release).
  - **Protect access to repositories in YAML pipelines**: el token solo sirve para repos de Azure Repos referenciados explícitamente por un `checkout` o un `uses` del job. Activado por defecto en orgs/proyectos creados después de mayo 2020. ⚠️ No aplica a repos de GitHub.
    - **[OBSERVADO]** En un proyecto con este ajuste **desactivado** (y el token ya limitado al proyecto), un job leyó con `System.AccessToken` el contenido de un repositorio del proyecto que no referenciaba (HTTP 200) y listó los tres repositorios del proyecto. No lo des por activado: míralo en cada organización y proyecto.
  - Si se activan a nivel organización, no se pueden desactivar por proyecto.
  - ⚠️ Si no se limita en ningún nivel, cualquier pipeline comprometido accede a cualquier repo de la organización. Recomendado activarlo a nivel organización. Orgs creadas antes de agosto 2019 deben revisar este ajuste. L: `/security/misc#separate-projects`
  - Proyecto público → scope siempre "project".
- Tras limitar: conceder a `X Build Service` *View project-level information* en el otro proyecto y **Read** en cada repo que haga checkout (y en repos de submódulos). ⚠️ Los submódulos de otro repo fallan aunque haya permisos: hacer `checkout` explícito del repo del submódulo ANTES del repo que lo usa. L: `/security/secure-access-to-repos`
- ⚠️ Con "Protect access to repositories", un `git clone` a pelo de otro repo puede fallar. Usar `checkout: git://Proyecto/Repo` o declarar el repo y referenciarlo:
  ```yaml
  resources:
    repositories:
    - repository: tools
      type: git
      name: OtroProyecto/tools
  jobs:
  - job: Build
    uses:
      repositories: [tools]   # da acceso al token sin hacer checkout
  ```
  (L: `/process/access-tokens` y `yaml-schema/jobs-job-uses`)
- `System.AccessToken` en YAML NO se expone automáticamente: hay que mapearlo con `env:` (`SYSTEM_ACCESSTOKEN: $(System.AccessToken)`). L: https://learn.microsoft.com/azure/devops/pipelines/build/variables#systemaccesstoken
- `checkout` con `persistCredentials: true` deja la credencial en el `.git/config` para que scripts posteriores hagan `git push/fetch`. L: `yaml-schema/steps-checkout`
- PAT vs System.AccessToken vs service connection:
  - Preferir `System.AccessToken` (efímero, por job) a PATs; PATs con duración corta y scopes mínimos. L: `/security/secrets#audit-and-rotate-secrets`
  - Para acceso PAT-free a recursos de Azure DevOps (checkout cross-org, templates, feeds) existe la **Azure DevOps service connection** con identidad de Entra (service principal/managed identity, workload identity federation). L: `/security/overview#secure-service-connections`, https://learn.microsoft.com/azure/devops/pipelines/library/add-devops-entra-service-connection
  - `az devops`/`az pipelines` en un pipeline: `AZURE_DEVOPS_EXT_PAT: $(System.AccessToken)` por step. L: https://learn.microsoft.com/azure/devops/cli/azure-devops-cli-in-yaml

### Identidades
**Cuenta de build service**
- La cuenta de proyecto la crea el sistema como miembro de *Project Collection Build Service Accounts*. L: `/pipelines/policies/permissions`
- ⚠️ "Project Collection Service Accounts" hereda pertenencia a Project Collection Administrators: no meter ahí identidades de agentes. L: `/security/misc#use-low-privileged-accounts-to-run-agents`
- Ajustar sus permisos: dar o quitar permisos a la cuenta build service en repos, feeds, work items (p.ej. impedir que cambie código o cree work items). La cuenta de proyecto aparece en la UI de permisos tras la primera run. L: `/process/access-tokens#manage-build-service-account-permissions`
- Cuándo usarlo en vez de un PAT personal (síntesis de `/process/access-tokens` y `add-devops-entra-service-connection`): siempre que la operación sea en la misma organización/proyecto y quepa en los permisos de la cuenta build service (checkout, push con `persistCredentials`, REST de builds/work items/wiki del proyecto, feeds). Ventajas: efímero, por job, no ligado a una persona. Cuando no basta (otra organización, permisos que no se quieren dar a toda la cuenta build service): **Azure DevOps service connection** (Entra, WIF) con permisos por pipeline.
- ⚠️ El token tiene el ámbito de la cuenta build service: cualquier pipeline del proyecto (incluida una rama modificada) obtiene los mismos permisos → no conceder a la cuenta build service más de lo que todos los pipelines del proyecto deban tener; para privilegios especiales, recurso protegido con checks.

**PATs**
- Recomendación oficial: preferir tokens de **Microsoft Entra** a PATs ("higher-risk"). L: https://learn.microsoft.com/azure/devops/organizations/accounts/manage-pats-with-policies-for-administrators
- Buenas prácticas (L: https://learn.microsoft.com/azure/devops/organizations/accounts/use-personal-access-tokens-to-authenticate#best-practices-for-using-pats):
  - Solo PATs con ámbito de **organización**: ⚠️ los PAT **globales se retiran**: Learn da el 1/12/2026 en las buenas prácticas y el 27/01/2027 en el aviso de cabecera de la misma página. Migrar ya a PAT de organización o a Entra.
  - Un PAT por herramienta/flujo; scopes mínimos; vida lo más corta posible; sin datos personales ni parte del token en el nombre.
  - No compartir; guardar en Key Vault; renovar antes de expirar; revocar al dejar de usarse; revocar de inmediato si se expone.
  - Algunas APIs (Organizations, Profiles, PAT Lifecycle) exigen tokens Entra.
  - NuGet en Pipelines: `NuGetAuthenticate`, no PAT como API key.
- ⚠️ Riesgo del PAT de una persona: actúa con los permisos de esa persona; al deshabilitar/quitar el usuario el PAT deja de acceder pero ⚠️ no se borra y vuelve a funcionar si se restaura el acceso. Offboarding: revocar con la **Token Administration API**. L: idem (FAQ "What happens to PATs when a user account is disabled?")
- Políticas (L: manage-pats-with-policies-for-administrators):
  - Tenant (Organization settings > Microsoft Entra): restringir PATs globales, *Restrict full-scoped personal access token creation*, *Enforce maximum personal access token lifespan* (días), *Automatically revoke leaked personal access tokens* (ON por defecto). Con allow-list. ⚠️ Solo afectan a PATs nuevos; los existentes siguen válidos hasta renovarse.
  - Organización (Organization settings > Policies): *Restrict personal access token (PAT) creation* (opción "packaging scope only"; también bloquea PATs globales en la org).
- Auditoría PAT: creación, expiración, descubrimiento público, revocación; ⚠️ no el uso; retención 90 días.

**Service connections**
- Azure: **workload identity federation** (OIDC, sin secretos) en lugar de SP con secreto; scope a resource group; no contributor de suscripción. L: `/security/overview#secure-service-connections`, `/security/misc#minimize-the-scope-of-service-connections`
- Permisos por pipeline ("Grant access permission to all pipelines" desmarcado por defecto desde Sprint 213), rol User solo a quien lo necesite, checks (Branch control, Approvals, Required template, Business hours, Exclusive lock). ⚠️ No se puede indicar una service connection por variable (sus checks se evalúan antes del stage). L: `/security/resources`, `/process/approvals`, https://learn.microsoft.com/azure/devops/server/release-notes/azuredevops2022u1#pipelines
- Revisar **Usage history**; deshabilitado automático tras **100 días** sin uso. L: `/security/misc#minimize-the-scope-of-service-connections`
- Agent pools: pipeline permissions de grano fino como las service connections. L: azuredevops2022u1 release notes
- GitHub: usar la GitHub App limitada a repos concretos; no "Grant access permission to all pipelines". PAT de GitHub desaconsejado (si acaso fine-grained). L: `/security/secure-access-to-repos#github-repositories`
- `AzureCLI@2` con `addSpnToEnvironment` para acceder a detalles del SPN sin pasar secretos. L: `/security/secrets#use-another-method`

**Managed identities / service principals para Azure DevOps**
- Se añaden **explícitamente** como usuario a cada organización (Organization settings > Users; usar el **Object ID de Enterprise applications**, no el de App registrations). ⚠️ Añadirla a un grupo de Entra no basta. Repos exige **Basic** (Stakeholder no incluye Repos). Permisos vía access level y grupos de Azure DevOps (no permisos de aplicación de Entra); mínimo access level, grupo específico, solo proyectos necesarios, revisión periódica. Mismos rate limits que usuarios; licencia por organización. L: https://learn.microsoft.com/azure/devops/integrate/get-started/authentication/service-principal-managed-identity
- Frente a PAT: no ligada al ciclo de vida de un empleado; tokens de corta vida; managed identity sin secreto; SP sin secreto solo con WIF (si no, certificado > secreto de cliente). L: idem (FAQ)
- **Azure DevOps service connection** (tipo "Azure DevOps"): pipelines autenticados con esa identidad por WIF. Escenarios: checkout de repos de otra organización, feeds de Azure Artifacts, REST desde scripts, publicación de extensiones en el Marketplace. Beneficios documentados: sin PAT, permisos por pipeline en lugar de la cuenta build service compartida, rotación automática, intentos de autenticación en auditoría. Requisitos: rol Creator/Administrator de service connections; identidad añadida a la org y al proyecto (p.ej. Readers). Errores `TF401444` (no está en la org) y `VS800075` (no está en el proyecto). L: https://learn.microsoft.com/azure/devops/pipelines/library/add-devops-entra-service-connection
- Agentes self-hosted: ⚠️ no ejecutarlos con una identidad de Entra con acceso directo a Azure DevOps (podría usar las APIs sin el token del job). L: `/security/misc#use-low-privileged-accounts-to-run-agents`


---

## 5. Entradas no confiables e inyeccion

### Inyección en scripts: no interpolar `$(var)` ni `${{ parameters.x }}` dentro de `script:`
- Hechos documentados:
  - La sintaxis macro `$(var)` se sustituye **antes** de ejecutar la tarea: "The variable expands before the platform shell encounters it". L: https://learn.microsoft.com/azure/devops/pipelines/scripts/cross-platform-scripting#environment-variables
  - Ejemplo oficial: `msbuild.exe myproj.proj -property:Configuration=$(MyConfig)`; si un paso anterior fija `MyConfig` a `Debug & deltree /y c:`, se borra el agente. Las variables creadas en scripts son read-write por defecto. L: `/security/inputs#variables`
  - Los parámetros se expanden al parsear el template y "might be exposed in pipeline logs"; validar y restringir valores; nunca pasar secretos como parámetros. L: https://learn.microsoft.com/azure/devops/pipelines/process/runtime-parameters#parameter-security-best-practices
  - Las expresiones de template se inyectan literalmente en el YAML compilado (visible en "Download full YAML"): "don't leverage template syntax for sensitive values". L: `/process/variables#what-syntax-should-i-use`
  - Argument injection: https://devblogs.microsoft.com/devops/pipeline-argument-injection/ (enlazado desde `/security/overview`).
- Patrón recomendado: mapear a variables de entorno y referenciarlas con la sintaxis del shell, entrecomilladas:
  ```yaml
  parameters:
  - name: environment
    type: string
    default: test
    values: [test, uat, pro]       # lista cerrada
  steps:
  - bash: |
      set -euo pipefail
      ./deploy.sh --env "$TARGET_ENV" --config "$BUILD_CONFIG"
    env:
      TARGET_ENV: ${{ parameters.environment }}
      BUILD_CONFIG: $(BuildConfiguration)
  - pwsh: |
      & ./deploy.ps1 -Env $env:TARGET_ENV
    env:
      TARGET_ENV: ${{ parameters.environment }}
  ```
  (El valor llega como dato en el entorno del proceso; el shell no lo parsea como código. Esta justificación es inferencia propia, coherente con la recomendación oficial de "map your secrets into environment variables".)
- Otras medidas documentadas:
  - Variables `readonly: true` en YAML; `isreadonly=true` en `setvariable`. Las variables de sistema (`Build.SourcesDirectory`…) y las de salida de tareas son siempre read-only. L: `/security/inputs#variables`
  - Parámetros de tipos restringidos: `string` (con `values:`), `number` (con `values:` o cualquier número), `boolean`, `object`, `step`, `stepList`, `job`, `jobList`, `deployment`, `deploymentList`, `stage`, `stageList`; `stringList` solo en el pipeline principal (no en templates; usar `object`). L: `/process/runtime-parameters#parameter-data-types`
  - Un pipeline en ejecución no puede modificar parámetros (sí variables). L: `/security/inputs#parameters`
  - ⚠️ No confiar en `PATH`: un script previo pudo alterarlo; usar rutas completas para binarios críticos. L: `/security/misc#rely-on-path`
  - ⚠️ Macro `$(var)` NO se expande en claves ni en `resources`, `trigger` o en la referencia de `checkout:`; ahí usar `${{ }}`/parámetros. Si la variable no existe, `$(var)` queda literal; `${{ }}` da cadena vacía. L: `/process/variables#understand-variable-syntax`


### Webhooks (criterio propio, sobre hechos de Learn)

- El endpoint de un Incoming WebHook es **publico y sin autenticacion** salvo que la service
  connection tenga secreto (HMAC-SHA1 del cuerpo en una cabecera). Sin secreto, cualquiera
  que conozca la organizacion y el nombre del webhook lanza el pipeline con el payload que
  quiera. L: `/yaml-schema/resources-webhooks-webhook`
- El payload se lee en compilacion (`${{ parameters.<hook>.resource.* }}`): pegado en un
  script es codigo. Solo ids numericos, por `env:`, y releer el resto por REST con el token
  del job en vez de fiarse de lo recibido.
- Los Service Hooks de Azure DevOps que llaman al webhook no firman el cuerpo: si el
  pipeline actua sobre lo que recibe, valida que el id existe y es del tipo esperado.

### Reexpansion de macros dentro de un valor

Un `${{ parameters.x }}` pegado en un script pasa primero por la expansion de compilacion y
**despues** por la de macros del agente. Si quien lanza el run escribe `$(ADMIN_PASSWORD)`
como valor de un parametro libre, el agente lo sustituye por la contraseña en el texto del
script: no hace falta inyectar comandos para leer un secreto, basta con que el script lo
imprima o lo mande a algun sitio. Y ocurre en cualquier stage que cargue el grupo, incluidos
los que corren **antes** de la aprobacion del environment.

**Pasarlo por `env:` no lo evita.** Por `env:` el valor deja de ser codigo del script (no
hay inyeccion de comandos), pero el agente expande las macros tambien en los valores de
`env:`: es el mismo mecanismo con el que se mapea un secreto (`env: { X: $(SECRETO) }`), y
tras la expansion de plantillas un `X: ${{ parameters.x }}` con valor `$(SECRETO)` es
indistinguible de eso. El script recibe el secreto en `$X`, y si lo lleva a un artifact, un
email, una tarjeta o un JSON, sale sin enmascarar (el enmascarado solo cubre el log). Un
token alfanumerico pasa ademas cualquier validacion de "nombre" o "identificador".
**[OBSERVADO]**: con un parametro libre de valor `$(Build.BuildId)`, los tres steps de la
prueba (uno con `${{ }}` pegado en el script y dos por `env:`) recibieron el numero de build,
y el step que validaba la forma (`^[A-Za-z0-9._/][A-Za-z0-9._/-]*$`) lo acepto; con valor
`$(DEPLOY_PASSWORD)`, en un job con el grupo cargado, el script recibio el secreto (longitud
20) en su variable de entorno.
L: https://learn.microsoft.com/azure/devops/pipelines/process/variables#understand-variable-syntax
("Runtime happens after template expansion"; las macros se procesan antes de cada tarea)
y `#recursive-expansion`. Defensas, de mas a menos fuerte:

- `values:` o un tipo (`number`, `boolean`) en el parametro: no cabe una macro.
  **[OBSERVADO]**: lanzar por API con un valor fuera de `values:` devuelve HTTP 400 («The
  'entorno' parameter value 'produccion' is not a valid value.») y no se crea la run.
- Quitar el `$` al compilar: `X: ${{ replace(parameters.x, '$', '') }}`. Sin `$` no hay
  macro (quitar solo `$(` no basta: `$$((` vuelve a dejar `$(`). **[OBSERVADO]**: con el
  `replace`, el valor `$(DEPLOY_PASSWORD)` llega al script como el texto `(DEPLOY_PASSWORD)`.
  El comprobador lo exige en todo parametro libre que llega a `env:` [SEC021].
- Validar la forma en el script con un patron que el secreto no pueda cumplir, y con
  `[[ "$X" =~ ^...$ ]]` (mira el valor entero), no con `echo "$X" | grep -E '^...$'`, que
  mira linea a linea y acepta un valor multilinea con una sola linea valida.
- Cargar el variable group solo en el job que lo usa: una macro de un grupo que el job no
  carga no se expande.

Lo mismo con una variable de un grupo no secreto (destinos de despliegue, nombres de servidor):
quien pueda editarla en Library escribe codigo que corre con secretos que el no puede ver.

### Inyeccion de logging commands

El agente interpreta `##vso[...]` en cualquier linea de stdout. Imprimir texto que escribe
otra persona (mensaje o asunto de commit, titulo de PR o de work item, nombre de rama,
respuesta de un servidor, version de un MANIFEST) le da a esa persona los comandos del
agente: `task.uploadfile` sube un fichero del host (un paquete con credenciales dentro, un
`settings.xml`) a los logs, `task.setvariable` y `task.prependpath` cambian los steps
siguientes. Defensas, de mas a menos fuerte:

```yaml
- bash: ./deploy.sh
  target:
    commands: restricted      # sin upload, attach, artifact.upload... (setvariable sigue)
    settableVariables: none   # y tampoco variables
```

- Neutralizar antes de imprimir: `printf '%s\n' "$MSG" | sed 's/##[vV][sS][oO]\[/# #vso[/g'`, o no imprimirlo. **[OBSERVADO]** con `task.setvariable`: las dos variantes probadas, `##VSO[task.setvariable …]` y `##Vso[Task.SetVariable Variable=…]`, se imprimieron tal cual y no fijaron ninguna variable; la forma en minúsculas sí. No se probó con otros comandos. Neutralizar sin distinguir mayúsculas no hace daño y no depende de ese detalle.
- `restricted` impide tambien `task.addattachment`: si el step lo necesita, separar el
  adjunto en un step sin secretos. Learn marca el step target como *public preview*. L: `/security/templates`, `yaml-schema/target`.

---

## 6. Secretos en comandos

### Lo documentado
- Hechos clave (L: `/security/secrets`, `/process/set-secret-variables`, `/scripts/logging-commands`):
  - Nunca en texto plano en el `.yml`. Orden recomendado: Key Vault (variable group enlazado o tarea `AzureKeyVault`) > variable group > variable secreta en la UI del pipeline. Las de la UI tienen ámbito de ese pipeline; los variable groups siguen el modelo de seguridad de Library.
  - Cifradas en reposo con RSA 2048.
  - ⚠️ **No se mapean automáticamente como variables de entorno**: hay que mapearlas con `env:` en cada step que las use.
    ```yaml
    - bash: ./publish.sh
      env:
        API_TOKEN: $(ApiToken)   # secreta definida en UI / variable group
    ```
  - ⚠️ El enmascarado en logs es "best effort": no enmascara **subcadenas** (`abc123` secreto → `abc` visible), ni valores dentro de estructuras (secreto `{"foo":"bar"}` → `bar` visible). No usar JSON/XML/YAML ni valores con `\r`/`\n` como secreto: un secreto por valor.
  - ⚠️ No pasar secretos por línea de comandos ("Some operating systems log command line arguments"), no hacer echo, no escribirlos a ficheros.
  - Secretos derivados (base64, etc.): registrarlos con `##vso[task.setsecret]valor`; solo enmascara desde ese momento, no apariciones previas.
  - `setvariable … issecret=true`: Learn pide no usarlo ("Don't use a logging command to set a secret variable, because anyone who can access your pipeline can also see the secret"; "Use this method only for debugging purposes"). Solo cuando un valor obtenido en runtime tiene que llegar a otro step, registrándolo antes con `task.setsecret`; mejor que lo use el mismo step que lo obtiene. L: `/security/secrets#use-secret-variables`, `/process/set-secret-variables`
  - Azure CLI: usar `--output none` en comandos que devuelven secretos.
  - Variables de Key Vault en variable group: solo se mapean los nombres; cada run obtiene el valor más reciente.
  - Limitar secretos a una rama: build validation + permisos del variable group + condición que solo referencie el grupo en `refs/heads/main`.
  - Rotar, auditar y revisar logs (incluidos de error) con entradas válidas e inválidas.
  - Parámetros: "No support for secret values". L: `/process/runtime-parameters`
- Forks: por defecto los secretos no llegan a builds de forks; no activar "Make secrets available to builds of forks". Si se activan, el token sigue restringido salvo "Make fork builds have the same permissions as regular builds". L: `/security/misc#forks`

### Comandos: secretos fuera de argv e inyección
- **No en argv**: "Some operating systems log command line arguments. Never pass secrets on the command line. Instead, we suggest that you map your secrets into environment variables." L: `/scripts/logging-commands`, `/process/set-secret-variables`
  - Criterio propio (no Learn): en Linux la línea de comandos de un proceso es visible para otros procesos del host (`ps`, `/proc/<pid>/cmdline`); con agentes compartidos amplía la exposición. **[OBSERVADO]**: `ps -eo args`, ejecutado mientras corría un proceso lanzado con `--password $(SECRETO)`, mostró la contraseña en sus argumentos. Lo observado es dentro del mismo job; que otro pipeline u otro usuario la lea exige que coincidan en la máquina (otro agente u otra sesión), y eso no se probó.
  - Si la herramienta solo acepta el secreto como argumento, preferir stdin/fichero/variable de entorno que soporte (`--password-stdin`, `.netrc`…). ⚠️ El ejemplo oficial de `PublishTestResults@2` con Docker hace `docker login -p $pswd` (mapeado por env pero pasado por argv): no copiarlo. (Comentario propio sobre L: `/tasks/reference/publish-test-results-v2#docker`.)
- **Mapeo por `env:`** (mecanismo para secretos en scripts):
  ```yaml
  - bash: |
      set +x                                   # nunca trazar con secretos en el entorno
      printf '%s' "$REGISTRY_TOKEN" | docker login myreg.example --username ci --password-stdin
    env:
      REGISTRY_TOKEN: $(RegistryToken)
  ```
- **Inyección por macro `$(var)`**: se sustituye antes de que el shell vea el script (L: `/scripts/cross-platform-scripting#environment-variables`); un valor con `&`, `;`, `$( )`, comillas… se ejecuta como código (ejemplo `Debug & deltree /y c:` en `/security/inputs#variables`). Aplica a variables de grupo, de cola, de salida de otros steps (`isOutput`) y a cualquier dato controlable por un usuario (nombres de rama, mensajes de commit, títulos de PR si se interpolan: inferencia, Learn no los enumera).
  - ⚠️ Con un secreto, `$(Secret)` dentro del script lo inserta en el texto del script y, si es argumento, en la línea de comandos → usar `env:`.
  - El script inline se escribe en un fichero temporal: no está en Learn, pero sí en el código de la tarea (`BashV3/bash.ts`: escribe el contenido en `Agent.TempDirectory` y ejecuta `bash <fichero>`, sin opciones). **[OBSERVADO]**: `grep` del secreto en `$AGENT_TEMPDIRECTORY/*.sh` encontró un fichero (`…/_temp/<uuid>.sh`) con la contraseña ya sustituida. Con el secreto por `env:`, ningún script temporal lo contiene (`grep` del secreto: 0 ficheros de 4).
  - **[OBSERVADO]** Un secreto usado solo como macro en el script **no** está en el entorno del proceso: el log muestra `--password ***` y `"$DEPLOY_PASSWORD"` está vacía. Para que llegue como variable de entorno hay que mapearlo en `env:`.
- **Inyección por `${{ }}`**: expansión en compilación; el valor queda literal en el YAML final (visible en "Download full YAML") y, dentro de `script:`, es código. Parámetros "might be exposed in pipeline logs or outputs… validate and restrict allowed parameter values". L: `/process/runtime-parameters#parameter-security-best-practices`, `/process/variables#what-syntax-should-i-use`
  - Mitigación: `values:` cerrados, tipos `boolean`/`number`, y pasar al script vía `env:`.
- **Enable shell tasks arguments validation** (org/proyecto): valida el input `arguments` de PowerShell, BatchScript, Bash, Ssh, AzureFileCopy, WindowsMachineFileCopy, PowerShellOnTargetMachines, SqlAzureDacpacDeployment, SqlDacpacDeploymentOnMachineGroup, AzureCLI, AzurePowerShell, ServiceFabricPowerShell (`;`, comillas, paréntesis…). ⚠️ No cubre el cuerpo inline (`script:`/`inlineScript:`). L: `/security/inputs#enable-shell-tasks-arguments-validation`
- **Valores derivados**: `##vso[task.setsecret]valor` registra un valor transformado (base64, token obtenido en runtime) como secreto **desde ese momento** ("Previous occurrences of the secret value won't be masked"). `##vso[task.setvariable variable=x;issecret=true]valor` crea una variable secreta en runtime; es "the least secure way to work with secret variables" y Learn lo reserva para depurar: úsalo solo si el valor tiene que llegar a otro step y regístralo antes con `setsecret`. L: `/scripts/logging-commands#setsecret-register-a-value-as-a-secret`, `/process/set-secret-variables`
  ```bash
  umask 077
  hdr="$(mktemp -p "$AGENT_TEMPDIRECTORY")"; trap 'rm -f "$hdr"' EXIT
  printf 'Authorization: Bearer %s\n' "$SYSTEM_ACCESSTOKEN" > "$hdr"   # cabecera por fichero, no en argv
  TOKEN=$(curl -sf -H @"$hdr" "$URL" | jq -r .token)
  echo "##vso[task.setsecret]$TOKEN"                        # registrar antes de cualquier salida
  echo "##vso[task.setvariable variable=apiToken;issecret=true]$TOKEN"   # solo si otro step lo necesita
  ```
- **`set -x` y secretos**:
  - Documentado: `set -x` hace que bash trace también el `echo "##vso[...]"`, el agente lo ve dos veces y el valor acaba con `'` añadido; solución `set +x` antes del comando. L: https://learn.microsoft.com/azure/devops/pipelines/troubleshooting/troubleshooting#variables-having--single-quote-appended
  - Consecuencia (inferencia): con `set -x` bash imprime cada comando con las variables **expandidas** → el secreto sale en el log y solo se enmascara si la coincidencia es exacta o una de las pocas codificaciones que el agente reconoce (§7); no si va mezclado con otro texto y codificado, como en una cabecera Basic. Evitar `set -x` en steps con secretos o envolver con `set +x`. Equivalente en PowerShell (`Set-PSDebug -Trace`): NO CONFIRMADO en Learn.
- ⚠️ No depender de `PATH` para binarios críticos (rutas completas). L: `/security/misc#rely-on-path`


---

## 7. Logs, salidas y fugas

**Cómo funciona el enmascarado** (L: `/process/set-secret-variables`, `/scripts/logging-commands`, `/security/secrets`)
- Best effort: "Azure Pipelines attempts to scrub secrets from logs wherever possible, but isn't foolproof."
- Se enmascaran todas las apariciones **exactas** del valor de: variables secretas, variables de grupos enlazados a Key Vault y elementos de service connections marcados como secretos por el proveedor. L: https://learn.microsoft.com/azure/devops/release-notes/2023/pipelines/sprint-215-update
- ⚠️ "We never mask substrings of secrets" (`abc123` secreto → `abc` visible).
- ⚠️ Estructurados: "If, for example, `{ "foo": "bar" }` is set as a secret, `bar` isn't masked". "Avoid using structured data formats like JSON, XML, or YAML to encapsulate secret values, including control characters such as carriage return `\r` and line feed `\n`… create individual secrets for each sensitive value." L: `/security/secrets#dont-use-structured-data-as-secrets`
- ⚠️ Multilínea: la doc solo dice que no se incluyan `\r`/`\n` en secretos ni estructuras; cómo se enmascara exactamente un secreto multilínea: NO CONFIRMADO. Recomendación propia coherente con la doc: claves PEM, ficheros de credenciales JSON, etc. como **secure file**, no como variable secreta.
- ⚠️ Transformados (base64, URL-encode, JSON-escape, hex, recortes): la doc ofrece `task.setsecret` para los valores "transformed (for example, base64 encoded) or derived" y no garantiza que se reconozca ninguno. Observado: unas pocas codificaciones directas del valor sí se tapan y el resto no (tabla de abajo); regístralos siempre. Cabecera `Authorization: Basic` = base64 de `usuario:secreto` → no se enmascara. **[OBSERVADO]**: `echo "$SECRETO"` sale como `***`; el base64 de `usuario:secreto` y los cuatro primeros caracteres (`${SECRETO:0:4}`) salen **en claro**; el mismo base64, después de `##vso[task.setsecret]`, sale como `***`. Variantes del valor exacto, **[OBSERVADO]**. Las filas de URL-encode, JSON, HTML y `printf '%q'` son del secreto ficticio con espacio, `@`, `"`, `/`, `&` y `+` (en uno alfanumérico esas formas son idénticas al valor); las del base64 de `usuario:<secreto>` y del trozo son de la primera tanda, con el otro secreto:

  | Lo que se imprime | En el log |
  |---|---|
  | El valor exacto, solo o dentro de un texto mayor (`xx<secreto>yy`) | `***` |
  | Su base64 (del secreto solo) | `***` |
  | Su URL-encode con `%20` (`urllib.parse.quote`) | `***` |
  | Su JSON escapado, con o sin comillas | `***` |
  | El base64 de `usuario:<secreto>` (cabecera Basic) | **en claro** |
  | Un trozo (`${S:0:4}`) | **en claro** |
  | URL-encode con `+` por espacio (`quote_plus`) | **en claro** |
  | HTML/XML escapado, y `printf '%q'` | **en claro** |
  | Hexadecimal, invertido, en mayúsculas, con un espacio entre caracteres | **en claro** |

  El agente se comporta como si registrara, además del valor, unas pocas codificaciones directas de él (es coherente con el código del agente, que añade a la lista de secretos su base64 y sus formas escapadas JSON, URI y con barra invertida; no está en Learn). No cubre el resultado de codificar el secreto junto con otro texto: registra siempre el derivado con `task.setsecret`. `curl -v`, `wget -d`, `--trace`, `GIT_CURL_VERBOSE`, `GIT_TRACE` imprimen cabeceras de petición: ⚠️ no usarlos con credenciales (consejo propio; Learn no menciona curl).
- ⚠️ Secretos cortos: todas las apariciones se enmascaran y eso puede delatarlos (`Jan 3, 202***`). Knob `AZP_IGNORE_SECRETS_SHORTER_THAN` (hasta 4) para no enmascarar secretos muy cortos. Mejor: no tener secretos cortos. L: sprint-215-update
- Se pueden ver enmascarados valores que no son secretos ("you may see additional variables and data masked"). L: `/process/set-secret-variables`
- ⚠️ Ficheros que escriba el script (artifacts, adjuntos `addattachment`/`uploadsummary`/`uploadfile`, `build.uploadlog`, resultados de tests, informes de cobertura): que NO pasen por el enmascarado no está dicho explícitamente en Learn (NO CONFIRMADO), pero la doc pide "Avoid… logging them to files" y el tutorial de Key Vault muestra un secreto legible en un artifact (`secret.txt`). Tratar todo fichero publicado como legible por cualquiera con *View builds*.

**System.Debug**
- Activa logs verbosos (`##[debug]`), `Agent.Diagnostic` (logs de red del agente, `environment.txt`, `capabilities.txt`) y métricas de recursos por paso. L: `/troubleshooting/review-logs`
- Qué imprime exactamente (variables, peticiones HTTP de las tareas…): NO CONFIRMADO en Learn. Criterio propio: no dejar `system.debug: true` fijo en pipelines con secretos; activarlo solo por run ("Enable system diagnostics"). `Agent.*` de los diagnósticos incluye "Environment variables" del agente (L: review-logs) → ⚠️ no guardar secretos en variables de entorno de la máquina/servicio del agente.

**Quién puede leer logs, artifacts, adjuntos y test results**
- *View builds* lo tienen por defecto **Readers**, Contributors, Build Admins y Project Admins. L: https://learn.microsoft.com/azure/devops/organizations/security/permissions-access#azure-pipelines , https://learn.microsoft.com/azure/devops/pipelines/policies/permissions
- Que *View builds* dé acceso a artifacts, adjuntos y test results de la run: Learn no lo tabula (NO CONFIRMADO en detalle); en la práctica quien ve la run ve sus pestañas. La auditoría registra "Log access and downloads". L: azure-devops-auditing
- Recursos "abiertos" (artifacts, pipelines, test plans, work items) los puede leer cualquier pipeline del proyecto y, sin limitar el job scope, de otros proyectos. L: `/security/resources`, `/security/misc#protect-projects`
- Restringir: los permisos de pipeline son jerárquicos (proyecto → pipeline); se puede quitar *View builds* a Readers en pipelines/carpetas sensibles. L: `/pipelines/policies/permissions#set-object-level-pipeline-permissions`



---

## 8. El host del agente (usuario de servicio compartido)

El detalle con fuentes esta en `self-hosted-agents.md` §11. Lo esencial:

| Donde | Persiste | Regla |
|---|---|---|
| `$(Agent.TempDirectory)` (`_work/_temp`) | No: se vacia al acabar el job (**[OBSERVADO]**: el pipeline siguiente no encuentra lo que dejo el anterior) | Unico sitio para ficheros con secretos |
| `_work/<n>/s` y `b` | Si (**[OBSERVADO]**: el mismo pipeline lo reencuentra en su siguiente run, y **otro pipeline puede leer la carpeta de trabajo ajena**) | `workspace: clean: all` si el job deja secretos o generados sensibles |
| `.git/config` del checkout | Si (cambios locales de `git config`) | `persistCredentials` solo si hace falta; nunca `git config` con tokens |
| HOME del usuario del agente (`.gitconfig`, `.git-credentials`, `.netrc`, `.npmrc`, `.docker/`, `.azure/`, `.m2/settings.xml`, `.kube/`) | Si, para todos los pipelines del agente (**[OBSERVADO]** en un agente propio con un fichero de marca. El `docker login` real se probo en un agente de Microsoft: la credencial quedo en `~/.docker/config.json` y seguia alli en el step siguiente; entre pipelines de un agente propio no se probo con Docker) | Prohibido escribir credenciales; config por job en `_temp` (`DOCKER_CONFIG`, etc.) |
| `~/.m2/repository`, cachés npm/pnpm | Si, compartidas | Un `mvn install` de SNAPSHOT contamina a otros pipelines: `verify` salvo necesidad |
| `_work/_tool` | Si | Solo tool installers con version fijada |
| `/tmp`, `/var/tmp` | Si (**[OBSERVADO]** en `/tmp`: un fichero de un pipeline seguia alli para otro pipeline distinto), y legible por otros usuarios con umask 022 | No usar |
| Procesos en segundo plano | **[OBSERVADO]**: el agente termina al acabar el job los que conservan su variable `VSTS_PROCESS_LOOKUP_ID` (`nohup … &`, `setsid …`); uno lanzado sin ella **sobrevivió y seguía vivo en el job de otro pipeline**. No probado con `docker run -d` | Matarlos en un step `condition: always()`: no está documentado, y un contenedor o un servicio no heredan esa variable |
| `.env` del agente | Si; cada variable de entorno es una capability visible en la UI (se excluyen con `VSO_AGENT_IGNORE`) y llega a todos los jobs | Nunca secretos |
| `_diag` | Si; trazas HTTP pueden llevar secretos | Permisos 700, no adjuntar a tickets |

Patron para cualquier fichero con un secreto:

```bash
set -euo pipefail
umask 077                                                # ficheros 600, carpetas 700
tmpdir="$(mktemp -d "${AGENT_TEMPDIRECTORY}/sec.XXXXXX")"
trap 'rm -rf "$tmpdir"' EXIT                             # tambien si el script falla
printf 'Authorization: Bearer %s\n' "$API_TOKEN" > "$tmpdir/hdr"   # API_TOKEN llega por env:
curl --fail --silent --show-error -H @"$tmpdir/hdr" "https://servicio.interno/api"
```

`trap EXIT` no corre tras un SIGKILL (la cancelacion termina en SIGKILL a los ~10 s): por
eso el fichero va bajo `$AGENT_TEMPDIRECTORY`, que el agente vacia de todos modos.

Configuracion de herramientas por job, sin tocar el HOME:

```bash
export DOCKER_CONFIG="$AGENT_TEMPDIRECTORY/docker"        # docker login
export AZURE_CONFIG_DIR="$AGENT_TEMPDIRECTORY/azure"      # az login
export NPM_CONFIG_USERCONFIG="$AGENT_TEMPDIRECTORY/npmrc" # token de feed npm
export GIT_CONFIG_GLOBAL="$AGENT_TEMPDIRECTORY/gitconfig" # git >= 2.32
mvn -s "$AGENT_TEMPDIRECTORY/settings.xml" ...            # credenciales de feed Maven
git -c "http.extraheader=AUTHORIZATION: bearer $SYSTEM_ACCESSTOKEN" fetch ...  # por comando
```

⚠️ El ultimo ejemplo pone el token en argv de `git` (visible en `ps` durante el comando).
Para evitarlo, `GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=http.extraheader
GIT_CONFIG_VALUE_0="AUTHORIZATION: bearer $SYSTEM_ACCESSTOKEN" git fetch ...` (por entorno).

Credenciales para curl sin argv ni disco (bash, sustitucion de proceso):

```bash
curl_auth_cfg() {   # formato de -K/--config: escapar \ y "
  local u=${DEPLOY_USER//\\/\\\\} p=${DEPLOY_PASS//\\/\\\\}
  printf 'user = "%s:%s"\n' "${u//\"/\\\"}" "${p//\"/\\\"}"
}
CURL=(/usr/bin/curl -q --silent --show-error --fail --proto =https)   # -q: sin ~/.curlrc
"${CURL[@]}" -K <(curl_auth_cfg) "https://servidor/api/status"
```

Lo que un job anterior puede haber dejado en el HOME o en `/tmp` para robar el siguiente:

- `~/.curlrc` (proxy, `trace-ascii`, `insecure`): curl lo lee salvo que `-q` sea la **primera**
  opcion.
- `json.py` u otro modulo en `/tmp` o en el directorio de trabajo: `python3 script.py` pone en
  `sys.path[0]` la carpeta del script, y `python3 -c` / `python3 -` (stdin) el directorio actual.
  Para codigo inline o temporal, `/usr/bin/python3 -I` (aislado: sin carpeta del script, sin cwd,
  sin `~/.local`, sin `PYTHON*`). Ojo: `-I` tambien quita la carpeta del script, asi que un script
  versionado que importa modulos vecinos se ejecuta sin `-I` desde su carpeta del checkout.
- `~/.local/lib/python3.X/site-packages/usercustomize.py`, binarios en `~/.local/bin` antes en el
  PATH: rutas absolutas (`/usr/bin/curl`, `/usr/bin/python3`) en steps con secretos de produccion.

Artifacts y workspace con secretos dentro: un paquete al que se le inyecta configuracion con
credenciales, un `settings.xml` generado, un keystore: viven en `_work/<n>/a` hasta el siguiente run
de ese pipeline, legibles por cualquier job del agente. Borrarlos en un step
`condition: always()` en cuanto dejan de hacer falta, y nunca publicarlos como artifact.

**Build y deploy en el mismo agente.** Si el agente que despliega a produccion compila codigo de PR o de cualquier
rama (un build ejecuta plugins y tests: codigo arbitrario) y despues despliega con las credenciales
de produccion, el build puede dejar cualquiera de las trampas anteriores. La mitigacion real es
separar: un agente o usuario solo para deploy a produccion, sin builds de PR; como minimo, que los
builds de PR no corran en el agente que despliega.

En agentes Windows instalados en PCs de desarrollo aplica lo mismo con `$env:AGENT_TEMPDIRECTORY`, y ademas
el agente corre con la sesion del usuario del PC: un job puede leer todo lo que ese usuario
lee. Esos pools no deben recibir credenciales de produccion.

---

## 9. Cadena de suministro y aislamiento

### Aislamiento de agentes self-hosted
- Un agente pertenece a un solo pool; compartir el pool entre proyectos facilita movimiento lateral → **pool dedicado por proyecto**; pool separado para artefactos de producción y para cargas sensibles. L: `/security/misc#separate-agents-for-each-project`, `/security/overview#secure-agents`
- Cuenta del agente de mínimos privilegios: Windows → Network Service, Local Service o gMSA; Linux/macOS → usuario dedicado no-root sin sudo. ⚠️ Nunca una identidad de Entra con acceso directo a Azure DevOps (podría usar las APIs sin el token del job). ⚠️ *Project Collection Service Accounts* hereda pertenencia a *Project Collection Administrators*. L: `/security/misc#use-low-privileged-accounts-to-run-agents`
- La identidad que **registra** el agente (permiso de administrar el pool) debe ser distinta de la que lo **ejecuta**, y las carpetas del agente, accesibles solo para ella y los administradores: "they contain secrets that could be decrypted or exfiltrated". L: `/agents/linux-agent#information-security-for-self-hosted-agents`
- Agente de un solo uso: `./run.sh --once` acepta un job y se apaga (solo en modo interactivo o en contenedor, con un orquestador que lo relance). Es la forma documentada de que el agente no conserve estado entre jobs. L: `/agents/linux-agent#run-once`, `/agents/docker`
- ⚠️ No ejecutar PRs de forks en self-hosted (código externo dentro de la red corporativa). Si no queda otra: aislamiento de red y que el agente no persista estado entre jobs; Learn añade limpiar y actualizar los agentes con regularidad o usar agentes distintos por fork o rama. L: `/security/misc#use-microsoft-hosted-agents-for-fork-builds`
- Contenedores: `mountReadOnly` para `externals`, `tasks`, `tools` (y `work` si no se escribe); imágenes con tag fijo (no `latest`); límites de CPU/memoria. L: `/security/misc#lock-down-containers`
  ```yaml
  resources:
    containers:
    - container: example
      image: ubuntu:22.04
      mountReadOnly: { externals: true, tasks: true, tools: true, work: false }
  ```
- Ramas de usuario: quien tiene *Create Branch* puede introducir código y YAML modificado que corre en el mismo pipeline aunque no tenga *Contribute* → tratar YAML y código como no confiables; proteger recursos con Branch control. L: `/security/misc#user-branches`



### Herramientas, paquetes y tareas

- Version exacta de todo lo que se instala en el job: `npm i -g pkg@1.2.3`, `pip install
  pkg==1.2.3`, `npx pkg@1.2.3`, `UseNode@1` con version, tool installers con version. Sin
  version, un paquete comprometido o un cambio mayor entra solo en el siguiente run
  (criterio propio; Learn lo pide para imagenes de contenedor: tag fijo, no `latest`).
- Binarios descargados: a fichero, SHA-256 comprobado contra un valor versionado en el repo,
  y despues ejecutar. Nunca `curl | bash` ni `iex (iwr ...)`.
- Tareas con version mayor fijada (`Task@N`). Las retiradas el 24/11/2026 dejan de funcionar
  el 15/03/2027 (lista en `operations.md` §8.5). Learn anuncia para las retiradas un error de
  retirada que no hace fallar el run. **[OBSERVADO]** tres dias despues de la retirada, cuatro
  de ellas seguian ejecutandose en verde y solo con avisos: nada obliga a migrar hasta que fallen.
- Imagen del agente de Microsoft con la version del sistema (`vmImage: ubuntu-24.04`), no
  `*-latest` ni un job sin `pool` [POOL002]. Eso fija el sistema, no el contenido: la imagen se
  regenera cada semana con otras versiones de las herramientas ("Images are typically updated
  weekly", `/agents/hosted`), asi que las herramientas se fijan aparte. **[OBSERVADO]**: un job sin `pool` y otro con `ubuntu-latest`
  corrieron en Ubuntu 26 (`ImageOS=ubuntu26`) el mismo dia en que la tabla de Learn asociaba
  `ubuntu-latest` a Ubuntu 24.04; con `ubuntu-24.04`, en `ubuntu24`.
- Rutas absolutas para binarios criticos en jobs con secretos: el PATH lo puede haber
  cambiado un step anterior o un job anterior (`~/.local/bin`). L: `/security/misc#rely-on-path`
- Considera desactivar tareas del Marketplace a nivel de organizacion si no se usan.

---

## 10. Checklist de auditoria

Gravedad: **CRITICO** = secreto expuesto o codigo no confiable ejecutado con credenciales;
**ALTO** = exposicion probable o privilegio claramente excesivo; **MEDIO** = falta una
defensa en profundidad; **BAJO** = higiene. Entre corchetes, la regla de
`check_pipeline.py` que lo detecta (si la hay).

### 10.1 En el YAML

| # | Comprobacion | Gravedad tipica |
|---|---|---|
| 1 | Ningun secreto literal en el YAML ni en comentarios [SEC011, SEC003] | CRITICO |
| 2 | Ningun `$(SECRETO)` ni `System.AccessToken` dentro del texto de un script; todo por `env:` [SEC002] | ALTO |
| 2b | Ni siquiera por `env:` y luego a argv: `curl -u "$U:$P"`, `--token "$PAT"`, `-H "Authorization: ... $T"`, `docker login -p`, URLs `https://u:${T}@` [SEC017]. Cabeceras por fichero (`-H @f`), `--netrc-file`, `--password-stdin` | ALTO (MEDIO si el host no tiene otros usuarios) |
| 3 | Ningun payload de webhook ni string libre de ejecucion dentro de un script [SEC004, SEC001] | CRITICO / ALTO |
| 4 | Variable groups en el stage/job que los usa (con el grupo en la raiz, sus secretos y sus checks alcanzan a todos los stages); credenciales de un entorno solo en sus agentes [SEC013, SEC014] | ALTO |
| 5 | Sin `set -x` / `Set-PSDebug -Trace` en steps con secretos [SEC007]; sin volcar `env` [SEC008] | ALTO |
| 6 | Secretos derivados (base64, cabeceras Basic, tokens obtenidos en runtime) registrados con `task.setsecret` antes de imprimir nada; `setvariable` de un secreto solo si otro step lo necesita, y entonces con `issecret=true` [SEC009] (Learn lo desaconseja, §6) | ALTO |
| 7 | TLS verificado en todas las llamadas [SEC005] | ALTO |
| 8 | Ningun fichero con secretos fuera de `$AGENT_TEMPDIRECTORY`; nada en `/tmp` [SEC012] ni en el HOME [SEC010] | ALTO |
| 9 | Nada descargado y ejecutado sin verificar [SEC006]; paquetes y herramientas con version fijada [SEC016] | ALTO / MEDIO |
| 10 | `persistCredentials: true` solo con git autenticado [SEC015]; `checkout: none` si el job no usa el repo | MEDIO |
| 11 | Ningun artifact, adjunto, summary, wiki, email o Teams con secretos o datos personales sin necesidad | CRITICO si los hay |
| 12 | Parametros de ejecucion con `values:` o tipados; los string libres solo por `env:` y sin `$` (`replace(parameters.x, '$', '')`) [SEC001, SEC021] | MEDIO (ALTO si el job carga secretos) |
| 13 | `System.Debug` no versionado [SEC019] | MEDIO |
| 14 | Hosts internos solo desde agentes de la red interna [NET001]; credenciales de produccion nunca en agentes de desarrollo ni hosted | ALTO |
| 15 | Jobs con secretos en Linux limpian lo que dejan (procesos, copias de secure files) con `condition: always()` | MEDIO |
| 16 | Binarios criticos por ruta absoluta en jobs con secretos de produccion; `curl -q` | BAJO / MEDIO |
| 17 | Codigo Python inline o temporal con `python3 -I` en steps con secretos [SEC018] | ALTO si el fichero esta en /tmp |
| 18 | Ningun texto ajeno (commit, PR, rama, respuesta HTTP) pegado en el script ni impreso sin neutralizar `##vso` [SEC020]; `target.settableVariables: none` / `commands: restricted` en steps con secretos | ALTO |
| 19 | Parametros y variables de grupos no secretos que acaban en scripts con secretos: por `env:` y validados, y sin `$` si son texto libre (el agente expande `$(SECRETO)` tambien en `env:`, §5) [SEC021] | ALTO |
| 19b | Ninguna `condition:` de stage o job hace de control de acceso, y todas llevan funcion de estado: sin `succeeded()` el stage despliega aunque el anterior falle y aunque se cancele el run [COND001] | ALTO |
| 19c | Pool explicito y, si es de Microsoft, imagen con version [POOL002]; tareas fuera de la lista de retirada [TASK002] | MEDIO |
| 20 | Ficheros con secretos generados en el job (paquetes con configuracion inyectada, settings.xml, keystores) borrados con `condition: always()` y nunca publicados | ALTO |
| 21 | El agente que despliega a produccion no ejecuta builds de PR ni de ramas no revisadas | ALTO (arquitectura) |

### 10.2 Fuera del YAML (comprobar en Azure DevOps)

| # | Comprobacion | Donde se mira |
|---|---|---|
| 22 | Variable groups con secretos sin "Open access", autorizados pipeline a pipeline | Library > grupo > Pipeline permissions |
| 23 | Check **Branch control** (`refs/heads/main`, rama protegida; con esa opcion `main` necesita al menos una politica o el check falla tambien desde `main`) en grupos, service connections, secure files, environments, pools y repositorios (p. ej. el de templates) con acceso a produccion | Recurso > Approvals and checks |
| 24 | Environment de produccion con Approvals (no basta ManualValidation, que la quita quien edita el YAML) y Exclusive lock si varios pipelines despliegan en el (el `lockBehavior` del YAML solo ordena los runs de un mismo pipeline; escribe `lockBehavior` siempre, porque el check sin el se comporta como `runLatest`). El environment creado antes y a mano: nombrarlo en el YAML lo crea sin checks (el run espera solo a que se autorice el pipeline) | Environments > (entorno) > Approvals and checks |
| 25 | Job authorization scope limitado al proyecto y "Protect access to repositories" activo | Organization/Project settings > Pipelines > Settings |
| 26 | "Limit variables that can be set at queue time" y "Enable shell tasks arguments validation" activos; Classic deshabilitado; "Disable implied YAML CI trigger" activo o `trigger:` explicito en todos los YAML | idem |
| 27 | Cuenta `{Proyecto} Build Service` sin permisos de mas (Contribute/Create branch solo donde se hace push) | Project settings > Repositories > Security |
| 28 | PATs usados por pipelines (p.ej. `ADO_PAT`): de una cuenta de servicio y no de una persona, scope minimo, caducidad, de organizacion (los globales se retiran: 1/12/2026 o 27/01/2027 segun el apartado de Learn) | User settings del dueño / Token Administration |
| 29 | Webhooks entrantes con secreto HMAC en la service connection | Project settings > Service connections |
| 30 | Quien tiene *View builds* en pipelines que manejan datos sensibles | Pipeline > Manage security |
| 31 | Auditoria activada ("Log Audit Events") y exportada mas alla de 90 dias | Organization settings > Policies / Auditing |
| 32 | Agentes: usuario sin sudo ni grupo `docker`, `.env` sin secretos, carpeta del agente 700, identidad que lo registra distinta de la que lo ejecuta, un pool por nivel de sensibilidad | Host y Agent pools > Capabilities |

### 10.3 Formato del hallazgo

```
- [ALTO] deploy/app.yml:120 — `$(ADO_PAT)` dentro del script: el PAT queda en argv del curl
  (visible en `ps` para cualquier usuario del agente) y en el fichero temporal del script.
  → mover a `env: { ADO_PAT: $(ADO_PAT) }` y usar "$ADO_PAT"; cabecera por fichero (-H @f).
```

---

## 11. Respuesta a una fuga

Un secreto que estuvo en un log, artifact, adjunto, commit o email **esta comprometido**,
aunque se borre: pudo leerse o descargarse (la auditoria registra "Log access and
downloads", si esta activada).

1. Rotar o revocar en el origen (PAT, contraseña del servicio, Key Vault).
2. Actualizar el variable group o el vault.
3. Quitar retention leases y borrar (y destruir) las runs afectadas; si fue un commit,
   el historial de git lo conserva: la rotacion es lo unico que lo arregla.
4. Revisar la auditoria: accesos y descargas de logs, uso de service connections.
5. Corregir la causa (argv, `set -x`, valor transformado sin `setsecret`, fichero publicado)
   y anadir la regla que lo habria detectado.

Detalles documentados que conviene tener a mano:

- Borrar una run exige *Delete builds* y quitar antes las retention leases o el "retain
  indefinitely"; queda un tiempo en la pestaña **Deleted** y *Destroy builds* la elimina del
  todo. L: `/policies/retention#delete-a-run`
- Un PAT publicado en un repo **publico de GitHub** lo detecta y revoca Azure DevOps solo
  (politica de tenant activa por defecto, evento `Token.PatPublicDiscoveryEvent`). No cubre
  logs privados ni otros sitios. L: manage-pats-with-policies-for-administrators
