# Git Workflow

Use a focused branch off `main`. The orchestrator owns commits, pushing,
pull requests and publication. Inspect `git diff origin/main...HEAD` to
understand the complete change, including commits already pushed.

Use an imperative subject in the form `<type>: <description>` and explain
non-obvious decisions in the body. Common types are `feat`, `fix`, `docs`,
`test`, `refactor`, `chore` and `ci`.

In the pull request, summarize the behavior and test evidence. State any
unverified compatibility, runtime or deployment claims. Preserve
repository protections and follow [merge discipline](merge-discipline.md).
For the implementation and review stages, see the
[development workflow](development-workflow.md).
