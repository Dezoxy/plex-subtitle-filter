import hashlib
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "package_release.py"
RELEASE = "plex-subtitle-filter-linux-amd64.tar.gz"
VERSION = "1.43.6.12345-abcdef001"
IMAGE = f"sha256:{'a' * 64}"
REPOSITORY = "lscr.io/linuxserver/plex"
PIN = f"{REPOSITORY}:1.43.6@{IMAGE}\n"
COMMIT = "e" * 40


def digest(data):
    return hashlib.sha256(data).hexdigest()


class ReleasePackageTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.work = Path(scratch.name)
        self.bundle = self.work / "bundle"
        self.bundle.mkdir()
        self.compat = self.work / "plex-image.txt"
        self.log = self.work / "regression.log"
        self.output = self.work / "release"
        self.members = {
            "start": b"synthetic start",
            "scanner": b"synthetic scanner",
            "filter.so": b"synthetic filter",
            "compat.tsv": (
                f"{VERSION}\t{IMAGE}\t{'b' * 64}\t{'c' * 64}\t{'d' * 64}\n"
            ).encode(),
        }
        self.members["SHA256SUMS"] = "".join(
            f"{digest(data)}  {name}\n" for name, data in self.members.items()
        ).encode()
        for name, data in self.members.items():
            path = self.bundle / name
            path.write_bytes(data)
            path.chmod(0o644 if name in ("compat.tsv", "SHA256SUMS") else 0o755)
        self.compat.write_text(PIN, encoding="ascii")
        self.log.write_text(
            f"Bundle manifest SHA256: {digest(self.members['SHA256SUMS'])}  SHA256SUMS\n"
            f"Testing Plex {VERSION} ({IMAGE})\n"
            "PASS isolated Plex validation covered 1 pinned images\n"
            f"Testing mapped libraries on Plex {VERSION} (native Linux x86-64)\n"
            "PASS isolated mapped library validation covered 1 pinned images\n",
            encoding="ascii",
        )

    def run_package(self, output=None, extra_args=()):
        return subprocess.run(
            [
                sys.executable,
                str(SCRIPT),
                "--bundle",
                str(self.bundle),
                "--compat",
                str(self.compat),
                "--commit",
                COMMIT,
                "--regression-log",
                str(self.log),
                "--output",
                str(output or self.output),
                *extra_args,
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )

    def assert_rejected(self, reason, extra_args=()):
        result = self.run_package(extra_args=extra_args)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(reason, result.stderr)
        self.assertFalse(self.output.exists())

    def test_exact_members_modes_checksums_and_report(self):
        result = self.run_package()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            {path.name for path in self.output.iterdir()},
            {RELEASE, "SHA256SUMS", "compatibility.json"},
        )
        archive = self.output / RELEASE
        with tarfile.open(archive, "r:gz") as tar:
            self.assertEqual(tar.getnames(), list(self.members))
            for entry in tar.getmembers():
                with self.subTest(entry=entry.name):
                    self.assertTrue(entry.isfile())
                    self.assertEqual(entry.mtime, 0)
                    self.assertEqual(entry.uid, 0)
                    self.assertEqual(entry.gid, 0)
                    self.assertEqual(
                        entry.mode,
                        0o644 if entry.name in ("compat.tsv", "SHA256SUMS") else 0o755,
                    )
                    self.assertEqual(
                        tar.extractfile(entry).read(), self.members[entry.name]
                    )

        report_path = self.output / "compatibility.json"
        report = json.loads(report_path.read_bytes())
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(report["patch_version"], "rehearsal")
        self.assertEqual(report["commit"], COMMIT)
        self.assertEqual(report["platform"], "linux/amd64")
        self.assertEqual(
            report["bundle_manifest_sha256"], digest(self.members["SHA256SUMS"])
        )
        self.assertEqual(report["archive_sha256"], digest(archive.read_bytes()))
        self.assertEqual(len(report["images"]), 1)
        self.assertEqual(report["images"][0]["repository"], REPOSITORY)
        self.assertEqual(report["images"][0]["version"], VERSION)
        self.assertEqual(report["images"][0]["digest"], IMAGE)
        self.assertEqual(report["images"][0]["server_sha256"], "b" * 64)
        self.assertEqual(report["images"][0]["scanner_sha256"], "c" * 64)
        self.assertEqual(report["images"][0]["libavformat_sha256"], "d" * 64)
        self.assertEqual(report["images"][0]["stock_and_filtered"], "passed")
        self.assertEqual(report["images"][0]["mapped_libraries"], "passed")
        self.assertEqual(
            (self.output / "SHA256SUMS").read_text(),
            f"{digest(archive.read_bytes())}  {RELEASE}\n"
            f"{digest(report_path.read_bytes())}  compatibility.json\n",
        )

    def test_archives_are_reproducible_across_file_timestamps(self):
        result = self.run_package()
        self.assertEqual(result.returncode, 0, result.stderr)
        for file in self.bundle.iterdir():
            os.utime(file, (123456, 123456))
        second = self.work / "second"
        result = self.run_package(second)
        self.assertEqual(result.returncode, 0, result.stderr)
        for first in self.output.iterdir():
            self.assertEqual(first.read_bytes(), (second / first.name).read_bytes())

    def test_rejects_bundle_file_changed_since_build(self):
        (self.bundle / "filter.so").write_bytes(b"edited")
        self.assert_rejected("bundle contents do not match")

    def test_rejects_built_manifest_mismatch(self):
        manifest = self.bundle / "SHA256SUMS"
        manifest.write_bytes(manifest.read_bytes() + b"\n")
        self.assert_rejected("manifest differs from the native test build")

    def test_rejects_bundle_with_extra_member(self):
        (self.bundle / "private.txt").touch()
        self.assert_rejected("unexpected bundle members")

    def test_rejects_world_writable_bundle_file(self):
        (self.bundle / "start").chmod(0o777)
        self.assert_rejected("unexpected mode for start")

    def test_rejects_symlink_even_when_target_matches(self):
        manifest = self.bundle / "SHA256SUMS"
        copy = self.work / "actual"
        manifest.rename(copy)
        manifest.symlink_to(copy)
        self.assert_rejected("regular file")

    def test_reports_explicit_patch_version(self):
        result = self.run_package(extra_args=("--patch-version", "v2026.12.0"))
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads((self.output / "compatibility.json").read_bytes())
        self.assertEqual(report["patch_version"], "v2026.12.0")

    def test_rejects_invalid_explicit_patch_version(self):
        for value in ("rehearsal", "2026.12.0", "v2026.13.0", "v2026.02.01"):
            with self.subTest(value=value):
                self.assert_rejected("patch version", ("--patch-version", value))

    def test_rejects_malformed_source_pin(self):
        for pin in (
            self.members["compat.tsv"].decode("ascii"),
            PIN + PIN,
            PIN.replace(REPOSITORY, "example.invalid/plex"),
            PIN.replace(":1.43.6@", ":latest@"),
            PIN.replace(IMAGE, "sha256:a"),
        ):
            with self.subTest(pin=pin):
                self.compat.write_text(pin, encoding="ascii")
                self.assert_rejected("must contain one digest-pinned Plex stable tag")

    def test_rejects_version_or_digest_mismatch_with_source_pin(self):
        for pin in (
            PIN.replace(":1.43.6@", ":1.43.60@"),
            PIN.replace(IMAGE, f"sha256:{'e' * 64}"),
        ):
            with self.subTest(pin=pin):
                self.compat.write_text(pin, encoding="ascii")
                self.assert_rejected("candidate")

    def test_rejects_missing_or_emulated_mapped_evidence(self):
        valid = self.log.read_text()
        for invalid in (
            valid.replace("native Linux x86-64", "QEMU user-mode emulation"),
            valid.replace(
                "PASS isolated mapped library validation covered 1 pinned images\n", ""
            ),
        ):
            with self.subTest(log=invalid):
                self.log.write_text(invalid)
                self.assert_rejected("native regression evidence")


if __name__ == "__main__":
    unittest.main()
