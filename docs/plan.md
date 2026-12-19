# Validation milestones

## Current scope

The patch targets one pinned Linux x86-64 build of Plex. Work in
this repository ends at a tested bundle and its documented interface.
The deployment project selects hosts, supplies paths and owns rollout.

## Acceptance checks

1. Build on a trusted machine. Require the C filter scenarios, launcher
   checks and Python tests to pass. Record the manifest digest.
2. Run the synthetic stock and filtered tests on the pinned build.
   Compare video and audio indices, embedded tracks and the external SRT
   after import and analysis. A successful process exit is insufficient.
3. Exercise representative directory mappings. Include a cross-library
   link and a file with an MP4 container under a Matroska filename.
4. Before use on a new platform, verify startup, playback and recovery
   with disposable state on that platform. Record any emulator differences.

## Future changes

Qualify each additional image separately. Revisit the scanner design if
a supported server setting can supply the same inventory behavior.
Keep media rewriting, server provisioning and database migrations outside
this project.

## Regression matrix

| Changed area | Command | Evidence |
| --- | --- | --- |
| Documentation, hooks, Python helpers | `scripts/regression.sh fast` | Documentation checks, unit tests and generated agents |
| Architecture decisions or model | `make check` | Structurizr validation and inspection |
| C filter, runtime, packaging or image pins | `scripts/regression.sh full` | Fast checks, build, C fixtures, launcher and both inventory suites on the pinned build |
| Playback or deployment | Disposable target environment | Client, playback mode and recovery results recorded separately |

## Filter filesystem checks

The synthetic scanner counts direct calls to `realpath` and `stat` during
stream discovery. Expect zero of each for an unsupported demuxer and for
an MKV with no subtitles. An eligible MKV with two subtitle streams must
call each function once. These checks cover the filter's own lookups.
They do not measure FFmpeg I/O or predict total scan time.

## Default library acceptance test

Verify each generated file with ffprobe before importing it. Compare the
stock inventory with the filtered import and repeat the filtered checks
after explicit Analyze and completed Butler deep analysis.

| Fixture | Audio indices | Stock embedded indices | External SRT |
| --- | --- | --- | --- |
| Matroska | 1, 3 | 2 | English |
| MP4 | 1 | 2 | English |
| Multilingual MKV | 1, 22 | 2 through 21 | English and Hungarian |
| Embedded only | 1, 3 | 2 | None |
| External only | 1, 2 | None | English |

Expect video at index 0 throughout. The multilingual file includes SRT,
ASS and bitmap PGS subtitles, with forced and hearing-impaired text tracks.
Filtering must leave no embedded subtitles and preserve every audio index
and exact external filename, codec and language. The external-only case
checks that a file without embedded subtitles retains its inventory.

## Existing catalogue and rollback

Use one disposable Docker volume for the synthetic catalogue across four
isolated containers. Import the original MKV once with stock Plex, then
stop Plex cleanly between phases. Check the same item and part IDs, video
at 0, audio at 1 and 3, and the English SRT throughout.

1. Stock import must show the embedded subtitle at index 2.
2. Start the patched scanner. Confirm index 2 is still present, request
   Analyze and wait for completion. The embedded track must disappear.
3. Restart with the patch and verify the filtered inventory before and
   after a completed Butler deep analysis.
4. Return to stock Plex. Check that the track is still absent until
   Analyze runs and restores index 2. Remove the disposable volume.

This supplements the clean stock reimport. It does not test saved client
selections or playback.

## Mapped library acceptance test

The [mapped runner](../tests/integration/layout.py) exercises these
cases alongside the default library suite in the full run. Each fixture
has an English SRT beside its library entry.

| Input directory | Resolved directory | Fixture | Expected embedded stream after filtering |
| --- | --- | --- | --- |
| `/library` | `/vault/videos` | MKV with audio on both sides of the subtitle | Hidden |
| `/shows` | `/vault/episodes` | MP4 episode with MOV_TEXT and a `.mkv` suffix | Hidden |
| `/library` | `/vault/episodes` | Wrong pair | Present |
| `/library` | `/outside` | Escaping symlink | Present |
| `/library` | `/vault/videos-extra` | Shared directory prefix | Present |
| `/other` | `/vault/videos` | Unrelated library | Present |
| `/media` | `/media` | Default replaced by explicit pairs | Present |

With a stock scanner, require the embedded stream in all seven cases.
With the patch, check the table at import and after a completed Analyze.
Verify that the original video and audio indices and the external SRT
survive in both runs. For a fixture with audio at 1 and 3 and an embedded
track at 2, the stock comparison uses the following command.

```sh
python3 scripts/check_inventory.py --part /library/Clip.mkv \
  --embedded-index 2 < stock.xml
```
