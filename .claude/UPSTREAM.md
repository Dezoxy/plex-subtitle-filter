# Harness provenance

This repository selects agents, skills, and common rules from
`development-base` at `d0c6e2c`. The base carries adaptations of
[ECC](https://github.com/affaan-m/ECC) from `Dezoxy/ECC@737f1182`.
The upstream MIT license is in [UPSTREAM-LICENSE](UPSTREAM-LICENSE).

The selection includes architecture authoring, documentation checks, test
and verification workflows, Python test guidance, Docker guidance, and
the corresponding implementation and review agents. The imported common
rules cover testing, coding style, code review, and security.

`docs-sync` describes this repository's documentation surface and gates.
The skill copies under `.agents/skills/` mirror `.claude/skills/`.
`scripts/codex_agents.py` generates the `.codex/agents/` copies.
