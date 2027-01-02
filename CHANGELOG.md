# Changelog

## v1.4.9 — Unpublished local candidate

- Let the coordinator choose an authorized equivalent before sending work to
  a model known to be unavailable. Keep local pins and profiles intact.
- Add Codex `--runtime-default` for independent standard work and `--run-model`
  for a single delegation. Doctor distinguishes the requested context from
  the effective selection and leaves access, quality and cost unchecked.
- Keep the one reserved retry for a confirmed rejection before work starts.
  Plain Codex 0.180.0 rejections still pause for review. Add offline tests
  for temporary choices, recovery evidence and interrupted reservations.

## v1.4.8 — 2027-01-01

- Prefer native delegation for compatible interactive Codex standard work.
  Preserve explicit profiles, unattended selection and historical task metadata.
- Add a local model selection check with `/spec-drive:doctor`.
- Handle plain Codex rejection messages without decoding exceptions or blind
  retries. Retain the existing one-retry limit for confirmed pre-work rejection.

## v1.4.7 — 2026-12-27

- Return structured Stop responses for Codex and Claude Code. Allow one
  continuation per turn, keep diagnostics separate and pause for external
  evidence, uncertain failures or exhausted attempts.
- Derive a title and slug for clear, authorized project creation while preserving
  explicit identities and asking about real conflicts.
- Permit evidence-backed dirty files when they are partial work from the same task.
- Allow executors to inspect Git state while keeping all Git mutations owned by the
  coordinator.
- Reopen tasks awaiting review when refactoring changes the pending plan.

Model defaults and the separately installed Codex companion are unchanged.

## v1.4.6 — 2026-10-01

Version 1.4.6 retains the unpublished 1.4.5 initialization fixes and adds a shared
recovery protocol to `/spec-drive:new`. Resolver, scaffold, routing and researcher
failures stop mutations and dependent dispatches, then return control to the calling
agent for read-only inspection. The agent applies only an unequivocal, safe,
already-authorized resolution; otherwise it asks the human one contextual question
with a concrete recommendation. Without an answer the decision remains pending.
Resumption rereads actual state and artifacts, preserving completed work without
reinitialization or blind retries. Scaffold protections, model recovery, defaults
and the Codex companion are unchanged from the preceding candidate. Version 1.4.5
was not published separately. Tests cover shell behavior and instruction contracts;
they do not establish conversational model E2E or installation results.

## v1.4.5 — Unreleased

- Distinguish new-directory creation, non-clobbering adoption of an existing
  directory, and read-only resume of an existing spec with its approval gates
  preserved.
- Preserve partial or conflicting project contents and report explicit diagnostics
  instead of overwriting them. Keep legacy path-only input compatible and make
  `/spec-drive:new` use the JSON opt-in contract.
- Add preservation, idempotency, worktree, optional legacy and concurrency
  regressions. Model defaults and the separately distributed Codex companion remain
  unchanged. This is a local source candidate, not a publication or installation
  claim.

## v1.4.4 — 2026-10-01

- Select the first pending numbered task using its position in the complete task
  list; reconcile stale cursors on resume and stop for ambiguous recovery instead
  of skipping work. Record success against the completed task's index.
- Align execution and continuation instructions: executors implement and verify;
  the coordinator independently verifies and owns local commits and tracking.
- Recover unambiguous malformed project input, ask before ambiguous mutations,
  and resolve local naming conventions before scaffolding without registry coupling.
- Invoke config resolution in explicit Bash, reject unsupported direct sourcing,
  and distinguish dependency/I/O failures from malformed JSON.
- Add focused selection and invocation regressions, including non-Bash shells
  and canonical-path expectations on macOS. No new dependencies, state fields,
  model defaults or automatic migrations.

## v1.4.3 — 2026-09-26

Source release with separate marketplace distribution and Codex adapter setup.
Provider checks apply only to the tested account, CLI version and date; they do
not establish CI results or successful installation in another environment.

- Preserve quoted legacy prompt-file commands; reject control characters before
  line-based resolver output and use literal CLI keys.
- Pause automatic continuation for unreconciled retry reservations or invalid
  state, preserving legacy states without recovery metadata.
- Clarify replacement invariants and supervised reconciliation; validate captured
  recovery evidence against actual files instead of declared booleans.
- Make staging and recovery regressions self-contained. Check all runtime
  directories, update/fresh reinstall copies, XDG preservation and tampering.
- Keep the four tiers; update Codex defaults to `gpt-5.6-luna` (light),
  `gpt-5.6-sol` (standard), and `gpt-6-astra` (advanced/frontier). Claude frontier
  uses the `opus` alias and preserves `--effort high`; other Claude tiers are unchanged.
  Existing scoped and legacy overrides still take precedence. These changes do not
  establish model availability for a user's account.

## v1.4.2 — 2026-09-25

Model-routing candidate with scoped overrides, compatible model-only inheritance
and bounded pre-work rejection recovery. The four tiers remain unchanged;
resolver and coordinator behavior changed. This entry describes candidate work,
not proof of a published or installed release.

### Documented

- Exact per-key selection order: a complete CLI-and-tier local override, a
  compatible base plus model-only partial override, a legacy global tier
  override, the CLI profile, then the default profile. A present invalid
  selected value fails; absent values fall through. Unknown or absent tiers
  inherit without probing profiles.
- The effective model is resolved immediately before each dispatch from the
  task's explicit tier. Historical `model_used` records what ran previously;
  it never pins or raises the model for later dispatches.
- Legacy global overrides remain usable with a warning. Conversion is a
  manual choice by the user; Spec-Drive does not copy or transform values.
- Model-rejection recovery is bounded, preserves partial work and unrelated
  profile values, and excludes prompts, provider messages, and secrets from
  persisted diagnostics.
- Release staging distinguishes local source/package/install fixtures from
  actual runtime smoke evidence and marketplace publication.

No experimental local model override or private execution evidence is included.

## v1.4.1 — 2026-08-18

Test-harness maintenance. **No runtime change.**

The plugin code shipped by v1.4.0 is unchanged: no command, agent, hook, skill,
schema, profile, or template was touched. Installing v1.4.1 over v1.4.0 changes
nothing at runtime.

### Fixed

- Test suites built expected paths from the raw output of `mktemp -d` and compared
  them against resolver output, which goes through `portable_realpath`. On macOS the
  temp root is reached through a symlink (`/var` -> `/private/var`), so the two sides
  disagreed and the suites failed on `macos-latest` while passing on `ubuntu-latest`.
  The product behaviour was correct throughout.
- A hooks assertion passed a non-existent start dir, so it exercised the `$PWD`
  fallback instead of the intended tier and could pick up a real workspace config
  above the repo.
- A failure diagnostic ran unguarded under `set -e` with pipefail, so a red suite
  with no `FAIL:` lines aborted the loop and hid every suite after it.

### Added

- `test/test-macos-pathing.sh`, covering a workspace root configured through a
  symlink, wired into `npm test`.

## v1.4.0 — 2026-08-07

Scoped project registration and portable workspace topology.

### Highlights

- Added explicit project/workspace configuration scopes with per-key `project > workspace > legacy XDG` resolution and strict invalid-present failures.
- Added an executable atomic project scaffold used by `/spec-drive:new`, with safe slugs, deterministic core artifacts, Git initialization, rollback, and existing-destination protection.
- Defined canonical project destinations: `spec/` for lifecycle canon, `audit/` for project evidence and diagnostics, `input/` for received material, and `output/` for non-spec deliverables.
- Preserved legacy unscoped configuration and heterogeneous flat or nested workspace layouts.
- Expanded regression coverage for rollback, concurrent project resolution, Linux/macOS portability, synthetic fixtures, and disclosure scanning.
- Kept all remote publication and marketplace/distribution synchronization behind separate explicit owner approval.

## v1.3.4 — 2026-07-20

- Internal test-tooling cleanup so a consistency check no longer flags its own configuration. No functional change to the plugin.

## v1.3.3 — 2026-07-17

- Subprocess model tiers now receive the task prompt via a file (`{promptfile}`) instead of inline command-line text — more robust for large prompts and text containing special characters.
- Codex, Claude frontier, and Coda subprocess profile templates updated to consume the prompt file / stdin.
- The model resolver requires `{promptfile}` for subprocess profiles.

Notes:
- Executors remain pure implementers; the coordinator owns git commits and tracking updates.
- Codex subprocess profiles run under `workspace-write`.

## v1.3.2 — 2026-07-17

- Fixed: the model resolver is now located via `${CLAUDE_PLUGIN_ROOT}`, so routing engages regardless of the working directory. Previously a relative path meant the resolver was not found and tasks fell back to the session model.

## v1.3.1 — 2026-07-17

- Codex subprocess profiles ship with concrete GPT model IDs (`gpt-5.4-mini`, `gpt-5.4`, `gpt-5.5`, `gpt-5.6-sol`).
- Added `agents/executor-subprocess.md`, a CLI-neutral subprocess implementer contract used by `/spec-drive:implement`.
- Executors are pure implementers; the coordinator owns git commits and tracking updates.
- Coda and generic default subprocess profiles remain documented stubs requiring a local `profiles.local.json` override.

Notes:
- Codex subprocess routing works out of the box on runtimes where those model IDs are available.
- Subprocess stdout must end in `TASK_COMPLETE` or `TASK_BLOCKED: <reason>` so the existing implement parser can consume it unchanged.

## v1.3.0 — 2026-07-16

Adaptive model router for spec execution.

- Added optional `model:` and `model_used:` task metadata while preserving existing task files.
- Introduced abstract routing tiers (`light`, `standard`, `advanced`, `frontier`) with Claude Code routing and generic cross-CLI profile stubs.
- Wired `/spec-drive:implement` dispatch through the model resolver with safe inherit fallbacks.
- Added routing reference fixtures as planner calibration examples, legacy no-model compatibility coverage, and schema-stability checks.

Notes:
- Out-of-box automatic model routing is supported for Claude Code agent profiles.
- Codex, Coda, and default subprocess profiles are scaffolding stubs; users provide concrete local commands via `profiles.local.json`.
- Routing quality is LLM-driven; the fixtures calibrate the planner prompt and are checked for reference consistency, not deterministic scoring.

## v1.2.1 — 2026-04-18

Post-QA polish release after the v1.2.0 calibration wave.

### Highlights

- researcher now performs an explicit sibling-spec discovery pass under `repoRoot/specs/`
- `research.md` now requires a `## Related Specs` section, even when no overlap is found
- task-planner now uses an explicit `remoteTarget` gate before adding Phase 5 PR lifecycle work
- local-only projects now default to no PR lifecycle unless there is positive remote-repo evidence
- structural tests now guard both behaviors against regression

## v1.2.0 — 2026-04-17

P336 closes as a calibration release that keeps the benchmark research gains while fixing the main regressions exposed by the rerun.

### Highlights

- added the canonical `/spec-drive:tasks` command surface directly as `commands/tasks.md`
- tightened coordinator conflict detection to reduce false positives from inert quoted or log-like text
- recalibrated architect and task-planner prompts to restore downstream compression without giving up rigor
- updated tests and validation flow to cover the corrected command surface and calibrated behavior
- confirmed the fixes with a full post-fix benchmark rerun and passing local structure/command/schema/smoke validation
