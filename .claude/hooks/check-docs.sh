#!/usr/bin/env bash
# PostToolUse. Adapted from development-base's documentation reminders.
set -euo pipefail
# shellcheck source=.claude/hooks/file-events.sh
source "${BASH_SOURCE[0]%/*}/file-events.sh"

output=""
while IFS= read -r -d '' file; do
  case "${file#"$project/"}" in
    docs/architecture/model/*.dsl|docs/architecture/workspace.dsl)
      message="Run 'make check' and inspect changed views. Update the view register if a key changed." ;;
    docs/architecture/decisions/*.md)
      message="Check the ADR format and decision index. Supersede an accepted decision with a new ADR." ;;
    .claude/skills/*/SKILL.md)
      message="Copy the source skill byte-for-byte to the corresponding .agents/skills/ directory." ;;
    .agents/skills/*/SKILL.md)
      message="Edit the corresponding .claude/skills/ source and keep the two copies identical." ;;
    CLAUDE.md|AGENTS.md)
      message="Edit CLAUDE.md and copy it to AGENTS.md. Keep the files byte-identical." ;;
    docs/architecture/overview/*.md)
      message="Start the overview page with a level-two heading and run 'make docs'." ;;
    docs/*.md|README.md)
      message="Run 'make docs' before the pull request." ;;
    *) continue ;;
  esac
  output+="$message"$'\n'
done < <(edited_paths)

[[ -z "$output" ]] || report "$output"
