"""Where a page's OCR is renumbered: a one-pager's is under its own volume's page."""

import json
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest
from barks_fantagraphics.comic_book_info import (
    ONE_PAGER_COLLECTION_VOLUME,
    get_located_one_pagers,
    get_one_pager_collection_slot,
    get_one_pager_fanta_vol_and_page,
)
from barks_fantagraphics.speech_groupers import OcrTypes

from barks_ocr.utils import panel_renumber_files
from barks_ocr.utils.panel_note_refs import RenumberedPage
from barks_ocr.utils.panel_renumber import PanelNumbers
from barks_ocr.utils.panel_renumber_files import (
    _renumber_notes,
    _renumber_other_pages_notes,
    find_lettering_in_panels,
    get_ocr_page,
    renumber_page_ocr,
)

if TYPE_CHECKING:
    from barks_fantagraphics.comics_database import ComicsDatabase


def _a_one_pager() -> tuple[int, str, int, str]:
    """Return a located one-pager's collection volume and page, and its own volume and page."""
    title = get_located_one_pagers()[0]
    slot = get_one_pager_collection_slot(title)
    volume, page = get_one_pager_fanta_vol_and_page(title)
    assert slot is not None
    assert volume is not None
    assert page is not None
    return ONE_PAGER_COLLECTION_VOLUME, f"{slot:03d}", volume, f"{page:03d}"


class TestGetOcrPage:
    def test_a_story_page_is_its_own(self) -> None:
        assert get_ocr_page(4, "171") == (4, "171")

    def test_a_collection_page_is_the_one_pagers_own_page(self) -> None:
        slot_volume, slot_page, volume, page = _a_one_pager()

        assert get_ocr_page(slot_volume, slot_page) == (volume, page)

    def test_a_page_of_the_collections_volume_that_is_not_a_slot_is_its_own(self) -> None:
        assert get_ocr_page(ONE_PAGER_COLLECTION_VOLUME, "080") == (1, "080")

    def test_a_page_that_is_not_a_number_is_left_as_it_is(self) -> None:
        assert get_ocr_page(1, "cover") == (1, "cover")


class TestRenumberPageOcr:
    def test_a_collection_page_is_renumbered_in_its_own_volume(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        slot_volume, slot_page, volume, page = _a_one_pager()
        looked_up: list[tuple[int, str]] = []

        def groups_file(_db: object, vol: int, fanta_page: str, ocr_type: OcrTypes) -> Path:
            looked_up.append((vol, fanta_page))
            return tmp_path / f"{vol}-{fanta_page}-{ocr_type.value}.json"  # not there

        monkeypatch.setattr(panel_renumber_files, "get_ocr_prelim_groups_json_file", groups_file)
        segments_file = tmp_path / "segments.json"
        segments_file.write_text(json.dumps({"panels": [[0, 0, 10, 10], [20, 0, 10, 10]]}))

        renumber_page_ocr(
            # Only the file lookup uses it, and that is stood in for.
            cast("ComicsDatabase", None),
            slot_volume,
            slot_page,
            PanelNumbers({1: 2}, (1,)),
            [[0, 0, 10, 10]],
            segments_file,
            write=False,
        )

        assert looked_up
        assert set(looked_up) == {(volume, page)}


class TestFindLetteringInPanels:
    @pytest.fixture
    def looked_up(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[tuple[int, str]]:
        """Stand in for the prelim files, one engine's of which is there."""
        asked: list[tuple[int, str]] = []

        def groups_file(_db: object, vol: int, fanta_page: str, ocr_type: OcrTypes) -> Path:
            asked.append((vol, fanta_page))
            return tmp_path / f"{ocr_type.value}.json"

        monkeypatch.setattr(panel_renumber_files, "get_ocr_prelim_groups_json_file", groups_file)
        groups = {
            "0": {"panel_num": 7, "ai_text": "SALE!"},
            "1": {"panel_num": 8, "ai_text": "THE\nEND"},
            "2": {"panel_num": -1, "ai_text": "12"},
        }
        (tmp_path / "easyocr.json").write_text(json.dumps({"groups": groups}))
        return asked

    def test_a_one_pagers_lettering_is_looked_for_in_its_own_volume(
        self, looked_up: list[tuple[int, str]]
    ) -> None:
        slot_volume, slot_page, volume, page = _a_one_pager()

        found = find_lettering_in_panels(
            cast("ComicsDatabase", None), slot_volume, slot_page, {8, 9}
        )

        assert found == ["panel 8 has lettering: group 1 ('THE END')"]
        assert set(looked_up) == {(volume, page)}

    def test_nothing_is_read_when_no_panel_is_named(self, looked_up: list[tuple[int, str]]) -> None:
        assert find_lettering_in_panels(cast("ComicsDatabase", None), 4, "171", set()) == []
        assert looked_up == []


# Page 110's first two panels are now one.
RENUMBERED = RenumberedPage("110", PanelNumbers({1: 1, 2: 1, 3: 2}, ()), old_count=3)


class TestRenumberNotes:
    def test_the_pages_own_notes_follow_their_panels(self) -> None:
        groups = {
            "0": {"panel_num": 1, "vision_note": "The logo, panel 1."},
            "1": {"panel_num": 2, "vision_note": "Donald in panel 3."},
            "2": {"panel_num": 2},
            "3": {"panel_num": -1, "vision_note": "The page number."},
        }

        result = _renumber_notes(groups, RENUMBERED, {"0": 1, "1": 3, "2": 3, "3": -1})

        assert groups["0"]["vision_note"] == "The logo, panel 1."
        assert groups["1"]["vision_note"] == "Donald in panel 2."
        assert "vision_note" not in groups["2"]
        assert result.changes == ['group 1\'s note: "panel 3" -> "panel 2"']


class TestRenumberOtherPagesNotes:
    @staticmethod
    def _page(folder: Path, page: str, note: str, indent: int = 4) -> Path:
        file = folder / f"{page}-easyocr-gemini-prelim-groups.json"
        page_json = {"groups": {"0": {"panel_num": 3, "vision_note": note}}}
        file.write_text(json.dumps(page_json, indent=indent))
        return file

    def test_only_a_page_that_names_the_renumbered_one_is_written(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(panel_renumber_files, "_backup", lambda _file: None)
        own = self._page(tmp_path, "110", "Donald in panel 3.")
        other = self._page(tmp_path, "114", "Panel 3: as on 110 p3 \u2014 a cloud.")
        unrelated = self._page(tmp_path, "115", "Panel 3: as on 111 p3.")
        before = {file: file.read_text() for file in (own, other, unrelated)}

        lines = _renumber_other_pages_notes(tmp_path, RENUMBERED, write=True)

        assert lines == ['page 114-easyocr: group 0\'s note: "110 p3" -> "110 p2"']
        assert other.read_text() == before[other].replace("110 p3", "110 p2")
        assert own.read_text() == before[own]
        assert unrelated.read_text() == before[unrelated]

    def test_nothing_is_written_unless_asked(self, tmp_path: Path) -> None:
        other = self._page(tmp_path, "114", "As on 110 p3.")
        before = other.read_text()

        lines = _renumber_other_pages_notes(tmp_path, RENUMBERED, write=False)

        assert lines == ['page 114-easyocr: group 0\'s note: "110 p3" -> "110 p2" (not written)']
        assert other.read_text() == before

    def test_a_file_in_another_format_is_listed_and_not_written(self, tmp_path: Path) -> None:
        other = self._page(tmp_path, "114", "As on 110 p3.", indent=2)
        before = other.read_text()

        lines = _renumber_other_pages_notes(tmp_path, RENUMBERED, write=True)

        assert len(lines) == 1
        assert "TO CHECK" in lines[0]
        assert other.read_text() == before
