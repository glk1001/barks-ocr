"""The line to draw round a panel: its outline where it has one, its box where it does not.

For whatever shows a panel to a person. A panel's box is the rectangle round it, which on a
page with slanted gutters or an L-shaped panel takes in parts of the panels beside it, so a
frame drawn from the box runs across its neighbours. This module knows nothing of any
drawing toolkit: it gives points in the image's own coordinates, y down.
"""

import json
from collections.abc import Sequence
from pathlib import Path

from comic_utils.panel_segmentation import get_panel_outlines

Bounds = tuple[float, float, float, float]  # left, top, right, bottom
Point = tuple[float, float]


def get_panel_outlines_from_file(segments_file: Path) -> dict[int, list[Point]]:
    """Return the outline of each panel of a page that has one, by panel number.

    Args:
        segments_file: The page's panel segments file.

    Returns:
        Panel number to the points round that panel. Empty for a page without outlines,
        which is most pages, and for a file that is not there.

    """
    if not segments_file.is_file():
        return {}

    info = json.loads(segments_file.read_text())
    return {
        num: [(point[0], point[1]) for point in outline]
        for num, outline in enumerate(get_panel_outlines(info), start=1)
        if outline is not None
    }


def get_frame_points(bounds: Bounds, outline: Sequence[Point] | None) -> list[Point]:
    """Return the points to draw a line through to frame a panel.

    Args:
        bounds: The panel's box: left, top, right, bottom.
        outline: The panel's outline, or None if it has none.

    Returns:
        The outline's points, or the box's corners clockwise from its top left. The line
        is closed by going back to the first point.

    """
    if outline:
        return list(outline)

    left, top, right, bottom = bounds
    return [(left, top), (right, top), (right, bottom), (left, bottom)]


def get_label_anchor(bounds: Bounds, outline: Sequence[Point] | None) -> Point:
    """Return where a panel's number goes: its top left corner.

    The top left corner of the box of a panel with an outline can be outside the panel,
    in the panel beside it, where a number would name the wrong one. So it is the
    outline's own point nearest that corner.

    Args:
        bounds: The panel's box: left, top, right, bottom.
        outline: The panel's outline, or None if it has none.

    Returns:
        The point to hang the number from.

    """
    left, top = bounds[0], bounds[1]
    if not outline:
        return left, top

    return min(outline, key=lambda point: (point[0] - left) ** 2 + (point[1] - top) ** 2)
