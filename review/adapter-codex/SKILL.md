---
name: spec-drive
description: |
  Spec-driven development workflow: idea, research, requirements, design, tasks, and implementation,
  with markdown artifacts and approval gates between phases. Use when the user wants to start, resume,
  or check a spec-drive project (e.g. "new spec-drive project", "run requirements", "spec status",
  "implement the tasks", "switch spec project"). Thin router over an explicitly selected spec-drive plugin core;
  does not duplicate its command logic.
---

# Spec Drive (Codex adapter)

Companion Codex distribuido junto al core, con instalación separada. Lee los comandos
y contratos del core seleccionado; no duplica su lógica. La copia de este checkout no
modifica por sí sola ninguna skill instalada.

## Paso 0 - Resolver la fuente

Precedencia: `SPEC_DRIVE_TEST_CORE` para pruebas aisladas, luego `SPEC_DRIVE_DIR` para
la instalación elegida. Ambas apuntan a la raíz que contiene `commands/`, `agents/`
y `hooks/`, no a la carpeta de este companion. Una ruta explícita inválida detiene
la ejecución: no se ignora ni se busca otra versión en caches.

Si ninguna variable está definida, se admite el layout anterior de una skill instalada
con un core en `../../core`, sólo cuando esa ruta contiene los archivos requeridos.
Este fallback es compatibilidad opcional, no un requisito de instalación.

Ejecutá este bloque en el mismo shell que los comandos dependientes:

```bash
if [ -n "${SPEC_DRIVE_TEST_CORE:-}" ]; then
  spec_drive_core_candidate="$SPEC_DRIVE_TEST_CORE"
elif [ -n "${SPEC_DRIVE_DIR:-}" ]; then
  spec_drive_core_candidate="$SPEC_DRIVE_DIR"
else
  spec_drive_adapter_real="$(python3 -c "import os; print(os.path.realpath(os.path.expanduser('~/.codex/skills/spec-drive')))")" || exit 1
  spec_drive_core_candidate="$spec_drive_adapter_real/../../core"
fi

if [ ! -f "$spec_drive_core_candidate/hooks/scripts/resolve-model.sh" ] ||
   [ ! -f "$spec_drive_core_candidate/commands/implement.md" ] ||
   [ ! -f "$spec_drive_core_candidate/agents/executor.md" ]; then
  echo "Spec-Drive: core no encontrado o incompleto; definí SPEC_DRIVE_DIR (instalación) o SPEC_DRIVE_TEST_CORE (prueba) con la raíz del core." >&2
  exit 1
fi
CLAUDE_PLUGIN_ROOT="$(cd "$spec_drive_core_candidate" && pwd -P)" || exit 1
export CLAUDE_PLUGIN_ROOT
```

Conservá esa raíz durante la sesión y registrá qué candidato se está usando.
Un export no sobrevive entre llamadas independientes de shell: repetí este bloque
o pasá la misma ruta explícita en cada comando que lo necesite. Para un piloto,
leé este companion por su ruta y usá `SPEC_DRIVE_TEST_CORE` en una sesión y proyecto
aislados, sin reemplazar la skill estable ni sus overrides.

## Paso 1 - Enrutar la intención del usuario

| El usuario quiere... | Comando | Archivo a leer y seguir |
|---|---|---|
| Crear un proyecto nuevo | `new` | `$CLAUDE_PLUGIN_ROOT/commands/new.md` |
| Correr o repetir research | `research` | `$CLAUDE_PLUGIN_ROOT/commands/research.md` |
| Generar requirements | `requirements` | `$CLAUDE_PLUGIN_ROOT/commands/requirements.md` |
| Generar design | `design` | `$CLAUDE_PLUGIN_ROOT/commands/design.md` |
| Generar tasks | `tasks` | `$CLAUDE_PLUGIN_ROOT/commands/tasks.md` |
| Ejecutar el loop de implementación | `implement` | `$CLAUDE_PLUGIN_ROOT/commands/implement.md` |
| Ver estado del proyecto activo | `status` | `$CLAUDE_PLUGIN_ROOT/commands/status.md` |
| Listar todos los proyectos | `list` | `$CLAUDE_PLUGIN_ROOT/commands/list.md` |
| Cambiar de proyecto activo | `switch` | `$CLAUDE_PLUGIN_ROOT/commands/switch.md` |
| Cancelar la ejecución activa | `cancel` | `$CLAUDE_PLUGIN_ROOT/commands/cancel.md` |
| Iterar specs tras un hallazgo en ejecución | `refactor` | `$CLAUDE_PLUGIN_ROOT/commands/refactor.md` |
| Pedir ayuda / ver comandos | `help` | `$CLAUDE_PLUGIN_ROOT/commands/help.md` |
| Diagnosticar selección de modelo | `doctor` | `$CLAUDE_PLUGIN_ROOT/commands/doctor.md` |

Leé el archivo correspondiente completo y seguí sus pasos literalmente, con tus propias
herramientas (lectura de archivos, shell, edición) en lugar de las de Claude Code: son
equivalentes. El `cwd` relevante es el directorio de trabajo actual del usuario, igual que en
Claude Code: los comandos ya saben buscar `.spec-drive-state.json` ahí, en `spec/`, o en el
directorio padre.

`tasks-cmd.md` es un duplicado exacto de `tasks.md` (existe por una colisión de nombre de comando
propia de Claude Code): no hace falta leerlo aparte.

## Paso 2 - Traducir delegación a subagente

Los comandos `new`, `research`, `requirements`, `design`, `tasks` e `implement`
aplican este protocolo a cada delegación `Agent` o `Task tool`. El coordinador
elige y reserva. El adaptador ejecuta una vez y devuelve el resultado.

### Identificar la unidad antes de elegir

Normalizá `role, prompt, basePath, unitKey, tier`. En `Agent: spec-drive:<role>`
tomá el rol del encabezado y el prompt del cuerpo. En `Task tool` usá
`subagent_type` y `prompt`. Resolvé las variables y la ruta absoluta de
`basePath`. Conservá los bytes del prompt de la unidad.

- Para definición usá fase y rol como `unitKey`. Solo una definición sin nivel
  usa `standard`. Para tareas usá ID y hash estable del bloque. Conservá el nivel
  explícito aunque el rol diga `model: inherit`. Una tarea sin nivel pasa cadena
  vacía y hereda. `model_used` es histórico.
- VERIFY conserva identidad y modelo de sesión. Consultá el nivel de sesión o
  cadena vacía solo para registrar el origen. Si cruza un subprocess, aplicá la
  captura y validación de artefactos sin sustituir su modelo.
- Antes de resolver, verificá aprobaciones, reservas, fallos y éxitos por
  `unitKey` entre todas las selecciones. Conciliá cualquier pendiente incluso
  si cambió el perfil. Aplicá una sola vez un éxito ya acreditado.

### Elegir antes del primer envío

Resolvé la base actual con contexto vacío. Sin indicios de indisponibilidad,
mantené el despacho ordinario dentro del permiso vigente sin exigir otra prueba
de acceso. El proyecto no concede permisos.

Para una alternativa verificá por unidad, incluidas las paralelas, nivel,
capacidades, herramientas, esfuerzo exigido, cuenta, proveedor, privacidad y
presupuesto restante compartido. Justificá la equivalencia con un sucesor
oficial documentado, una sesión compatible o una validación aplicable. Cotejá
los límites con datos efectivos del host o evidencia vigente del mismo entorno.
El catálogo y el nombre por sí solos no acreditan capacidad ni acceso.

Si la cuenta ya rechazó una preferencia o consta su retiro, descartala mientras
siga vigente esa evidencia. Para una unidad nueva elegí una opción compatible
dentro del permiso actual sin preguntar de nuevo ni sondear al proveedor.
Revalidá cualquier opción reutilizada en esta ejecución. Si falta acreditar un
límite obligatorio, hacé cero envíos, registrá qué falta y pausá Stop con
`awaitingApproval=true`. Si solo falta una decisión, hacé una propuesta concreta
con el motivo y permiso necesarios, una sola vez. La elección previa nunca autoriza
repetir un envío.

Usá el selector del core elegido. Pasá un solo contexto como argumento separado.
La llamada sin contexto de los comandos de definición consulta la base.

```bash
bash "$CLAUDE_PLUGIN_ROOT/hooks/scripts/resolve-model.sh" "$TIER" codex "$CONTEXT"
```

| Contexto | Condición y comprobación |
|---|---|
| Vacío | Conservá el perfil efectivo. Prevalece el local por CLI y nivel, luego el global histórico. Validá también la base de un override parcial. |
| `--interactive-native` | Preferí la sesión interactiva compatible de Codex standard cuando el host permite delegar. Exigí `mechanism=inherit` y `source=session:interactive-native` para atribuirle esa selección. |
| `--runtime-default` | Solo antes del primer envío de Codex standard independiente autorizado, sin selección local. Verificá los límites efectivos del proceso nuevo por separado. Exigí `selection=runtime_default`, `mechanism=subprocess` y `model=` vacío. |
| `--run-model=ID` | Sustituto temporal distinto y justificado para un nivel Codex válido con plantilla conocida. Exigí `selection=run_model` y el ID elegido. |
| `--run-model=ANTERIOR,NUEVO` | Solo con excepción explícita del usuario para esta unidad. ANTERIOR debe coincidir con el ID local efectivo y NUEVO debe ser distinto. Exigí `selection=run_model` y NUEVO. La coincidencia nunca acredita permiso. |

Respetá las fijaciones del usuario. Una selección local prevalece salvo excepción
coincidente. Nunca escribas perfiles ni cambies la tarea para elegir otro modelo.
Bajo el lock existente, revalidá base, `source`, `base_source` si existe,
`cli`, `tier`, `mechanism`, `model`, plantilla, `cmd` y selección antes de invocar.
Un error, una discrepancia o una configuración inválida detienen el despacho.
Para diagnosticar pasá el mismo contexto a `doctor.sh` sin ejecutar el comando.

### Ejecutar y acreditar el resultado

Leé el contrato de `$CLAUDE_PLUGIN_ROOT/agents/<role>.md`. Para el ejecutor en
subprocess usá `agents/executor-subprocess.md`. Liberá el lock antes de invocar.
Con `inherit` delegá nativamente en la sesión. Con `agent` usá el modelo resuelto
si lo permite el host. Si la vía nativa no está disponible o falla, pausá Stop
con `awaitingApproval=true` y conciliá sin cambiar de mecanismo.

Con `subprocess` prepará un promptfile privado (`mktemp`, modo 600) con contrato
y prompt resuelto. Escapá la ruta como un solo argumento respetando las comillas
de `{promptfile}`. Nunca interpolés el prompt en el shell. Reconocé la plantilla
original exacta desde la entrada o base antes de sustituir `{MODEL}`.

- `codex exec -m {MODEL} -s workspace-write -- < {promptfile}` usa el ID que
  ya expandió el selector.
- `codex exec -s workspace-write -- < {promptfile}` solo es conocida cuando el
  selector devuelve `selection=runtime_default` sobre la base anterior. Omití `-m`.

Para ambas agregá `--skip-git-repo-check` y `--json` una sola vez cada uno antes
de `--`. Conservá stdin y sandbox. Capturá stdout JSONL completo, stderr y código
real por separado hasta EOF. Exigí eventos válidos y completos. Leé la señal
final del último mensaje del asistente. Conservá los comandos opacos tal como
los resolvió el selector, incluso si se parecen al comando expandido. Mantené
su formato propio sin agregar flags, exigir JSONL, inferir ID ni sustituirlo.

Devolvé el `DispatchResult` de `agents/coordinator.md`. Solo un resultado exitoso
(`exitCode=0` para subprocess) con señal exigida y artefacto válido para la
unidad permite avanzar una vez. Respetá las aprobaciones de fase y la verificación
del coordinador. Ante fallo o artefacto ausente conservá el punto de reanudación.

Registrá en `.progress.md` unidad, CLI, nivel, preferencia, evidencia y motivo,
origen saneado, mecanismo, ID o modalidad solicitada, ID observado o `unknown`,
código de salida si existe y resultado. Usá solo la categoría de origen y los ID
validados. Omití datos de cuenta, rutas privadas, secretos, comandos, prompts
y errores crudos. Nunca deduzcas el ID observado del solicitado.

### Clasificar antes del manejo genérico

Solo la firma `codex-0.156.1-chatgpt-model-rejection-v1` de Codex 0.156.1 en
la plantilla conocida con ID explícito, sin trabajo iniciado ni artefacto parcial
del intento, acredita `outcome=unavailable_before_work` y `started=no`. Exigí
toda la evidencia siguiente.

1. Proceso terminado con exit 1 y JSONL completo y válido con `thread.started`,
   opcionalmente el único aviso de metadata `item.completed`/`item.type=error`
   idéntico a la captura 0.156.1 salvo el ID, `turn.started`, `error` y
   `turn.failed` terminal. Ningún evento adicional.
2. Tanto `error.message` como `turn.failed.error.message` contienen JSON anidado
   que parsea al mismo objeto con `type=error`, `status=400`,
   `error.type=invalid_request_error` y el ID explícito exacto de `selectedModel`
   en `error.message="The '<selectedModel>' model is not supported when using Codex with a ChatGPT account."`.
3. Conservá versión, firma y causa fija saneada. Un HTTP 400, exit 1, aviso,
   `turn.started` o ausencia de archivos por separado no prueban el rechazo.

El rechazo en texto plano de Codex 0.180.0, aun coincidente en ambos mensajes,
es `plain_rejection_unconfirmed`, `other_failure`, `started=unknown`. Nunca lo
decodifiques como JSON. Ante un fallo con identidad sin cotejo, formato o
versión desconocidos, autenticación, red, captura truncada, evidencia ambigua
o trabajo observado, registrá `other_failure`. Si hubo trabajo o efectos parciales,
usá `started=yes`. Ante incertidumbre usá `started=unknown`. En esos fallos preservá la evidencia,
pausá Stop con `awaitingApproval=true` y conciliá antes de una nueva ejecución
autorizada. El predeterminado sin ID explícito, Agent nativo, Coda y comandos
opacos carecen de firma para repetir automáticamente.

### Reservar un único reintento

Usá el campo opcional `modelRecovery.episodes` de `.spec-drive-state.json`.
Combiná `unitKey` con el `selectionFingerprint` SHA-256 de CLI, nivel, mecanismo,
modelo, comando y proveedor del rechazo original. Excluí los bytes del prompt
y `model_used`. Conservá esa clave durante el episodio. Bajo el lock existente
`{basePath}/.execution-state.lock` validá estado, episodio y selección en cada
transición y persistí atómicamente sin sobrescribir cambios concurrentes.

1. Todo rechazo confirmado preserva cursor, checks, contadores normales,
   progreso e historial. Solo para el primero registrá `awaiting_choice`, ID
   fallido, `choiceQueries=0` y `retryReservations=0`. Si hay un sustituto distinto,
   acreditado y autorizado, seguí sin consultar. Si falta una decisión, reservá
   `choiceQueries=1` antes de preguntar. Liberá el lock y presentá una única
   propuesta concreta con el motivo y el permiso necesario. Sin respuesta,
   esperá sin repetir la pregunta. Una respuesta inválida, conflicto o fallo de
   persistencia bloquea el despacho.
2. Revalidá permisos, límites y sustituto con `--run-model=ID` o la excepción de
   pin autorizada para esa unidad. Nunca uses `--runtime-default` como reintento.
   Exigí la misma base, CLI, nivel, cuenta, proveedor, mecanismo, plantilla,
   unidad, rol y bytes de prompt. En argv solo puede cambiar el ID. Persistí
   `retry_reserved`, `retryReservations=1` y el ID elegido antes de invocar fuera
   del lock. Recuperá el lock para conciliar. Un segundo rechazo deja `blocked`
   sin otra consulta ni despacho. Si hubo trabajo y falló, aplicá el conteo normal
   y conservá los efectos. Marcá `resolved` solo tras validar el éxito.
3. Al retomar, una reserva pendiente detiene el despacho automático. Si hay duda
   sobre el inicio o retorno, conservá la reserva y fijá `awaitingApproval=true`.
   Conciliá proceso, capturas, unidad y artefacto bajo supervisión. Acreditá bajo
   lock el éxito ya obtenido y avanzá una vez. Si falta evidencia, detallá la
   incertidumbre y exigí autorización explícita antes de ejecutar de nuevo.
   Reinicios, cambios de perfil, estado corrupto o symlinks inesperados nunca
   reinician límites. Archivá un episodio agotado y abrí otro bajo el mismo lock
   solo tras una corrección explícita que cambie la selección efectiva y un pedido
   de continuar del usuario. Conservá el registro archivado.

### Evidencia local 1.4.3

`test/test-model-recovery.sh` usa exclusivamente una captura sintética
del repositorio; no consume los booleanos de `cases.json/rejection.jsonl` históricos.
`--evidence DIR` exige `agent.json` y `task.json`, producidos por un coordinador siguiendo
este protocolo con CLI controlada (sin proveedor), y abre los archivos referenciados.

Cada manifest tiene `schemaVersion:2`, `guided:true`, `shellReplay:false`, `kind` Agent/Task,
`role`, `unitKey`, `episodeKey`, `scenario` success/interrupted, `dispatches` 2/1,
`choiceQueries` 0/1, `templateArgv` con un argumento `{MODEL}`, e `invocations` (rutas JSON).
Cada invocation contiene `unitKey,role,cli,tier,mechanism,provider,model,argv,prompt,
stdoutJsonl,stderr,exitCode`. Las rutas son relativas al manifest y quedan dentro de DIR.
`prompt` referencia bytes sintéticos efectivamente recibidos por la CLI; stdout y stderr
son capturas completas. Un manifest booleano no sustituye estos archivos.

`snapshots` referencia estados Spec-Drive JSON reales: `before,afterRejection,
afterReservation,afterRestart` y `afterSuccess` en éxito. El episodio conserva los nombres
del schema: `choiceQueries,retryReservations,status,unitKey,selectionFingerprint`.
Rechazo/reserva preservan todos los campos fuera de modelRecovery. Éxito de Agent/task-planner
cambia design→tasks y awaitingApproval=true; ejecución avanza taskIndex una vez.
Éxito exige además `artifact:{path,sha256}`, bytes no vacíos y episodio resolved.
Interrupción exige `hookAfterRestart`, captura del hook real que bloquea la reserva,
y estado idéntico a afterReservation. El lector no ejecuta recuperación ni reemplaza
la revisión del artefacto realizada por el coordinador.

Estos archivos prueban coherencia de la captura, no autentican por sí solos quién la produjo
ni disponibilidad comercial. Las pruebas unitarias crean fixtures con guided=false y
shellReplay=true; nunca se presentan como integración guiada. Capturas históricas sin estos
campos quedan incompletas y deben renovarse, no darse por aprobadas.
