# Merge Discipline

Branch each pull request from current `main`. If a change depends on
unmerged work, wait for that pull request to land, then branch from
`main`. Squash merges create a fresh commit and the original branch tip
cannot establish that its contents landed.

The orchestrator reviews the complete pull request and checks that every
required check passed on its current head and that review conversations
are resolved. When authorized, squash merge through the normal protected
workflow and use `--match-head-commit <reviewed-sha>` with `gh pr merge`.
Confirm the resulting content on `origin/main` after fetching by comparing
the affected files. A merged status alone is insufficient.

If a branch needs a different base, start from that base and replay only
the intended commits. Review the resulting diff before opening a pull
request.
