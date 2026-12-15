# Harness provenance

This repository selects agents, skills, and common rules from
`development-base` at `d0c6e2cfbb1f3a75241b80beecdffdacb51a77a3`. The
base carries adaptations of [ECC](https://github.com/affaan-m/ECC) from
`Dezoxy/ECC@737f1182`. The upstream MIT license remains in
[UPSTREAM-LICENSE](UPSTREAM-LICENSE).

The base selection includes architecture authoring, documentation checks,
test and verification workflows, Python guidance, Docker guidance, and
implementation and review agents. It also supplies `error-handling`,
`python-patterns`, `security-review`, and the sources for the adapted
`feature-threat-model`, `git-workflow`, `github-ops`, and `search-first`
skills and `refactor-cleaner` agent. The common workflow, orchestration,
patterns, performance and hooks rules are adapted from the base. Its
merge discipline is a base-local rule.

The `module-regression` skill and `pr-test-analyzer` agent come from the
same ECC revision, `737f1182f395ffe044f88433e99d11b70d5bdec7`, and use
this repository's validation plan and local gates.

The skill copies under `.agents/skills/` mirror `.claude/skills/`.
`scripts/codex_agents.py` generates the `.codex/agents/` copies.

The command guard and advisory edit hooks adapt development-base checks.
The shared file event reader handles Claude and Codex inputs.

The C review and build roles adapt ECC C++ guidance to the C filter.
The Plex integration and compatibility roles describe this project.

The release verifier follows the local archive and provenance contract.
