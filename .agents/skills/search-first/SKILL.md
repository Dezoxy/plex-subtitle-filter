---
name: search-first
description: Find local and upstream solutions before adding a dependency, helper, or integration.
metadata:
  origin: ECC
---

# Research Before You Code

Use this skill when a proposed feature, helper or dependency may already
exist. Define the required behavior, constraints and acceptance check
before searching.

1. Search the local source and tests with `rg --files` and targeted `rg`.
   Check the [validation plan](../../../docs/plan.md) and relevant
   [architecture decisions](../../../docs/architecture/README.md).
2. Check existing tools first. Use the Python standard library, system
   tools already available in the builder and the FFmpeg interfaces
   compatible with the supported Plex pins.
3. For an unresolved upstream question, consult primary documentation
   or public source for the pinned version. Check public repositories or
   the relevant package registry if an existing implementation would
   avoid duplication. Limit searches to the channels the task needs.
4. Evaluate compatibility, license, maintenance and transitive
   dependencies. Adopt or extend a suitable implementation when the
   evidence warrants it. Otherwise build the smallest local solution.
   Include the required notice when reusing third-party code.

Describe the sources checked and the result that shaped the decision.
Use generic paths and synthetic data when preparing examples. Report an
unavailable search channel when it limits the conclusion.
