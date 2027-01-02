#!/usr/bin/env bash
# Read configuration only. Never evaluate a profile command or probe a provider.
set -euo pipefail
scripts="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
cli="${1:-codex}"
tier="${2:-standard}"
context="${3:-}"
case "$cli" in ''|*[!A-Za-z0-9_.-]*) echo 'Invalid CLI identifier' >&2; exit 2 ;; esac
case "$tier" in light|standard|advanced|frontier) ;; *) echo 'Invalid tier' >&2; exit 2 ;; esac
case "$context" in ''|--interactive-native) ;; *) echo 'Invalid context' >&2; exit 2 ;; esac
version="$(jq -er .version "$scripts/../../package.json")"
printf 'spec-drive=%s\ncli=%s\ntier=%s\n' "$version" "$cli" "$tier"
case "${4:-}" in
    ''|*[!0-9A-Za-z.+_-]*) echo 'cli_version=unchecked' ;;
    *) printf 'cli_version=%s\n' "$4" ;;
esac
printf 'account_access=unchecked\nquality=unchecked\n'
if [ "$context" = --interactive-native ] && [ "$cli" = codex ]; then
    echo 'native=confirmed-by-caller'
else
    echo 'native=unchecked'
fi
if ! selection="$(bash "$scripts/resolve-model.sh" "$tier" "$cli" "$context" 2>&1)"; then
    # Never echo provider commands, raw errors or private absolute paths.
    printf '%s\n' "$selection" | sed -n '/^error=[a-z_]*$/p' >&2
    echo 'Check the selected tier in profiles.local.json, its base profile and template.' >&2
    exit 1
fi
mechanism=""
while IFS= read -r line; do
    case "$line" in
        mechanism=*) mechanism="${line#*=}"; printf '%s\n' "$line" ;;
        warning=legacy_global_override) printf '%s\n' "$line" ;;
        model=*)
            case "$mechanism" in
                inherit) echo 'model=session' ;;
                *) value="${line#*=}"; printf 'model=%s\n' "${value:-unspecified}" ;;
            esac ;;
        source=*|base_source=*)
            value="${line#*=}"
            printf '%s=%s\n' "${line%%=*}" "${value##*/}" ;;
        note=*) echo 'Unresolved tier. Configure a local profile.' >&2; exit 1 ;;
    esac
done <<<"$selection"
