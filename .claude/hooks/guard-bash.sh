#!/usr/bin/env bash
# PreToolUse(Bash). Adapted from development-base's command guard.
# Checks common typed forms. It does not interpret shell code or read scripts.
set -euo pipefail

decide() {
  local decision="$1" reason="$2"
  # Codex currently honors deny and does not implement ask for PreToolUse.
  if [[ "$decision" == ask && "$client" == codex ]]; then
    decision=deny
    reason="$reason The owner can run the confirmed command directly."
  fi
  jq -nc --arg d "$decision" --arg r "$reason" \
    '{hookSpecificOutput:{hookEventName:"PreToolUse",permissionDecision:$d,permissionDecisionReason:$r}}'
  exit 0
}

client="${1:-claude}"
if ! command -v jq >/dev/null 2>&1; then
  printf '%s\n' 'The project command guard requires jq on PATH.' >&2
  exit 2
fi

# Read a bounded JSON envelope before matching the command text.
input="$(head -c 65537)"
if (( ${#input} > 65536 )); then
  decide ask 'The hook input exceeds the guard limit. Split the shell command.'
fi
cmd="$(jq -er '.tool_input.command | strings' <<< "$input" 2>/dev/null)" ||
  decide ask 'The guard could not read the shell command.'
cmd="${cmd//$'\\\n'/}"

start=$'(^|[[:space:];&|/(`"\x27])'
end=$'([[:space:];&|)"\x27]|$)'
args=$'[^;&|\n]*'
git_options="([[:space:]]+(-[cC][[:space:]]+(\"[^\"]+\"|'[^']+'|[^[:space:]]+)|-[^[:space:];&|]+))*"
git="${start}git${git_options}[[:space:]]+"

[[ "$cmd" =~ ${start}rm[[:space:]]+-[a-zA-Z]*r[a-zA-Z]*[[:space:]]+($|~|/|\.\./) ]] &&
  decide deny 'Recursive deletion of a sensitive path. Use a scoped file list.'
[[ "$cmd" =~ ${git}push([[:space:]]+${args})?[[:space:]]+(--force[^[:space:]]*|-[a-zA-Z]*f[a-zA-Z]*|--mirror|--prune|\+[^[:space:]]*)${end} ]] &&
  decide deny 'Destructive git push can rewrite shared refs.'
[[ "$cmd" =~ ${git}(commit|push|merge)([[:space:]]+${args})?[[:space:]]+--no-verify${end} ||
   "$cmd" =~ ${git}commit([[:space:]]+${args})?[[:space:]]+-[a-zA-Z]*n[a-zA-Z]*${end} ||
   "$cmd" =~ ${start}git[[:space:]]+-c[[:space:]]+core\.[Hh]ooks[Pp]ath= ||
   "$cmd" =~ ${git}config[[:space:]]+(--(local|global)[[:space:]]+)?core\.[Hh]ooks[Pp]ath[[:space:]]+ ]] &&
  decide deny 'This command can bypass Git hooks. Resolve the hook findings first.'
[[ "$cmd" =~ ${start}(cat|less|bat|more|head|tail|xxd|base64|strings)[[:space:]]${args}(\.env|\.pem|id_rsa|id_ed25519)${end} ||
   "$cmd" =~ ${start}gh[[:space:]]+auth[[:space:]]+token${end} ]] &&
  decide deny 'This command may print a credential or key.'
[[ "$cmd" =~ ${git}tag[[:space:]]+(-d|--delete)${end} ||
   "$cmd" =~ ${git}push[[:space:]]${args}--delete${end} ||
   "$cmd" =~ ${start}gh[[:space:]]+release[[:space:]]+(create|delete|edit)${end} ||
   "$cmd" =~ ${start}gh[[:space:]]+pr[[:space:]]+merge[[:space:]]${args}--admin${end} ||
   "$cmd" =~ ${start}docker[[:space:]]+push${end} ]] &&
  decide ask 'This changes a release, tag, image registry or merge protection. Get explicit owner authorization.'

exit 0
