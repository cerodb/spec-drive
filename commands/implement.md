---
description: Start autonomous task execution loop
argument-hint: ""
allowed-tools: [Read, Write, Edit, Bash, Glob, Grep, Agent]
---

# /spec-drive:implement

The coordinator command. Orchestrates autonomous task execution by delegating each task to the appropriate agent. Never implements tasks directly.

<mandatory>
This command follows the delegation principle: it NEVER implements task code directly. It delegates implementation to an executor, then owns all trusted git/state transitions itself. The coordinator reads state, preflights task files, delegates implementation, re-runs Verify, commits implementation files, commits Spec-Drive tracking, and updates state.
</mandatory>

## When Invoked

The user has a tasks.md ready for execution, or execution is resuming after a session restart.

## Execution Flow

### Step 1: Find Active Project

Locate the spec directory:

1. Check if the current working directory contains `.spec-drive-state.json`
2. If not, scan for a `spec/` subdirectory containing `.spec-drive-state.json`
3. If not found, check the parent directory for a project root with `spec/.spec-drive-state.json`

If no active project is found, output an error:
```
No active spec-drive project found.
Run /spec-drive:new <name> to create one, or cd into the project directory.
```

Set `basePath` to the directory containing `.spec-drive-state.json`.

### Step 2: Read State

Read `{basePath}/.spec-drive-state.json`. Parse:
- `phase` -- if not "tasks" or "execution", reject
- `taskIndex` -- current task position in the full task list (0-based, including completed tasks)
- `totalTasks` -- full task count (completed + pending)
- `taskIteration` -- retry count for current task
- `maxTaskIterations` -- max retries per task (default: 5)
- `globalIteration` -- total loop iterations
- `maxGlobalIterations` -- safety cap (default: 100)

If `phase` is not "tasks" and not "execution", reject with:
```
Cannot start execution: current phase is "{phase}".
Execution requires phase "tasks" or "execution".
Run /spec-drive:tasks first to generate the task plan.
```

### Step 3: Validate Phase Checklist (first run only)

If `phase` is "tasks" (first invocation), validate the **tasks -> execution** checklist by reading `skills/spec-workflow/references/phase-checklists.md`:

1. **tasks.md exists**: Read `{basePath}/tasks.md`. If missing:
   ```
   Checklist failed: tasks.md does not exist in {basePath}
   Fix: Run /spec-drive:tasks to generate the task plan.
   ```

2. **Has unchecked tasks**: Search for `- [ ]` pattern. If no matches:
   ```
   Checklist failed: tasks.md has no unchecked tasks (all already completed or empty).
   ```

3. **Has [VERIFY] checkpoint**: Search for `[VERIFY]`. If no matches:
   ```
   Checklist failed: tasks.md has no [VERIFY] checkpoint tasks.
   Fix: Add quality checkpoint tasks at phase boundaries.
   ```

4. **Tasks have Verify fields**: Search for `Verify:` or `**Verify**:`. If no matches:
   ```
   Checklist failed: Task entries are missing Verify fields.
   Fix: Each task must include a Verify command that exits 0 on success.
   ```

<mandatory>
If ANY checklist item fails, stop immediately. Do NOT proceed to execution.
</mandatory>

### Step 4: Initialize Execution State

If `phase` is "tasks" (first run):

1. Count all numbered task entries, completed and pending, in document order. Do not count nested acceptance-criteria checkboxes.
2. If no pending numbered tasks remain, stop with error: "No unchecked tasks found in tasks.md. Nothing to execute."
3. Update state:
   - `phase` = `"execution"`
   - `taskIndex` = position of the first pending task in the full list
   - `totalTasks` = counted value
   - `taskIteration` = `1`
   - `globalIteration` = `1`
   - `awaitingApproval` = `false`
4. Write updated state to `.spec-drive-state.json`

If `phase` is already "execution" (resuming):
Before dispatch, inspect Current Task, Blockers and the current task result. If
`awaitingApproval=true`, keep the pause until the requested evidence or decision
is supplied and verified. A generic continuation is insufficient. For older
failed results with no pause flag, reconcile the failure first. Resume ordinary
recoverable work within its remaining budget. Clear an external pause only after
verifying its resolution, preserving the cursor, attempts and recovery history.

1. Re-read all numbered tasks, including completed tasks. Reconcile `totalTasks` and `taskIndex` using Step 5, not the stored index into a shrinking pending list.
2. Preserve retry counters, task results and recovery evidence. If reconciliation changes the selected task while a retry, recovery episode or parallel group is unresolved, STOP for supervised reconciliation; never transfer that evidence to another task or authorize another dispatch.
3. Existing projects need no new fields or migration. Do not reinterpret historical `taskResults` as proof of completion. If checkboxes conflict with recorded work or the task order was edited during execution, STOP and ask rather than guessing.

### Step 5: Parse Current Task

Read `{basePath}/tasks.md` and select the first pending numbered task in document order. Never apply an advancing index to a filtered list of pending tasks.

1. Build `tasks` from all numbered task entries (`- [ ] X.Y` and `- [x] X.Y`, also accepting `[X]`), including completed tasks. Ignore checkboxes inside task blocks.
2. Apply this selection rule on first invocation, every loop and resume (`completed` is the checkbox value):

```python
# Task selection reference: tasks contains every numbered task in document order.
totalTasks = len(tasks)
taskIndex = next((i for i, task in enumerate(tasks) if not task["completed"]), totalTasks)
```

3. If there are no numbered tasks, STOP: a missing/empty plan is not successful completion. If no pending task remains, go to Step 9 only after any unresolved work/recovery has been reconciled.
4. Extract the selected task's full block and parse Do, Files, Done when, Verify and Commit. Preserve this task's full-list index for result recording before selecting another task.

Do not reset retry counters just because selection is recomputed. Normal successful tracking determines completion; ambiguous interrupted tracking requires human reconciliation.

### Step 6: Coordinator Pre-flight and Dispatch

The coordinator owns git and Spec-Drive tracking state. Executors are pure implementers.

Before dispatching a Regular Task or `[P]` task:

1. Parse the task block's `Files` field into explicit repo-relative paths.
2. Check the listed files with read-only `git status`. If they have no pre-existing
   changes, proceed normally with dispatch.
3. Otherwise inspect the listed-file changes with scoped `git diff`, together with the
   current task block and preserved attempt/recovery evidence. Continue only when the
   evidence makes the changes unequivocally authorized partial
   work from this same task and resuming will preserve it. A matching filename, task
   cursor, or generic instruction to continue does not by itself prove ownership.
4. If changes are unknown, mixed with unrelated work, foreign, concurrent, or otherwise
   uncertain, preserve them and stop for a contextual decision before dispatch. Report
   the paths and relevant evidence without exposing file contents unnecessarily.
5. Never broadly stage, stash, reset, clean, overwrite, or discard changes. Do not reset
   attempt or model-recovery limits merely because partial work was recognized.

This evidence-backed preflight applies to every dispatch mechanism. It permits a bounded
same-task resume, not incidental ownership of a dirty worktree.

#### Prepare task context

Before dispatch, prepare `progressContext` from `{basePath}/.progress.md`: include Original Goal,
Current Task, Blockers, Next, relevant learnings, completed dependencies, restrictions, approval
boundaries and verification evidence needed by this task. Keep stored history intact, send only this
extract, and allow targeted follow-up reads. For parallel batches, prepare a separate extract for each
task. VERIFY checkpoints receive all evidence required by their declared verification scope.

#### Detect Task Type and Dispatch

Inspect the task description to determine the type. When this command runs through the Codex adapter,
follow the shared Codex adapter's `Paso 2 - Traducir delegación a subagente` protocol for every
regular task, parallel unit, and VERIFY subprocess boundary, and have the adapter apply it. Normalize
each dispatch to role, prompt, basePath, unitKey, and tier; resolve the current Codex selection
immediately before dispatch. VERIFY keeps its checkpoint identity and session tier, without
inventing a task tier.
For the known Codex subprocess template, add `--skip-git-repo-check` and `--json` once
each, capture JSONL stdout/stderr/exit through EOF, and keep opaque custom commands intact.

Use the adapter's interactive rule for every resolution below. Append
`--interactive-native` only to compatible interactive Codex standard requests.
Never change transport after a failed native delegation. Respect the user's
provider, privacy and budget limits before dispatching any replacement.

Before generic failure handling, construct a `DispatchResult` with `unitKey`, `cli`, `tier`,
`selectedModel` when known, `source`, original `exitCode`, `outcome` (`success`,
`unavailable_before_work`, or `other_failure`), start certainty (`yes`, `no`, or `unknown`),
and optional adapter version/signature/sanitized cause. A rejection is recoverable only when
the Codex subprocess satisfies the exact adapter signature
`codex-0.156.1-chatgpt-model-rejection-v1`: exit 1; complete parseable JSONL in the documented
event order; selected ID matches the nested status-400 `invalid_request_error` in both
`error.message` and terminal `turn.failed.error.message`; and any metadata warning exactly
matches the captured warning apart from that ID. `turn.started`, metadata alone, HTTP status,
exit code, or missing file changes do not establish work or rejection. Auth/network errors,
truncation, malformed JSONL, unknown version/shape, different ID, work events, or ambiguity
are `other_failure`; work events mean `started=yes`, uncertain start means `unknown`. Native
Agent, Coda, and opaque commands use ordinary failure handling. Sanitize diagnostics to a
fixed cause and validated selected ID.

Matching plain messages from Codex 0.180.0 are `plain_rejection_unconfirmed`,
`other_failure`, `started=unknown`. Do not decode plain messages as JSON.
On unclear start, authentication/network failures, invalid capture or partial
artifacts, pause before generic retries. Preserve evidence and the cursor, set
`awaitingApproval=true`, record the blocker and inspect before any authorized
restart. A partial artifact from this attempt means observed work. Use
`/spec-drive:doctor` to check selection and propose a compatible local override.

For a confirmed initial rejection only, preserve the task cursor, checks, iteration counters,
progress, and historical model metadata. Re-resolve the same CLI and explicit tier. If it
selects a different configured ID, persist a one-retry reservation and dispatch once. If there
is no different ID, persist `awaiting_choice` before asking one model choice. A missing answer
leaves that episode pending without another query. An invalid answer or failed write/lock/
concurrency check blocks without dispatch. A valid choice updates only
`profiles[cli][tier].model`; preserve unrelated JSON values and the existing mechanism, mode,
and permissions. Require a regular file, hold the existing lock, verify the file still matches
the bytes read, write a temporary sibling, and replace atomically. If no compatible scoped
entry exists, create only the model partial over a compatible base; an opaque or incompatible
command blocks for manual repair. Re-resolve and verify the same CLI, tier, mechanism, pre-substitution command template,
and provider before reserving the retry. Only the substituted model ID may differ in argv;
the expanded cmd necessarily changes with the ID. Any other change blocks. Reuse the same role, prompt bytes,
and unit key. A retry that starts work follows normal failure accounting; a second confirmed
rejection blocks without another query or dispatch. Success still requires the ordinary valid
artifact gate. Never add a dispatcher executable or infer a fallback model/provider.

Persist recovery under the optional `.spec-drive-state.json` `modelRecovery.episodes` field;
legacy state without this field remains valid. Build `unitKey` from a stable definition role or
task ID plus stable task-block hash. Build a SHA-256 `selectionFingerprint` from effective CLI,
tier, mechanism, selected model, command, and provider; it must exclude prompt bytes and
historical `model_used`. Key an episode by both values. Reuse the existing
`{basePath}/.execution-state.lock` for definition and task dispatch preparation, query
reservations, and retry reservations. Under that lock, compare current state and selection,
then atomically persist `awaiting_choice` before asking or `retry_reserved` before retrying.
Release the lock before user interaction or subprocess execution. Reacquire it to record the
outcome and refuse to overwrite a concurrent change. If launch or return is uncertain after a
restart, retain an uncertain reservation and block automatic redispatch. Supervised reconciliation
inspects process status, complete captures, unit and artifact; report what ran and what is unknown.
Record proven success under the existing lock and advance once without requiring a model change.
Otherwise preserve the reservation and request explicit authority before any new execution.

The same unit and fingerprint resume the existing episode. Repeated invocation, unrelated
configuration changes, malformed state, unexpected symlinks, or concurrent conflicts never
reset its limits. A confirmed pre-work rejection preserves task index, checkmarks, normal
attempt counters, progress, and history. Once a retry starts work, any later failure uses
ordinary attempt accounting and keeps partial effects. Advance only after validating the
required artifact for that unit. Archive an exhausted episode and open another only when an
explicit correction changes the effective selection and the user requests continuation; do
both atomically under the existing lock and preserve the archived record.

#### Resolve Model Tier (pre-dispatch, Regular Tasks only)

Before delegating a Regular Task, resolve its `model:` tier to a concrete dispatch mechanism:

1. Parse the `model:` field from the task block (e.g. `model: standard`, placed after `Traces:` and
   before `Cwd:`). If the field is absent, treat the tier as empty -- the resolver's inherit fallback
   handles this case.
2. Resolve only the explicit tier from the task block. Do not increase the model because the history is
   long or the environment is noisy.
3. Run the resolver via the Bash tool as
   `"${CLAUDE_PLUGIN_ROOT}/hooks/scripts/resolve-model.sh" <tier> codex` when using the
   Codex adapter. Pass the CLI explicitly so plugin-root detection cannot select another
   runtime. For other adapters, pass their explicit CLI identifier.
   `CLAUDE_PLUGIN_ROOT` points at this plugin's root. Do NOT use a bare relative path such as
   `hooks/scripts/resolve-model.sh`: the coordinator's working directory is the user's project, not the
   plugin, so a relative path is not found and every task would silently fall back to `inherit`. If
   `CLAUDE_PLUGIN_ROOT` is not set in your runtime, resolve the plugin root from the path of this
   command file (same fallback contract as `agents/coordinator.md`). `<tier>` may be empty for tasks
   with no `model:` field. Capture stdout and parse the three `key=value` lines it always emits:
   - `mechanism=` -- one of `agent`, `subprocess`, `inherit`
   - `model=` -- concrete selected model id when available, including subprocess profiles
   - `cmd=` -- command template with `{promptfile}` placeholder (set only when
     `mechanism=subprocess`; shipped `{MODEL}`/`{CMD}` profile stubs must be overridden before use)
4. Branch the dispatch on `mechanism`:
   - **`mechanism=agent`** -- invoke `spec-drive:executor` via the Agent tool WITH the resolved
     `model` added as a parameter: `Agent(subagent_type: "spec-drive:executor", model: <resolved
     model>, prompt: <executor contract>)`. Same call as the inherit case below, one field added.
   - **`mechanism=subprocess`** -- read `agents/executor-subprocess.md`, write the full CLI-neutral
     subprocess implementer prompt to a secure temporary file, and run the profile's `cmd` template via
     the Bash tool after substituting `{promptfile}` with that file path. Never substitute prompt
     content into the shell command line. Capture the subprocess's stdout and parse the trailing
     `TASK_COMPLETE` / `TASK_BLOCKED` line exactly as Step 7 parses agent results today.
   - **`mechanism=inherit`** -- current behavior: invoke `spec-drive:executor` via the Agent tool with
     no `model` parameter (the agent runs on whatever model the coordinator itself is running on).
     This is the fallback for tasks with no `model:` field and unknown/unresolvable tiers.
     For explicit tiers, missing tooling, unresolved selections and invalid
     profiles stop dispatch. Report the CLI, tier and correction needed without
     exposing raw stderr. Never silently inherit on resolver failure.

#### Regular Task (no marker)

Delegate to the `spec-drive:executor` agent via Task tool, dispatched per the resolved mechanism from
the resolution step above:

- **`mechanism=agent`**:
  ```
  Agent tool: spec-drive:executor
  model: <resolved model>

  Execute this task:

  basePath: {basePath}

  Task Block:
  {full task block text}

  Progress:
  {progressContext}
  ```

- **`mechanism=subprocess`**:
  ```
  promptFile="$(mktemp "${TMPDIR:-/tmp}/spec-drive-subprocess-prompt.XXXXXX")"
  chmod 600 "$promptFile"
  cat >"$promptFile" <<'SPEC_DRIVE_PROMPT'
  <CLI-neutral subprocess implementer contract (agents/executor-subprocess.md instructions)>

  Execute this task:

  basePath: {basePath}

  Task Block:
  {full task block text}

  Progress:
  {progressContext}
  SPEC_DRIVE_PROMPT
  Bash: <profile cmd template, {promptfile} substituted with "$promptFile">
  rm -f "$promptFile"
  ```
  Parse the subprocess's stdout for a trailing `TASK_COMPLETE` or `TASK_BLOCKED` line, same as Step 7.
  Do not put the prompt content directly on the shell command line. Do not send `agents/executor.md` verbatim to subprocess runtimes; that contract is optimized for
  Claude Code's Agent-tool execution surface and may mention tool names or delegation patterns that
  other CLIs do not implement.

- **`mechanism=inherit`** (explicit selection, compatible interactive standard
  context, absent or unknown tier):
  ```
  Task tool: spec-drive:executor

  Execute this task:

  basePath: {basePath}

  Task Block:
  {full task block text}

  Progress:
  {progressContext}
  ```

#### [VERIFY] Task

`[VERIFY]` tasks remain coordinator-owned quality checkpoints and are not converted into
regular implementation tasks. Keep the session tier and do not invent a commercial task
tier. Before a VERIFY delegation, the Codex adapter still resolves the session tier (or
empty tier when unavailable) with explicit CLI `codex` to record the current selection and
source. Do not use that lookup to change the checkpoint's session model. If VERIFY crosses
a subprocess boundary, use Paso 2 capture and artifact rules from the adapter. Delegate to
the `spec-drive:qa-engineer` agent via Task tool:

```
Task tool: spec-drive:qa-engineer

Run this verification task:

basePath: {basePath}

Task Block:
{full task block text}

Progress:
{progressContext}
```

#### [P] Parallel Batch

When the current task has a `[P]` marker:

1. Collect consecutive pending `[P]` tasks starting from the current taskIndex in the full list; stop at a completed or non-parallel task
2. Determine batch size (respect `maxConcurrency` from config, default: 2)
3. For each task in the batch, delegate to `spec-drive:executor` via Task tool with an isolated `progressFile`:
   - prepare that unit's `progressContext`
   - resolve that unit's explicit tier again with the active CLI before dispatch
   - keep the task's explicit tier unchanged; never infer it from `model_used`
   ```
   Agent: spec-drive:executor

   Execute this task:

   basePath: {basePath}
   progressFile: .progress-task-{taskIndex}.md

   Task Block:
   {task block for this specific task}

   Progress:
   {progressContext}
   ```
4. Update state with `parallelGroup`:
   ```json
   {
     "startIndex": <first task index>,
     "endIndex": <last task index>,
     "taskIndices": [<all indices>],
     "isParallel": true
   }
   ```
5. After each parallel executor returns `TASK_COMPLETE`, the coordinator serializes trusted post-processing under the existing `.execution-state.lock`:
   - re-run that task's Verify command in the trusted coordinator context
   - `git add` only that task's declared Files
   - `git commit -m "<exact Commit message>"`
   - update that task's checkbox / `model_used:` field and merge its isolated progress notes
6. After ALL parallel tasks complete and their implementation commits succeed, commit the merged tracking update separately
7. Clear `parallelGroup` from state
8. Recompute `taskIndex` with Step 5 after the batch's tracking is committed; never advance twice via Step 7

### Step 7: Handle Executor Result and Own Git

After the delegated executor completes, parse the final decisive line from its response/stdout:

- `TASK_COMPLETE`
- `TASK_BLOCKED: <reason>`
- `VERIFICATION_PASS` / `VERIFICATION_FAIL` for QA tasks

#### On TASK_COMPLETE (or VERIFICATION_PASS)

The coordinator must perform the trusted post-processing. Do not trust the executor's success signal alone.

1. Re-run the task's exact Verify command in the trusted coordinator context. This is the authoritative check before any commit.
2. For definition commands, require exit code zero and each declared output artifact to
   exist and pass its phase checklist before running any "after delegation" state update.
   For implementation/VERIFY dispatches, require the exact success signal and valid required
   artifact(s). A zero exit without its artifact is a failed dispatch: retain phase, task
   index, progress checkpoint, and attempts as appropriate; do not advance or commit.
3. If Verify fails, treat the task as failed: append the failure to `.progress.md`, increment iteration counters, and retry/stop per limits below. Do not commit.
4. Stage ONLY the task's declared `Files` paths:
   ```bash
   git add <files from Files field>
   ```
5. Commit implementation changes with the exact message from the task's `Commit` line:
   ```bash
   git commit -m "<exact Commit message>"
   ```
   If the task explicitly says "only if fixes needed" and no files changed, skip only this implementation commit and continue to tracking.
6. Mark the task as `[x]` in `{basePath}/tasks.md`.
7. Append `model_used: <tier-or-mechanism>` to the completed task's block, where the value reflects the tier/mechanism that actually executed the implementation. This is historical metadata only; it never pins future dispatches.
8. Update the progress file (`progressFile` if provided, else `{basePath}/.progress.md`):
   - add task to Completed Tasks
   - set Current Task to "Awaiting next task" with the resume point, verification status, and any pending items
   - set Next to the next resume point, verification note, and pending items
   - append only actionable, non-duplicated learnings from the executor output when useful
9. Commit tracking state separately:
   ```bash
   git add {basePath}/tasks.md {basePath}/<progressFile or .progress.md>
   git commit -m "chore(spec-drive): update progress for task <task-id>"
   ```
10. Preserve the completed task's full-list index as `completedTaskIndex` for result recording
11. Reset `taskIteration` to 1
12. Increment `globalIteration` by 1
13. Record success in `taskResults`:
   ```json
   { "<completedTaskIndex>": { "status": "success" } }
   ```
14. Recompute `taskIndex` with Step 5 and write updated state to `.spec-drive-state.json`
15. Loop back to Step 5 for the next task

#### On TASK_BLOCKED / Failure (or VERIFICATION_FAIL)

First distinguish an external wait from a retryable failure. If the task needs
independent evidence, access or a human decision that another attempt cannot
provide, persist `awaitingApproval=true` in execution and record the missing input
and exact resume condition in Current Task / Blockers in `.progress.md`. Explain
what is needed and stop. Preserve the result of any actual attempt and its cost.
Waiting itself consumes no retry and never resets limits. Apply this rule to
failed Verify checks too. Do not turn an ordinary retryable failure into a wait.
For ordinary failures the coordinator handles retries as follows.

1. Increment `taskIteration` by 1
2. Increment `globalIteration` by 1
3. Record failure in `taskResults`:
   ```json
   { "<taskIndex>": { "status": "failed", "error": "<failure details>" } }
   ```
4. Append failure details to `{basePath}/.progress.md` Learnings section
   only when they add an actionable lesson; do not duplicate a known failed approach.
   Update Current Task and Next with partial work, the last Verify result and the
   specific next action so a later session can resume without replaying the history.

**Check iteration limits:**

- If `taskIteration > maxTaskIterations`:
  ```
  Task {taskIndex} failed after {maxTaskIterations} attempts.
  Last error: {error details}
  Manual intervention required. Fix the issue and re-run /spec-drive:implement.
  ```
  STOP execution.

- If `globalIteration > maxGlobalIterations`:
  ```
  Global iteration limit ({maxGlobalIterations}) exceeded.
  Current task: {taskIndex}/{totalTasks}
  This is a safety cap to prevent infinite token burn.
  Review .progress.md for failure patterns and re-run /spec-drive:implement.
  ```
  STOP execution.

- Otherwise: write updated state and retry by looping back to Step 5

### Step 8: Continue Loop

After processing the current task result, check if there are more tasks:

- Re-read the full task list using Step 5; if any pending task remains, continue with it.
- Only if every numbered task is completed and no unresolved work remains, proceed to Step 9. A stored index alone never proves completion.

### Step 9: All Tasks Complete

When Step 5 confirms a nonempty task list with every numbered task completed and no unresolved work:

1. Output:
   ```
   ALL_TASKS_COMPLETE

   Project: {name}
   Tasks completed: {totalTasks}/{totalTasks}
   Global iterations used: {globalIteration}
   ```

2. Archive state (do NOT delete):
   - Set `phase` to `"completed"` in `.spec-drive-state.json`
   - Remove any `.progress-task-*.md` temp files
   - Remove `.execution-state.lock` directory if present: `rmdir {basePath}/.execution-state.lock 2>/dev/null || true`

3. Output final summary with any learnings from `.progress.md`

## State Persistence

The coordinator writes state after every significant event (task completion, failure, retry). This ensures the stop-watcher hook can resume execution after a session restart by re-invoking `/spec-drive:implement`.

## Constraints

<mandatory>
- Read task/state/progress files and the declared artifacts needed for trusted verification; avoid unrelated source exploration
- The coordinator owns task-scoped git staging, commits and tracking/state updates; executors MUST NOT perform them
- Local commit ownership does not authorize push, publication or unrelated git changes
- NEVER write application code -- that is the executor's job
- Executors implement and run Verify; the coordinator MUST independently re-run Verify before committing or marking completion
- NEVER make implementation decisions -- delegate and let the agent decide
- ONLY orchestrate: select task, delegate, verify, commit and update tracking/state; never implement application code
</mandatory>

## Error Handling

- If native delegation is unavailable or fails, record the blocker and pause for reconciliation without changing mechanisms or automatically retrying
- If state file becomes corrupted: attempt to reconstruct from tasks.md checkmarks and .progress.md
- If tasks.md is deleted during execution: stop with error, suggest re-running /spec-drive:tasks

Missing task tiers resolve as empty/inherit; only definitions without a tier use standard.
Opaque commands keep their existing output contract: no added flags or JSONL requirement.
