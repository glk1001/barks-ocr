"""Which panel a piece of text is in, asked of each place in this repo that asks.

All four go by the one rule in ``comic_utils.panel_segmentation``, which has its own
tests. These pin that each caller hands it the page's outlines and reads its answer
right, on a page made up to tell the two rules apart: two panels with a slanted gutter
between them, whose boxes therefore overlap.
"""

from unittest.mock import MagicMock

import pytest
from barks_fantagraphics.panel_boxes import PagePanelBoxes, PanelBox

from barks_ocr.pipeline.gemini_grouper import get_enclosing_panel_num
from barks_ocr.tools.ocr_check import _get_enclosing_panel_num, _is_in_wrong_panel, _panel_overhang
from barks_ocr.tools.string_replacer import PageCleaner
from barks_ocr.tools.vision_seed import _panel_of
from barks_ocr.utils.ocr_box import PointList

# The gutter runs from the top at x 600-620 down to the bottom at x 400-420.
LEFT_OUTLINE = ((0, 0), (600, 0), (400, 400), (0, 400))
RIGHT_OUTLINE = ((620, 0), (1000, 0), (1000, 400), (420, 400))
LEFT_BOX = (0, 0, 601, 401)
RIGHT_BOX = (420, 0, 581, 401)

# Low down beside the gutter, on the right panel's side of it. It is wholly inside the
# right panel and no part of it is in the left - but it is wholly inside both boxes.
BESIDE_THE_GUTTER: PointList = [(500, 300), (590, 300), (590, 380), (500, 380)]
WELL_INSIDE_THE_LEFT: PointList = [(50, 50), (200, 50), (200, 120), (50, 120)]
ACROSS_THE_GUTTER: PointList = [(420, 150), (600, 150), (600, 250), (420, 250)]
OFF_THE_PANELS: PointList = [(1100, 50), (1200, 50), (1200, 120), (1100, 120)]


def _panel_box(num: int, box: tuple[int, int, int, int], outline: tuple | None) -> PanelBox:
    x, y, w, h = box
    return PanelBox(num, x, y, x + w - 1, y + h - 1, w, h, outline)


def _page(*, outlines: bool) -> PagePanelBoxes:
    panels = [
        _panel_box(1, LEFT_BOX, LEFT_OUTLINE if outlines else None),
        _panel_box(2, RIGHT_BOX, RIGHT_OUTLINE if outlines else None),
    ]
    return PagePanelBoxes("001", 1000, 400, _panel_box(-1, (0, 0, 1001, 401), None), panels)


def _segments(*, outlines: bool) -> dict:
    info: dict = {"panels": [list(LEFT_BOX), list(RIGHT_BOX)]}
    if outlines:
        info["outlines"] = [[list(p) for p in LEFT_OUTLINE], [list(p) for p in RIGHT_OUTLINE]]
    return info


def _cleaner(page: PagePanelBoxes) -> PageCleaner:
    return PageCleaner(
        dry_run=True,
        speech_page_group=MagicMock(),
        page_panel_boxes=page,
        skip_pages=[],
        target_regex=None,
        replacement_string="",
    )


CASES = [
    # text box, panel by the boxes alone, panel by the outlines
    pytest.param(WELL_INSIDE_THE_LEFT, 1, 1, id="well-inside-the-left"),
    pytest.param(BESIDE_THE_GUTTER, 1, 2, id="beside-the-gutter"),
    pytest.param(ACROSS_THE_GUTTER, 1, -1, id="across-the-gutter"),
    pytest.param(OFF_THE_PANELS, -1, -1, id="off-the-panels"),
]


@pytest.mark.parametrize(("text_box", "by_boxes", "by_outlines"), CASES)
class TestEveryCallerGoesByTheOutline:
    def test_the_grouper(self, text_box: PointList, by_boxes: int, by_outlines: int) -> None:
        assert get_enclosing_panel_num(text_box, _segments(outlines=False)) == by_boxes
        assert get_enclosing_panel_num(text_box, _segments(outlines=True)) == by_outlines

    def test_the_checker(self, text_box: PointList, by_boxes: int, by_outlines: int) -> None:
        assert _get_enclosing_panel_num(text_box, _page(outlines=False)) == by_boxes
        assert _get_enclosing_panel_num(text_box, _page(outlines=True)) == by_outlines

    def test_the_string_replacer(
        self, text_box: PointList, by_boxes: int, by_outlines: int
    ) -> None:
        # A method, so it cannot be imported by name as the others' helpers are.
        assert _cleaner(_page(outlines=False))._get_enclosing_panel_num(text_box) == by_boxes  # noqa: SLF001
        assert _cleaner(_page(outlines=True))._get_enclosing_panel_num(text_box) == by_outlines  # noqa: SLF001

    def test_the_vision_seed(self, text_box: PointList, by_boxes: int, by_outlines: int) -> None:
        # Unplaced text goes on to the centre fallback, which agrees here: the centre of
        # the box across the gutter is in the gutter. More of that below.
        assert _panel_of([list(p) for p in text_box], _page(outlines=False)) == by_boxes
        assert _panel_of([list(p) for p in text_box], _page(outlines=True)) == by_outlines


class TestVisionSeedCentreFallback:
    def test_text_across_the_gutter_goes_to_the_panel_its_centre_is_in(self) -> None:
        # Its centre, (510, 200), is level with where the gutter runs from x 500 to 520.
        mostly_right = [(480, 150), (640, 150), (640, 250), (480, 250)]
        mostly_left = [(380, 150), (540, 150), (540, 250), (380, 250)]

        assert _panel_of([list(p) for p in mostly_right], _page(outlines=True)) == 2  # noqa: PLR2004
        assert _panel_of([list(p) for p in mostly_left], _page(outlines=True)) == 1

    def test_a_centre_in_the_gutter_itself_is_in_no_panel(self) -> None:
        on_the_gutter = [(430, 150), (590, 150), (590, 250), (430, 250)]

        assert _panel_of([list(p) for p in on_the_gutter], _page(outlines=True)) == -1
        # By the boxes alone its centre is in both, and the first wins.
        assert _panel_of([list(p) for p in on_the_gutter], _page(outlines=False)) == 1

    def test_text_off_every_panel_is_in_none(self) -> None:
        assert _panel_of([list(p) for p in OFF_THE_PANELS], _page(outlines=True)) == -1


class TestIsInWrongPanel:
    def test_text_beside_the_gutter_is_in_the_right_panel_not_the_left(self) -> None:
        says_left = {"panel_num": 1, "text_box": BESIDE_THE_GUTTER}
        says_right = {"panel_num": 2, "text_box": BESIDE_THE_GUTTER}

        assert _is_in_wrong_panel(says_left, _page(outlines=True))
        assert not _is_in_wrong_panel(says_right, _page(outlines=True))

    def test_by_the_boxes_alone_the_same_text_was_wrongly_blamed(self) -> None:
        says_right = {"panel_num": 2, "text_box": BESIDE_THE_GUTTER}

        assert _is_in_wrong_panel(says_right, _page(outlines=False))

    def test_text_across_the_gutter_is_not_blamed_whatever_it_claims(self) -> None:
        for panel_num in (1, 2):
            group = {"panel_num": panel_num, "text_box": ACROSS_THE_GUTTER}

            assert not _is_in_wrong_panel(group, _page(outlines=True))


class TestPanelOverhang:
    def test_text_wholly_inside_its_panel_does_not_overhang(self) -> None:
        right = _page(outlines=True).panel_boxes[1]

        assert _panel_overhang(BESIDE_THE_GUTTER, right) == (0.0, 0.0)

    def test_text_in_the_next_panel_is_wholly_outside_this_ones_outline(self) -> None:
        """The case the box got wrong: all of it is inside the left panel's box."""
        left_by_box = _page(outlines=False).panel_boxes[0]
        left = _page(outlines=True).panel_boxes[0]

        assert _panel_overhang(BESIDE_THE_GUTTER, left_by_box) == (0.0, 0.0)

        outside, furthest = _panel_overhang(BESIDE_THE_GUTTER, left)
        assert outside == pytest.approx(1.0)
        # The far corner, (590, 380), from the edge that runs (600, 0) to (400, 400).
        assert furthest == pytest.approx(161.0, abs=0.1)

    def test_text_across_the_gutter_is_part_out(self) -> None:
        left = _page(outlines=True).panel_boxes[0]

        outside, furthest = _panel_overhang(ACROSS_THE_GUTTER, left)

        # The left panel's edge crosses the box from x 525 at its top to x 475 at its
        # bottom, so it holds 80 of the box's 180 pixels of width on average.
        assert outside == pytest.approx(100 / 180)
        assert furthest == pytest.approx(111.8, abs=0.1)

    def test_a_panel_without_an_outline_is_measured_by_its_box_as_before(self) -> None:
        left_by_box = _page(outlines=False).panel_boxes[0]
        half_out: PointList = [(500, 100), (700, 100), (700, 200), (500, 200)]

        outside, worst_edge = _panel_overhang(half_out, left_by_box)

        assert outside == pytest.approx(0.495, abs=0.001)
        assert worst_edge == pytest.approx(99)
