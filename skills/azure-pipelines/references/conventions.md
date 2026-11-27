# Convenciones de autoria y perfil de organizacion

Son convenciones de esta skill, no de Microsoft: hacen que los pipelines de un repo se lean
igual, que sus nombres sirvan de contrato y que lo propio de cada organizacion viva en un
solo sitio. Lo que una organizacion decida distinto lo dice su perfil (seccion 4) y manda
sobre esto, nunca sobre las reglas de seguridad de `SKILL.md`.

Contenido: 1 Cabecera del YAML · 2 Estructura del pipeline y de sus scripts · 3 Iconos de
`displayName` (indice generico, como elegir, formato) · 4 Perfil de organizacion (que
contiene, esquema del JSON del comprobador, como crear uno).

---

## 1. Cabecera del YAML

Cada pipeline y cada template abre con un bloque de comentarios que deja escritas las
decisiones, porque el YAML no las explica y quien lo revisa las necesita:

- Que hace y por que existe (2-4 lineas). Que no hace, si se presta a confusion.
- Disparo: manual, schedule (hora local y su equivalente UTC en los dos horarios), trigger
  de recurso o webhook.
- Stages: en que pool o agente corre cada uno y por que (que necesita alcanzar).
- Secretos: que grupo o conexion usa cada stage y para que.
- Requisitos fuera del YAML: autorizaciones de recursos, checks, definicion.
- En templates: `Uso:` con un ejemplo de llamada, parametros y outputs que produce.

Los comentarios dentro de los pasos explican el porque (el build o la incidencia que lo
motivo), no lo que ya dice el codigo.

## 2. Estructura del pipeline y de sus scripts

- **Un stage por agente o entorno distinto**, no un stage que haga de todo: cada stage carga
  solo sus variable groups y corre donde alcanza lo que necesita (regla 3 de `SKILL.md`).
- **El YAML orquesta; el script decide.** La logica va en scripts versionados
  (`scripts/<pipeline>/`) con modulos puros y tests, y el pipeline ejecuta esos tests en su
  primer paso, antes de consultar o escribir nada. Un script inline de mas de unas pocas
  lineas es candidato a salir del YAML.
- **stdout es valor de retorno; el diagnostico va por stderr.** Si el pipeline captura la
  salida de un CLI, un aviso por stdout se pierde dentro de la variable.
- **Ausencia sin error es el peor fallo**: una consulta o un filtro que no selecciona nada
  falla en rojo o se cuenta en el log, no pasa en silencio.
- **Cifras y tablas por codigo.** Si interviene un modelo de IA, solo redacta texto, y lo que
  cita (ids, rutas, versiones) se contrasta con los datos antes de usarlo.
- **Nombres como contrato**: `stage:`, `job:` y el `name:` de un step son identificadores
  que otros leen (`dependsOn`, outputs, condiciones, paneles). Antes de renombrar, busca
  quien los referencia. El step que exporta un output lleva siempre `name:`.

## 3. Iconos de `displayName`

Cada stage, job y step empieza su `displayName` por **el icono de su tipo de tarea**, el
mismo en todo el repo: en la vista de un run se distingue de un vistazo que compila, que
despliega y que toca credenciales. **La coleccion es cerrada**: la fuente es
`scripts/iconos.json` (la lee `check_pipeline.py`) y esta tabla lleva los mismos iconos en
el mismo orden (lo comprueba un test). Una organizacion puede anadir iconos propios en su
perfil; nunca sueltos en un YAML.

**Como elegir, en este orden**:

1. **El mismo paso ya existe en el repo**: copia su icono (y si encaja, su texto).
   `grep -rn 'displayName:.*Publicar' --include=*.yml` lo encuentra; ICON005 avisa si dos
   ficheros usan iconos distintos para el mismo texto.
2. **La tarea de Azure DevOps tiene icono fijo** (`por_tarea` de `iconos.json`, ICON004):
   `checkout` 📌; descargar artifacts 📥; publicarlos 📦, lleve lo que lleve el artifact;
   `PublishTestResults` y `PublishCodeCoverageResults` 🧪; instaladores de runtime
   (`UseNode`, `UsePythonVersion`, `UseDotNet`, `GoTool`) ⚙️; `JavaToolInstaller` ☕; tareas
   `*Authenticate`, `AzureKeyVault` y `DownloadSecureFile` 🔑; `ManualValidation` ✋;
   `SonarQubeAnalyze` y `SonarQubePublish` 🛡️. Las tareas que pueden hacer cosas distintas
   (`Delay`, `Bash`, `Maven`, `Docker`) no tienen icono fijo: manda lo que hace el paso.
3. **La tabla**, con los criterios que la siguen.

**Formato**: `"<N. ><icono> <texto>"`. El numero de paso, si lo hay, va antes del icono
(`"2. 🔨 Compilar"`). Un solo icono por nombre. Los `displayName` de parametros de
ejecucion y de `schedules` no llevan icono: no son pasos.

| Icono | Tarea | Ejemplos |
|---|---|---|
| 📌 | Checkout de repositorios | `Checkout del codigo`, `Checkout de las plantillas` |
| ☕ | JDK / Java: seleccionarlo o instalarlo | `Seleccionar JDK 21` |
| ⚙️ | Preparar herramientas y entorno: instalar runtimes y CLIs, leer configuracion | `Instalar Node.js`, `Leer configuracion` |
| 🔑 | Credenciales, tokens, autenticacion de feeds, certificados, secretos inyectados | `Autenticar el feed`, `Descargar certificado` |
| 🔨 | Compilar y empaquetar | `Compilar`, `Generar paquete` |
| 🧪 | Tests y publicar sus resultados o la cobertura | `Tests unitarios`, `Publicar cobertura` |
| 🔍 | Detectar, buscar, leer o extraer datos | `Detectar modulos modificados`, `Buscar commit` |
| ✅ | Validar, comprobar | `Validar parametros`, `Comprobar acceso` |
| 🩺 | Salud: health check, sondas, inventario, diagnostico e informacion del agente, refresco de configuracion en caliente | `Health check`, `Version de las herramientas del agente` |
| 🛡️ | Analisis de calidad y seguridad: analisis estatico, dependencias, secretos, quality gates | `Analisis estatico`, `Quality gate`, `Escanear secretos` |
| 🤖 | IA: llamadas a modelos y agentes, indexado semantico | `Resumir con el modelo`, `Review con IA` |
| 📊 | Generar informe, metricas, resumen o diagramas | `Generar informe`, `Resumen` |
| 📦 | Publicar artifact, adjunto o datos de extension | `Publicar paquete como artifact`, `Adjuntar informe` |
| 📥 | Descargar artifact | `Descargar artifacts del build` |
| 📝 | Publicar en la wiki o en la documentacion | `Publicar informe en la wiki` |
| 📧 | Email | `Enviar email` |
| 📢 | Chat y notificaciones (Teams, Slack) | `Notificar resultado` |
| 💬 | Comentar en una PR | `Comentar en la PR` |
| 🔀 | Ramas, merges, PRs | `Crear Pull Request`, `Merge a ramas de release` |
| 🏷️ | Tags de git o de work items | `Crear tag de release` |
| 🗂️ | Escribir en Boards (work items) | `Crear bug`, `Actualizar work items` |
| ⏳ | Esperar, programar hora o retraso | `Esperar a la hora programada` |
| ⚠️ | Aviso a usuarios: mantenimiento, ventana de despliegue | `Activar aviso de mantenimiento` |
| 🚀 | Desplegar, publicar en un registro o marketplace | `Desplegar en produccion`, `Publicar imagen` |
| 🧹 | Limpiar: disco, caches, temporales | `Limpiar workspace` |
| 🚦 | Resultado o veredicto final | `Veredicto`, `Resultado de los tests` |
| 🔢 | Versiones | `Calcular version` |
| 🎬 | Video y multimedia | `Renderizar el video` |
| ✋ | Aprobacion manual | `Revisar y aprobar` |

Criterios para elegir:

- **Si un paso hace dos cosas, manda la principal**: `Escanear secretos y generar informe`
  es 🛡️; `Comprobar servidores y adjuntar el resultado` es 🩺.
- **Los nombres de entorno no son tareas**: `Refrescar TEST` no es 🧪 porque ponga TEST.
- **Publicar** es 📦 por defecto, pero va con su destino si lo tiene: wiki 📝, email 📧
  (enviarlo), chat 📢, registro o marketplace 🚀, resultados de tests o cobertura 🧪. Subir
  algo como artifact del build es siempre 📦.
- **Ninguno encaja**: usa el de la tarea mas parecida antes que inventar uno (preparar
  Docker o Python es ⚙️, crear work items 🗂️, un resumen 📊).
- **Un solo icono, al principio** (ICON003), y con el selector de variante cuando lo lleva
  (`⚙️`, `🛡️`, `🏷️`, `🗂️`, `⚠️`), que es como esta en la coleccion (ICON002).
- **`displayName` que pone quien llama** (`${{ parameters.displayName }}`): el comprobador
  no lo ve; el icono lo pone cada llamada.

**Al cambiar iconos no se toca el texto.** Cambiar solo el icono es seguro; el texto puede
ser un contrato (un panel o un script que busca el stage por su nombre). Antes de renombrar
un texto, busca quien lo lee y valida con el preview del servidor que el YAML expandido solo
cambia en las lineas `displayName`.

Si el repo no quiere iconos, el comprobador los omite con `--skip ICON`.

## 4. Perfil de organizacion

La skill es generica. Lo que solo vale para una organizacion va en su **perfil**, que son
dos ficheros:

| Fichero | Para quien | Que lleva |
|---|---|---|
| `references/<org>.md` | Para quien escribe el pipeline | Pools y agentes (que alcanza cada uno), variable groups y service connections, plantillas del repo, patrones de scripts, gobierno (definiciones, documentacion, commits) y lecciones aprendidas con su porque |
| `scripts/profiles/<org>.json` | Para `check_pipeline.py` | Lo mismo en forma comprobable: que pool es de que entorno, que no alcanza, que no puede cargar |

Con un perfil instalado, **leelo antes de decidir pools, grupos, plantillas o nombres**.
Sin perfil, deduce esas convenciones del propio repo (pools que ya se usan, grupos, como se
llaman los stages) y pregunta lo que no se pueda deducir: no inventes nombres de pools ni
de grupos.

### 4.1 Esquema de `scripts/profiles/<org>.json`

Todas las claves son opcionales salvo `organizacion`.

| Clave | Contenido | Regla que activa |
|---|---|---|
| `organizacion` | Nombre del perfil (sale en el resumen del comprobador) | |
| `detecta.remoto` | Subcadenas del remoto `origin` que identifican los repos de la organizacion (`dev.azure.com/<org>/`) | Seleccion con `--profile auto` |
| `pools.<nombre>` | `entorno` (etiqueta: `PRO`, `TEST`...), `so` (`linux` o `windows`), `agente` y `exigeDemandDeAgente` | SEC013 (stages en agentes distintos), comentarios de `script:`, POOL001 (pool sin la demand de su agente) |
| `hostsInternos` | Expresiones regulares de hosts de la red interna | NET001 (host interno desde un agente hosted) |
| `soloDesde[]` | `patron`, `entornos`, `que`, `arreglo`: un recurso que solo se alcanza desde ciertos entornos (un relay SMTP) | NET002 |
| `sinDescargaDePipelineArtifacts` | `entornos` y `motivo` | ART001 |
| `gruposPorEntorno[]` | `patron` (regex del nombre del grupo; el ultimo grupo de captura es su entorno) y `prohibidoEn` | SEC014 (credenciales de un entorno cargadas en otro) |
| `comandosAusentes[]` | `comando`, `usa`, `entornos` | PY001 |
| `iconos` | `coleccion` y `por_tarea` que se anaden al indice generico | ICON002, ICON004 |

Sin perfil el comprobador aplica solo las reglas genericas: seguridad (SEC*), correccion,
iconos y, para saber si dos stages corren en agentes distintos, el propio nombre del pool.

### 4.2 Crear el perfil de una organizacion

1. Parte del perfil de ejemplo de los tests (`scripts/tests/fixtures/profiles/acme.json`) o de
   otro que ya haya en `references/`, como guia de que preguntas hay que responder, no como
   contenido: pools y que alcanza cada uno, grupos y conexiones, plantillas, gobierno.
2. Escribe `references/<org>.md` con lo que se pueda verificar en el repo y en Azure DevOps
   (cita `ruta:linea` o el build que lo demuestra) y marca lo que sea criterio propio.
3. Escribe `scripts/profiles/<org>.json` solo con lo que de verdad sea una regla, y anade
   un test que la haga saltar (`scripts/tests/`).
4. Menciona el perfil en la seccion «Perfil de organizacion» de `SKILL.md`.
