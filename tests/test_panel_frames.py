"""The line drawn round a panel: its outline where it has one, its box where it does not."""

import json
from pathlib import Path

from barks_ocr.utils.panel_frames import (
    get_frame_points,
    get_label_anchor,
    get_panel_outlines_from_file,
)

# Two panels with a slanted gutter between them, the right one wider at the top.
LEFT_OUTLINE = [(0, 0), (600, 0), (400, 400), (0, 400)]
RIGHT_OUTLINE = [(620, 0), (1000, 0), (1000, 400), (420, 400)]
RIGHT_BOUNDS = (420, 0, 1000, 400)


def _segments_file(tmp_path: Path, info: dict) -> Path:
    file = tmp_path / "001.json"
    file.write_text(json.dumps(info))
    return file


class TestGetPanelOutlinesFromFile:
    def test_a_page_with_outlines_gives_each_by_its_panel_number(self, tmp_path: Path) -> None:
        file = _segments_file(
            tmp_path,
            {
                "panels": [[0, 0, 601, 401], [420, 0, 581, 401]],
                "outlines": [[list(p) for p in LEFT_OUTLINE], [list(p) for p in RIGHT_OUTLINE]],
            },
        )

        assert get_panel_outlines_from_file(file) == {1: LEFT_OUTLINE, 2: RIGHT_OUTLINE}

    def test_a_page_without_outlines_gives_none(self, tmp_path: Path) -> None:
        file = _segments_file(tmp_path, {"panels": [[0, 0, 601, 401], [620, 0, 381, 401]]})

        assert get_panel_outlines_from_file(file) == {}

    def test_outlines_that_do_not_pair_off_with_the_panels_are_left_out(
        self, tmp_path: Path
    ) -> None:
        file = _segments_file(
            tmp_path,
            {"panels": [[0, 0, 601, 401], [420, 0, 581, 401]], "outlines": [LEFT_OUTLINE]},
        )

        assert get_panel_outlines_from_file(file) == {}

    def test_a_file_that_is_not_there_gives_none(self, tmp_path: Path) -> None:
        assert get_panel_outlines_from_file(tmp_path / "missing.json") == {}


class TestGetFramePoints:
    def test_a_panel_without_an_outline_is_framed_by_its_box(self) -> None:
        assert get_frame_points((10, 20, 110, 220), None) == [
            (10, 20),
            (110, 20),
            (110, 220),
            (10, 220),
        ]

    def test_a_panel_with_an_outline_is_framed_by_it(self) -> None:
        assert get_frame_points(RIGHT_BOUNDS, RIGHT_OUTLINE) == RIGHT_OUTLINE


class TestGetLabelAnchor:
    def test_a_box_is_numbered_at_its_top_left_corner(self) -> None:
        assert get_label_anchor((10, 20, 110, 220), None) == (10, 20)

    def test_an_outline_is_numbered_at_its_own_point_nearest_that_corner(self) -> None:
        """The box's corner, (420, 0), is in the left panel. The number must not be."""
        assert get_label_anchor(RIGHT_BOUNDS, RIGHT_OUTLINE) == (620, 0)

    def test_an_outline_that_has_the_boxes_corner_is_numbered_there(self) -> None:
        assert get_label_anchor((0, 0, 600, 400), LEFT_OUTLINE) == (0, 0)
