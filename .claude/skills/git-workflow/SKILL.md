---
name: git-workflow
description: Use focused branches, conventional commits and protected squash merges for this repository.
metadata:
  origin: ECC
---

# Git Workflow

Use this skill when creating or updating a branch or pull request. Read
the [repository rules](../../../.claude/rules/common/git-workflow.md)
and [merge discipline](../../../.claude/rules/common/merge-discipline.md).

1. Inspect status and current branch. Preserve existing workspace edits.
2. Start a focused branch from current `main`. If work needs another pull
   request to land first, wait for that merge before starting from its result.
3. Review the complete branch diff with `git diff origin/main...HEAD`.
   Inspect staged and unstaged changes before committing. Exclude local
   bundles, Plex binaries, logs, database files and real media.
4. Use a conventional subject such as `fix: preserve scanner audio indices`.
   A useful body explains why the change was needed.
5. The orchestrator owns commits, pushes and pull requests. Include the
   behavior, test results and outstanding checks in the pull request.
6. Confirm required checks and resolved conversations on the current head.
   Squash merge through the protected branch rules when authorized and
   check the changed content on `origin/main` after fetching.

Maintain shared history with forward commits. Obtain explicit owner
authorization for destructive Git operations. Keep compatibility pins
and verified results in the same review when qualifying a Plex build.
