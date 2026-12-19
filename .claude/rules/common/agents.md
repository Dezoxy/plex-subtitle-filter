# Agent Orchestration

The orchestrator decides scope, writes bounded implementation contracts,
coordinates independent work, verifies results and owns all Git and
publication actions. Agents own only the files and operations in their
briefs. Run independent assignments in parallel where useful. Collect
and verify all delegated work before ending the task.

Claude uses the definitions under `.claude/agents/`. Codex uses their
generated twins under `.codex/agents/` and explicitly selects
`gpt-6.3-astra` for all subagents, including advisors and nested workers.
Follow the [effort settings](performance.md) for each assignment.
The advisor evaluates consequential trade-offs and has no edit authority.
Owner decisions remain with the owner.

| Agent | When to use |
| --- | --- |
| `implementer` | Make a bounded implementation against a written contract |
| `tdd-guide` | Plan tests for a behavior change or regression |
| `code-reviewer` | Review correctness, clarity and consistency |
| `python-reviewer` | Review Python changes |
| `security-reviewer` | Review path handling, preload, pinning and trust boundaries |
| `infra-reviewer` | Review container and CI changes |
| `silent-failure-hunter` | Inspect failures, fallbacks and evidence propagation |
| `pr-test-analyzer` | Review test assertions, controls and observed coverage |
| `refactor-cleaner` | Find dead code or duplicate logic in an authorized cleanup |
