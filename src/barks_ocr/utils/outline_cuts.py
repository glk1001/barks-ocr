"""Lettering that a panel's outline leaves out although the panel's box holds it.

A panel is given an outline when its shape is not its box, and the outline is then taken
as the panel's shape everywhere. The tracer that makes outlines follows dark ink, so a
balloon touching the frame line can be traced round as if it were outside the panel, and
its tail with it. The outline then cuts the panel's own lettering out of the panel.

``ocr_check``'s ``box_outside_panel`` cannot see this. It measures how far a box's corners
are from the outline, and an outline traced round a balloon runs a few pixels from every
corner. What can be seen is a box that the panel's box holds and its outline does not, and
that no other panel holds either: on a page with slanted gutters, lettering outside one
panel's outline but inside its box is in the next panel, which holds it.
"""

from collections.abc import Sequence

from comic_utils.panel_segmentation import get_rect_area_in_outline

RawPanel = Sequence[int]  # x, y, w, h
RawOutline = Sequence[Sequence[int]]
Rect = tuple[float, float, float, float]  # x0, y0, x1, y1

BOX_HOLDS = 0.9  # of the lettering's area, inside the panel's box
SHAPE_HOLDS = 0.5  # of it inside a panel's shape, for that panel to hold it


def _area_in_box(rect: Rect, panel: RawPanel) -> float:
    x0, y0, x1, y1 = rect
    x, y, w, h = panel
    return max(0.0, min(x1, x + w) - max(x0, x)) * max(0.0, min(y1, y + h) - max(y0, y))


def find_outline_cut(
    panels: Sequence[RawPanel], outlines: Sequence[RawOutline | None], rect: Rect
) -> tuple[int, float] | None:
    """Return the panel whose outline cuts out a piece of lettering, if one does.

    Args:
        panels: The page's panel boxes, each ``[x, y, w, h]``.
        outlines: Each panel's outline, or None for a panel that is its box. See
            ``get_panel_outlines``.
        rect: The lettering's box: x0, y0, x1, y1.

    Returns:
        The panel's number, from 1, and the part of the lettering inside its outline; or
        None when no outline cuts it: some panel's shape holds it, or no outlined panel's
        box does.

    """
    x0, y0, x1, y1 = rect
    area = (x1 - x0) * (y1 - y0)
    if area <= 0:
        return None

    shares = [
        _area_in_box(rect, panel) / area
        if outline is None
        else get_rect_area_in_outline(rect, outline) / area
        for panel, outline in zip(panels, outlines, strict=True)
    ]
    if max(shares, default=0.0) >= SHAPE_HOLDS:
        return None

    for number, (panel, outline) in enumerate(zip(panels, outlines, strict=True), start=1):
        if outline is not None and _area_in_box(rect, panel) / area >= BOX_HOLDS:
            return number, shares[number - 1]

    return None
