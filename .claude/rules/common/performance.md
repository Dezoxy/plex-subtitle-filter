# Performance and Model Routing

Use Codex `gpt-6.2-sol` for workers and `gpt-6.2-astra` when an advisor is
needed. See [agent assignments](agents.md) for the roles. Keep briefings
focused on the files, evidence and acceptance gates each agent needs.

For the patch, keep checks on the analyzer path and avoid extra media
reads. Compare stock and patched behavior under the same pins and test
environment. Distinguish emulator costs from native results. When a
build fails, diagnose its first failing stage before retrying.
