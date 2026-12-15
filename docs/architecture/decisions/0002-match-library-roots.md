# 2. Match each library path to its resolved directory

Date: 2026-12-15

## Status

Accepted

## Context

A library may expose symlinks to several storage trees. Requiring both
paths to start with a single directory misses valid files. Checking two
independent lists would also allow a link to another library's storage.
A filename ending in `.mkv` can contain an MP4 with MOV_TEXT.

## Decision

Allow an explicit list of input and resolved directory pairs. Require
both paths to match the same pair. Use the detected container format
when evaluating a supported filename. Retain the single-directory
default for simple installations.

## Consequences

An unmatched link leaves subtitles visible. Check both good links and
links into the wrong directory after a mount change. This selection rule
does not restrict what Plex can read. The operator controls filesystem
permissions and maintains the mappings outside this repository.
