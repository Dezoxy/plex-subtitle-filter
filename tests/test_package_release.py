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
        self.compat = self.work / "compat.tsv"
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
        self.compat.write_bytes(self.members["compat.tsv"])
        self.log.write_text(
            f"Bundle manifest SHA256: {digest(self.members['SHA256SUMS'])}  SHA256SUMS\n"
            f"Testing Plex {VERSION} ({IMAGE})\n"
            "PASS isolated Plex validation covered 1 pinned images\n"
            f"Testing mapped libraries on Plex {VERSION} (native Linux x86-64)\n"
            "PASS isolated mapped library validation covered 1 pinned images\n",
            encoding="ascii",
        )

    def run_package(self, output=None):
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
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        )

    def assert_rejected(self, reason):
        result = self.run_package()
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
        self.assertEqual(report["commit"], COMMIT)
        self.assertEqual(report["platform"], "linux/amd64")
        self.assertEqual(
            report["bundle_manifest_sha256"], digest(self.members["SHA256SUMS"])
        )
        self.assertEqual(report["archive_sha256"], digest(archive.read_bytes()))
        self.assertEqual(report["images"][0]["digest"], IMAGE)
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

    def test_rejects_incompatible_expected_pin_list(self):
        self.compat.write_bytes(b"wrong compatibility data")
        self.assert_rejected("compatibility table differs")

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
