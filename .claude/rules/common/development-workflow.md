# Development Workflow

1. Read the validation plan and relevant existing tests. Search for
   reusable code or a supported upstream solution when adding behavior.
2. Scope the change and identify affected contracts, trust boundaries and
   downstream checks. Record significant architecture decisions.
3. For regression fixes and new tested behavior, write a focused test
   that fails for the intended reason and verify that it passes after the
   fix. Include controls on both sides of any changed boundary.
4. Request independent review from the applicable
   [project agents](agents.md). Resolve material findings and re-run
   affected checks.
5. Run `make test` and `make docs`. Follow the validation plan for changes
   to filter behavior, packaging or compatibility pins. The orchestrator
   follows the [Git workflow](git-workflow.md) for publication.
