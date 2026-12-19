# Plex subtitle filter

An experimental scanner patch for LinuxServer.io Plex Media Server on
Linux x86-64. Plex can catalogue a film with just its external subtitles
without rewriting the film or changing the database schema.

**This hides all embedded subtitles in eligible files**, including forced,
SDH and bitmap tracks. Have replacements ready before running Analyze.
[Direct Play](https://support.plex.tv/articles/200250387-streaming-media-direct-play-and-direct-stream/)
still sends the original file. A player can discover its own tracks.

## How it works

The [launcher](runtime/start) checks the bundle and Plex build, installs a
wrapper in the container's writable layer, then hands off to `/init`.
Only scanner analysis and deep analysis load the [filter](src/filter.c).
After FFmpeg discovers the streams, the filter reports embedded subtitles
as data. Audio and video keep their original indices. Plex builds its own
inventory and can still serve external SRT files.

Keeping the embedded tracks out of that inventory avoids an extra reader
when Plex would otherwise extract a subtitle from the movie. This can
matter on an on-demand filesystem. See the
[architecture and decisions](docs/architecture/README.md)
for the scope, failure modes and alternatives.

## Build and validate

Use local Docker with Linux amd64 support, Python 3.10 or later and FFmpeg
with H.264 encoding. The [builder](scripts/builder.Dockerfile) compiles
on Ubuntu 26.04 using FFmpeg development headers from Ubuntu 24.04.
Plex loads its own libavformat 60 at runtime. Keep the header version
aligned with that library when upgrading the compiler or base image.

Cache the [candidate Plex image](runtime/plex-image.txt) before building.
Only this image is qualified by the current test suite.
This repository contains no Plex binaries or media.

```sh
image=$(python3 scripts/plex_image.py runtime/plex-image.txt)
docker pull --platform linux/amd64 "$image"
./scripts/build.sh
./tests/unit/runtime.sh "$PWD/build/bundle"
python3 -m unittest discover -s tests/integration
```

Run `scripts/regression.sh fast` for documentation and unit checks.
On native Linux x86-64, `scripts/regression.sh full` also builds the
bundle and runs the runtime and inventory suites. On Apple Silicon
with Docker Desktop, supply a static Linux user-mode emulator.

```sh
scripts/regression.sh full --context desktop-linux --qemu /absolute/path/to/qemu-x86_64
```

The runners use synthetic files under `/media` and in
[mapped libraries](docs/plan.md#mapped-library-acceptance-test),
disposable state and isolated containers. They need no Plex account.
They launch the server directly to exercise scanner behavior.
A fresh stock import provides the comparison baseline.
Test the full image entrypoint and recovery with a disposable copy of your
library before rollout.

## Runtime contract

Deployment belongs in the infrastructure project. Keep the exact tested
bundle together and record the SHA-256 of `build/bundle/SHA256SUMS`
independently. The launcher itself runs before it can check any hash.
Only allow trusted writers to change the bundle and its parent directory.

| Setting | Required value |
| --- | --- |
| Image | Repository and digest from the [verified release report](docs/releases.md) |
| Platform | `linux/amd64`, writable container layer |
| Mount | `build/bundle` at `/opt/plex-subtitle-filter`, read-only |
| Entrypoint | `/opt/plex-subtitle-filter/start` with no arguments |
| `VERSION` | `docker` to keep the [image version](https://docs.linuxserver.io/images/docker-plex/) |
| `PSF_BUNDLE_SHA256` | The trusted 64-character lowercase manifest digest |
| `PSF_ROOT_PAIRS` | Optional list of input and resolved directory pairs |
| `PSF_DEBUG` | Set to `1` for diagnostic messages about skipped inputs |

### Choose the library paths

By default, both paths must be beneath `/media`. To handle symlinks,
replace that default with explicit pairs of **container paths**. Mount
both sides so the scanner can follow the link. For example, set

```sh
PSF_ROOT_PAIRS='/library=/vault/videos;/shows=/vault/episodes'
```

This allows `/library/Clip.mkv` pointing to `/vault/videos/Clip.mkv`.
A link into `/vault/episodes` from that same library stays unfiltered.
A real MP4 carrying MOV_TEXT can have a `.mkv` name. The filter checks
FFmpeg's detected format. Keep unrelated libraries outside the pairs.
Use absolute directories without a trailing slash, duplicate separators,
or dot components. Reserve `=` and `;` for the mapping syntax. An empty
or malformed setting disables filtering for the entire list. An unmatched
path leaves embedded subtitles visible. Verify both sides with a canary
after changing a mount or root pair.

### Scanner diagnostics

After successful stream discovery, the filter writes diagnostics to the
scanner's standard error. Messages contain counts or fixed reasons and
omit media paths. A malformed or empty root setting produces
`warning=invalid_root_pairs` once per scanner process. Filtering stays
disabled for the entire invalid list. A successful match that hides tracks
reports `embedded_subtitles_hidden` with the count.

Set `PSF_DEBUG=1` temporarily to see why an input was skipped. Other values
leave skip messages off. Possible reasons include `skip=unmatched_path`
for a valid mapping that did not match, `skip=invalid_path`,
`skip=unresolved_path`, `skip=not_regular_file`, `skip=unsupported_format`
and `skip=no_subtitles`. Unsupported formats and files without subtitles
skip path resolution, so these reasons can appear even when the path
would not resolve. An invalid root list still takes priority. Use the
inventory check below to verify what Plex recorded.

## Check the result

Run Analyze on a known fixture with embedded subtitles and wait for it
to finish. Pass fresh Plex metadata XML for that one item to the checker.

```sh
python3 scripts/check_inventory.py --part '/media/Canary (2025).mkv' < canary.xml
```

The default check requires video at index 0, audio at 1 and 3, an English
external SRT matching the filename and no embedded subtitles. A mismatch
returns a nonzero exit code. The checker accepts MKV, MP4 and WebM suffixes
in any letter case. The expected part path still has to match exactly.
This is a manual or automated test command.
There is no background monitor.

An unsupported Plex build or a bad bundle can prevent startup. Keep a
consistent backup and the original container configuration. To remove the
patch, recreate the container at the same Plex version with the stock
entrypoint and no bundle. Reanalyze affected items to refresh the catalogue.
Check saved subtitle selections separately. Repeat validation on upgrades.

## Contributing

Start with [AGENTS.md](AGENTS.md) and the [documentation index](docs/README.md).
This independent project is licensed under [GPL-3.0-only](LICENSE).
[Third-party tooling](.claude/UPSTREAM.md) retains its own notices.
This project is unaffiliated with Plex and LinuxServer.io.

### Pull requests

Use a feature branch and open a pull request against `main`. Resolve
review threads and wait for required checks before squash merging. Direct
pushes to `main` are disabled, including for the owner.

Run `make docs` and `make test` locally. For model changes, cache the
[Structurizr image](docs/architecture/README.md#view-register) and run
`make check`. The [CI workflow](.github/workflows/ci.yml) checks the build
and runtime. Run the separate Plex inventory suite above when changing
the filter or qualifying a new Plex build.

[CodeQL](.github/workflows/codeql.yml) covers C, Python and GitHub Actions.
[Renovate](.github/renovate.json5) proposes dependency updates through
pull requests, including stable Plex releases and digest updates.
The builder probes the candidate image to generate `compat.tsv`. The
required native test checks the actual scanner inventory before merge.

## Release verification

The [release workflow](.github/workflows/release.yml) rehearses native
Linux amd64 qualification on pull requests. A version tag runs the
checks again before publication. See the [release guide](docs/releases.md)
for the archive contents, compatibility report and provenance checks.
