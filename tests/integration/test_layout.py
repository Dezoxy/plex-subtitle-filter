import unittest
from xml.etree import ElementTree as ET

from run import InventoryError

from layout import CASES, LayoutLab, check_case_inventory


class LayoutTest(unittest.TestCase):
    def fixture(self, name):
        return next(case for case in CASES if case.name == name)

    def metadata(self, case, *, embedded=True, codec="mov_text", sidecar=True):
        root = ET.Element("MediaContainer")
        video = ET.SubElement(root, "Video")
        media = ET.SubElement(video, "Media")
        part = ET.SubElement(media, "Part", file=str(case.path))
        ET.SubElement(part, "Stream", streamType="1", index="0")
        for index in case.audio:
            ET.SubElement(part, "Stream", streamType="2", index=str(index))
        if embedded:
            ET.SubElement(part, "Stream", streamType="3", index="2", codec=codec)
        if sidecar:
            ET.SubElement(
                part,
                "Stream",
                streamType="3",
                file=str(case.path.with_suffix(".en.srt")),
                languageCode="eng",
                codec="srt",
            )
        return ET.tostring(root, encoding="unicode")

    def test_stock_requires_embedded_for_every_case(self):
        for case in CASES:
            with self.subTest(case=case.name):
                check_case_inventory(self.metadata(case), case, configured=False)
                with self.assertRaisesRegex(InventoryError, "embedded subtitle"):
                    check_case_inventory(
                        self.metadata(case, embedded=False), case, configured=False
                    )

    def test_explicit_pairs_filter_only_the_matching_library_and_target(self):
        self.assertEqual(len(CASES), 7)
        for case in CASES:
            hidden = case.name in {"movie", "episode"}
            with self.subTest(case=case.name):
                check_case_inventory(
                    self.metadata(case, embedded=not hidden), case, configured=True
                )
                with self.assertRaisesRegex(InventoryError, "embedded subtitle"):
                    check_case_inventory(
                        self.metadata(case, embedded=hidden), case, configured=True
                    )

    def test_renamed_mp4_stock_inventory_requires_mov_text(self):
        case = self.fixture("episode")
        with self.assertRaisesRegex(InventoryError, "MOV_TEXT"):
            check_case_inventory(
                self.metadata(case, codec="srt"), case, configured=False
            )

    def test_external_sidecar_is_required_after_filtering(self):
        case = self.fixture("movie")
        with self.assertRaisesRegex(InventoryError, "English SRT"):
            check_case_inventory(
                self.metadata(case, embedded=False, sidecar=False),
                case,
                configured=True,
            )

    def test_episode_lookup_uses_exact_part_and_episode_listing(self):
        case = self.fixture("episode")
        lab = object.__new__(LayoutLab)
        requested = []

        def http(path, *, ready):
            requested.append((path, ready))
            return (
                '<MediaContainer><Video ratingKey="1"><Media><Part file="/other/Shadow.mkv" />'
                '</Media></Video><Video ratingKey="2"><Media>'
                f'<Part file="{case.path}" /></Media></Video></MediaContainer>'
            )

        lab.http = http
        self.assertEqual(lab.find_case(7, case), 2)
        self.assertEqual(
            requested, [("/library/sections/7/all?type=4&includeMedia=1", True)]
        )
