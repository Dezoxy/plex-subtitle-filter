#!/usr/bin/env python3
"""Exercise the filter against locally cached, digest-pinned Plex images."""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from itertools import pairwise
from pathlib import Path
from urllib.parse import urlencode

from pgs import pgs_sample

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from check_inventory import InventoryError, check_inventory
from plex_image import parse_compat_row, read_candidate, read_candidate_row

PLEX = "/usr/lib/plexmediaserver"
SCANNER = f"{PLEX}/Plex Media Scanner"
SUPPORT = "/config/Library/Application Support/Plex Media Server"
DATABASE = f"{SUPPORT}/Plug-in Support/Databases/com.plexapp.plugins.library.db"
LOG = f"{SUPPORT}/Logs/Plex Media Server.log"
MOUNT = "/opt/plex-subtitle-filter"
START = f"{MOUNT}/start"
QEMU = "/lab/qemu-x86_64"
PLEX_HOSTS = (
    "servers.plex.tv",
    "meta.plex.tv",
    "plex.tv",
    "metadata.provider.plex.tv",
    "clients.plex.tv",
)
HEX = r"[a-f0-9]{64}"
CUE = "1\n00:00:00,250 --> 00:00:01,750\nSynthetic canary subtitle\n"
STOCK_QEMU = f"""set -eu
mv '{SCANNER}' '{SCANNER}.stock'
cat >'{SCANNER}' <<'SCAN'
#!/bin/sh
exec {QEMU} '{SCANNER}.stock' "$@"
SCAN
chmod 0755 '{SCANNER}'
"""


class LabError(RuntimeError):
    """The local test did not establish the expected behavior."""


class PendingRequest(LabError):
    """Plex loopback did not serve this request yet."""


class HTTPResponseError(LabError):
    """Plex returned an unexpected HTTP status."""

    def __init__(self, method, path, status):
        self.status = status
        super().__init__(f"{method} {path.partition('?')[0]} returned HTTP {status}")


def require(condition, message):
    if not condition:
        raise LabError(message)


def passed(message):
    print(f"PASS {message}", flush=True)


def read_compat(path):
    rows = []
    for number, line in enumerate(path.read_text().splitlines(), 1):
        try:
            rows.append(parse_compat_row(line))
        except ValueError as exc:
            raise LabError(f"invalid compatibility row {number}") from exc
    require(rows, "no compatibility rows")
    require(
        len({row.version for row in rows}) == len(rows),
        "duplicate Plex versions in compatibility table",
    )
    require(
        len({row.digest for row in rows}) == len(rows),
        "duplicate image digests in compatibility table",
    )
    return rows


def read_current_compat(path):
    try:
        candidate = read_candidate(ROOT / "runtime" / "plex-image.txt")
        return [read_candidate_row(path, candidate)]
    except ValueError as exc:
        raise LabError(str(exc)) from exc


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def command(args, *, env=None, timeout=30):
    return subprocess.run(
        args, env=env, text=True, capture_output=True, timeout=timeout, check=False
    )


class Docker:
    def __init__(self, context):
        self.env = os.environ.copy()
        for name in (
            "DOCKER_HOST",
            "DOCKER_CONTEXT",
            "DOCKER_TLS_VERIFY",
            "DOCKER_CERT_PATH",
        ):
            self.env.pop(name, None)
        endpoint = command(
            [
                "docker",
                "context",
                "inspect",
                context,
                "--format",
                "{{.Endpoints.docker.Host}}",
            ],
            env=self.env,
        )
        require(endpoint.returncode == 0, "Docker context inspection failed")
        socket = endpoint.stdout.strip().removeprefix("unix://")
        require(
            endpoint.stdout.startswith("unix:///")
            and stat.S_ISSOCK(Path(socket).stat().st_mode),
            "Docker context must use an existing local Unix socket",
        )
        self.host = f"unix://{Path(socket).resolve()}"

    def run(self, *args, timeout=30, check=True):
        result = command(
            ["docker", "--host", self.host, *args], env=self.env, timeout=timeout
        )
        if check:
            require(
                result.returncode == 0, f"docker {args[0]} exited {result.returncode}"
            )
        return result

    def verify_image(self, pin):
        result = self.run(
            "image",
            "inspect",
            "--format",
            "{{.Os}}/{{.Architecture}}",
            pin.image,
            check=False,
        )
        require(
            result.returncode == 0 and result.stdout.strip() == "linux/amd64",
            f"locally cached linux/amd64 image required for {pin.version} ({pin.digest})",
        )


def bind(path, target):
    source = str(path.resolve(strict=True))
    require(
        not any(character in source for character in ',\n\r"'),
        "unsupported character in bind-mount path",
    )
    return ["--mount", f"type=bind,source={source},target={target},readonly"]


@dataclass(frozen=True)
class Subtitle:
    codec: str
    language: str
    disposition: str = "0"


PGS = "hdmv_pgs_subtitle"
ENGLISH_SRT = (("en", "eng"),)
FORCED_SRT = Subtitle("subrip", "eng", "forced")
MULTILINGUAL = (
    FORCED_SRT,
    Subtitle("ass", "eng", "hearing_impaired"),
    *(
        Subtitle(codec, language)
        for language in ("hun", "deu", "spa", "fra", "ita", "jpn", "pol", "por")
        for codec in ("subrip", "ass")
    ),
    Subtitle("subrip", "swe"),
    Subtitle(PGS, "swe"),
)


@dataclass(frozen=True)
class Fixture:
    stem: str
    extension: str
    audio: tuple[int, ...]
    subtitles: tuple[Subtitle, ...] = (FORCED_SRT,)
    sidecars: tuple[tuple[str, str], ...] = ENGLISH_SRT

    @property
    def path(self):
        return f"/media/{self.stem}.{self.extension}"

    @property
    def embedded(self):
        # The second audio stream follows all embedded subtitles.
        return tuple(range(2, 2 + len(self.subtitles)))


BASE_FIXTURES = (
    Fixture("Subtitle Canary Matroska (2025)", "mkv", (1, 3)),
    Fixture(
        "Subtitle Canary MPEG4 (2025)",
        "mp4",
        (1,),
        (Subtitle("mov_text", "eng", "forced"),),
    ),
)
FIXTURES = (
    *BASE_FIXTURES,
    Fixture(
        "Subtitle Canary Multilingual (2025)",
        "mkv",
        (1, 22),
        MULTILINGUAL,
        (*ENGLISH_SRT, ("hu", "hun")),
    ),
    Fixture("Subtitle Canary Embedded Only (2025)", "mkv", (1, 3), sidecars=()),
    Fixture("Subtitle Canary External Only (2025)", "mkv", (1, 2), subtitles=()),
)


def verify_fixture(output, fixture):
    result = command(
        ["ffprobe", "-v", "error", "-count_packets", "-show_streams", "-of", "json", output]
    )
    require(result.returncode == 0, f"ffprobe failed for {fixture.stem}")
    streams = json.loads(result.stdout)["streams"]
    expected = [(0, "video")]
    expected.extend((index, "audio") for index in fixture.audio)
    expected.extend((index, "subtitle") for index in fixture.embedded)
    require(
        [(stream["index"], stream["codec_type"]) for stream in streams]
        == sorted(expected),
        f"generated stream order differs for {fixture.stem}",
    )
    for index, subtitle in zip(fixture.embedded, fixture.subtitles):
        stream = streams[index]
        require(
            stream["codec_name"] == subtitle.codec
            and int(stream.get("nb_read_packets", 0)) > 0
            and stream["tags"]["language"] == subtitle.language
            and all(
                stream["disposition"][flag] == int(subtitle.disposition == flag)
                for flag in ("forced", "hearing_impaired")
            ),
            f"unexpected subtitle at index {index} for {fixture.stem}",
        )


def generate_fixtures(scratch, fixtures=FIXTURES):
    media = scratch / "media"
    media.mkdir()
    media.chmod(0o755)
    embedded = scratch / "embedded.srt"
    embedded.write_text(CUE)
    bitmap = scratch / "embedded.sup"
    bitmap.write_bytes(pgs_sample())
    for fixture in fixtures:
        output = media / Path(fixture.path).name
        extra_audio = ["-map", "3:a"] if len(fixture.audio) > 1 else []
        bitmap_input = []
        options = []
        for number, subtitle in enumerate(fixture.subtitles):
            is_bitmap = subtitle.codec == PGS
            if is_bitmap:
                bitmap_input = ["-f", "sup", "-i", bitmap]
            options.extend(
                [
                    "-map",
                    "4:s" if is_bitmap else "2:s",
                    f"-c:s:{number}",
                    "copy" if is_bitmap else subtitle.codec,
                    f"-metadata:s:s:{number}",
                    f"language={subtitle.language}",
                    f"-disposition:s:{number}",
                    subtitle.disposition,
                ]
            )
        result = command(
            [
                "ffmpeg",
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=128x72:rate=12:duration=6",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=440:sample_rate=48000:duration=6",
                "-i",
                embedded,
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=680:sample_rate=48000:duration=6",
                *bitmap_input,
                "-map",
                "0:v",
                "-map",
                "1:a",
                *options,
                *extra_audio,
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-metadata",
                f"comment={fixture.stem}",
                output,
            ]
        )
        require(result.returncode == 0, f"ffmpeg could not generate {fixture.stem}")
        output.chmod(0o644)
        for suffix, _ in fixture.sidecars:
            sidecar = output.with_suffix(f".{suffix}.srt")
            sidecar.write_text(CUE.replace("canary subtitle", f"{suffix} sidecar"))
            sidecar.chmod(0o644)
        verify_fixture(output, fixture)
    passed("generated synthetic MKV and MP4 canaries verified with ffprobe")
    return media


def wait_for(description, probe, *, seconds=60):
    deadline = time.monotonic() + seconds
    last = ""
    while time.monotonic() < deadline:
        try:
            result = probe()
            if result:
                return result
        except (InventoryError, PendingRequest) as exc:
            last = f" ({exc})"
        time.sleep(0.5)
    raise LabError(f"timed out waiting for {description}{last}")


class Lab:
    def __init__(self, docker, scratch, pin, qemu):
        self.docker = docker
        self.pin = pin
        self.qemu = qemu
        self.cid_file = scratch / (uuid.uuid4().hex + ".cid")
        self.cid = None

    def run_args(self, bundle=None, bundle_pin=None, *, remove=True, catalogue=None):
        config = ["--tmpfs", "/config:rw,mode=1777"]
        if catalogue is not None:
            config = [
                "--mount",
                f"type=volume,source={catalogue},target=/config,volume-nocopy",
            ]
        args = [
            "run",
            "--pull",
            "never",
            "--cidfile",
            str(self.cid_file),
            "--network",
            "none",
            "--dns",
            "127.0.0.1",
            "--dns-opt",
            "attempts:1",
            "--cap-drop=ALL",
            "--security-opt",
            "no-new-privileges",
            "--platform",
            "linux/amd64",
            "--entrypoint",
            "/bin/bash",
            *config,
            "--tmpfs",
            "/transcode:rw,mode=1777",
            "--tmpfs",
            "/tmp:rw,mode=1777",
            "--workdir",
            PLEX,
            "--env",
            "VERSION=docker",
            "--env",
            "HOME=/config",
            "--env",
            f"PLEX_MEDIA_SERVER_HOME={PLEX}",
            "--env",
            "PLEX_MEDIA_SERVER_APPLICATION_SUPPORT_DIR=/config/Library/Application Support",
        ]
        # Stop unavailable Plex metadata and codec fetches from waiting on DNS.
        for host in PLEX_HOSTS:
            args.extend(("--add-host", f"{host}:127.0.0.1"))
        if remove:
            args.append("--rm")
        if self.qemu is not None:
            args += bind(self.qemu, QEMU) + ["--env", "PSF_QEMU=1"]
        if bundle is not None:
            args += bind(bundle, MOUNT) + ["--env", f"PSF_BUNDLE_SHA256={bundle_pin}"]
        return args

    def start(self, media, bundle, bundle_pin, *, catalogue=None):
        server = [QEMU, "./Plex Media Server"] if self.qemu else ["./Plex Media Server"]
        script = 'mkdir -p /run/plex-temp && exec "$@"'
        if bundle is not None:
            script = f'"{START}" --install-only && ' + script
        elif self.qemu:
            script = STOCK_QEMU + script
        result = self.docker.run(
            *self.run_args(bundle, bundle_pin, remove=False, catalogue=catalogue),
            *bind(media, "/media"),
            "--detach",
            self.pin.image,
            "-c",
            script,
            "plex-test",
            *server,
        )
        self.cid = result.stdout.strip()
        require(re.fullmatch(HEX, self.cid), "invalid test container ID")
        version = wait_for("Plex identity", self.identity, seconds=100)
        require(
            version == self.pin.version,
            "Plex identity differs from compatibility table",
        )

    def stop(self):
        self.docker.run(
            "stop", "--signal", "SIGTERM", "--timeout", "45", self.cid, timeout=60
        )
        status = self.docker.run(
            "inspect",
            "--format",
            "{{.State.Status}} {{.State.ExitCode}} {{.State.OOMKilled}}",
            self.cid,
        ).stdout.strip()
        require(status == "exited 0 false", f"unclean Plex shutdown ({status})")

    def close(self):
        if not self.cid_file.exists():
            return
        cid = self.cid_file.read_text().strip()
        require(
            re.fullmatch(HEX, cid), "refusing cleanup with an invalid test container ID"
        )
        result = self.docker.run("rm", "--force", cid, check=False)
        if result.returncode:
            existing = self.docker.run(
                "ps", "--all", "--quiet", "--no-trunc", "--filter", f"id={cid}"
            )
            require(
                not existing.stdout.strip(),
                "could not clean up isolated test container",
            )

    def exec(self, *args, timeout=30, check=True):
        require(self.cid, "test container is not running")
        return self.docker.run("exec", self.cid, *args, timeout=timeout, check=check)

    def http(self, path, method="GET", *, ready=False):
        timeout = 8 if method == "GET" else 40
        result = self.exec(
            "curl",
            "--silent",
            "--show-error",
            "--noproxy",
            "*",
            "--max-time",
            str(timeout),
            "--request",
            method,
            "--write-out",
            "\n%{http_code}",
            f"http://127.0.0.1:32400{path}",
            timeout=timeout + 10,
            check=False,
        )
        body, _, code = result.stdout.rpartition("\n")
        if result.returncode or code == "000":
            if ready:
                return ""
            raise PendingRequest(
                f"{method} {path.partition('?')[0]} temporarily unavailable"
            )
        if ready and code != "200":
            return ""
        if code not in ("200", "201"):
            raise HTTPResponseError(method, path, code or "unavailable")
        return body

    def identity(self):
        body = self.http("/identity", ready=True)
        if body:
            return ET.fromstring(body).get("version")
        status = self.docker.run(
            "inspect", "--format", "{{.State.Status}} {{.State.ExitCode}}", self.cid
        ).stdout.strip()
        require(status == "running 0", f"Plex lab exited before identity ({status})")
        return None

    def create_library(self, name, location, *, series=False, only_library=False):
        permissions = self.exec(
            "sh",
            "-ec",
            'test -d "$1" && test -r "$1" && test -x "$1"',
            "check-library",
            location,
            check=False,
        )
        require(
            permissions.returncode == 0,
            f"Plex cannot read or traverse the synthetic library mount {location}",
        )
        kind = "show" if series else "movie"
        query = urlencode(
            {
                "name": name,
                "type": kind,
                "agent": "tv.plex.agents.series" if series else "tv.plex.agents.movie",
                "scanner": "Plex TV Series" if series else "Plex Movie",
                "language": "en-US",
                "location": location,
            }
        )
        attempted = False
        awaiting_visibility = False

        def create_or_find():
            nonlocal attempted, awaiting_visibility
            body = self.http("/library/sections", ready=True)
            if not body:
                return None
            catalogue = ET.fromstring(body)
            require(
                catalogue.tag == "MediaContainer", "unexpected Plex catalogue response"
            )
            sections = catalogue.findall("Directory")
            matches = [section for section in sections if section.get("title") == name]
            if matches:
                require(
                    attempted and len(matches) == 1,
                    f"unexpected existing library {name}",
                )
                require(
                    not only_library or len(sections) == 1,
                    "fresh Plex config must have exactly one library",
                )
                match = matches[0]
                require(
                    match.get("type") == kind
                    and [entry.get("path") for entry in match.findall("Location")]
                    == [location],
                    f"unexpected library type or location for {name}",
                )
                return int(match.attrib["key"])
            if awaiting_visibility:
                return None

            # Catalogue reads can succeed before Plex registers its library agents.
            # Retry a rejection only after a fresh catalogue read confirms absence.
            attempted = True
            try:
                self.http(f"/library/sections?{query}", "POST")
            except HTTPResponseError as exc:
                if exc.status != "400":
                    raise
                raise PendingRequest(str(exc)) from exc
            except PendingRequest:
                # The server may have received this request. Reconcile without resending.
                awaiting_visibility = True
                raise
            awaiting_visibility = True
            return None

        return wait_for(
            f"creating synthetic library {name}", create_or_find, seconds=150
        )

    def import_media(self):
        return self.create_library("Synthetic canary", "/media", only_library=True)

    def find_item(self, section, fixture):
        response = ET.fromstring(self.http(f"/library/sections/{section}/all"))
        for video in response.findall("Video"):
            if any(
                part.get("file") == fixture.path
                for part in video.findall("./Media/Part")
            ):
                return int(video.attrib["ratingKey"])
        return None

    def snapshot(self, stage, fixture, item, *, filtered):
        embedded = () if filtered else fixture.embedded
        label = fixture.extension if fixture in BASE_FIXTURES else fixture.stem

        def matches():
            metadata = self.http(f"/library/metadata/{item}")
            check_inventory(
                metadata,
                audio=fixture.audio,
                embedded=embedded,
                sidecars=fixture.sidecars,
                part_file=fixture.path,
            )
            return metadata

        metadata = wait_for(f"{stage} {label} inventory", matches)
        sidecars = [suffix for suffix, _ in fixture.sidecars]
        evidence = "English SRT=1" if sidecars == ["en"] else f"SRT={sidecars}"
        passed(
            f"{stage} {label} video=[0] audio={list(fixture.audio)} "
            f"embedded={list(embedded)} {evidence}"
        )
        return metadata

    def catalogue_snapshot(self, stage, item, *, filtered, part_id=None):
        metadata = self.snapshot(stage, FIXTURES[0], item, filtered=filtered)
        video = ET.fromstring(metadata).find("Video")
        require(video.get("ratingKey") == str(item), f"{stage} changed item")
        current = video.find("./Media/Part").get("id", "")
        require(re.fullmatch(r"[1-9][0-9]*", current), f"{stage} missing part ID")
        require(part_id is None or current == part_id, f"{stage} changed part")
        return current

    def sqlite(self, query):
        sqlite = f"{PLEX}/Plex SQLite"
        args = (
            [QEMU, "-0", sqlite, f"{PLEX}/Plex Media Server"] if self.qemu else [sqlite]
        )
        result = self.exec(
            *args, "-readonly", "-batch", "-bail", DATABASE, query, check=False
        )
        if result.returncode:
            return ""
        return result.stdout.strip()

    def deep_analysis(self, item):
        return self.sqlite(f"""
SELECT coalesce(json_extract(media_parts.extra_data, '$."ma:deepAnalysisVersion"'), ''),
       instr(coalesce(media_parts.extra_data, ''), 'requiredBandwidths')
FROM media_parts JOIN media_items ON media_items.id = media_parts.media_item_id
WHERE media_items.metadata_item_id = {item};
""")

    def server_log(self):
        return self.exec("cat", LOG, check=False).stdout.splitlines()

    def scanner_completed(self, action, item, log_offset):
        lines = self.server_log()[log_offset:]
        for launch, started in pairwise(lines):
            if (
                "Plex Media Scanner" not in launch
                or f" --{action} " not in launch
                or not re.search(rf" --item {item}(?:\s|$)", launch)
            ):
                continue
            process = re.search(r"Jobs: Starting child process with pid (\d+)", started)
            if process and any(
                f"exit code for process {process[1]} is 0 (success)" in line
                for line in lines
            ):
                return True
        return False

    def explicit_analysis(self, item):
        mark = len(self.server_log())
        try:
            self.http(f"/library/metadata/{item}/analyze", "PUT")
        except PendingRequest:
            # Curl can time out after Plex has accepted the request. Require the job below.
            pass
        wait_for(
            "successful explicitly requested scanner Analyze",
            lambda: self.scanner_completed("analyze", item, mark),
        )

    def check_idempotent(self):
        original = f"{SCANNER}.original"
        before = self.exec("sha256sum", SCANNER, original).stdout
        require(
            before.splitlines()[1].split()[0] == self.pin.scanner_hash,
            "installed backup differs from stock scanner",
        )
        self.exec(START, "--check")
        require(
            before == self.exec("sha256sum", SCANNER, original).stdout,
            "--check changed the scanner files",
        )
        self.exec(START, "--install-only")
        require(
            before == self.exec("sha256sum", SCANNER, original).stdout,
            "reinstall changed the scanner files",
        )
        passed(
            "verification-only check and idempotent install preserved wrapper and stock scanner"
        )


@contextmanager
def isolated_lab(docker, scratch, pin, qemu):
    lab = Lab(docker, scratch, pin, qemu)
    try:
        yield lab
    finally:
        lab.close()


def runtime_rejects(result, diagnostic):
    require(
        result.returncode == 78,
        f"runtime rejection expected exit 78, observed {result.returncode}",
    )
    require(
        f"plex-subtitle-filter: {diagnostic}" in result.stderr,
        f"missing expected runtime diagnostic: {diagnostic}",
    )


def verify_failed_start(
    docker, scratch, pin, qemu, bundle, bundle_pin, stage, diagnostic
):
    with isolated_lab(docker, scratch, pin, qemu) as lab:
        result = docker.run(
            *lab.run_args(bundle, bundle_pin),
            pin.image,
            START,
            "--install-only",
            check=False,
        )
        runtime_rejects(result, diagnostic)
    passed(f"{stage} refused before starting Plex")


def complete_deep_analysis(lab, cases):
    for fixture, item in cases:
        require(
            lab.deep_analysis(item) == "|0",
            f"{fixture.stem} lacks the expected pre-Butler analysis state",
        )
    try:
        lab.http("/butler/DeepMediaAnalysis", "POST")
    except PendingRequest:
        # The database checks below establish whether the task actually ran.
        pass
    for fixture, item in cases:

        def deep_analysis_complete(item=item):
            return re.fullmatch(r"[1-9][0-9]*\|[1-9][0-9]*", lab.deep_analysis(item))

        wait_for(
            f"Plex recording Butler deep analysis for {fixture.stem}",
            deep_analysis_complete,
        )


@contextmanager
def disposable_catalogue(docker):
    volume = docker.run("volume", "create").stdout.strip()
    require(re.fullmatch(HEX, volume), "invalid anonymous catalogue volume ID")
    try:
        yield volume
    finally:
        docker.run("volume", "rm", volume)


def exercise_migration(docker, scratch, media, pin, qemu, bundle, bundle_pin):
    fixture = FIXTURES[0]
    library = scratch / "migration"
    library.mkdir()
    library.chmod(0o755)
    original = media / Path(fixture.path).name
    for source in (original, original.with_suffix(".en.srt")):
        shutil.copy(source, library)

    @contextmanager
    def server(catalogue, *, filtered):
        with isolated_lab(docker, scratch, pin, qemu) as lab:
            patch = (bundle, bundle_pin) if filtered else (None, None)
            lab.start(library, *patch, catalogue=catalogue)
            yield lab
            lab.stop()

    with disposable_catalogue(docker) as catalogue:
        with server(catalogue, filtered=False) as lab:
            section = lab.import_media()
            item = wait_for("stock import", partial(lab.find_item, section, fixture))
            part = lab.catalogue_snapshot(
                "migration stock import", item, filtered=False
            )

        with server(catalogue, filtered=True) as lab:
            lab.catalogue_snapshot(
                "before filtered Analyze", item, filtered=False, part_id=part
            )
            lab.explicit_analysis(item)
            lab.catalogue_snapshot(
                "after filtered Analyze", item, filtered=True, part_id=part
            )

        with server(catalogue, filtered=True) as lab:
            lab.catalogue_snapshot(
                "after filtered restart", item, filtered=True, part_id=part
            )
            complete_deep_analysis(lab, [(fixture, item)])
            lab.catalogue_snapshot("after Butler", item, filtered=True, part_id=part)

        with server(catalogue, filtered=False) as lab:
            lab.catalogue_snapshot(
                "before stock Analyze", item, filtered=True, part_id=part
            )
            lab.explicit_analysis(item)
            lab.catalogue_snapshot(
                "after stock Analyze", item, filtered=False, part_id=part
            )

    passed("migration and rollback preserved the same Plex item and part")


def main_run(docker, scratch, media, pin, qemu, bundle, bundle_pin):
    with isolated_lab(docker, scratch, pin, qemu) as lab:
        lab.start(media, None, None)
        section = lab.import_media()
        for fixture in FIXTURES:
            item = wait_for(
                "unfiltered import", partial(lab.find_item, section, fixture)
            )
            lab.snapshot("unfiltered positive control", fixture, item, filtered=False)

    working_bundle = scratch / "bundle"
    shutil.copytree(bundle, working_bundle, symlinks=True)
    with isolated_lab(docker, scratch, pin, qemu) as lab:
        lab.start(media, working_bundle, bundle_pin)
        lab.check_idempotent()
        section = lab.import_media()
        items = []
        for fixture in FIXTURES:
            item = wait_for("filtered import", partial(lab.find_item, section, fixture))
            lab.snapshot("filtered import", fixture, item, filtered=True)
            items.append(item)
        for fixture, item in zip(FIXTURES, items):
            lab.explicit_analysis(item)
            lab.snapshot("after explicit Analyze", fixture, item, filtered=True)

        cases = list(zip(FIXTURES, items))
        complete_deep_analysis(lab, cases)
        for fixture, item in cases:
            lab.snapshot(
                "after completed Butler deep analysis", fixture, item, filtered=True
            )

        filter_path = working_bundle / "filter.so"
        filter_path.rename(scratch / "pristine-filter.so")
        for stage, diagnostic in (
            ("missing filter", "missing or unexpected bundle file: filter.so"),
            ("corrupt filter", "bundle content does not match SHA256SUMS"),
        ):
            result = lab.exec(
                SCANNER, "--analyze", "--item", str(items[0]), check=False
            )
            runtime_rejects(result, diagnostic)
            passed(f"{stage} refused an installed scanner Analyze")
            verify_failed_start(
                docker,
                scratch,
                pin,
                qemu,
                working_bundle,
                bundle_pin,
                stage,
                diagnostic,
            )
            if stage == "missing filter":
                filter_path.write_bytes(b"not a shared object\n")
        (scratch / "pristine-filter.so").replace(filter_path)
        lab.explicit_analysis(items[0])
        lab.snapshot(
            "after restoring a valid filter", FIXTURES[0], items[0], filtered=True
        )

    incorrect_pin = "0" * 64 if bundle_pin != "0" * 64 else "1" * 64
    verify_failed_start(
        docker,
        scratch,
        pin,
        qemu,
        working_bundle,
        incorrect_pin,
        "mismatched pin",
        "bundle manifest hash mismatch",
    )
    compat = working_bundle / "compat.tsv"
    old_hash = digest(compat)
    version = "0.0.0.0000-deadbeef0"
    compat.write_text(compat.read_text().replace(pin.version, version))
    manifest = working_bundle / "SHA256SUMS"
    manifest.write_text(
        manifest.read_text().replace(
            f"{old_hash}  compat.tsv", f"{digest(compat)}  compat.tsv"
        )
    )
    verify_failed_start(
        docker,
        scratch,
        pin,
        qemu,
        working_bundle,
        digest(manifest),
        "unsupported build",
        "unsupported Plex package version",
    )

    with isolated_lab(docker, scratch, pin, qemu) as lab:
        lab.start(media, None, None)
        section = lab.import_media()
        for fixture in FIXTURES:
            item = wait_for(
                "clean stock reimport for rollback rehearsal",
                partial(lab.find_item, section, fixture),
            )
            lab.snapshot(
                "rollback rehearsal using a clean stock import",
                fixture,
                item,
                filtered=False,
            )


def exercise(args):
    qemu = args.qemu.resolve(strict=True) if args.qemu else None
    if qemu:
        require(
            qemu.is_file() and os.access(qemu, os.X_OK),
            "QEMU must be a local executable file",
        )
    else:
        require(
            platform.system() == "Linux" and platform.machine() in ("x86_64", "AMD64"),
            "native mode requires Linux x86_64; supply --qemu for emulation",
        )
    docker = Docker(args.context)
    source = (args.bundle or ROOT / "build" / "bundle").resolve(strict=True)
    with tempfile.TemporaryDirectory(
        prefix="plex-subtitle-filter-", dir="/tmp"
    ) as work:
        scratch = Path(work)
        bundle = scratch / "input-bundle"
        shutil.copytree(source, bundle, symlinks=True)
        manifest = digest(bundle / "SHA256SUMS")
        require(
            args.pin is None or args.pin == manifest,
            "supplied bundle pin differs from SHA256SUMS",
        )
        compat = bundle / "compat.tsv"
        pins = (
            read_current_compat(compat) if args.bundle is None else read_compat(compat)
        )
        for pin in pins:
            docker.verify_image(pin)
        media = generate_fixtures(scratch)
        for number, pin in enumerate(pins):
            print(f"Testing Plex {pin.version} ({pin.digest})", flush=True)
            iteration = scratch / str(number)
            iteration.mkdir()
            main_run(docker, iteration, media, pin, qemu, bundle, manifest)
            exercise_migration(docker, iteration, media, pin, qemu, bundle, manifest)
    passed(f"isolated Plex validation covered {len(pins)} pinned images")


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
        help="operator-supplied static Linux qemu-x86_64 binary for emulation",
    )
    parser.add_argument(
        "--bundle",
        type=Path,
        help="runtime bundle directory (default: build/bundle)",
    )
    parser.add_argument(
        "--pin", help="expected SHA256SUMS SHA-256 digest (default: compute locally)"
    )
    args = parser.parse_args()
    if args.pin is not None and not re.fullmatch(HEX, args.pin):
        parser.error("--pin must be 64 lowercase hexadecimal characters")
    try:
        exercise(args)
    except (LabError, InventoryError) as exc:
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
            f"FAIL local test could not proceed ({type(exc).__name__})", file=sys.stderr
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
