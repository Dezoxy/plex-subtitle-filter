---
name: feature-threat-model
description: Model a change that crosses a trust boundary in the Plex subtitle filter before implementation.
metadata:
  origin: development-base
---

# Feature Threat Model

For a security-relevant change, trace data and authority before coding.
Use the [architecture model](../../../docs/architecture/README.md) to
locate the affected boundary. Typical boundaries include the mounted
bundle and launcher, selected Plex image and scanner ABI, library entry
and resolved file, and local canary and disposable Plex container.

## One-page analysis

1. **Feature and data flow.** Trace the inputs, the process that uses
   them, and any changes to filesystem, process or server access.
2. **Assets.** Check the integrity of the launcher, bundle and image
   pins, media bytes, stream indices, external sidecars, and Plex
   catalogue. Keep tokens and any real host or library details private.
3. **Threats.** Consider spoofed image or bundle identities, writable
   artifacts, malformed or escaping paths, unintended preload,
   credential exposure, expensive media reads and access from an
   unrelated library. Identify which cases apply to the change.
4. **Invariants.** Verify paired directory containment, read-only media,
   original scanner analysis scope, unchanged catalogue schema and the
   prohibition on live Plex connections for development. Check exact
   pins and fail-safe behavior on invalid configuration.
5. **Mitigations and evidence.** Name each expected behavior, test and
   reviewer. Use `security-reviewer` for trust boundary changes and
   `infra-reviewer` for changes to mounts, Docker or actions. Include
   positive and negative controls and record remaining uncertainty.
6. **Decision.** Separate implemented mitigations from proposed ones.
   Bring any change in scope, trust boundary or residual risk needing
   acceptance to the owner.

Capture the result in the relevant architecture record. If the
architecture has a threat register, use its next available threat ID
and include the boundary, status and evidence.
