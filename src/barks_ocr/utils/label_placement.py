"""Where to put each speech label so that it covers as little as possible.

A label belongs just below its own text. When that would cover another group's text or
another label, it is moved: the nearest place that covers least wins. Only a label that
collides moves, so an uncrowded page keeps every label in its usual place.

Rectangles are ``(left, top, right, bottom)`` with y running down, in whatever pixels the
caller draws the labels in; the module knows nothing of Kivy or PIL.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

type Rect = tuple[float, float, float, float]

# What covering one square pixel costs. Another group's text is what the reader is there
# to compare, and a label under a label cannot be read at all; a label over part of its own
# text is the milder fault.
_OTHER_TEXT_COST = 1.0
_LABEL_COST = 1.5
_OWN_TEXT_COST = 0.6
_TAG_COST = 0.5
# What moving a label one pixel from its usual place costs, per pixel of its height: a
# label goes a little way to clear a collision, and not across the page for a sliver.
_DISTANCE_COST = 0.06

# How finely places are tried, and how far beyond its text a label may go, as fractions of
# the height of the area, so that a page is laid out alike at any size.
_STEP_FRACTION = 1 / 200
_REACH_FRACTION = 1 / 20
_MAX_PASSES = 6


@dataclass(frozen=True, slots=True)
class LabelSpec:
    """One label to place.

    Attributes:
        text_rect: The group's own text on the page.
        preferred: The label's usual top left corner.
        size: The label's width and height.
        tag_rect: The group's panel tag, if it has one.
        pinned: The label stays exactly at ``preferred``, and the others keep clear of it.

    """

    text_rect: Rect
    preferred: tuple[float, float]
    size: tuple[float, float]
    tag_rect: Rect | None = None
    pinned: bool = False


def place_labels(specs: Sequence[LabelSpec], bounds: Rect) -> list[tuple[float, float]]:
    """Choose each label's top left corner.

    Args:
        specs: The labels to place.
        bounds: The area the labels must stay inside, where they fit.

    Returns:
        One top left corner per spec, in the same order.

    """
    options = [_candidates(spec, bounds) for spec in specs]
    base = [_standing_cost(i, specs, options[i]) for i in range(len(specs))]
    placed = [(float(places[0][0]), float(places[0][1])) for places in options]

    # Each label in turn takes its best place given where the others now are, until none
    # wants to move. Every move lowers the total, so this settles.
    for _ in range(_MAX_PASSES):
        moved = False
        for i, spec in enumerate(specs):
            if spec.pinned:
                continue
            others = [
                (*placed[j], placed[j][0] + s.size[0], placed[j][1] + s.size[1])
                for j, s in enumerate(specs)
                if j != i
            ]
            cost = base[i] + _LABEL_COST * _overlap(options[i], spec.size, others)
            best = options[i][int(np.argmin(cost))]
            new = (float(best[0]), float(best[1]))
            if new != placed[i]:
                placed[i] = new
                moved = True
        if not moved:
            break
    return placed


def _candidates(spec: LabelSpec, bounds: Rect) -> np.ndarray:
    """Return the places a label may go, as an (n, 2) array with its usual place first."""
    preferred = np.array([spec.preferred], dtype=float)
    if spec.pinned:
        return preferred

    step = (bounds[3] - bounds[1]) * _STEP_FRACTION
    reach = (bounds[3] - bounds[1]) * _REACH_FRACTION
    width, height = spec.size
    left, top, right, bottom = spec.text_rect
    xs = np.arange(left - width - reach, right + reach + step, step)
    ys = np.arange(top - height - reach, bottom + reach + step, step)
    grid = np.stack(np.meshgrid(xs, ys), axis=-1).reshape(-1, 2)
    places = np.vstack([preferred, grid])
    low = np.array(bounds[:2])
    high = np.maximum(np.array(bounds[2:]) - np.array(spec.size), low)
    return np.clip(places, low, high)


def _standing_cost(index: int, specs: Sequence[LabelSpec], places: np.ndarray) -> np.ndarray:
    """Cost each place by everything about it that does not depend on the other labels."""
    spec = specs[index]
    other_texts = [s.text_rect for j, s in enumerate(specs) if j != index]
    tags = [s.tag_rect for s in specs if s.tag_rect is not None]
    distance = np.hypot(*(places - np.array(spec.preferred)).T)
    return (
        _OTHER_TEXT_COST * _overlap(places, spec.size, other_texts)
        + _OWN_TEXT_COST * _overlap(places, spec.size, [spec.text_rect])
        + _TAG_COST * _overlap(places, spec.size, tags)
        + _DISTANCE_COST * spec.size[1] * distance
    )


def _overlap(places: np.ndarray, size: tuple[float, float], rects: Sequence[Rect]) -> np.ndarray:
    """Return, for a label at each place, the total area of ``rects`` it covers."""
    if not rects:
        return np.zeros(len(places))
    r = np.array(rects, dtype=float)
    x, y = places[:, :1], places[:, 1:]
    across = np.minimum(x + size[0], r[:, 2]) - np.maximum(x, r[:, 0])
    down = np.minimum(y + size[1], r[:, 3]) - np.maximum(y, r[:, 1])
    return (across.clip(0) * down.clip(0)).sum(axis=1)
