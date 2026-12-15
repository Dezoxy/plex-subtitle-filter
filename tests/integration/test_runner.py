import tempfile
import unittest
from pathlib import Path

from run import LabError, read_compat


class CompatTest(unittest.TestCase):
    def read_rows(self, rows):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "compat.tsv"
            path.write_text("\n".join(rows) + "\n")
            return read_compat(path)

    def test_pins_are_loaded_without_header(self):
        rows = [self.row(), self.row("1.9.9.1234-fffffffff", "f")]
        pins = self.read_rows(rows)
        self.assertEqual(pins[0].version, "1.2.3.4567-abcdef123")
        self.assertEqual(pins[0].digest, "sha256:" + "a" * 64)
        self.assertEqual(pins[1].server_hash, "e" * 64)

    def test_rejects_bad_and_ambiguous_rows(self):
        for rows in (
            [self.row().replace("sha256:", "")],
            [self.row()] * 2,
            ["header"],
            [],
        ):
            with self.subTest(rows=rows), self.assertRaises(LabError):
                self.read_rows(rows)

    def row(self, version="1.2.3.4567-abcdef123", digest="a"):
        return "\t".join(
            (version, "sha256:" + digest * 64, "e" * 64, "c" * 64, "d" * 64)
        )
