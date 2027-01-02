#!/usr/bin/env bash
# Resolve a tier to an agent, subprocess, or inherited model mechanism.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$SCRIPT_DIR/resolve-config.sh"
PLUGIN_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
tier="${1:-}"
cli_arg="${2:-}"
context="${3:-}"
context_error() { printf 'error=invalid_dispatch_context\nreason=%s\n' "$1" >&2; exit 1; }
valid_model_id() {
    local LC_ALL=C
    [[ "$1" =~ ^[A-Za-z0-9][A-Za-z0-9._:/-]*$ ]]
}
[ "$#" -le 3 ] || context_error "expected at most one dispatch context"
case "$tier" in --*) context_error "expected a tier before the context" ;; esac
selection="" expected_pin="" run_model=""
case "$context" in
    ''|--interactive-native) ;;
    --runtime-default)
        [ "$tier" = standard ] || context_error "runtime default requires standard"
        selection=runtime_default ;;
    --run-model=*)
        run_model="${context#--run-model=}"
        if [[ "$run_model" == *,* ]]; then
            expected_pin="${run_model%%,*}"
            run_model="${run_model#*,}"
            valid_model_id "$expected_pin" || context_error "invalid expected pin"
        fi
        valid_model_id "$run_model" || context_error "invalid replacement model"
        selection=run_model ;;
    *) context_error "unknown dispatch context" ;;
esac

emit_inherit() { printf 'mechanism=inherit\nmodel=\ncmd=\n'; }
emit_inherit_unresolved() {
    printf 'mechanism=inherit\nmodel=\ncmd=\nnote=model_used: inherit (unresolved:%s)\n' "$1"
}

# Unknown/absent tiers preserve the historical inherit behavior without probing
# configuration, including unrelated CLI configuration.
case "$tier" in
    light|standard|advanced|frontier) ;;
    *) [ -z "$selection" ] || context_error "selection requires a valid tier"
       emit_inherit; exit 0 ;;
esac

detect_cli() {
    if command -v jq >/dev/null 2>&1; then
        local configured_cli resolve_status
        if configured_cli="$(spec_drive_resolve_value cli "$PWD")"; then
            if [ -n "$configured_cli" ] && [ "$configured_cli" != null ]; then printf '%s\n' "$configured_cli"; return; fi
        else
            resolve_status=$?
            [ "$resolve_status" -ne 3 ] || return 3
        fi
    fi
    if [ -n "${CLAUDE_PLUGIN_ROOT:-}" ] || [ -n "${CLAUDECODE:-}" ]; then printf 'claude-code\n';
    elif [ -n "${CODEX_HOME:-}" ] || [ -n "${CODEX_SANDBOX:-}" ]; then printf 'codex\n';
    else printf 'default\n'; fi
}

config_error() { printf 'error=invalid_profile\nreason=%s: %s\n' "$1" "$2" >&2; exit 1; }
# Keep the explicit argument intact for validation, including trailing LF.
if [ -n "$cli_arg" ]; then
    cli="$cli_arg"
elif cli="$(detect_cli)"; then :; else
    detect_status=$?
    [ "$detect_status" -ne 3 ] || exit 3
    config_error resolver "CLI detection failed"
fi
# Validate before using the CLI value to construct a profile path or selector.
case "$cli" in ''|--*|*[!A-Za-z0-9_.-]*) config_error resolver "invalid CLI identifier" ;; esac
[ -z "$selection" ] || [ "$cli" = codex ] || context_error "selection requires Codex"
command -v jq >/dev/null 2>&1 || config_error resolver "jq is required"

local_profile="${XDG_CONFIG_HOME:-$HOME/.config}/spec-drive/profiles.local.json"
cli_profile="$PLUGIN_ROOT/profiles/$cli.json"
default_profile="$PLUGIN_ROOT/profiles/default.json"

escape_controls() {
    # Encode control bytes so metadata and diagnostics remain one physical line.
    LC_ALL=C od -An -v -t u1 | awk '{for(i=1;i<=NF;i++){n=$i+0;if(n==10)printf "\\n";else if(n==13)printf "\\r";else if(n==9)printf "\\t";else if(n<32||n==127)printf "\\x%02x",n;else printf "%c",n}}'
}
safe() { printf '%s' "$1" | escape_controls; }
profile_error() { config_error "$(safe "$1")" "$(safe "$2")"; }

validate_profile_file() {
    local file="$1"
    [ -f "$file" ] || return 1
    jq -se 'length == 1' "$file" >/dev/null 2>&1 || profile_error "$file" "expected one JSON document"
    jq -e 'type == "object"' "$file" >/dev/null 2>&1 || profile_error "$file" "profile root must be an object"
}

# Prints a JSON value if the selector exists; absence is represented by no
# output. A present null/empty/wrong-typed value is retained for validation at
# selection time, allowing a complete new override to outrank legacy damage.
lookup_profile() {
    local file="$1" selector="$2"
    shift 2
    [ -f "$file" ] || return 0
    validate_profile_file "$file" || return 1
    local result
    result="$(jq -c --argjson path "$(jq -cn --args '$ARGS.positional' "$@")" '
      def walk($p): if ($p|length)==0 then {state:"found",value:.}
        elif type!="object" then {state:"bad"}
        elif has($p[0]) then .[$p[0]]|walk($p[1:])
        else {state:"absent"} end;
      walk($path)
    ' "$file")"
    case "$result" in
        '{"state":"bad"}') profile_error "$file#$selector" "selected profile path has an invalid container type" ;;
        '{"state":"absent"}') return 0 ;;
        *) jq -c '.value' <<<"$result" ;;
    esac
}

local_new="" local_legacy="" cli_entry="" default_entry=""
local_new_source="$local_profile#profiles.$cli.$tier"
local_legacy_source="$local_profile#$tier"
cli_source="$cli_profile#$tier"
default_source="$default_profile#$tier"
if { [ -e "$local_profile" ] || [ -L "$local_profile" ]; } && [ ! -f "$local_profile" ]; then
    profile_error "$local_profile" "expected a regular profile file"
fi
if [ -f "$local_profile" ]; then
    validate_profile_file "$local_profile"
    local_new="$(lookup_profile "$local_profile" "profiles.$cli.$tier" profiles "$cli" "$tier")"
    local_legacy="$(lookup_profile "$local_profile" "$tier" "$tier")"
    if [ -n "$local_legacy" ]; then
        printf 'warning=legacy_global_override\n' >&2
        printf 'reason=%s contains a global tier override; convert manually by placing each intended CLI override under profiles.<cli>.<tier>. No values were copied or displayed.\n' "$(safe "$local_profile")" >&2
    fi
fi

# Only a compatible interactive caller can attest native capability. Never
# infer it from a TTY, environment variables, or the presence of a Codex CLI.
if [ "$context" = --interactive-native ] && [ "$cli" = codex ] && [ "$tier" = standard ] &&
   [ -z "$local_new" ] && [ -z "$local_legacy" ]; then
    emit_inherit
    printf 'cli=codex\ntier=standard\nsource=session:interactive-native\n'
    exit 0
fi

# A complete scoped value wins before reading lower-priority profiles. For a
# partial value, lower profiles are read only to find and validate its base.
entry="" source="" base_source=""
if [ -n "$local_new" ] && [ "$(jq -r 'type=="object" and has("model") and ((keys-["model"]|length)==0)' <<<"$local_new")" = true ]; then
    selected_kind=partial
else
    selected_kind=complete
fi
if [ -n "$local_new" ] && [ "$selected_kind" = complete ]; then
    entry="$local_new"; source="$local_new_source"
elif [ -n "$local_new" ]; then
    # Partial overrides require a compatible local legacy, CLI, or default base.
    if [ -n "$local_legacy" ]; then entry="$local_legacy"; base_source="$local_legacy_source"
    else
        cli_entry="$(lookup_profile "$cli_profile" "$tier" "$tier")"
        if [ -n "$cli_entry" ]; then entry="$cli_entry"; base_source="$cli_source"
        else default_entry="$(lookup_profile "$default_profile" "$tier" "$tier")"; entry="$default_entry"; base_source="$default_source"; fi
    fi
    source="$local_new_source"
else
    if [ -n "$local_legacy" ]; then entry="$local_legacy"; source="$local_legacy_source"
    else
        cli_entry="$(lookup_profile "$cli_profile" "$tier" "$tier")"
        if [ -n "$cli_entry" ]; then entry="$cli_entry"; source="$cli_source"
        else default_entry="$(lookup_profile "$default_profile" "$tier" "$tier")"; entry="$default_entry"; source="$default_source"; fi
    fi
fi
if [ -z "$entry" ]; then
    [ -z "$selection" ] && [ -z "$local_new" ] || context_error "missing base profile"
    emit_inherit_unresolved "$tier"; exit 0
fi

validate_model() {
    valid_model_id "$1" || profile_error "$2" "model must match ^[A-Za-z0-9][A-Za-z0-9._:/-]*$"
}
# Populate mechanism, model and the unexpanded cmd. Validate any supplied
# base model before allowing a partial override to replace it.
read_entry() {
    local value="$1" src="$2"
    jq -e 'type=="object" and (.mechanism|type)=="string"' <<<"$value" >/dev/null 2>&1 || profile_error "$src" "entry must be an object with a mechanism"
    # Validate JSON strings before shell extraction can discard LF or NUL bytes.
    jq -e '[.mechanism, .model, .cmd] | all(.[];
      if type == "string" then (explode | all(.[]; . >= 32 and . != 127)) else true end)
    ' <<<"$value" >/dev/null 2>&1 || profile_error "$src" "profile fields must not contain control characters"
    mechanism="$(jq -r '.mechanism' <<<"$value")"
    model="$(jq -r '.model // empty' <<<"$value")"
    cmd="$(jq -r '.cmd // empty' <<<"$value")"
    case "$mechanism" in agent|subprocess|inherit) ;; *) profile_error "$src" "unsupported mechanism" ;; esac
    if jq -e 'has("model")' <<<"$value" >/dev/null; then
        jq -e '.model|type=="string"' <<<"$value" >/dev/null 2>&1 || profile_error "$src" "model must be a string"
        validate_model "$model" "$src"
    fi
    if jq -e 'has("cmd")' <<<"$value" >/dev/null; then
        jq -e '.cmd|type=="string"' <<<"$value" >/dev/null 2>&1 || profile_error "$src" "cmd must be a string"
    fi
    if [ "$selected_kind" = partial ]; then
        case "$mechanism" in
            agent) ;;
            subprocess) [[ "$cmd" =~ (^|[[:space:]])\{MODEL\}($|[[:space:]]) ]] ||
                profile_error "$src" "partial override requires a standalone {MODEL} argument in its subprocess base" ;;
            *) profile_error "$src" "model-only override cannot inherit mechanism" ;;
        esac
        jq -e '.model | type == "string" and (explode | all(.[]; . >= 32 and . != 127))' <<<"$local_new" >/dev/null 2>&1 || profile_error "$source" "model must be a string without control characters"
        model="$(jq -r '.model' <<<"$local_new")"
        validate_model "$model" "$source"
    fi
    if [ "$mechanism" = subprocess ]; then
        case "$cmd" in *'{prompt}'*) profile_error "$src" "inline {prompt} is not supported; use {promptfile}" ;; esac
        case "$cmd" in *'{promptfile}'*) ;; *) profile_error "$src" "subprocess cmd template must consume {promptfile}" ;; esac
        # Legacy commands are opaque shell text; quoted promptfile placeholders
        # remain valid. Only MODEL substitution requires a standalone token.
        if [[ "$cmd" == *'{MODEL}'* ]]; then
            [[ "$cmd" =~ (^|[[:space:]])\{MODEL\}($|[[:space:]]) ]] || profile_error "$src" "{MODEL} must occupy a complete command argument"
            [ -n "$model" ] || profile_error "$src" "{MODEL} requires an explicit model"
        fi
        case "$cmd" in *'{CMD}'*) profile_error "$src" "unresolved subprocess placeholder" ;; esac
    elif [[ "$cmd" == *'{'* || "$cmd" == *'}'* ]]; then
        profile_error "$src" "placeholders require a subprocess mechanism"
    fi
}
read_entry "$entry" "${base_source:-$source}"

# Only the caller can authorize an exception. Match it against the effective
# local pin, never a shipped preference or the base of a partial override.
if [ -n "$expected_pin" ]; then
    [ -n "$local_new$local_legacy" ] && [ "$model" = "$expected_pin" ] ||
        context_error "expected local pin does not match"
elif [ -n "$local_new$local_legacy" ]; then
    selection=""
fi
if [ -n "$selection" ]; then
    [ "$mechanism" = subprocess ] && [ "$cmd" = 'codex exec -m {MODEL} -s workspace-write -- < {promptfile}' ] ||
        context_error "selection requires the known Codex template"
    if [ "$selection" = runtime_default ]; then
        model=""
        cmd='codex exec -s workspace-write -- < {promptfile}'
    else
        [ "$model" != "$run_model" ] || context_error "replacement must differ from the current model"
        model="$run_model"
    fi
fi
cmd="${cmd//\{MODEL\}/$model}"
printf 'mechanism=%s\nmodel=%s\ncmd=%s\ncli=%s\ntier=%s\nsource=%s\n' \
    "$(safe "$mechanism")" "$(safe "$model")" "$(safe "$cmd")" \
    "$(safe "$cli")" "$(safe "$tier")" "$(safe "$source")"
[ -z "$base_source" ] || printf 'base_source=%s\n' "$(safe "$base_source")"
[ -z "$selection" ] || printf 'selection=%s\n' "$selection"
