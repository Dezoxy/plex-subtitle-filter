import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from plex_image import parse_candidate_row, read_candidate

DIGEST = "sha256:" + "a" * 64
IMAGE = f"lscr.io/linuxserver/plex:1.43.6@{DIGEST}"
ROW = "\t".join(("1.43.6.11212-fa660d0cd", DIGEST, "b" * 64, "c" * 64, "d" * 64))


class ImageCandidateTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.candidate_file = Path(scratch.name) / "plex-image.txt"
        self.table = Path(scratch.name) / "compat.tsv"
        self.candidate_file.write_text(IMAGE + "\n")

    def test_reads_stable_tag_and_digest(self):
        candidate = read_candidate(self.candidate_file)
        self.assertEqual(candidate.image, IMAGE)
        self.assertEqual(candidate.tag, "1.43.6")
        self.assertEqual(candidate.digest, DIGEST)

    def test_rejects_noncanonical_candidates(self):
        for value in (
            "",
            IMAGE,
            IMAGE + "\r\n",
            IMAGE + "\n\n",
            (IMAGE + "\n") * 2,
            IMAGE.replace("1.43.6", "latest") + "\n",
            IMAGE.replace("1.43.6", "1.43.6-beta") + "\n",
            IMAGE.replace("1.43.6", "1.43.6.11212-fa660d0cd-ls123") + "\n",
            IMAGE.replace("lscr.io", "docker.io") + "\n",
            IMAGE.replace("sha256:", "sha512:") + "\n",
            IMAGE[:-1] + "A\n",
            IMAGE.split("@", 1)[0] + "\n",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.candidate_file.write_bytes(value.encode())
                read_candidate(self.candidate_file)

    def test_requires_matching_package_version_digest_and_hashes(self):
        candidate = read_candidate(self.candidate_file)
        row = parse_candidate_row((ROW + "\n").encode(), candidate)
        self.assertEqual(row.version, "1.43.6.11212-fa660d0cd")
        self.assertEqual(row.digest, DIGEST)
        self.assertEqual(row.server_hash, "b" * 64)
        self.assertEqual(row.scanner_hash, "c" * 64)
        self.assertEqual(row.avformat_hash, "d" * 64)

        for value in (
            "",
            ROW,
            ROW + "\r\n",
            ROW + "\n\n",
            (ROW + "\n") * 2,
            ROW.replace("1.43.6.", "1.43.60.") + "\n",
            ROW.replace("1.43.6.", "1.43.7.") + "\n",
            ROW.replace(".11212-fa660d0cd", "") + "\n",
            ROW.replace(DIGEST, "sha256:" + "e" * 64) + "\n",
            ROW.replace("b" * 64, "b" * 63) + "\n",
            ROW.replace("c" * 64, "C" * 64) + "\n",
            ROW.replace("d" * 64, "") + "\n",
            ROW + "\textra\n",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_candidate_row(value.encode(), candidate)

    def test_cli_prints_the_digest_reference_only_after_validation(self):
        def verify(*args):
            return subprocess.run(
                [sys.executable, SCRIPTS / "plex_image.py", self.candidate_file, *args],
                capture_output=True,
                text=True,
                check=False,
            )

        self.table.write_text(ROW + "\n")
        for args in ((), (self.table,)):
            with self.subTest(args=args):
                result = verify(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, f"lscr.io/linuxserver/plex@{DIGEST}\n")

        self.table.write_text(ROW.replace("1.43.6", "1.43.7") + "\n")
        result = verify(self.table)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertIn("candidate tag", result.stderr)
