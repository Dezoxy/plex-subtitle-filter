import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch
from urllib.parse import urlsplit

from run import FIXTURES, Lab, LabError, read_compat


class CompatTest(unittest.TestCase):
    def read_rows(self, rows):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "compat.tsv"
            path.write_text("\n".join(rows) + "\n")
            return read_compat(path)

    def test_single_active_pin_is_loaded(self):
        (pin,) = self.read_rows([self.row("1.43.6.12345-abcdef001")])
        self.assertEqual(pin.version, "1.43.6.12345-abcdef001")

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


class FixtureTest(unittest.TestCase):
    def test_multilingual_tracks_cover_text_bitmap_and_dispositions(self):
        (fixture,) = (f for f in FIXTURES if "Multilingual" in f.stem)
        codecs = [track.codec for track in fixture.subtitles]
        self.assertEqual(codecs.count("subrip"), 10)
        self.assertEqual(codecs.count("ass"), 9)
        self.assertEqual(codecs[-1], "hdmv_pgs_subtitle")
        dispositions = {track.disposition for track in fixture.subtitles}
        self.assertEqual(dispositions, {"forced", "hearing_impaired", "0"})

    def test_inventory_expectations_for_stock_and_filtered_scans(self):
        english = (("en", "eng"),)
        bilingual = (*english, ("hu", "hun"))
        cases = {
            "Matroska": ((1, 3), (2,), english),
            "MPEG4": ((1,), (2,), english),
            "Multilingual": ((1, 22), tuple(range(2, 22)), bilingual),
            "Embedded Only": ((1, 3), (2,), ()),
            "External Only": ((1, 2), (), english),
        }
        lab = Lab(None, Path("/tmp"), None, None)
        self.assertEqual(len(FIXTURES), len(cases))
        for name, (audio, embedded, sidecars) in cases.items():
            (fixture,) = (f for f in FIXTURES if name in f.stem)
            for filtered in (False, True):
                with (
                    self.subTest(name=name, filtered=filtered),
                    patch.object(lab, "http", return_value="metadata"),
                    patch("run.passed"),
                    patch("run.check_inventory") as check,
                ):
                    lab.snapshot("test", fixture, 1, filtered=filtered)
                    check.assert_called_once_with(
                        "metadata",
                        audio=audio,
                        embedded=() if filtered else embedded,
                        sidecars=sidecars,
                        part_file=fixture.path,
                    )


EMPTY_SECTIONS = "<MediaContainer/>"
ONE_SECTION = (
    '<MediaContainer><Directory key="1" type="movie" title="Synthetic canary">'
    '<Location path="/media"/></Directory></MediaContainer>'
)


class LibraryCreationTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab(None, Path("/tmp"), None, None)
        self.requests = []
        self.responses = []
        self.readable = True
        self.lab.exec = self.exec
        sleep = patch("run.time.sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def exec(self, *args, **kwargs):
        if args[0] != "curl":
            self.assertEqual(args[-1], "/media")
            return CompletedProcess(args, 0 if self.readable else 1)
        method = args[args.index("--request") + 1]
        url = urlsplit(args[-1])
        self.assertEqual(
            (url.hostname, url.port, url.path),
            ("127.0.0.1", 32400, "/library/sections"),
        )
        self.requests.append(method)
        expected, code, body = self.responses.pop(0)
        self.assertEqual(method, expected)
        return CompletedProcess(args, 28 if code == "000" else 0, f"{body}\n{code}")

    def test_waits_for_catalogue_and_retries_400_after_confirmed_absence(self):
        self.responses = [
            ("GET", "503", ""),
            ("GET", "200", EMPTY_SECTIONS),
            ("POST", "400", ""),
            ("GET", "503", ""),
            ("GET", "200", EMPTY_SECTIONS),
            ("POST", "201", ""),
            ("GET", "200", ONE_SECTION),
        ]
        self.assertEqual(self.lab.import_media(), 1)
        self.assertEqual(self.responses, [])

    def test_400_with_existing_section_does_not_repeat_post(self):
        self.responses = [
            ("GET", "200", EMPTY_SECTIONS),
            ("POST", "400", ""),
            ("GET", "200", ONE_SECTION),
        ]
        self.assertEqual(self.lab.import_media(), 1)
        self.assertEqual(self.requests.count("POST"), 1)

    def test_ambiguous_request_is_polled_without_resending(self):
        self.responses = [
            ("GET", "200", EMPTY_SECTIONS),
            ("POST", "000", ""),
            ("GET", "200", EMPTY_SECTIONS),
            ("GET", "200", ONE_SECTION),
        ]
        self.assertEqual(self.lab.import_media(), 1)
        self.assertEqual(self.requests.count("POST"), 1)

    def test_permanent_http_error_is_not_retried(self):
        self.responses = [
            ("GET", "200", EMPTY_SECTIONS),
            ("POST", "403", ""),
        ]
        with self.assertRaisesRegex(
            LabError, "POST /library/sections returned HTTP 403"
        ):
            self.lab.import_media()
        self.assertEqual(self.responses, [])

    def test_retry_expiry_reports_last_rejection(self):
        self.responses = [
            ("GET", "200", EMPTY_SECTIONS),
            ("POST", "400", ""),
        ]
        with (
            patch("run.time.monotonic", side_effect=[0, 0, 151]),
            self.assertRaisesRegex(LabError, "timed out.*HTTP 400"),
        ):
            self.lab.import_media()

    def test_unreadable_mount_fails_before_using_the_api(self):
        self.readable = False
        with self.assertRaisesRegex(LabError, "cannot read or traverse.*/media"):
            self.lab.import_media()
        self.assertEqual(self.requests, [])

    def test_wrong_library_location_is_rejected(self):
        self.responses = [
            ("GET", "200", EMPTY_SECTIONS),
            ("POST", "201", ""),
            ("GET", "200", ONE_SECTION.replace("/media", "/outside")),
        ]
        with self.assertRaisesRegex(LabError, "unexpected library type or location"):
            self.lab.import_media()
        self.assertEqual(self.responses, [])
