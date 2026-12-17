"""Cutting one panel out of a page, for whatever looks at a panel on its own.

A panel's box is the rectangle round it. On a page with slanted gutters or an L-shaped
panel that rectangle takes in parts of the panels beside it, so a crop by box shows a
model, or a person at a contact sheet, things that are not in the panel. A panel that has
an outline is therefore cut to it: the crop keeps the box's size, so anything measured on
it (a box Jev draws round a small object, say) stays in the same coordinates, and what
lies outside the outline is painted the page's paper colour.

A panel without an outline, which is most panels, is cut by its box exactly as before.
"""

import json
from collections.abc import Sequence
from pathlib import Path

import cv2
import numpy as np
from comic_utils.panel_segmentation import get_panel_outlines

Point = tuple[float, float]


def get_segments_size(segments_file: Path) -> tuple[int, int]:
    """Return the page size a segments file's boxes were measured on."""
    w, h = json.loads(segments_file.read_text())["size"]
    return int(w), int(h)


def get_panel_outline(segments_file: Path, box: Sequence[int]) -> list[Point] | None:
    """Return the outline of the panel that has this box.

    The panel is found by its box and not by its number, so a tag row that is out of step
    with its segments gets no outline and not another panel's.

    Args:
        segments_file: The page's panel segments file.
        box: The panel's box, [x, y, w, h].

    Returns:
        The points round the panel, or None if the page has no outlines or no panel of
        the page has this box.

    """
    info = json.loads(segments_file.read_text())
    for panel_box, outline in zip(info["panels"], get_panel_outlines(info), strict=True):
        if outline is not None and [int(v) for v in panel_box] == [int(v) for v in box]:
            return [(point[0], point[1]) for point in outline]
    return None


def get_paper_colour(page_rgb: np.ndarray) -> np.ndarray:
    """Return a page's paper colour: the median of its four corner pixels.

    Args:
        page_rgb: The page, RGB uint8.

    Returns:
        The colour, three uint8 values.

    """
    corners = np.array([page_rgb[y, x] for y in (0, -1) for x in (0, -1)])
    return np.median(corners, axis=0).astype(np.uint8)


def crop_panel(
    page_rgb: np.ndarray,
    segments_size: tuple[int, int],
    box: Sequence[int],
    outline: Sequence[Point] | None = None,
) -> np.ndarray:
    """Cut a panel out of a page, scaling its box if the image and segments sizes differ.

    Args:
        page_rgb: The page, RGB uint8.
        segments_size: The page size the box and outline were measured on.
        box: The panel's box, [x, y, w, h].
        outline: The points round the panel, or None to cut by the box alone.

    Returns:
        The crop, the size of the box. Without an outline it is a view of the page; with
        one it is a copy, paper colour wherever the box lies outside the outline.

    """
    fx, fy = page_rgb.shape[1] / segments_size[0], page_rgb.shape[0] / segments_size[1]
    x, y, w, h = box
    left, top = round(x * fx), round(y * fy)
    crop = page_rgb[top : round((y + h) * fy), left : round((x + w) * fx)]
    if outline is None:
        return crop

    points = np.array(
        [[round(px * fx) - left, round(py * fy) - top] for px, py in outline], dtype=np.int32
    )
    inside = np.zeros(crop.shape[:2], dtype=np.uint8)
    cv2.fillPoly(inside, [points], 255)
    return np.where(inside[..., None] > 0, crop, get_paper_colour(page_rgb)).astype(np.uint8)


def crop_page_panel(page_rgb: np.ndarray, segments_file: Path, box: Sequence[int]) -> np.ndarray:
    """Cut a panel out of its page as its segments file describes it.

    Args:
        page_rgb: The page, RGB uint8.
        segments_file: The page's panel segments file.
        box: The panel's box, [x, y, w, h].

    Returns:
        The crop: by the panel's outline if it has one, by its box if not.

    """
    return crop_panel(
        page_rgb,
        get_segments_size(segments_file),
        box,
        get_panel_outline(segments_file, box),
    )
