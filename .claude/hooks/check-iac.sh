#!/usr/bin/env bash
# PostToolUse. Adapted from development-base's advisory workflow check.
set -euo pipefail
# shellcheck source=.claude/hooks/file-events.sh
source "${BASH_SOURCE[0]%/*}/file-events.sh"
command -v actionlint >/dev/null 2>&1 || exit 0

output=""
while IFS= read -r -d '' file; do
  case "${file#"$project/"}" in
    .github/workflows/*.yml|.github/workflows/*.yaml) ;;
    *) continue ;;
  esac
  [[ -f "$file" ]] || continue
  if ! lint="$(actionlint -shellcheck= -pyflakes= "$file" 2>&1)"; then
    output+="actionlint $file"$'\n'"$lint"$'\n'
  fi
done < <(edited_paths)

[[ -z "$output" ]] || report "$output"
