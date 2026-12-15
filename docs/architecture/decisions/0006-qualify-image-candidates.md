# 6. Qualify one image per patch release

Date: 2026-12-15

## Status

Accepted

## Context

A distribution can rebuild its image without changing the short Plex
version. A manually maintained compatibility table also requires the
maintainer to discover binary hashes before testing an update.

## Decision

Renovate proposes a stable tag and immutable digest together. Probe the
pinned Linux amd64 image for the installed package and binary hashes.
Generate the table inside the bundle and check it against the candidate.
Require native scanner qualification before merging. Repeat it on a
version tag and include the exact image identity in the signed report.

## Consequences

The image pin is a request for testing. Only the release report is
evidence for consumers. A failed upgrade leaves the previous release
available. Consumers can verify the report without giving this project
write access to their infrastructure.
