"""Changing a text box by dragging: which part was taken hold of, and where it goes.

Boxes and points are in image pixels, y down.
"""

from math import hypot

Box = tuple[float, float, float, float]  # left, top, right, bottom

# How much of a box's width or height a side's reach may take up inside it, at each end.
# The rest is left to move a small box by.
_MAX_INNER_REACH = 0.25


def get_sides_at(
    box: Box, x: float, y: float, corner_reach: float, side_reach: float
) -> frozenset[int]:
    """Return the sides a drag from a point moves.

    Args:
        box: The box.
        x: Across, to the point.
        y: Down, to the point.
        corner_reach: How near a corner takes hold of it.
        side_reach: How near a side takes hold of it.

    Returns:
        Indexes into the box: two for a corner, one for a side, none if the point is near
        neither.

    """
    left, top, right, bottom = box
    distance, corner = min((hypot(x - box[i], y - box[j]), (i, j)) for i in (0, 2) for j in (1, 3))
    if distance <= corner_reach:
        return frozenset(corner)

    inner_x = min(side_reach, (right - left) * _MAX_INNER_REACH)
    inner_y = min(side_reach, (bottom - top) * _MAX_INNER_REACH)
    if top <= y <= bottom:
        if left - side_reach <= x <= left + inner_x:
            return frozenset({0})
        if right - inner_x <= x <= right + side_reach:
            return frozenset({2})
    if left <= x <= right:
        if top - side_reach <= y <= top + inner_y:
            return frozenset({1})
        if bottom - inner_y <= y <= bottom + side_reach:
            return frozenset({3})
    return frozenset()


def move_sides(
    box: Box, sides: frozenset[int], dx: float, dy: float, size: tuple[float, float]
) -> Box:
    """Return the box with some sides moved, kept inside an image.

    A side taken past the one opposite becomes the opposite one.

    Args:
        box: The box as it was when the drag began.
        sides: The sides to move, as `get_sides_at` gives them.
        dx: How far across.
        dy: How far down.
        size: The image's width and height.

    Returns:
        The new box.

    """
    limits = (*size, *size)
    steps = (dx, dy, dx, dy)
    x0, y0, x1, y1 = (
        min(max(edge + steps[i], 0.0), limits[i]) if i in sides else edge
        for i, edge in enumerate(box)
    )
    return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)


def is_in_box(box: Box, x: float, y: float) -> bool:
    """Whether a point is in a box."""
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def is_smaller_than(box: Box, size: float) -> bool:
    """Whether a box is narrower or lower than a size."""
    return box[2] - box[0] < size or box[3] - box[1] < size
