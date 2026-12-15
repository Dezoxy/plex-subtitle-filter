"""Validate the single Plex image candidate and its generated compatibility row."""

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path

PLEX_REPOSITORY = "lscr.io/linuxserver/plex"
HEX = r"[a-f0-9]{64}"
STABLE_TAG = r"[0-9]+\.[0-9]+\.[0-9]+"
PACKAGE_VERSION = rf"{STABLE_TAG}\.[0-9]+-[a-f0-9]+"


@dataclass(frozen=True)
class ImageCandidate:
    tag: str
    digest: str

    @property
    def image(self):
        return f"{PLEX_REPOSITORY}:{self.tag}@{self.digest}"

    @property
    def pinned_image(self):
        return f"{PLEX_REPOSITORY}@{self.digest}"


@dataclass(frozen=True)
class CompatibilityRow:
    version: str
    digest: str
    server_hash: str
    scanner_hash: str
    avformat_hash: str

    @property
    def image(self):
        return f"{PLEX_REPOSITORY}@{self.digest}"


def read_candidate(path):
    match = re.fullmatch(
        rf"{re.escape(PLEX_REPOSITORY)}:({STABLE_TAG})@(sha256:{HEX})\n",
        path.read_bytes().decode("ascii"),
    )
    if match is None:
        raise ValueError(f"{path} must contain one digest-pinned Plex stable tag")
    return ImageCandidate(*match.groups())


def parse_compat_row(line):
    match = re.fullmatch(
        rf"({PACKAGE_VERSION})\t(sha256:{HEX})\t({HEX})\t({HEX})\t({HEX})",
        line,
    )
    if match is None:
        raise ValueError("invalid compatibility row")
    return CompatibilityRow(*match.groups())


def parse_candidate_row(content, candidate):
    line = content.decode("ascii")
    if not line.endswith("\n"):
        raise ValueError("expected one newline-terminated compatibility row")
    row = parse_compat_row(line[:-1])
    if row.digest != candidate.digest:
        raise ValueError("compatibility row digest differs from Plex candidate digest")
    if not row.version.startswith(candidate.tag + "."):
        raise ValueError("Plex package version differs from candidate tag")
    return row


def read_candidate_row(path, candidate):
    return parse_candidate_row(path.read_bytes(), candidate)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("table", type=Path, nargs="?")
    args = parser.parse_args()
    try:
        candidate = read_candidate(args.candidate)
        if args.table is not None:
            read_candidate_row(args.table, candidate)
    except (OSError, ValueError) as exc:
        print(f"{exc}", file=sys.stderr)
        return 1
    print(candidate.pinned_image)
    return 0


if __name__ == "__main__":
    sys.exit(main())
