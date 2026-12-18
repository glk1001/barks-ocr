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
from barks_ocr.utils.panel_renumber import PanelNumbers
from barks_ocr.utils.panel_renumber_files import get_ocr_page, renumber_page_ocr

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
