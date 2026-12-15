#!/usr/bin/env bash
# Shared input and output for the advisory edit hooks.
project="$(cd -P -- "${BASH_SOURCE[0]%/*}/../.." && pwd)" || exit 0
command -v jq >/dev/null 2>&1 || exit 0
input="$(cat)"
edit_cwd="$(jq -r '.cwd | strings' <<< "$input" 2>/dev/null || true)"
[[ "$edit_cwd" == /* ]] || edit_cwd="$project"

edited_paths() {
  jq -j '
    if .tool_name == "apply_patch" then
      .tool_input.command | strings | split("\n")[] |
      capture("^\\*\\*\\* (?:Add File|Update File|Delete File|Move to): (?<path>.+)$").path
    else
      (.tool_input.file_path //
       (try .tool_response.filePath catch null)) | strings
    end |
    select(length > 0 and (contains("\u0000") | not)) | . + "\u0000"
  ' <<< "$input" 2>/dev/null |
    while IFS= read -r -d '' path; do
      [[ "$path" == /* ]] || path="$edit_cwd/$path"
      parent="$(cd -P -- "${path%/*}" 2>/dev/null && pwd)" || continue
      [[ "$parent" == "$project" || "$parent" == "$project/"* ]] || continue
      path="$parent/${path##*/}"
      [[ -L "$path" ]] || printf '%s\0' "$path"
    done
}

report() {
  jq -nc --arg c "$1" \
    '{hookSpecificOutput:{hookEventName:"PostToolUse",additionalContext:$c}}'
}
