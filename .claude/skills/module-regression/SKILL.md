---
name: module-regression
description: Trace affected components and run their downstream regression gates using the validation plan.
metadata:
  origin: ECC
---

# Module Regression

Use this skill when a change to the builder, bundle, launcher, scanner
or inventory checker could break another part of the repository. The
[validation plan](../../../docs/plan.md) is the local source for
regression scope and acceptance evidence.

1. Inspect the complete change, including untracked files. Name the
   changed component, downstream callers and the source or test that
   demonstrates each dependency.
2. Select gates for each affected component. Always run `make test`
   and `make docs`. Run the builder's C fixtures and the launcher checks
   for changes affecting those paths. Run the isolated stock and
   patched Plex inventory checks for changes to filtering, packaging
   or pins.
3. Record commands, exit codes, important assertions and any gates that
   could not run. Distinguish files checked locally, a mocked launcher,
   emulated Plex and native Plex. Keep evidence scoped to the exact
   versions exercised.
4. Investigate failures by following the affected caller. Re-run the
   changed component and affected downstream gate after a fix. Keep a
   durable regression assertion where the original defect escaped
   existing checks.

Use local Docker, pinned images, synthetic media and disposable state
for integration runs. The [build guide](../../../README.md#build-and-validate)
lists the commands and prerequisites.

Use `scripts/regression.sh fast` for the baseline. Use
`scripts/regression.sh full` for the builder, runtime, default library
and mapped library checks on every supported pin.
