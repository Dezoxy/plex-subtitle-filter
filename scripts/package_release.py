"""Verify the qualified bundle and write the three public release assets."""

import argparse
import gzip
import hashlib
import io
import json
import re
import stat
import sys
import tarfile
from pathlib import Path

ARCHIVE = "plex-subtitle-filter-linux-amd64.tar.gz"
REPORT = "compatibility.json"
MANIFEST = "SHA256SUMS"
MODES = {
    "start": 0o755,
    "scanner": 0o755,
    "filter.so": 0o755,
    "compat.tsv": 0o644,
    MANIFEST: 0o644,
}
HEX = r"[0-9a-f]{64}"
VERSION = r"[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+-[0-9a-f]+"
COMPAT = rf"({VERSION})\t(sha256:{HEX})\t({HEX})\t({HEX})\t({HEX})"


def digest(content):
    return hashlib.sha256(content).hexdigest()


def checksums(files):
    return "".join(f"{digest(content)}  {name}\n" for name, content in files).encode(
        "ascii"
    )


def read_bundle(bundle, compat, expected_manifest):
    if not stat.S_ISDIR(bundle.lstat().st_mode):
        raise ValueError("bundle must be a directory")
    if {member.name for member in bundle.iterdir()} != MODES.keys():
        raise ValueError("missing or unexpected bundle members")
    files = {}
    for name, mode in MODES.items():
        path = bundle / name
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError(f"{name} must be a regular file with one link")
        if stat.S_IMODE(info.st_mode) != mode:
            raise ValueError(f"unsafe or unexpected mode for {name}")
        files[name] = path.read_bytes()

    if digest(files[MANIFEST]) != expected_manifest:
        raise ValueError("bundle manifest differs from the native test build")
    if files[MANIFEST] != checksums(
        (name, data) for name, data in files.items() if name != MANIFEST
    ):
        raise ValueError("bundle contents do not match the manifest")
    if files["compat.tsv"] != compat.read_bytes():
        raise ValueError("bundle compatibility table differs from the source pins")
    return files


def read_images(compat):
    images = []
    for line in compat.decode("ascii").splitlines():
        match = re.fullmatch(COMPAT, line)
        if match is None:
            raise ValueError("invalid compatibility table")
        version, image, server, scanner, library = match.groups()
        images.append(
            {
                "version": version,
                "digest": image,
                "server_sha256": server,
                "scanner_sha256": scanner,
                "libavformat_sha256": library,
                "stock_and_filtered": "passed",
                "mapped_libraries": "passed",
            }
        )
    if (
        not images
        or len({image["version"] for image in images}) != len(images)
        or len({image["digest"] for image in images}) != len(images)
    ):
        raise ValueError("compatibility table requires unique version and image pins")
    return images


def verify_regression(lines, images):
    stock = [f"Testing Plex {image['version']} ({image['digest']})" for image in images]
    mapped = [
        f"Testing mapped libraries on Plex {image['version']} (native Linux x86-64)"
        for image in images
    ]
    expected = [
        *stock,
        f"PASS isolated Plex validation covered {len(images)} pinned images",
        *mapped,
        f"PASS isolated mapped library validation covered {len(images)} pinned images",
    ]
    observed = [
        line
        for line in lines
        if line.startswith(
            (
                "Testing Plex ",
                "Testing mapped libraries on Plex ",
                "PASS isolated Plex validation covered ",
                "PASS isolated mapped library validation covered ",
            )
        )
    ]
    if observed != expected:
        raise ValueError("native regression evidence does not cover every pinned image")


def write_archive(path, files):
    with (
        path.open("xb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as compressed,
        tarfile.open(fileobj=compressed, mode="w", format=tarfile.USTAR_FORMAT) as tar,
    ):
        for name, data in files.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            entry.mode = MODES[name]
            tar.addfile(entry, io.BytesIO(data))


def package(args):
    if not re.fullmatch(r"[0-9a-f]{40}", args.commit):
        raise ValueError("expected a full source commit SHA")
    lines = args.regression_log.read_text(encoding="utf-8").splitlines()
    builds = [
        re.fullmatch(rf"Bundle manifest SHA256: ({HEX})  SHA256SUMS", line)
        for line in lines
        if line.startswith("Bundle manifest SHA256:")
    ]
    if len(builds) != 1 or builds[0] is None:
        raise ValueError(
            "expected one bundle manifest digest from the regression build"
        )
    manifest = builds[0][1]
    files = read_bundle(args.bundle, args.compat, manifest)
    images = read_images(files["compat.tsv"])
    verify_regression(lines, images)

    args.output.mkdir()
    archive = args.output / ARCHIVE
    write_archive(archive, files)
    archive_contents = archive.read_bytes()
    report = {
        "commit": args.commit,
        "platform": "linux/amd64",
        "qualification": "scripts/regression.sh full (native)",
        "bundle_manifest_sha256": manifest,
        "archive_sha256": digest(archive_contents),
        "images": images,
    }
    report_contents = (json.dumps(report, indent=2) + "\n").encode("ascii")
    (args.output / REPORT).write_bytes(report_contents)
    (args.output / MANIFEST).write_bytes(
        checksums(((ARCHIVE, archive_contents), (REPORT, report_contents)))
    )
    print(f"Packaged native-qualified manifest {manifest}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--compat", type=Path, required=True)
    parser.add_argument("--regression-log", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        package(args)
    except (OSError, ValueError) as exc:
        print(f"Release packaging failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
