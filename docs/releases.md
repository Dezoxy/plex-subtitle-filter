# Release qualification

The [workflow](../.github/workflows/release.yml) runs on pull requests
to main and manual dispatches. Both are rehearsals. The read-only job
builds once on native Linux amd64, runs the [full matrix](plan.md),
then verifies the manifest and packages those same bytes. Its Actions
artifact is for inspection only. A PR report identifies the tested merge
commit, which can differ from the final squash commit.

## Publishing

Keep version tag creation restricted to the owner. Block updates and
deletions with a separate ruleset without bypasses. Require a reviewed
commit from
protected main. Check that the release workflow and supported image pins
match that commit. Publish only with explicit owner authorization.

After verifying those rules, set the repository Actions variable
`PSF_RELEASE_TAGS_PROTECTED` to `true` to enable publication. Leave it
unset for rehearsals. This switch records operator readiness and cannot
enforce tag permissions by itself.

A new tag push uses `vYYYY.M.N`, with an unpadded month and a sequence
number for that month. The workflow checks main ancestry and repeats
qualification. A separate job downloads the three assets, checks the
outer sums, attests the assets, rechecks the tag object and creates
the GitHub release. Never move a tag or replace an existing release.

| Asset | Purpose |
| --- | --- |
| `plex-subtitle-filter-linux-amd64.tar.gz` | Tested launcher, scanner wrapper, filter, image pins and internal manifest |
| `compatibility.json` | Source commit, platform, image digests, component hashes, inventory results and both bundle digests |
| `SHA256SUMS` | Checksums for the archive and report |

## Verifying a published release

Use the trusted project checkout with the reviewed commit available
locally. Set `TAG` to the approved version and `COMMIT` to its full commit
ID from the merged PR. The verifier checks the attestation identity,
tag, commit, image, report and archive against the approved Git objects.
It expects report schema 1 and refuses rehearsal reports.

```bash
set -euo pipefail
assets=$(mktemp -d)
gh release download "${TAG:?}" -R Dezoxy/plex-subtitle-filter -D "$assets"
python3 scripts/verify_release.py --assets "$assets" --tag "$TAG" --commit "${COMMIT:?}" --source .
```

Keep these files private and unchanged until installation. Use the
repository and digest from the single verified image record. Never
select a newer candidate independently of its patch release.

## Manual inspection

Use an empty directory on Linux. Set `TAG` to the approved version and
`COMMIT` to the independently reviewed full commit ID. Use the GitHub CLI
with attestation support, jq and GNU coreutils.

```bash
set -euo pipefail
: "${TAG:?set the approved version}" "${COMMIT:?set the reviewed commit}"
repo=Dezoxy/plex-subtitle-filter
archive=plex-subtitle-filter-linux-amd64.tar.gz
gh release download "$TAG" --repo "$repo" -p "$archive" -p compatibility.json -p SHA256SUMS
for asset in "$archive" compatibility.json SHA256SUMS; do
  gh attestation verify "$asset" --repo "$repo" \
    --signer-workflow "$repo/.github/workflows/release.yml" \
    --source-ref "refs/tags/$TAG" --source-digest "$COMMIT"
done
sha256sum "$archive" compatibility.json | cmp - SHA256SUMS
jq -e --arg c "$COMMIT" '.commit == $c and .platform == "linux/amd64"' compatibility.json
tar -tvzf "$archive"
```

Check for exactly five ordinary files. Expect `start`, `scanner` and
`filter.so` at mode 0755, and `compat.tsv` and `SHA256SUMS` at 0644.
Stop on any discrepancy. Compare the image digests and qualification
results against the approved pins. Then verify the internal manifest.

```bash
mkdir bundle
tar --no-same-owner -xzf "$archive" -C bundle
manifest=$(jq -er .bundle_manifest_sha256 compatibility.json)
printf '%s  bundle/SHA256SUMS\n' "$manifest" | sha256sum --check
(cd bundle && sha256sum --check SHA256SUMS)
```

Keep the verified manifest digest with the deployment configuration.
Roll back using the complete previous bundle, its matching digest and
a compatible Plex image. The deployment project owns that operation.
Scanner inventory results do not establish client playback behavior.
