## What the patch changes

The patch changes the list of streams Plex sees during analysis. A player
that asks Plex for the available subtitles can choose an external SRT.
A player that parses the original Direct Play response can still find the
embedded tracks. No media bytes are removed.

### Runtime boundary

The operator selects a trusted bundle and compatible Plex image. The
launcher checks the manifest, package and executable hashes, installs a
wrapper in the writable container layer and starts the image normally.
The wrapper loads the native filter for analysis and deep analysis.
Other scanner operations run without it. Plex owns the catalogue.

### Path selection

The input path and its canonical target must belong to the same configured
pair. A recognized MP4 can use a Matroska filename. Both paths must be
visible inside the container. This logic assumes stable mounts while
the scanner reads a file. It cannot enforce storage access permissions.

### Failure and recovery

A failed startup check can keep the server offline. A skipped filter
can leave embedded tracks visible even when the scan succeeds. Test a
known title against a stock baseline after every path or version change.
Recreate the stock container and reanalyze to remove the patch's effects.
A saved subtitle selection may need to be chosen again.
