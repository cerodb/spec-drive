---
description: Inspect model selection locally without dispatching
argument-hint: "[light|standard|advanced|frontier] [--interactive-native|--runtime-default|--run-model=ID|--run-model=OLD,NEW]"
allowed-tools: [Bash]
---

# /spec-drive:doctor

Use the active CLI and one valid tier (default `standard`). Pass the same single
context as the proposed dispatch or an empty string for the base profile. Use the
CLI version supplied by the host, or an empty string if unknown. Supply validated
arguments separately. Never interpolate raw user text into shell code.

```bash
bash "$CLAUDE_PLUGIN_ROOT/hooks/scripts/doctor.sh" "$CLI" "$TIER" "$CONTEXT" "$VERSION"
```

For Codex standard, `--interactive-native` represents a caller-confirmed compatible
session. `--runtime-default` previews an independently authorized process before
the first send. For a valid Codex tier, `--run-model=ID` previews a temporary
substitute. Local selections take precedence. `--run-model=OLD,NEW` requires a
matching local pin and a different ID on the known template. A match grants no
permission to dispatch. Other CLIs use the base profile.

Report plugin and CLI versions, tier, requested `context`, effective `selection`,
mechanism, sanitized `source` and optional `base_source`, and requested model.
A surviving pin reports `selection=profile`. The independent default reports
`selection=runtime_default` and `model=unspecified`. Record observed identity
only from trusted runtime evidence, otherwise `unknown`. Account access, quality
and cost remain `unchecked`. On failure identify the CLI, tier and context or
profile to review. Never run a template, call a model, read project artifacts,
expose raw errors or private paths, write files or clear a recovery pause.
