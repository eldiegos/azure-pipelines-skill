# Mejoras de la skill a partir de las pruebas reales (2026-11-27)

Lo que las pruebas de [`resultados-empiricos-2026-11-27.md`](resultados-empiricos-2026-11-27.md)
permitían cambiar en la skill. **Estado: aplicado el 27/11/2026.** Las referencias marcan cada
hecho comprobado con **[OBSERVADO]**, el comprobador tiene las reglas nuevas con sus tests
(`scripts/tests/fixtures/defaults.yml`) y el esqueleto cumple la regla nueva SEC021 (no la
cumplía: pasaba un parámetro libre a `env:` con su `$`).

Sobre el pipeline inicial del artículo, el comprobador daba 3 avisos; ahora da 6 avisos y 3
notas, y cubre los cinco fallos: `TRG001`, `SEC013`, `POOL002`, `BASH001`, `LOCK001`,
`COND001`, `OUT002`, `SEC002`, `SEC017`. Sobre el pipeline corregido, 0.

Diferencias respecto a la propuesta original:

- `SEC013` ampliada sale como nota (`info`), no como aviso, cuando los stages comparten agente:
  el comprobador no puede saber si todos los stages usan el grupo.
- `POOL002` es aviso para el job sin `pool` y nota para una imagen `*-latest` explícita.
- `COND001` cubre también los steps, como nota.
- `SEC021` cubre además los payloads de webhook que llegan a `env:` (mismo mecanismo de
  expansión; no se probó con un webhook real).
- Reglas añadidas que no estaban propuestas: `BASH001` (bash de varias líneas sin `set -e`) y
  el mensaje de `TASK002`, que ahora distingue tarea retirada de tarea obsoleta.

Dos puntos de la lista original quedaron matizados por pruebas posteriores:

- Donde dice que un check *Branch control* con el grupo en la raíz hace fallar «todos» los stages:
  lo observado es que falla el primero y los demás se omiten.
- Donde dice que se observó «lo contrario» de que los procesos en segundo plano pueden sobrevivir:
  el agente termina los que conservan su variable `VSTS_PROCESS_LOOKUP_ID`, pero uno lanzado sin
  ella sobrevivió y seguía vivo en el job de otro pipeline.

Lo que sigue es la lista original, que queda como registro.

## 1. Afirmaciones marcadas «NO CONFIRMADO» que ya se pueden confirmar

| Dónde | Qué dice hoy | Qué se observó |
|---|---|---|
| `security.md` §6, «que el script inline se materialice en un fichero temporal: NO CONFIRMADO» | Sin confirmar | Confirmado: el código de `BashV3/bash.ts` escribe el script en `Agent.TempDirectory`, y en una ejecución real el fichero `.sh` contenía la contraseña sustituida |
| `self-hosted-agents.md` §6.3, «[NO CONFIRMADO en Learn] si el script se ejecuta con `set -e`» | Sin confirmar | Confirmado que no: el código ejecuta `bash <fichero>` sin opciones, y en real un script con un comando fallido a mitad terminó en verde |
| `security.md` §3, «que declararlo en stage/job reduzca la exposición… NO CONFIRMADO como guía oficial» | Inferencia | Hay evidencia directa: con el grupo en la raíz, un check *Branch control* hace fallar **todos** los stages en una rama no permitida; con el grupo en un stage, solo ese |
| `security.md` §5, reexpansión de macros dentro de `env:` | Afirmado como criterio propio | Confirmado: un parámetro libre con `$(DEPLOY_PASSWORD)` llegó al script convertido en el secreto; `${{ replace(parameters.x, '$', '') }}` lo evita |
| `security.md` §7, enmascarado de subcadenas y transformados | Citas de Learn | Confirmado en real: un trozo de 4 caracteres y el base64 salen en claro; tras `task.setsecret`, el base64 sale como `***` |

Confirmado además en un agente propio con Linux (tres pipelines distintos, uno tras otro):

| Dónde | Qué dice hoy | Qué se observó |
|---|---|---|
| `security.md` §8 y `self-hosted-agents.md` §11.1, HOME del usuario del agente | «Sí persiste», marcado como práctica general, no doc de MS | Confirmado: un fichero escrito por un pipeline en la carpeta personal seguía allí para otro pipeline distinto |
| Ídem, `/tmp` | Práctica general | Confirmado: sigue ahí |
| Ídem, `Agent.TempDirectory` | «No: se limpia tras cada job» (Learn) | Confirmado: el siguiente pipeline no lo encuentra |
| Ídem, `_work/<n>` | Persiste (Learn) | Confirmado: el mismo pipeline lo reencuentra en su siguiente ejecución, y otro pipeline puede leer la carpeta de trabajo ajena |
| `self-hosted-agents.md` §9 y §11, procesos en segundo plano: «[NO CONFIRMADO] que el agente los mate; asumir que pueden sobrevivir» | Sin confirmar | **Observado lo contrario**: un `nohup … &` lanzado por un step ya no existía cuando se ejecutó el siguiente job. El agente (instalado como servicio) terminó ese proceso al acabar el job. Mantener la recomendación de matarlos explícitamente, pero quitar el «pueden sobrevivir» como hecho |

## 2. Comportamientos que la skill no describe y ahora se conocen

Para `yaml-syntax.md` §9.4 y `operations.md` §6.5 (bloqueo de stage con `lockBehavior`, sin *environment*):

- Sin `lockBehavior`, dos ejecuciones entran a la vez en el mismo stage.
- `sequential`: entran de una en una y por orden de llegada; ninguna se cancela.
- `runLatest`: la ejecución que ya está dentro termina; la intermedia que esperaba se cancela; la última entra después.
- `runLatest` no impide que una ejecución antigua despliegue si llega al stage cuando la reciente ya ha salido. El bloqueo evita la simultaneidad, no el despliegue de una versión vieja.

- El bloqueo de stage es de cada pipeline: dos pipelines distintos con `lockBehavior` sobre el mismo *environment* entraron a la vez. Con el check *Exclusive lock* en el *environment* (y jobs `deployment` que lo nombran), el segundo esperó al primero.
- Crear una definición cuyo YAML nombra un *environment* inexistente lo crea al momento, sin checks: confirma el aviso de `operations.md` §9.2 de no crear environments de producción «al vuelo».

- En un bloqueo de stage, `runLatest` no canceló una ejecución de `main` que esperaba cuando la ejecución posterior era de otra rama: confirma que solo cancela dentro de la misma rama.
- El check *Exclusive lock* en un *environment*, sin `lockBehavior` en el YAML, canceló la ejecución intermedia: su comportamiento por defecto es `runLatest`.

Para `operations.md` §6.5 y `yaml-syntax.md` §7.3 (horarios):

- Con un horario definido en la definición (interfaz), el `cron` del YAML no se ejecutó ni antes ni después de la hora de la interfaz; solo salió la ejecución de la interfaz.

Para `security.md` §2 (Branch control):

- Con «exigir rama protegida», el check falla incluso desde la rama permitida si esa rama no tiene ninguna política; pasa en cuanto tiene una.

Para `yaml-syntax.md` §3.6 y §4.3 (outputs y condiciones):

- Una salida se lee desde el stage siguiente aunque no se escriba `dependsOn` (la dependencia implícita basta); desde un stage que no depende directamente del productor llega vacía, sin error.
- Al cancelar una ejecución, un stage con `condition:` sin función de estado se ejecuta igualmente, con el aviso «will continue running after cancellation was requested because its condition re-evaluated to true». Es la demostración directa de la regla `and(succeeded(), …)`.

Para `operations.md` §8.5 (retirada de tareas):

- `CmdLine@1`, `CopyFiles@1`, `CacheBeta@0` y `ArchiveFiles@1`, tres días después de su retirada, se ejecutan y terminan en verde con avisos (`warning`) sobre Node 6 o sobre su obsolescencia. No aparece ningún error de retirada.

Para `self-hosted-agents.md` y `conventions.md` (imagen por defecto):

- Un job sin `pool` y otro con `vmImage: ubuntu-latest` se ejecutaron con `ImageOS=ubuntu26`; con `vmImage: ubuntu-24.04`, con `ubuntu24`. La tabla de Learn asociaba `ubuntu-latest` a Ubuntu 24.04 ese mismo día: la documentación iba por detrás de la etiqueta.

Para `yaml-syntax.md` §6 (parámetros):

- Lanzar por API con un valor fuera de `values:` devuelve HTTP 400 («The 'x' parameter value 'y' is not a valid value.») y no crea la ejecución.

Para `security.md` §2 (recursos protegidos):

- Un pipeline no autorizado para un variable group queda detenido en `Checkpoint.Authorization`; al autorizarlo por la API de permisos, la ejecución en espera continúa sola.
- Un *Branch control* que falla deja el stage como fallido con «Branch protection check failed».

## 3. Reglas nuevas para `check_pipeline.py`

El analizador dio 3 avisos sobre el pipeline inicial del artículo (`TRG001`, `SEC002`, `SEC017`) y no vio otros tres fallos que sí son detectables de forma estática:

| Regla propuesta | Qué detectaría | Por qué |
|---|---|---|
| `COND001` | `condition:` de un stage o job que no usa ninguna función de estado (`succeeded`, `failed`, `always`, `canceled`, `succeededOrFailed`) | En real, el stage desplegó tras fallar el anterior |
| `POOL002` | Job de agente sin `pool` en ningún nivel, o con una etiqueta `*-latest` | En real se ejecutó en una imagen distinta de la documentada |
| `SEC013` ampliada | Variable group en la raíz con más de un stage, aunque no declaren pools distintos | Hoy solo salta si los stages usan agentes distintos; el check de rama afecta a todos igualmente |
| `SEC021` | Parámetro `string` sin `values:` que llega a `env:` sin `replace(…, '$', '')` | En real, el parámetro llegó convertido en un secreto |
| `OUT002` | Macro `$(x)` usada en un stage cuando `x` solo se fija con `task.setvariable` en otro stage | En real, bash la ejecutó como comando y el paso salió en verde |
| `LOCK001` (info) | Stage con `deployment` o llamado como un despliegue, sin `lockBehavior` | En real, dos ejecuciones desplegaron a la vez |

`COND001` y `POOL002` son las más baratas y las que más habrían aportado en el ejemplo.

## 4. Técnica de prueba que conviene documentar

- Los jobs de servidor (`pool: server` con `Delay@1`) no consumen agente: permiten probar bloqueos, checks de recursos y horarios en una organización con un solo trabajo paralelo gratuito.
- `[skip ci]` en el mensaje del commit evita que los pushes de preparación disparen los pipelines sin `trigger`.
- La API REST basta para todo el montaje: repositorio y push, definiciones, grupo de variables, permisos por pipeline, check de rama, ejecuciones con parámetros y rama, y lectura de la línea de tiempo y los registros.
- El agente gratuito asigna tres o cuatro trabajos y se detiene unos cinco minutos: hay que agrupar las pruebas con agente en pocos jobs.
