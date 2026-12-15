# 3. Pin the runtime bundle and keep deployment separate

Date: 2026-12-15

## Status

Accepted

## Context

A scanner update can change stream discovery or the library ABI.
Operators need an independently versioned patch and a way to remove it
without editing the installed image or coupling it to a specific host.

## Decision

Build a bundle with a launcher, scanner wrapper, native library and
compatibility table. The infrastructure project owns staging, the
trusted manifest digest, image selection and container recreation.
Mount the bundle read-only. Verify the selected package and binary hashes
before installing the wrapper in the disposable container layer.

## Consequences

A version mismatch can stop startup. The launcher needs a trusted source
because execution precedes its integrity checks. Recreating the stock
container removes the wrapper. Existing catalogue records persist until
Plex analyzes the affected items again.
