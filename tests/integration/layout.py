#!/usr/bin/env python3
"""Check configured library pairs using synthetic symlinks in isolated Plex."""

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from functools import partial
from pathlib import Path, PurePosixPath
from urllib.parse import urlencode

import run as integration

ROOT_PAIRS = "/library=/vault/videos;/shows=/vault/episodes"
LIBRARIES = ("/shows", "/library", "/other", "/media")
MOUNTS = (*LIBRARIES, "/vault", "/outside")


@dataclass(frozen=True)
class Case:
    name: str
    path: PurePosixPath
    target: PurePosixPath
    hide_with_pairs: bool = False
    container: str = "mkv"

    @property
    def library(self):
        return "/" + self.path.parts[1]

    @property
    def audio(self):
        return (1, 3) if self.container == "mkv" else (1,)


CASES = (
    Case(
        "movie",
        PurePosixPath("/library/Canary Feature (2025).mkv"),
        PurePosixPath("/vault/videos/feature.mkv"),
        hide_with_pairs=True,
    ),
    Case(
        "episode",
        PurePosixPath("/shows/Canary Show (2025)/Canary Show (2025) - S01E01.mkv"),
        PurePosixPath("/vault/episodes/episode.mkv"),
        hide_with_pairs=True,
        container="mp4",
    ),
    Case(
        "wrong-pair",
        PurePosixPath("/library/Canary Wrong Pair (2025).mkv"),
        PurePosixPath("/vault/episodes/wrong-pair.mkv"),
    ),
    Case(
        "escaping",
        PurePosixPath("/library/Canary Escape (2025).mkv"),
        PurePosixPath("/outside/escape.mkv"),
    ),
    Case(
        "prefix-sibling",
        PurePosixPath("/library/Canary Prefix Sibling (2025).mkv"),
        PurePosixPath("/vault/videos-extra/prefix-sibling.mkv"),
    ),
    Case(
        "unrelated",
        PurePosixPath("/other/Canary Unrelated (2025).mkv"),
        PurePosixPath("/vault/videos/unrelated.mkv"),
    ),
    Case(
        "default-replaced",
        PurePosixPath("/media/Canary Default (2025).mkv"),
        PurePosixPath("/media/Canary Default (2025).mkv"),
    ),
)


def create_fixtures(scratch):
    originals = integration.generate_fixtures(scratch)
    by_container = {
        fixture.extension: originals / Path(fixture.path).name
        for fixture in integration.FIXTURES
    }
    tree = scratch / "tree"
    for mount in MOUNTS:
        (tree / mount.lstrip("/")).mkdir(parents=True)
    for case in CASES:
        original = by_container[case.container]
        target = tree / case.target.relative_to("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        container = "matroska" if case.container == "mkv" else "mp4"
        # Unique container metadata keeps Plex from treating the copies as one file.
        remux = integration.command(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-i",
                original,
                "-map",
                "0",
                "-c",
                "copy",
                "-metadata",
                f"comment=Synthetic {case.name}",
                "-f",
                container,
                target,
            ]
        )
        integration.require(
            remux.returncode == 0, f"could not create fixture {case.name}"
        )
        probe = integration.command(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_format",
                "-show_streams",
                "-of",
                "json",
                target,
            ]
        )
        integration.require(
            probe.returncode == 0, f"ffprobe failed for fixture {case.name}"
        )
        inventory = json.loads(probe.stdout)
        streams = inventory["streams"]
        expected = [(0, "video"), (1, "audio"), (2, "subtitle")]
        expected.extend((index, "audio") for index in case.audio[1:])
        codec = "subrip" if case.container == "mkv" else "mov_text"
        integration.require(
            container in inventory["format"]["format_name"].split(",")
            and [(stream["index"], stream["codec_type"]) for stream in streams]
            == expected
            and streams[2]["codec_name"] == codec,
            f"unexpected container or stream inventory for fixture {case.name}",
        )

        entry = tree / case.path.relative_to("/")
        if case.path != case.target:
            entry.parent.mkdir(parents=True, exist_ok=True)
            entry.symlink_to(case.target)
        shutil.copyfile(original.with_suffix(".en.srt"), entry.with_suffix(".en.srt"))

    integration.passed(
        "verified mapped fixtures with ffprobe, including MOV_TEXT in a renamed MP4"
    )
    return [
        arg
        for mount in MOUNTS
        for arg in integration.bind(tree / mount.lstrip("/"), mount)
    ]


def check_case_inventory(metadata, case, *, configured):
    embedded = () if configured and case.hide_with_pairs else (2,)
    integration.check_inventory(
        metadata, audio=case.audio, embedded=embedded, part_file=str(case.path)
    )
    if case.container == "mp4" and embedded:
        stream = ET.fromstring(metadata).find(
            './Video/Media/Part/Stream[@streamType="3"][@index="2"]'
        )
        if stream is None or stream.get("codec") != "mov_text":
            raise integration.InventoryError("expected an embedded MOV_TEXT subtitle")
    return embedded


class LayoutLab(integration.Lab):
    def start_layout(self, mounts, bundle, bundle_pin):
        server = ["./Plex Media Server"]
        if self.qemu is not None:
            server.insert(0, integration.QEMU)
        script = 'mkdir -p /run/plex-temp && exec "$@"'
        options = []
        if bundle is not None:
            script = f'"{integration.START}" --install-only && ' + script
            options = ["--env", f"PSF_ROOT_PAIRS={ROOT_PAIRS}"]
        elif self.qemu is not None:
            script = integration.STOCK_QEMU + script
        result = self.docker.run(
            *self.run_args(bundle, bundle_pin, remove=False),
            *mounts,
            *options,
            "--detach",
            self.pin.image,
            "-c",
            script,
            "plex-layout-test",
            *server,
        )
        self.cid = result.stdout.strip()
        integration.require(
            re.fullmatch(integration.HEX, self.cid), "invalid test container ID"
        )
        version = integration.wait_for("Plex identity", self.identity, seconds=150)
        integration.require(
            version == self.pin.version, "Plex identity differs from image pin"
        )
        integration.wait_for(
            "Plex catalogue migrations",
            lambda: self.http("/library/sections", ready=True),
            seconds=150,
        )

        for case in CASES:
            result = self.exec("realpath", "-e", str(case.path))
            integration.require(
                result.stdout.strip() == str(case.target),
                f"{case.name}: unexpected resolved target",
            )
        integration.passed("resolved all mapped fixture paths in the lab")

    def import_library(self, library):
        series = library == "/shows"
        name = f"Synthetic {library.lstrip('/')}"
        self.http(
            "/library/sections?"
            + urlencode(
                {
                    "name": name,
                    "type": "show" if series else "movie",
                    "agent": "tv.plex.agents.series"
                    if series
                    else "tv.plex.agents.movie",
                    "scanner": "Plex TV Series" if series else "Plex Movie",
                    "language": "en-US",
                    "location": library,
                }
            ),
            "POST",
        )
        sections = ET.fromstring(self.http("/library/sections")).findall("Directory")
        matches = [section for section in sections if section.get("title") == name]
        integration.require(
            len(matches) == 1, f"expected one synthetic library for {library}"
        )
        return int(matches[0].attrib["key"])

    def find_case(self, section, case):
        listing = f"/library/sections/{section}/all"
        if case.library == "/shows":
            listing += "?type=4&includeMedia=1"
        body = self.http(listing, ready=True)
        if not body:
            return None
        for video in ET.fromstring(body).findall("Video"):
            if any(
                part.get("file") == str(case.path)
                for part in video.findall("./Media/Part")
            ):
                return int(video.attrib["ratingKey"])
        return None

    def snapshot_case(self, stage, case, item, *, configured):
        def match():
            metadata = self.http(f"/library/metadata/{item}", ready=True)
            if metadata:
                embedded = check_case_inventory(metadata, case, configured=configured)
                # Polling requires a truthy result even when the subtitle is hidden.
                return (embedded,)
            return None

        (embedded,) = integration.wait_for(
            f"{stage} {case.name} inventory", match, seconds=150
        )
        integration.passed(
            f"{stage} {case.name} video=[0] audio={list(case.audio)} "
            f"embedded={list(embedded)} English SRT=1"
        )


def exercise_layout(docker, scratch, pin, qemu, mounts, bundle=None, bundle_pin=None):
    lab = LayoutLab(docker, scratch, pin, qemu)
    configured = bundle is not None
    mode = "configured" if configured else "stock"
    try:
        lab.start_layout(mounts, bundle, bundle_pin)
        items = []
        for library in LIBRARIES:
            section = lab.import_library(library)
            for case in (case for case in CASES if case.library == library):
                item = integration.wait_for(
                    f"{mode} import {case.name}",
                    partial(lab.find_case, section, case),
                    seconds=150,
                )
                lab.snapshot_case(f"{mode} import", case, item, configured=configured)
                items.append((case, item))
        for case, item in items:
            lab.explicit_analysis(item)
            lab.snapshot_case(
                f"{mode} completed Analyze", case, item, configured=configured
            )
    finally:
        lab.close()


def exercise(args):
    qemu = args.qemu.resolve(strict=True) if args.qemu else None
    if qemu:
        integration.require(
            qemu.is_file() and os.access(qemu, os.X_OK),
            "QEMU must be a local executable file",
        )
    else:
        integration.require(
            platform.system() == "Linux" and platform.machine() in ("x86_64", "AMD64"),
            "native mode requires Linux x86_64; supply --qemu for emulation",
        )
    docker = integration.Docker(args.context)
    compat = integration.ROOT / "runtime" / "compat.tsv"
    pins = integration.read_compat(compat)
    for pin in pins:
        docker.verify_image(pin)
    with tempfile.TemporaryDirectory(prefix="plex-layout-", dir="/tmp") as work:
        scratch = Path(work)
        bundle = scratch / "bundle"
        shutil.copytree(integration.ROOT / "build" / "bundle", bundle, symlinks=True)
        integration.require(
            (bundle / "compat.tsv").read_bytes() == compat.read_bytes(),
            "built bundle compatibility table differs from the repository",
        )
        bundle_pin = integration.digest(bundle / "SHA256SUMS")
        mounts = create_fixtures(scratch)
        execution = "QEMU user-mode emulation" if qemu else "native Linux x86-64"
        for pin in pins:
            print(
                f"Testing mapped libraries on Plex {pin.version} ({execution})",
                flush=True,
            )
            exercise_layout(docker, scratch, pin, qemu, mounts)
            exercise_layout(docker, scratch, pin, qemu, mounts, bundle, bundle_pin)
    integration.passed(
        f"isolated mapped library validation covered {len(pins)} pinned images"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--context",
        default="default",
        help="local Unix-socket Docker context (default: default)",
    )
    parser.add_argument(
        "--qemu",
        type=Path,
        help="operator-supplied static Linux qemu-x86_64 executable",
    )
    args = parser.parse_args()
    try:
        exercise(args)
    except (integration.LabError, integration.InventoryError) as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 1
    except (
        OSError,
        KeyError,
        ValueError,
        ET.ParseError,
        subprocess.SubprocessError,
    ) as exc:
        print(
            f"FAIL local layout test could not proceed ({type(exc).__name__})",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
