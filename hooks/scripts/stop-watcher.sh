#!/bin/bash
# Stop Hook for Spec-Drive
# Execution loop driver — detects active projects and outputs continuation prompts
# 1. Finds active project (cwd or ~/spec-drive-projects/)
# 2. Validates state file integrity
# 3. Checks for completion / iteration limits
# 4. Outputs continuation prompt for execution or auto mode
# 5. Cleans up orphaned temp progress files

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/resolve-config.sh"

# Read hook input from stdin
INPUT=$(cat)

# Bail out cleanly if jq is unavailable
command -v jq >/dev/null 2>&1 || exit 0

# A block decision prevents Stop and creates another model turn. Diagnostics
# must never become prompts. Both clients accept an empty object for no action.
notice() { jq -Rs '{systemMessage: .}'; }
resume_once() { jq -Rs '{decision: "block", reason: .}'; }

# Never chain continuations in the same turn, even after a state change.
CWD=$(jq -ser '
    select(length == 1) | .[0] |
    select((has("stop_hook_active") | not) or .stop_hook_active == false) |
    .cwd | select(type == "string" and length > 0)
' <<<"$INPUT" 2>/dev/null || true)
if [ -z "$CWD" ]; then
    printf '{}\n'
    exit 0
fi

# Get transcript path for completion check
TRANSCRIPT_PATH=$(jq -r '.transcript_path // empty' <<<"$INPUT" 2>/dev/null || true)

# Default project root (overridable via workspace or XDG config)
PROJECT_ROOT="$(spec_drive_resolve_project_root "$CWD")"

PROJECT_ROOT_REAL="$(portable_realpath "$PROJECT_ROOT")"

is_safe_spec_path() {
    local candidate="$1"
    [ -n "$candidate" ] || return 1
    [ -d "$candidate" ] || return 1
    local resolved
    resolved="$(portable_realpath "$candidate")"
    case "$resolved" in
        "$PROJECT_ROOT_REAL"/*/spec) return 0 ;;
        *) return 1 ;;
    esac
}

# --- Project Discovery ---
# Primary: check if cwd itself has a spec/ subdir with state
SPEC_PATH=""
STATE_FILE=""

# Also check if cwd IS the spec dir
if [ -f "$CWD/.spec-drive-state.json" ]; then
    SPEC_PATH="$CWD"
    STATE_FILE="$SPEC_PATH/.spec-drive-state.json"
elif [ -f "$CWD/spec/.spec-drive-state.json" ]; then
    SPEC_PATH="$CWD/spec"
    STATE_FILE="$SPEC_PATH/.spec-drive-state.json"
# Check parent dir (user might be in spec/ subdir)
elif [ -f "$(dirname "$CWD")/spec/.spec-drive-state.json" ] 2>/dev/null; then
    SPEC_PATH="$(dirname "$CWD")/spec"
    STATE_FILE="$SPEC_PATH/.spec-drive-state.json"
# Secondary: count execution and auto projects together. A project-bound
# cwd above takes precedence. A workspace cannot choose between two matches.
elif [ -d "$PROJECT_ROOT" ]; then
    for dir in "$PROJECT_ROOT"/*/spec; do
        state="$dir/.spec-drive-state.json"
        [ -f "$state" ] && [ ! -L "$state" ] && is_safe_spec_path "$dir" || continue
        if jq -e '.awaitingApproval == false and
            (.phase == "execution" or
             (.mode == "auto" and (.phase | IN("idea","research","requirements","design","tasks"))))' \
            "$state" >/dev/null 2>&1; then
            if [ -n "$SPEC_PATH" ]; then
                notice <<<"Ambiguous Active Spec. Open the intended project before resuming."
                exit 0
            fi
            SPEC_PATH="$dir"
            STATE_FILE="$state"
        fi
    done
fi

# No active project found — nothing to do
if [ -z "$SPEC_PATH" ] || [ -z "$STATE_FILE" ]; then
    printf '{}\n'
    exit 0
fi

if ! is_safe_spec_path "$SPEC_PATH"; then
    notice <<EOF
## Unsafe Spec Path

Resolved spec path is outside the approved project root:
$SPEC_PATH
EOF
    exit 0
fi

# --- State Validation ---
if [ -L "$STATE_FILE" ]; then
    notice <<'RECOVERY'
## Unsafe State Path

`.spec-drive-state.json` is a symlink. Refusing to follow it or resume execution.
Inspect the path and recovery episode before continuing.
RECOVERY
    exit 0
fi

if ! STATE=$(jq -cse 'select(length == 1) | .[0] | select(type == "object")' "$STATE_FILE" 2>/dev/null); then
    notice <<'RECOVERY'
## Corrupt State Detected

The file `.spec-drive-state.json` is invalid JSON.

### Recovery Steps
1. Check git history: `git log --oneline -5 -- .spec-drive-state.json`
2. Compare the last good version with current artifacts before any repair
3. If no git history, manually reconstruct from `.progress.md` task checkmarks
4. Run `/spec-drive:status` to verify state after recovery
RECOVERY
    exit 0
fi

# --- Read State ---
# Read a single snapshot. Missing legacy counters retain their defaults.
if ! jq -e '
    def integer_from($min): type == "number" and floor == . and . >= $min and . <= 9007199254740991;
    (.awaitingApproval | type == "boolean") and
    (.phase | IN("idea","research","requirements","design","tasks","execution","completed")) and
    ((has("mode") | not) or (.mode | IN("normal","auto"))) and
    ((has("name") | not) or (.name | type == "string")) and
    (all(.taskIndex, .totalTasks; . == null or integer_from(0))) and
    (. as $state | all("globalIteration","taskIteration","maxGlobalIterations","maxTaskIterations";
        . as $key | ($state | (has($key) | not) or (.[$key] | integer_from(1))))) and
    (.phase != "execution" or ((.taskIndex | integer_from(0)) and (.totalTasks | integer_from(0)) and .taskIndex <= .totalTasks)) and
    ((has("taskResults") | not) or (.taskResults | type == "object" and all(.[]; .status | IN("pending","success","failed"))))
' <<<"$STATE" >/dev/null 2>&1; then
    notice <<<"Invalid Spec-Drive state. Inspect the phase, approval flag and counters before resuming."
    exit 0
fi
NAME=$(jq -r '.name // "unknown"' <<<"$STATE")
PHASE=$(jq -r '.phase' <<<"$STATE")
MODE=$(jq -r '.mode // "normal"' <<<"$STATE")
TASK_INDEX=$(jq -r '.taskIndex // 0' <<<"$STATE")
TOTAL_TASKS=$(jq -r '.totalTasks // 0' <<<"$STATE")
TASK_ITERATION=$(jq -r '.taskIteration // 1' <<<"$STATE")
MAX_TASK_ITER=$(jq -r '.maxTaskIterations // 5' <<<"$STATE")
GLOBAL_ITERATION=$(jq -r '.globalIteration // 1' <<<"$STATE")
MAX_GLOBAL_ITER=$(jq -r '.maxGlobalIterations // 100' <<<"$STATE")
AWAITING=$(jq -r '.awaitingApproval' <<<"$STATE")

# Recovery episodes are optional for compatibility with legacy state. A present
# but malformed block is never treated as empty, since doing so could reset limits.
if jq -e 'has("modelRecovery")' <<<"$STATE" >/dev/null 2>&1; then
    if ! jq -e '
        (.modelRecovery | type == "object") and
        ((.modelRecovery | keys) == ["episodes"]) and
        (.modelRecovery.episodes | type == "object") and
        ([.modelRecovery.episodes[]? |
          (type == "object" and
           (.status as $s | ["awaiting_choice", "retry_reserved", "blocked", "resolved", "archived"] | index($s) != null) and
           (.choiceQueries | type == "number" and floor == . and . >= 0 and . <= 1) and
           (.retryReservations | type == "number" and floor == . and . >= 0 and . <= 1) and
           (.unitKey | type == "string" and length > 0) and
           (.selectionFingerprint | type == "string" and test("^[a-f0-9]{64}$")) and
           ((has("reservationCertainty") | not) or (.reservationCertainty == "certain" or .reservationCertainty == "uncertain")) and
           ((has("archiveReason") | not) or .archiveReason == "explicit_effective_correction_and_continue") and
           ([to_entries[] | select(.key == "failedModel" or .key == "selectedModel" or .key == "createdAt" or .key == "updatedAt") | .value | type == "string"] | all) and
           ((keys - ["unitKey", "selectionFingerprint", "status", "choiceQueries", "retryReservations", "reservationCertainty", "failedModel", "selectedModel", "archiveReason", "createdAt", "updatedAt"]) == []))] | all)
    ' <<<"$STATE" >/dev/null 2>&1; then
        notice <<'RECOVERY'
## Corrupt Recovery State

The optional `modelRecovery` block is malformed. It was not reset or ignored.
Inspect the state and recovery evidence before continuing; do not dispatch or
ask for another choice until the persisted episode is repaired.
RECOVERY
        exit 0
    fi
    RECOVERY_BLOCKING=$(jq -r '
      [.modelRecovery.episodes[]? |
       select(.status == "awaiting_choice" or .status == "blocked" or
              .status == "retry_reserved")]
      | length > 0
    ' <<<"$STATE")
    if [ "$RECOVERY_BLOCKING" = "true" ]; then
        notice <<'RECOVERY'
## Recovery Episode Pending

A persisted model recovery episode is awaiting a choice, blocked, or has a
pending retry reservation (regardless of certainty). Resume must inspect that same unit and episode;
do not ask again, reserve another retry, or dispatch it automatically.
RECOVERY
        exit 0
    fi
fi

if [ "$AWAITING" = "true" ] || [ "$PHASE" = "completed" ]; then
    printf '{}\n'
    exit 0
fi

# --- Check transcript for ALL_TASKS_COMPLETE ---
if [ -n "$TRANSCRIPT_PATH" ] && [ -f "$TRANSCRIPT_PATH" ]; then
    if tail -100 "$TRANSCRIPT_PATH" 2>/dev/null | grep -q "^ALL_TASKS_COMPLETE$"; then
        printf '{}\n'
        exit 0
    fi
fi

# --- Check global iteration limit ---
if [ "$GLOBAL_ITERATION" -ge "$MAX_GLOBAL_ITER" ]; then
    notice <<EOF
## Iteration Limit Reached

Spec **$NAME** hit the global iteration cap ($GLOBAL_ITERATION/$MAX_GLOBAL_ITER).

This safety limit prevents infinite token burn. To continue:
1. Review .progress.md for stuck tasks
2. Increase maxGlobalIterations in .spec-drive-state.json if needed
3. Run /spec-drive:implement to resume
EOF
    exit 0
fi

# --- Execution phase: output continuation prompt ---
if [ "$PHASE" = "execution" ] && [ "$TASK_INDEX" -lt "$TOTAL_TASKS" ]; then
    # The counter is the upcoming attempt (1-based). The last allowed
    # attempt may run, but an exhausted task must not be dispatched again.
    if [ "$TASK_ITERATION" -gt "$MAX_TASK_ITER" ]; then
        notice <<<"Task iteration limit reached. Review progress before resuming."
        exit 0
    fi
    # A historical failure may require external evidence. Only the coordinator
    # can distinguish that case from an ordinary retry. Never parse error prose.
    if jq -e '(.taskResults[.taskIndex | tostring].status // "pending") != "pending"' <<<"$STATE" >/dev/null; then
        notice <<<"Review the recorded task result and blockers before resuming with /spec-drive:implement."
        exit 0
    fi
    resume_once <<EOF
Continue spec: $NAME (Task $((TASK_INDEX + 1))/$TOTAL_TASKS, Iter $GLOBAL_ITERATION)

## State
Path: $SPEC_PATH | Index: $TASK_INDEX | Iteration: $TASK_ITERATION/$MAX_TASK_ITER

## Resume
1. Read $SPEC_PATH/.spec-drive-state.json and $SPEC_PATH/tasks.md
2. Follow /spec-drive:implement Step 5: select the first pending numbered task in the full list, not a stored index into pending tasks; reconcile unresolved recovery before dispatch
3. On TASK_COMPLETE: coordinator independently re-runs Verify, commits declared files, then updates tracking/state
4. Output ALL_TASKS_COMPLETE only after checking that every numbered task is completed and no unresolved work remains

## Critical
- Delegate via Task tool — do NOT implement yourself
- On failure: increment taskIteration, retry up to max
EOF
fi

# --- Auto mode: continue analysis phases ---
if [ "$MODE" = "auto" ] && [ "$PHASE" != "execution" ]; then
    # Determine next phase command
    NEXT_PHASE=""
    case "$PHASE" in
        idea)       NEXT_PHASE="research" ;;
        research)   NEXT_PHASE="requirements" ;;
        requirements) NEXT_PHASE="design" ;;
        design)     NEXT_PHASE="tasks" ;;
        tasks)      NEXT_PHASE="implement" ;;
    esac

    if [ -n "$NEXT_PHASE" ]; then
        resume_once <<EOF
Continue spec: $NAME (Auto mode — phase: $PHASE)

## Resume
1. Read $SPEC_PATH/.spec-drive-state.json
2. Run /spec-drive:$NEXT_PHASE to continue auto cycle
3. Validate phase checklist before proceeding
EOF
    fi
elif [ "$PHASE" != "execution" ] || [ "$TASK_INDEX" -ge "$TOTAL_TASKS" ]; then
    printf '{}\n'
fi

# --- Cleanup orphaned .progress-task-*.md files older than 60 min ---
# Portable: avoid GNU-only find -mmin (not available on macOS/BSD).
# Strategy: list matching files, check mtime via python3 (preferred) or stat,
# fall through silently if neither is available.
if is_safe_spec_path "$SPEC_PATH"; then
    _cleanup_old_progress_files() {
        local spec_path="$1"
        local max_age_seconds=3600
        local file mtime now age

        # python3 path: most reliable cross-platform
        if command -v python3 >/dev/null 2>&1; then
            python3 - "$spec_path" "$max_age_seconds" <<'PYEOF' 2>/dev/null || true
import os, sys, glob, time
spec_path, max_age = sys.argv[1], int(sys.argv[2])
now = time.time()
for f in glob.glob(os.path.join(spec_path, ".progress-task-*.md")):
    try:
        if now - os.path.getmtime(f) > max_age:
            os.remove(f)
    except OSError:
        pass
PYEOF
            return
        fi

        # stat fallback: Linux uses -c %Y, macOS uses -f %m
        local stat_fmt
        if stat -c '%Y' /dev/null >/dev/null 2>&1; then
            stat_fmt="-c"
            stat_arg="%Y"
        elif stat -f '%m' /dev/null >/dev/null 2>&1; then
            stat_fmt="-f"
            stat_arg="%m"
        else
            return  # no supported mtime tool — skip gracefully
        fi

        now=$(date +%s 2>/dev/null) || return
        for file in "$spec_path"/.progress-task-*.md; do
            [ -f "$file" ] || continue
            mtime=$(stat "$stat_fmt" "$stat_arg" "$file" 2>/dev/null) || continue
            age=$(( now - mtime ))
            if [ "$age" -gt "$max_age_seconds" ]; then
                rm -f "$file" 2>/dev/null || true
            fi
        done
    }
    _cleanup_old_progress_files "$SPEC_PATH"
fi

exit 0
