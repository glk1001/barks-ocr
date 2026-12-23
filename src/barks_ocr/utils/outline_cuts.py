"""Lettering and art that a panel's outline leaves out although the panel holds them.

A panel is given an outline when its shape is not its box, and the outline is then taken
as the panel's shape everywhere. The tracer that makes outlines follows dark ink, so a
balloon touching the frame line can be traced round as if it were outside the panel, and
its tail with it. The outline then cuts the panel's own lettering out of the panel.

``ocr_check``'s ``box_outside_panel`` cannot see this. It measures how far a box's corners
are from the outline, and an outline traced round a balloon runs a few pixels from every
corner. What can be seen is a box that the panel's box holds and its outline does not, and
that no other panel holds either: on a page with slanted gutters, lettering outside one
panel's outline but inside its box is in the next panel, which holds it.

The tracer can also leak in through a break in the frame line and go round what it finds
there - a patch of sky, a white figure - as if that were outside the panel. No lettering
need be lost, so the test above says nothing. What such a leak leaves is a pocket: the
outline goes in through the break and comes back to it, and so all but shuts on itself. A
true shape, however odd, does not do that. How much of its box a panel fills cannot be used
instead, as a round panel leaves out as much as a leak does, and neither can the colour of
what is left out, as some of it is the colour of the paper.
"""

from collections.abc import Sequence

from comic_utils.panel_segmentation import get_rect_area_in_outline
from shapely import make_valid
from shapely.geometry import MultiPolygon, Polygon, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union

RawPanel = Sequence[int]  # x, y, w, h
RawOutline = Sequence[Sequence[int]]
Rect = tuple[float, float, float, float]  # x0, y0, x1, y1

BOX_HOLDS = 0.9  # of the lettering's area, inside the panel's box
SHAPE_HOLDS = 0.5  # of it inside a panel's shape, for that panel to hold it

# Measured 2026-12-23 over the 2,941 outlined panels there were: the four real leaks lost 4
# to 15 percent of their boxes and nothing else lost as much as 0.2, for any reach from 8 to 20.
POCKET_REACH = 12  # pixels each side of a pocket's mouth is grown by, to shut it
POCKET_MIN_SHARE = 0.01  # of the panel's box, for a pocket to be art and not a nick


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


def _panel_shape(panel: RawPanel, outline: RawOutline | None) -> BaseGeometry:
    if outline is None:
        x, y, w, h = panel
        return box(x, y, x + w, y + h)
    return make_valid(Polygon([(point[0], point[1]) for point in outline]))


def _pockets(shape: BaseGeometry) -> BaseGeometry:
    """Return what a shape encloses, or would if its narrow openings were shut."""
    grown = shape.buffer(POCKET_REACH)
    parts = grown.geoms if isinstance(grown, MultiPolygon) else [grown]
    holes = [Polygon(ring) for p in parts if isinstance(p, Polygon) for ring in p.interiors]
    return unary_union(holes).buffer(POCKET_REACH)


def find_art_cuts(
    panels: Sequence[RawPanel], outlines: Sequence[RawOutline | None]
) -> list[tuple[int, float]]:
    """Return the panels whose outline goes round a pocket of their own art.

    Args:
        panels: The page's panel boxes, each ``[x, y, w, h]``.
        outlines: Each panel's outline, or None for a panel that is its box. See
            ``get_panel_outlines``.

    Returns:
        Each such panel's number, from 1, and the part of its box that is in the pocket. A
        pocket another panel fills, as an inset does, is not one.

    """
    shapes = [_panel_shape(p, o) for p, o in zip(panels, outlines, strict=True)]
    cuts = []
    for index, (panel, outline) in enumerate(zip(panels, outlines, strict=True)):
        if outline is None:
            continue
        others = unary_union(shapes[:index] + shapes[index + 1 :])
        share = _pockets(shapes[index]).difference(others).area / (panel[2] * panel[3])
        if share >= POCKET_MIN_SHARE:
            cuts.append((index + 1, share))
    return cuts
