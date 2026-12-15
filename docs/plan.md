# Validation milestones

## Current scope

The patch targets one pinned Linux x86-64 build of Plex 1.43.6. Work in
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
