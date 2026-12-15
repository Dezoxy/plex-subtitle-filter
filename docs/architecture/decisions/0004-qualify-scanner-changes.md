# 4. Qualify changes against a stock scanner

Date: 2026-12-15

## Status

Accepted

## Context

The scanner can finish successfully even when a path rule skips the
intended library. A clean catalogue can also hide a broken fixture if
Plex never detected its embedded stream. Unit tests alone cannot prove
that Plex stores the intended stream inventory.

## Decision

Keep a fast local check and a full regression run. In the full run,
compare stock and filtered scans of synthetic media using pinned images,
temporary databases and isolated networking. Check both direct files
and mapped libraries. Include unrelated files and links that leave the
selected tree. Require evidence of completed analysis before comparing
the inventory again.

## Consequences

The full run needs local Docker, pinned Plex images and fixture tools.
It takes longer than the fast checks. Label emulation separately from
native Linux evidence. A successful inventory comparison establishes
catalogue behavior only. Playback with a particular client still needs
its own test.
