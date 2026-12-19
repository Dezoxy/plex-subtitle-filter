import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from run import (
    FIXTURES,
    Lab,
    LabError,
    disposable_catalogue,
    exercise_migration,
    read_compat,
)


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


class MigrationTest(unittest.TestCase):
    def setUp(self):
        self.lab = Lab(None, Path("/tmp"), None, None)

    def test_only_migration_replaces_config_tmpfs(self):
        self.assertIn("/config:rw,mode=1777", self.lab.run_args())
        catalogue = "a" * 64
        args = self.lab.run_args(catalogue=catalogue)
        self.assertNotIn("/config:rw,mode=1777", args)
        self.assertIn(
            f"type=volume,source={catalogue},target=/config,volume-nocopy", args
        )
        self.assertIn("/transcode:rw,mode=1777", args)
        self.assertEqual(args[args.index("--network") + 1], "none")

    def test_refuses_a_replaced_or_unidentified_item_or_part(self):
        xml = (
            '<MediaContainer><Video ratingKey="7"><Media><Part id="11"/>'
            "</Media></Video></MediaContainer>"
        )
        self.lab.snapshot = Mock(return_value=xml)
        self.assertEqual(self.lab.catalogue_snapshot("import", 7, filtered=False), "11")
        for changed in (
            xml.replace('ratingKey="7"', 'ratingKey="8"'),
            xml.replace('id="11"', 'id="12"'),
            xml.replace('id="11"', ""),
        ):
            self.lab.snapshot.return_value = changed
            with self.subTest(xml=changed), self.assertRaises(LabError):
                self.lab.catalogue_snapshot("Analyze", 7, filtered=True, part_id="11")

    def test_forced_stop_fails_before_catalogue_reuse(self):
        self.lab.docker = Mock()
        self.lab.cid = "b" * 64
        self.lab.docker.run.return_value.stdout = "exited 137 false"
        with self.assertRaisesRegex(LabError, "shutdown"):
            self.lab.stop()

    def test_catalogue_removed_after_lab_failure(self):
        docker = Mock()
        volume = "c" * 64
        docker.run.return_value.stdout = volume + "\n"
        with self.assertRaisesRegex(LabError, "failed"):
            with disposable_catalogue(docker) as name:
                self.assertEqual(name, volume)
                raise LabError("failed")
        docker.run.assert_called_with("volume", "rm", volume)

    def test_unknown_volume_is_never_mounted_or_removed(self):
        docker = Mock()
        docker.run.return_value.stdout = "other"
        with self.assertRaises(LabError), disposable_catalogue(docker):
            self.fail("unexpected volume accepted")
        self.assertEqual(docker.run.call_count, 1)

    def test_only_stock_import_creates_library_and_all_phases_share_one_volume(self):
        docker = Mock()
        volume = "d" * 64
        docker.run.return_value.stdout = volume
        labs = [Mock(spec=Lab) for _ in range(4)]
        stock, filtered, restarted, rollback = labs
        stock.find_item.return_value = 7
        stock.catalogue_snapshot.return_value = "11"
        restarted.deep_analysis.side_effect = ["|0", "1|23"]
        with (
            tempfile.TemporaryDirectory() as work,
            patch("run.Lab", side_effect=labs),
            patch("run.passed"),
        ):
            scratch = Path(work)
            video = scratch / Path(FIXTURES[0].path).name
            video.touch()
            video.with_suffix(".en.srt").touch()
            bundle = scratch / "bundle"
            exercise_migration(docker, scratch, scratch, None, None, bundle, "pin")
        stock.import_media.assert_called_once()
        for lab in labs:
            installed = lab in (filtered, restarted)
            expected = (bundle, "pin") if installed else (None, None)
            lab.start.assert_called_once_with(
                scratch / "migration", *expected, catalogue=volume
            )
            lab.stop.assert_called_once()
            lab.close.assert_called_once()
        for lab in labs[1:]:
            lab.import_media.assert_not_called()
            for snapshot in lab.catalogue_snapshot.call_args_list:
                self.assertEqual(snapshot.args[1], 7)
                self.assertEqual(snapshot.kwargs["part_id"], "11")
        filtered.explicit_analysis.assert_called_once_with(7)
        rollback.explicit_analysis.assert_called_once_with(7)
        restarted.http.assert_called_once_with("/butler/DeepMediaAnalysis", "POST")
        states = [
            call.kwargs["filtered"]
            for lab in labs
            for call in lab.catalogue_snapshot.call_args_list
        ]
        self.assertEqual(states, [False, False, True, True, True, True, False])
        docker.run.assert_called_with("volume", "rm", volume)
