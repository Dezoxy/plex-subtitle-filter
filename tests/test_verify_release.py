import io
import json
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import package_release as pack
import verify_release as verify

TAG = "v2026.12.0"
COMMIT = "e" * 40
VERSION = "1.43.6.12345-abcdef001"
IMAGE = f"sha256:{'a' * 64}"
REPOSITORY = "lscr.io/linuxserver/plex"
PIN = f"{REPOSITORY}:1.43.6@{IMAGE}\n".encode()


class VerifyReleaseTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        work = Path(scratch.name)
        self.source = work / "checkout"
        self.assets = work / "assets"
        self.bundle = work / "bundle"
        self.bundle.mkdir()
        self.members = {
            "start": b"synthetic start",
            "scanner": b"synthetic scanner",
            "filter.so": b"synthetic filter",
            "compat.tsv": (
                f"{VERSION}\t{IMAGE}\t{'b' * 64}\t{'c' * 64}\t{'d' * 64}\n"
            ).encode(),
        }
        self.members[pack.MANIFEST] = pack.checksums(self.members.items())
        for name, mode in pack.MODES.items():
            path = self.bundle / name
            path.write_bytes(self.members[name])
            path.chmod(mode)
        pin = work / "plex-image.txt"
        pin.write_bytes(PIN)
        log = work / "regression.log"
        manifest_digest = pack.digest(self.members[pack.MANIFEST])
        log.write_text(
            f"Bundle manifest SHA256: {manifest_digest}  SHA256SUMS\n"
            f"Testing Plex {VERSION} ({IMAGE})\n"
            "PASS isolated Plex validation covered 1 pinned images\n"
            f"Testing mapped libraries on Plex {VERSION} (native Linux x86-64)\n"
            "PASS isolated mapped library validation covered 1 pinned images\n",
            encoding="ascii",
        )
        with patch("builtins.print"):
            pack.package(
                SimpleNamespace(
                    bundle=self.bundle,
                    compat=pin,
                    regression_log=log,
                    commit=COMMIT,
                    patch_version=TAG,
                    output=self.assets,
                )
            )
        self.report = json.loads((self.assets / pack.REPORT).read_bytes())
        self.attestations = {}
        self.git = {
            "runtime/plex-image.txt": PIN,
            "runtime/start": self.members["start"],
            "runtime/scanner": self.members["scanner"],
        }
        runner = patch.object(verify.subprocess, "run", side_effect=self.run_command)
        runner.start()
        self.addCleanup(runner.stop)

    def run_command(self, command, **kwargs):
        self.assertTrue(kwargs["check"])
        if command[0] == "git":
            path = command[-1].split(":", 1)[1]
            self.assertEqual(
                command,
                [
                    "git",
                    "--no-replace-objects",
                    "-C",
                    str(self.source),
                    "cat-file",
                    "blob",
                    f"{COMMIT}:{path}",
                ],
            )
            return subprocess.CompletedProcess(command, 0, stdout=self.git[path])
        self.assertEqual(command[:3], ["gh", "attestation", "verify"])
        asset = Path(command[3])
        self.assertNotEqual(asset.parent, self.assets)
        self.assertEqual(
            command[4:],
            [
                "--hostname",
                "github.com",
                "--repo",
                "Dezoxy/plex-subtitle-filter",
                "--signer-workflow",
                "Dezoxy/plex-subtitle-filter/.github/workflows/release.yml",
                "--source-ref",
                f"refs/tags/{TAG}",
                "--deny-self-hosted-runners",
                "--source-digest",
                COMMIT,
            ],
        )
        self.attestations[asset.name] = asset.read_bytes()
        return subprocess.CompletedProcess(command, 0)

    def rewrite_report(self):
        (self.assets / pack.REPORT).write_text(
            json.dumps(self.report), encoding="ascii"
        )
        self.rewrite_sums()

    def rewrite_sums(self):
        (self.assets / pack.MANIFEST).write_bytes(
            pack.checksums(
                (name, (self.assets / name).read_bytes())
                for name in (pack.ARCHIVE, pack.REPORT)
            )
        )

    def rewrite_archive(self, change=None):
        archive = self.assets / pack.ARCHIVE
        with tarfile.open(archive, "w:gz", format=tarfile.USTAR_FORMAT) as tar:
            for name, data in self.members.items():
                entry = tarfile.TarInfo(name)
                entry.size = len(data)
                entry.mode = pack.MODES[name]
                if change is not None and name == "start":
                    setattr(entry, *change)
                tar.addfile(entry, io.BytesIO(data))
        self.report["archive_sha256"] = pack.digest(archive.read_bytes())
        self.rewrite_report()

    def verify(self, tag=TAG, commit=COMMIT):
        return verify.verify(self.assets, tag, commit, self.source)

    def test_verifies_three_assets_and_returns_the_report(self):
        self.assertEqual(self.verify(), self.report)
        self.assertEqual(
            self.attestations,
            {
                name: (self.assets / name).read_bytes()
                for name in (pack.ARCHIVE, pack.REPORT, pack.MANIFEST)
            },
        )

    def test_attestation_failure_stops_verification(self):
        with (
            patch.object(
                verify.subprocess,
                "run",
                side_effect=subprocess.CalledProcessError(1, ["gh"]),
            ),
            self.assertRaisesRegex(ValueError, "attestation"),
        ):
            self.verify()

    def test_rejects_bad_tag_and_short_commit_before_commands(self):
        with self.assertRaisesRegex(ValueError, "vYYYY.M.N"):
            self.verify(tag="v2026.13.0")
        with self.assertRaisesRegex(ValueError, "full source commit"):
            self.verify(commit=COMMIT[:12])
        self.assertFalse(self.attestations)

    def test_rejects_a_downloaded_symlink(self):
        report = self.assets / pack.REPORT
        other = self.bundle / pack.REPORT
        report.rename(other)
        report.symlink_to(other)
        with self.assertRaisesRegex(ValueError, "regular file"):
            self.verify()

    def test_rejects_outer_checksum_mismatch(self):
        (self.assets / pack.MANIFEST).write_bytes(b"bad checksums")
        with self.assertRaisesRegex(ValueError, "release checksums"):
            self.verify()

    def test_rejects_duplicate_report_keys(self):
        (self.assets / pack.REPORT).write_bytes(
            b'{"patch_version":"rehearsal",' + json.dumps(self.report).encode()[1:]
        )
        self.rewrite_sums()
        with self.assertRaisesRegex(ValueError, "duplicate report key"):
            self.verify()

    def test_rejects_invalid_report_fields(self):
        baseline = self.report.copy()
        for key, invalid in (
            ("schema_version", True),
            ("schema_version", 2),
            ("patch_version", "rehearsal"),
            ("commit", "f" * 40),
            ("platform", "linux/arm64"),
            ("qualification", "emulated"),
            ("archive_sha256", "f" * 64),
            ("bundle_manifest_sha256", "f" * 64),
            ("images", [{**baseline["images"][0], "scanner_sha256": "f" * 64}]),
            (
                "images",
                [{**baseline["images"][0], "repository": "example.invalid/plex"}],
            ),
            ("images", [{**baseline["images"][0], "mapped_libraries": "skipped"}]),
        ):
            with self.subTest(key=key, invalid=invalid):
                self.report = {**baseline, key: invalid}
                self.rewrite_report()
                with self.assertRaisesRegex(ValueError, "compatibility report"):
                    self.verify()

    def test_rejects_invalid_archive_members(self):
        for attr, value in (
            ("name", "../start"),
            ("name", "/start"),
            ("name", "extra"),
            ("name", "scanner"),
            ("type", tarfile.SYMTYPE),
            ("type", tarfile.LNKTYPE),
            ("mode", 0o777),
        ):
            with self.subTest(attr=attr, value=value):
                self.rewrite_archive((attr, value))
                with self.assertRaisesRegex(ValueError, "archive member"):
                    self.verify()

    def test_rejects_an_archive_member_changed_after_manifest(self):
        self.members["filter.so"] = b"changed filter"
        self.rewrite_archive()
        with self.assertRaisesRegex(ValueError, "bundle checksums"):
            self.verify()

    def test_rejects_version_or_digest_mismatch_with_tagged_candidate(self):
        for pin in (
            PIN.replace(b":1.43.6@", b":1.43.60@"),
            PIN.replace(IMAGE.encode(), f"sha256:{'e' * 64}".encode()),
        ):
            with self.subTest(pin=pin):
                self.git["runtime/plex-image.txt"] = pin
                with self.assertRaisesRegex(ValueError, "candidate"):
                    self.verify()

    def test_compares_both_startup_files_with_committed_source(self):
        for name in ("start", "scanner"):
            with self.subTest(name=name):
                file = f"runtime/{name}"
                self.git[file] = b"changed source"
                with self.assertRaisesRegex(ValueError, f"{name} differs"):
                    self.verify()
                self.git[file] = self.members[name]
