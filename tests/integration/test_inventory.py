import subprocess
import sys
import unittest
from pathlib import Path

from run import InventoryError, check_inventory

CHECKER = Path(__file__).resolve().parents[2] / "scripts" / "check_inventory.py"
PART = "/media/Synthetic (2025).mkv"
SIDECAR = "/media/Synthetic (2025).en.srt"
VIDEO = '<Stream streamType="1" index="0" codec="h264"/>'
AUDIO_FIRST = '<Stream streamType="2" index="1" codec="aac"/>'
AUDIO_LAST = '<Stream streamType="2" index="3" codec="aac"/>'
EMBEDDED = '<Stream streamType="3" index="2" codec="srt" languageCode="eng"/>'
EXTERNAL = f'<Stream streamType="3" file="{SIDECAR}" codec="srt" languageCode="eng"/>'
HUNGARIAN = EXTERNAL.replace(".en.srt", ".hu.srt").replace('"eng"', '"hun"')
AV = VIDEO + AUDIO_FIRST + AUDIO_LAST
FILTERED = AV + EXTERNAL


def metadata(streams):
    return f'<MediaContainer><Video><Media><Part file="{PART}">{streams}</Part></Media></Video></MediaContainer>'


def check(xml, *options):
    return subprocess.run(
        [sys.executable, CHECKER, *options],
        input=xml,
        text=True,
        capture_output=True,
        check=False,
    )


class InventoryTest(unittest.TestCase):
    def test_exact_filtered_inventory_preserves_index_after_embedding_gap(self):
        result = check(metadata(FILTERED))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("PASS", result.stdout)

    def test_rejects_embedded_even_with_both_audio_streams_and_sidecar(self):
        self.assertEqual(check(metadata(FILTERED + EMBEDDED)).returncode, 1)

    def test_accepts_unfiltered_control_only_with_expected_embedded_index(self):
        valid = check(metadata(FILTERED + EMBEDDED), "--embedded-index", "2")
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertEqual(
            check(metadata(FILTERED), "--embedded-index", "2").returncode, 1
        )

    def test_rejects_missing_renumbered_and_duplicate_audio(self):
        for replacement in ("", AUDIO_LAST.replace('"3"', '"2"'), AUDIO_FIRST):
            with self.subTest(replacement=replacement):
                self.assertEqual(
                    check(
                        metadata(FILTERED.replace(AUDIO_LAST, replacement))
                    ).returncode,
                    1,
                )

    def test_rejects_wrong_video_even_if_audio_and_sidecar_are_correct(self):
        result = check(metadata(FILTERED.replace('index="0"', 'index="4"')))
        self.assertEqual(result.returncode, 1)

    def test_rejects_missing_extra_and_wrong_sidecar(self):
        for replacement in (
            "",
            EXTERNAL * 2,
            EXTERNAL.replace(".en.srt", ".fr.srt"),
            EXTERNAL.replace('"eng"', '"deu"'),
            EXTERNAL.replace('"srt"', '"ass"'),
        ):
            with self.subTest(replacement=replacement):
                self.assertEqual(
                    check(metadata(FILTERED.replace(EXTERNAL, replacement))).returncode,
                    1,
                )

    def test_media_extensions_ignore_case_but_part_identity_is_exact(self):
        for suffix in (".MKV", ".Mp4", ".webm", ".WebM"):
            with self.subTest(suffix=suffix):
                part = PART.replace(".mkv", suffix)
                xml = metadata(FILTERED).replace(PART, part)
                check_inventory(xml, part_file=part)
                wrong_case = PART.replace(".mkv", suffix.swapcase())
                with self.assertRaises(InventoryError):
                    check_inventory(xml, part_file=wrong_case)
        with self.assertRaises(InventoryError):
            check_inventory(metadata(FILTERED).replace(".mkv", ".avi"))

    def test_no_sidecars_requires_absence(self):
        check_inventory(metadata(AV), sidecars=())
        with self.assertRaises(InventoryError):
            check_inventory(metadata(FILTERED), sidecars=())

    def test_sidecars_match_exact_filename_language_pairs_in_any_order(self):
        expected = (("en", "eng"), ("hu", "hun"))
        check_inventory(metadata(AV + HUNGARIAN + EXTERNAL), sidecars=expected)
        for external in (
            EXTERNAL,
            EXTERNAL * 2,
            EXTERNAL * 2 + HUNGARIAN,
            EXTERNAL + HUNGARIAN.replace(".hu.srt", ".hu.vtt"),
            EXTERNAL + HUNGARIAN.replace('"srt"', '"ass"'),
            EXTERNAL.replace('"eng"', '"hun"') + HUNGARIAN.replace('"hun"', '"eng"'),
        ):
            with self.subTest(external=external), self.assertRaises(InventoryError):
                check_inventory(metadata(AV + external), sidecars=expected)

    def test_rejects_malformed_or_ambiguous_documents(self):
        for xml in (
            "<MediaContainer>",
            "<MediaContainer/>",
            metadata(FILTERED + '<Stream streamType="4"/>'),
            metadata(FILTERED).replace('index="3"', ""),
            metadata(FILTERED).replace("</Video>", "</Video><Video/>"),
        ):
            with self.subTest(xml=xml):
                result = check(xml)
                self.assertEqual(result.returncode, 1)
                self.assertIn("FAIL", result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_accepts_mp4_canary_audio_index_and_verifies_identity_when_given(self):
        xml = metadata(VIDEO + AUDIO_FIRST + EXTERNAL).replace(".mkv", ".mp4")
        result = check(
            xml, "--audio-index", "1", "--part", PART.replace(".mkv", ".mp4")
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(check(xml, "--audio-index", "1", "--part", PART).returncode, 1)
