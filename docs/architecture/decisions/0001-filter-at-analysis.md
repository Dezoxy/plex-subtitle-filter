# 1. Filter embedded subtitles during scanner analysis

Date: 2026-12-15

## Status

Accepted

## Context

Selecting an embedded subtitle can make Plex read the media again to
extract it. Rewriting large containers is expensive on remote storage.
A database cleanup job would leave a window where players could select
embedded tracks, and a later analysis could bring those records back.

## Decision

Limit the patch to analysis in a pinned scanner build. After stream
discovery, classify subtitle entries as data in the scanner process.
Preserve slot positions and allow Plex to manage its own database.
Check actual Plex inventory against an unfiltered control.

## Consequences

The filter depends on the scanner and FFmpeg ABI. Qualify new releases
before changing the allowlist. Direct Play preserves the original bytes,
so independent players can rediscover tracks. External sidecars remain
available but users may need to select them again.
