"""Cutting a panel out of a page: by its outline where it has one, by its box where not."""

import json
from pathlib import Path

import numpy as np

from barks_ocr.tools.panel_tags import PagePanels, only_pages
from barks_ocr.utils.panel_crops import (
    crop_page_panel,
    crop_panel,
    get_panel_outline,
    get_paper_colour,
    get_segments_size,
)

PAPER = (250, 240, 220)
LEFT_INK = (200, 0, 0)
RIGHT_INK = (0, 0, 200)

PAGE_SIZE = (200, 120)
# Two panels with a slanted gutter between them: it runs from x=120 at the top to x=80
# at the bottom, so each panel's box takes in a corner of the other.
LEFT_OUTLINE = [(10, 10), (120, 10), (80, 109), (10, 109)]
RIGHT_OUTLINE = [(121, 10), (189, 10), (189, 109), (81, 109)]
LEFT_BOX = [10, 10, 111, 100]
RIGHT_BOX = [81, 10, 109, 100]


GUTTER_HALF_WIDTH = 2


def _page() -> np.ndarray:
    """Return a page of two inked panels on paper, a slanted strip of paper between them.

    The strip is a few pixels wide so that no test turns on which side of a slanted line
    a pixel on it is counted.
    """
    width, height = PAGE_SIZE
    page = np.full((height, width, 3), PAPER, dtype=np.uint8)
    for y in range(10, 110):
        gutter = 120.5 - (y - 10) * 40 / 99
        for x in range(10, 190):
            if x < gutter - GUTTER_HALF_WIDTH:
                page[y, x] = LEFT_INK
            elif x > gutter + GUTTER_HALF_WIDTH:
                page[y, x] = RIGHT_INK
    return page


def _segments_file(tmp_path: Path, *, with_outlines: bool) -> Path:
    info: dict[str, object] = {"size": list(PAGE_SIZE), "panels": [LEFT_BOX, RIGHT_BOX]}
    if with_outlines:
        info["outlines"] = [[list(p) for p in LEFT_OUTLINE], [list(p) for p in RIGHT_OUTLINE]]
    segments_file = tmp_path / "001.json"
    segments_file.write_text(json.dumps(info))
    return segments_file


def _colours(crop: np.ndarray) -> set[tuple[int, ...]]:
    return {tuple(int(v) for v in colour) for colour in crop.reshape(-1, 3)}


class TestCropPanel:
    def test_a_box_crop_takes_in_the_panel_beside_it(self) -> None:
        crop = crop_panel(_page(), PAGE_SIZE, LEFT_BOX)

        assert crop.shape[:2] == (100, 111)
        assert _colours(crop) == {LEFT_INK, RIGHT_INK, PAPER}

    def test_an_outline_crop_shows_the_panel_alone(self) -> None:
        crop = crop_panel(_page(), PAGE_SIZE, LEFT_BOX, LEFT_OUTLINE)

        assert _colours(crop) == {LEFT_INK, PAPER}

    def test_an_outline_crop_is_the_size_of_the_box_crop(self) -> None:
        page = _page()

        by_box = crop_panel(page, PAGE_SIZE, RIGHT_BOX)
        by_outline = crop_panel(page, PAGE_SIZE, RIGHT_BOX, RIGHT_OUTLINE)

        assert by_outline.shape == by_box.shape

    def test_inside_the_outline_nothing_changes(self) -> None:
        page = _page()

        by_box = crop_panel(page, PAGE_SIZE, RIGHT_BOX)
        by_outline = crop_panel(page, PAGE_SIZE, RIGHT_BOX, RIGHT_OUTLINE)

        is_ink = (by_outline != np.array(PAPER)).any(axis=2)
        assert is_ink.sum() > 0.7 * is_ink.size
        assert _colours(by_outline[is_ink]) == {RIGHT_INK}
        assert (by_outline[is_ink] == by_box[is_ink]).all()
        assert (by_box == np.array(RIGHT_INK)).all(axis=2).sum() == is_ink.sum()

    def test_an_outline_that_is_the_box_changes_nothing(self) -> None:
        page = _page()
        x, y, w, h = LEFT_BOX
        as_outline = [(x, y), (x + w - 1, y), (x + w - 1, y + h - 1), (x, y + h - 1)]

        by_box = crop_panel(page, PAGE_SIZE, LEFT_BOX)
        by_outline = crop_panel(page, PAGE_SIZE, LEFT_BOX, as_outline)

        assert (by_outline == by_box).all()

    def test_an_outline_crop_does_not_write_on_the_page(self) -> None:
        page = _page()
        before = page.copy()

        crop_panel(page, PAGE_SIZE, LEFT_BOX, LEFT_OUTLINE)[:] = 0

        assert (page == before).all()

    def test_the_outline_is_scaled_with_the_box(self) -> None:
        page = np.repeat(np.repeat(_page(), 2, axis=0), 2, axis=1)

        crop = crop_panel(page, PAGE_SIZE, LEFT_BOX, LEFT_OUTLINE)

        assert crop.shape[:2] == (200, 222)
        assert _colours(crop) == {LEFT_INK, PAPER}


class TestPaperColour:
    def test_it_is_the_colour_of_the_corners(self) -> None:
        assert tuple(int(v) for v in get_paper_colour(_page())) == PAPER

    def test_one_inked_corner_does_not_decide_it(self) -> None:
        page = _page()
        page[0, 0] = (0, 0, 0)
        page[-1, -1] = (255, 255, 255)

        assert tuple(int(v) for v in get_paper_colour(page)) == PAPER


class TestSegmentsFile:
    def test_size(self, tmp_path: Path) -> None:
        assert get_segments_size(_segments_file(tmp_path, with_outlines=False)) == PAGE_SIZE

    def test_a_page_without_outlines_gives_none(self, tmp_path: Path) -> None:
        segments_file = _segments_file(tmp_path, with_outlines=False)

        assert get_panel_outline(segments_file, LEFT_BOX) is None

    def test_a_panel_is_found_by_its_box(self, tmp_path: Path) -> None:
        segments_file = _segments_file(tmp_path, with_outlines=True)

        assert get_panel_outline(segments_file, RIGHT_BOX) == RIGHT_OUTLINE

    def test_a_box_no_panel_has_gives_none(self, tmp_path: Path) -> None:
        segments_file = _segments_file(tmp_path, with_outlines=True)

        assert get_panel_outline(segments_file, [10, 10, 50, 50]) is None

    def test_crop_by_the_file(self, tmp_path: Path) -> None:
        page = _page()

        with_outlines = crop_page_panel(
            page, _segments_file(tmp_path, with_outlines=True), LEFT_BOX
        )
        assert _colours(with_outlines) == {LEFT_INK, PAPER}

        without = crop_page_panel(page, _segments_file(tmp_path, with_outlines=False), LEFT_BOX)
        assert _colours(without) == {LEFT_INK, RIGHT_INK, PAPER}


class TestOnlyPages:
    @staticmethod
    def _pages(*fanta_pages: str) -> list[PagePanels]:
        nowhere = Path("nowhere")
        return [
            PagePanels(story_page, fanta_page, nowhere, nowhere, nowhere)
            for story_page, fanta_page in enumerate(fanta_pages, start=1)
        ]

    def test_no_pages_named_keeps_them_all(self) -> None:
        pages = self._pages("075", "076", "077")

        assert only_pages(pages, "") == pages

    def test_named_pages_are_kept_in_story_order(self) -> None:
        pages = self._pages("075", "076", "077", "078")

        kept = only_pages(pages, "78,75-76")

        assert [page.fanta_page for page in kept] == ["075", "076", "078"]

    def test_a_page_the_title_does_not_have_keeps_nothing(self) -> None:
        assert only_pages(self._pages("075", "076"), "24") == []
