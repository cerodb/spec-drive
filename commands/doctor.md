---
description: Inspect model selection locally without dispatching
argument-hint: "[light|standard|advanced|frontier]"
allowed-tools: [Bash]
---

# /spec-drive:doctor

Use the active CLI identifier (`codex` or `claude-code` for those clients)
and the same context as a real delegation.
Default to standard. Accept only the four listed tiers, one at a time.
Run `bash "$CLAUDE_PLUGIN_ROOT/hooks/scripts/doctor.sh" "$CLI" "$TIER"`.
Append `--interactive-native` only under the Codex companion's interactive
selection rule. If the host supplies a CLI version, pass it as the fourth
argument after the context (empty string for default context). Never
interpolate raw user arguments into a shell command.

Report the plugin version, CLI and its version if supplied by the host,
tier, mechanism, source and effective model. For inherit, report the session
model only if known. Label unknowns as unchecked. If configuration fails,
identify the CLI/tier to correct. This check does not establish account access
or quality. Do not run a profile command, call a model, read project artifacts,
print private paths or write files.
