"""Verify downloaded Plex subtitle filter assets for an approved tag and commit."""

import argparse
import errno
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory

from package_release import (
    ARCHIVE,
    MANIFEST,
    MODES,
    PATCH_VERSION,
    REPORT,
    checksums,
    digest,
)
from plex_image import PLEX_REPOSITORY, parse_candidate_row, read_candidate

REPOSITORY = "Dezoxy/plex-subtitle-filter"
WORKFLOW = f"{REPOSITORY}/.github/workflows/release.yml"


def snapshot_asset(source, destination):
    try:
        fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        if exc.errno == errno.ELOOP:
            raise ValueError(f"{source.name} must be a regular file") from exc
        raise
    with os.fdopen(fd, "rb") as asset:
        if not stat.S_ISREG(os.fstat(asset.fileno()).st_mode):
            raise ValueError(f"{source.name} must be a regular file")
        with destination.open("xb") as snapshot:
            shutil.copyfileobj(asset, snapshot)


def attest(path, tag, commit):
    try:
        subprocess.run(
            [
                "gh",
                "attestation",
                "verify",
                str(path),
                "--hostname",
                "github.com",
                "--repo",
                REPOSITORY,
                "--signer-workflow",
                WORKFLOW,
                "--source-ref",
                f"refs/tags/{tag}",
                "--deny-self-hosted-runners",
                "--source-digest",
                commit,
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=90,
        )
    except subprocess.CalledProcessError as exc:
        raise ValueError(
            f"GitHub attestation verification failed for {path.name}"
        ) from exc


def read_source(source, commit, path):
    return subprocess.run(
        [
            "git",
            "--no-replace-objects",
            "-C",
            str(source),
            "cat-file",
            "blob",
            f"{commit}:{path}",
        ],
        check=True,
        stdout=subprocess.PIPE,
        timeout=30,
    ).stdout


def read_archive(path):
    files = {}
    with tarfile.open(path, "r:gz") as archive:
        for member in archive:
            if (
                member.name not in MODES
                or member.name in files
                or member.type != tarfile.REGTYPE
                or member.mode != MODES[member.name]
                or member.pax_headers
            ):
                raise ValueError(f"unsafe or unexpected archive member {member.name!r}")
            with archive.extractfile(member) as content:
                files[member.name] = content.read()
    if files.keys() != MODES.keys():
        raise ValueError("missing archive members")
    if files[MANIFEST] != checksums(
        (name, files[name]) for name in MODES if name != MANIFEST
    ):
        raise ValueError("bundle checksums do not match the archive contents")
    return files


def unique_keys(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError(f"duplicate report key {key!r}")
        fields[key] = value
    return fields


def verify(assets, tag, commit, source):
    if not re.fullmatch(PATCH_VERSION, tag):
        raise ValueError("expected an approved tag in vYYYY.M.N format")
    if not re.fullmatch(r"[a-f0-9]{40}", commit):
        raise ValueError("expected a full source commit SHA")
    with TemporaryDirectory(prefix="psf-release-verify-") as directory:
        work = Path(directory)
        for name in (ARCHIVE, REPORT, MANIFEST):
            snapshot_asset(assets / name, work / name)
            attest(work / name, tag, commit)

        archive_contents = (work / ARCHIVE).read_bytes()
        report_contents = (work / REPORT).read_bytes()
        if (work / MANIFEST).read_bytes() != checksums(
            ((ARCHIVE, archive_contents), (REPORT, report_contents))
        ):
            raise ValueError("release checksums do not match the archive and report")
        report = json.loads(report_contents, object_pairs_hook=unique_keys)
        files = read_archive(work / ARCHIVE)

        pin = work / "plex-image.txt"
        pin.write_bytes(read_source(source, commit, "runtime/plex-image.txt"))
        row = parse_candidate_row(files["compat.tsv"], read_candidate(pin))
        for name in ("start", "scanner"):
            if files[name] != read_source(source, commit, f"runtime/{name}"):
                raise ValueError(f"{name} differs from the approved source commit")

        expected = {
            "schema_version": 1,
            "patch_version": tag,
            "commit": commit,
            "platform": "linux/amd64",
            "qualification": "scripts/regression.sh full (native)",
            "bundle_manifest_sha256": digest(files[MANIFEST]),
            "archive_sha256": digest(archive_contents),
            "images": [
                {
                    "repository": PLEX_REPOSITORY,
                    "version": row.version,
                    "digest": row.digest,
                    "server_sha256": row.server_hash,
                    "scanner_sha256": row.scanner_hash,
                    "libavformat_sha256": row.avformat_hash,
                    "stock_and_filtered": "passed",
                    "mapped_libraries": "passed",
                }
            ],
        }
        if report != expected or type(report["schema_version"]) is not int:
            raise ValueError("compatibility report differs from the qualified release")
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", required=True, type=Path)
    parser.add_argument("--tag", required=True, help="approved release tag")
    parser.add_argument(
        "--commit", required=True, help="approved full source commit SHA"
    )
    parser.add_argument(
        "--source", required=True, type=Path, help="local source checkout"
    )
    args = parser.parse_args()
    try:
        report = verify(args.assets, args.tag, args.commit, args.source)
    except (
        OSError,
        EOFError,
        ValueError,
        tarfile.TarError,
        subprocess.SubprocessError,
    ) as exc:
        print(f"Release verification failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
