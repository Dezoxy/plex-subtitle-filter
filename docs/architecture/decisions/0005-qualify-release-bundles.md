# 5. Publish only the bundle that passed native qualification

Date: 2026-12-15

## Status

Accepted

## Context

Building the same source twice can yield different binaries when a
compiler package changes. A checksum printed by the second build would
identify a file that never ran through the scanner tests.

## Decision

Build once on Linux x86-64, qualify that bundle against the supported
Plex images and package the tested files. Keep the compatibility results
with the release. Bind the release archive to the source revision with
GitHub artifact provenance. Reserve publication for a version tag.
Pull requests can exercise qualification without release credentials.

## Consequences

A failed qualification prevents publication. Consumers must verify the
source identity and archive digest before trusting the launcher. Pin the
manifest separately for startup checks. Publish a new version for a fix
and keep the previous version available for rollback.
