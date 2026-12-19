# Performance and Model Routing

Use `gpt-6.3-astra` for every Codex subagent. Read each worker's
`model_reasoning_effort` from its generated file in `.codex/agents/`.
Use `high` for unlisted workers and `xhigh` for advisor assignments.
Change worker defaults in `scripts/codex_agents.py` and regenerate
the files. Keep [agent assignments](agents.md) focused on the files,
evidence and acceptance gates each agent needs.

For the patch, keep checks on the analyzer path and avoid extra media
reads. Compare stock and patched behavior under the same pins and test
environment. Distinguish emulator costs from native results. When a
build fails, diagnose its first failing stage before retrying.
