#!/usr/bin/env bash
# PostToolUse. Adapted from development-base's advisory Ruff checks.
set -euo pipefail
# shellcheck source=.claude/hooks/file-events.sh
source "${BASH_SOURCE[0]%/*}/file-events.sh"
command -v ruff >/dev/null 2>&1 || exit 0

output=""
while IFS= read -r -d '' file; do
  [[ "$file" == *.py && -f "$file" ]] || continue
  if ! lint="$(ruff check --isolated --no-cache --quiet --output-format concise "$file" 2>&1)"; then
    output+="Ruff check $file"$'\n'"$lint"$'\n'
  fi
  if ! format="$(ruff format --isolated --no-cache --check "$file" 2>&1)"; then
    output+="Ruff format check $file"$'\n'"$format"$'\n'
  fi
done < <(edited_paths)

[[ -z "$output" ]] || report "$output"
