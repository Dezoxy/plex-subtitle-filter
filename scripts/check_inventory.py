#!/usr/bin/env python3
"""Check one Plex item from metadata XML on stdin against the synthetic canary."""

import argparse
import re
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import PurePosixPath

MAX_XML_BYTES = 1 << 20
DEFAULT_SIDECARS = (("en", "eng"),)


class InventoryError(ValueError):
    """The metadata does not match the canary."""


def require(condition, message):
    if not condition:
        raise InventoryError(message)


def check_inventory(
    xml,
    *,
    video=(0,),
    audio=(1, 3),
    embedded=(),
    part_file=None,
    sidecars=DEFAULT_SIDECARS,
):
    """Match stream indexes and SRT (filename suffix, languageCode) pairs."""
    require(len(xml) <= MAX_XML_BYTES, "metadata XML exceeds 1 MiB")
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        raise InventoryError("malformed metadata XML") from None
    require(root.tag == "MediaContainer", "expected a MediaContainer document")
    part = root
    for tag in ("Video", "Media", "Part"):
        children = part.findall(tag)
        require(len(children) == 1, f"expected exactly one {tag} element")
        part = children[0]

    raw_path = part.get("file", "")
    path = PurePosixPath(raw_path)
    require(
        path.is_absolute() and path.suffix.lower() in (".mkv", ".mp4", ".webm"),
        "invalid canary media path",
    )
    require(
        part_file is None or raw_path == part_file,
        "metadata is for a different media part",
    )
    expected_sidecars = Counter(
        (str(path.with_suffix(f".{suffix}.srt")), language)
        for suffix, language in sidecars
    )
    external = Counter()
    indices = {"1": [], "2": [], "3": []}
    for stream in part.findall("Stream"):
        stream_type = stream.get("streamType")
        require(stream_type in indices, "unexpected or missing stream type")
        sidecar = stream.get("file")
        if sidecar is not None:
            require(stream_type == "3", "unexpected external video or audio stream")
            require(stream.get("codec") == "srt", "expected an SRT sidecar")
            external[sidecar, stream.get("languageCode")] += 1
            continue
        index = stream.get("index", "")
        require(re.fullmatch(r"[0-9]{1,6}", index), "missing or invalid stream index")
        indices[stream_type].append(int(index))

    for kind, stream_type, expected in (
        ("video", "1", video),
        ("audio", "2", audio),
        ("embedded subtitle", "3", embedded),
    ):
        observed = sorted(indices[stream_type])
        require(
            observed == sorted(expected),
            f"{kind} indexes expected={sorted(expected)} observed={observed}",
        )
    label = "English SRT" if sidecars == DEFAULT_SIDECARS else "SRT"
    require(
        external == expected_sidecars,
        f"{label} sidecar mismatch: expected {len(sidecars)} matching filenames "
        f"and languages, observed {external.total()} sidecars",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--video-index",
        type=int,
        action="append",
        help="repeat for each video stream (default: 0)",
    )
    parser.add_argument(
        "--audio-index",
        type=int,
        action="append",
        help="repeat for each audio stream (default: 1, 3)",
    )
    parser.add_argument(
        "--embedded-index",
        type=int,
        action="append",
        default=[],
        help="repeat for each expected embedded subtitle (default: none)",
    )
    parser.add_argument("--part", help="expected absolute Plex path to the media part")
    args = parser.parse_args()
    try:
        check_inventory(
            sys.stdin.buffer.read(MAX_XML_BYTES + 1),
            video=args.video_index or (0,),
            audio=args.audio_index or (1, 3),
            embedded=args.embedded_index,
            part_file=args.part,
        )
    except InventoryError as exc:
        print(f"FAIL Plex canary inventory. {exc}", file=sys.stderr)
        return 1
    print("PASS Plex canary inventory")
    return 0


if __name__ == "__main__":
    sys.exit(main())
