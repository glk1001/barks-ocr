"""Whether a balloon's foot is a trail of bubbles: a thought, whatever the group's type says.

A thought balloon has separate small bubbles running down from its foot where a speech
balloon has a pointed tail. The text cannot tell them apart -- NOW I'VE GOT TO GET A LADDER
QUICK! is as good either way -- so a thought stored as ``dialogue`` is found only by looking,
and nothing did: Vols. 15 to 18 passed every check with about 150 of them.

A bubble is a small shape in the balloon's own paper colour, smooth, near enough an ellipse,
and closed all round by an ink outline. The first of a trail lies against the balloon, which
is measured from the balloon's own edge and not from the text box, and the next is further
off and no bigger. A trail scores up to 1, and a single bubble up to ``LONE_BUBBLE``.

The score ranks, and never decides. An eye, a window pane or a button by a balloon is the
same shape, so every hit is for a person to look at.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

import cv2
import numpy as np

Rect = tuple[int, int, int, int]  # x0, y0, x1, y1

# How far round the text box the balloon and its trail are looked for: a trail runs down,
# or to a side, and hardly ever up.
REACH_SIDE = 170
REACH_UP = 60
REACH_DOWN = 230

PAPER_MIN = 170  # the darkest channel of a pixel that can be paper and not ink
PAPER_MIN_PIXELS = 50
PAPER_TOLERANCE = 28  # per channel, from the balloon's own paper colour
INK_MAX = 140  # the lightest channel of a pixel that can be outline
OUTLINE_REACH = 7  # pixels across; the outline is 2 or 3 thick and starts a pixel or two off

BUBBLE_AREA = (25, 5000)
BUBBLE_MAX_SIDE = 100
BUBBLE_ASPECT = (0.4, 2.8)
MIN_CONTOUR_POINTS = 6  # what an ellipse can be fitted to
MIN_BLOB_SCORE = 0.05

FOOT_REACH = 44.0  # pixels from the balloon's edge the first bubble can be
FOOT_NEAR = 20.0  # and within which it loses nothing for it
NEXT_REACH = 26.0  # pixels between the edges of one bubble and the next
NEXT_MAX_GROWTH = 1.35  # of the area: a trail gets smaller
LONE_BUBBLE = 0.4

# Measured 2026-12-24 on Vols. 15 to 18, all 8,112 balloons of them, once their types were
# put right: 93 percent of the thoughts score this or more, most of the rest having no
# balloon or, being wrongly typed the other way, a pointed tail.
MIN_TRAIL_SCORE = 0.3


@dataclass(frozen=True)
class Bubble:
    """One bubble-like shape near a balloon, in page coordinates."""

    x: float
    y: float
    area: int
    size: float  # the mean of its width and height
    score: float  # 0 to 1, how like a bubble it is
    gap: float  # from the balloon's edge


@dataclass(frozen=True)
class Trail:
    """The likeliest trail at a balloon's foot: its score and its first bubble."""

    score: float
    x: int
    y: int


def _ramp(value: float) -> float:
    return min(1.0, max(0.0, value))


def _shape_score(contour: np.ndarray, area: int, closed: float) -> float:
    """Score a shape from 0 to 1 for how like a drawn bubble it is."""
    drawn = cv2.contourArea(contour)
    full = drawn + cv2.arcLength(contour, closed=True) / 2 + 1  # to the pixels' outer edges
    hull = cv2.contourArea(cv2.convexHull(contour))
    if hull <= 0:
        return 0.0
    _, (side_a, side_b), _ = cv2.fitEllipse(contour)
    ellipse = math.pi / 4 * (side_a + 1) * (side_b + 1)
    _, (box_a, box_b), _ = cv2.minAreaRect(contour)
    roundness = min(side_a, side_b) / max(side_a, side_b, 1)
    return (
        _ramp((drawn / hull - 0.84) / 0.08)  # no dents
        * _ramp((0.30 - abs((full - 1) / ellipse - 1)) / 0.12)  # no corners
        * _ramp((0.96 - (full - 1) / ((box_a + 1) * (box_b + 1))) / 0.06)  # nor a window pane
        * _ramp((roundness - 0.28) / 0.17)  # not a sliver
        * _ramp((area / full - 0.80) / 0.12)  # nothing drawn inside it
        * _ramp((closed - 0.60) / 0.30)  # an outline all round
    )


def find_bubbles(page: np.ndarray, rect: Rect, other_text: Sequence[Rect] = ()) -> list[Bubble]:
    """Return the bubble-like shapes round a balloon.

    Args:
        page: The page image, height by width by three channels, in any channel order.
        rect: The balloon's text box: x0, y0, x1, y1.
        other_text: The page's other text boxes. The holes of letters are bubble-like, so
            nothing inside one counts.

    Returns:
        The shapes, nearest to the balloon first; none if the text is not on plain paper.

    """
    height, width = page.shape[:2]
    x0, y0, x1, y1 = max(0, rect[0]), max(0, rect[1]), min(width, rect[2]), min(height, rect[3])
    left, top = max(0, x0 - REACH_SIDE), max(0, y0 - REACH_UP)
    crop = page[top : min(height, y1 + REACH_DOWN), left : min(width, x1 + REACH_SIDE)]
    text = crop[y0 - top : y1 - top, x0 - left : x1 - left].reshape(-1, 3)
    text = text[text.min(axis=1) > PAPER_MIN] if len(text) else text
    if len(text) < PAPER_MIN_PIXELS:
        return []

    paper = np.median(text, axis=0)
    # Of whole channels at a time: taking the extreme along an axis is most of the work.
    is_paper = cv2.inRange(
        crop,
        np.clip(paper - PAPER_TOLERANCE + 1, 0, 255).astype(np.uint8),
        np.clip(paper + PAPER_TOLERANCE - 1, 0, 255).astype(np.uint8),
    )
    count, labels, stats, centres = cv2.connectedComponentsWithStats(is_paper, connectivity=4)
    in_text = np.bincount(
        labels[y0 - top : y1 - top, x0 - left : x1 - left].ravel(), minlength=count
    )
    in_text[0] = 0
    balloon = int(in_text.argmax())
    solid = _filled(labels == balloon)
    from_balloon = cv2.distanceTransform((~solid).astype(np.uint8), cv2.DIST_L2, 5)
    near_ink = cv2.dilate(
        cv2.inRange(crop, np.zeros(3, np.uint8), np.full(3, INK_MAX - 1, np.uint8)) // 255,
        cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (OUTLINE_REACH, OUTLINE_REACH)),
    )

    bubbles = []
    for label in range(1, count):
        x, y, w, h, area = (int(n) for n in stats[label])
        cx, cy = (float(n) for n in centres[label])
        on_edge = x == 0 or y == 0 or x + w == crop.shape[1] or y + h == crop.shape[0]
        if (
            label == balloon
            or on_edge
            or not BUBBLE_AREA[0] <= area <= BUBBLE_AREA[1]
            or max(w, h) >= BUBBLE_MAX_SIDE
            or not BUBBLE_ASPECT[0] < w / h < BUBBLE_ASPECT[1]
            or solid[int(cy), int(cx)]
            or any(
                bx0 <= cx + left <= bx1 and by0 <= cy + top <= by1
                for bx0, by0, bx1, by1 in other_text
            )
        ):
            continue
        shape = (labels[y : y + h, x : x + w] == label).astype(np.uint8)
        contours, _ = cv2.findContours(shape, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
        contour = np.asarray(max(contours, key=len))
        if len(contour) < MIN_CONTOUR_POINTS:
            continue
        closed = near_ink[y : y + h, x : x + w][contour[:, 0, 1], contour[:, 0, 0]].mean()
        score = _shape_score(contour, area, float(closed))
        if score > MIN_BLOB_SCORE:
            gap = float(from_balloon[y : y + h, x : x + w][shape > 0].min())
            bubbles.append(Bubble(cx + left, cy + top, area, (w + h) / 2, score, gap))
    return sorted(bubbles, key=lambda b: b.gap)


def _filled(balloon: np.ndarray) -> np.ndarray:
    """Return the balloon with its lettering filled in."""
    outside = np.pad((~balloon).astype(np.uint8), 1, constant_values=1)
    cv2.floodFill(outside, None, (0, 0), (2,))
    return outside[1:-1, 1:-1] != 2  # noqa: PLR2004 -- the value just filled with


def find_trail(bubbles: Sequence[Bubble]) -> Trail | None:
    """Return the likeliest trail among the shapes round a balloon.

    Args:
        bubbles: What ``find_bubbles`` returned.

    Returns:
        The best trail, or None if no shape is near enough to the balloon to start one.

    """
    best = None
    for first in bubbles:
        near = _ramp((FOOT_REACH - first.gap) / (FOOT_REACH - FOOT_NEAR))
        follow = max((_follows(first, other) for other in bubbles), default=0.0)
        score = first.score * near * (LONE_BUBBLE + (1 - LONE_BUBBLE) * follow)
        if score > 0 and (best is None or score > best.score):
            best = Trail(score, round(first.x), round(first.y))
    return best


def _follows(first: Bubble, other: Bubble) -> float:
    """Score from 0 to 1 how well one bubble carries on a trail from another."""
    apart = math.hypot(other.x - first.x, other.y - first.y)
    touching = (first.size + other.size) / 2
    if (
        other.gap <= first.gap + 3
        or other.area >= first.area * NEXT_MAX_GROWTH
        or apart <= touching * 0.8
    ):
        return 0.0
    return other.score * _ramp((touching + NEXT_REACH - apart) / 10)


def find_page_trails(
    page: np.ndarray, balloons: dict[str, Rect], text: Sequence[Rect] = ()
) -> dict[str, Trail]:
    """Return the trail at the foot of each balloon on a page that may have one.

    A trail near two balloons is given to the nearer alone.

    Args:
        page: The page image. See ``find_bubbles``.
        balloons: The text box of each balloon, by group id.
        text: Every text box on the page, the balloons' own included.

    Returns:
        The likeliest trail of each balloon, by group id; a balloon with none is left out.

    """
    found = {
        gid: find_bubbles(page, rect, [other for other in text if other != rect])
        for gid, rect in balloons.items()
    }
    nearest: dict[tuple[int, int], float] = {}
    for bubbles in found.values():
        for bubble in bubbles:
            key = (round(bubble.x), round(bubble.y))
            nearest[key] = min(bubble.gap, nearest.get(key, math.inf))
    trails = {}
    for gid, bubbles in found.items():
        own = [
            b for b in bubbles if b.gap <= nearest[round(b.x), round(b.y)] + 1 or b.gap > FOOT_REACH
        ]
        if trail := find_trail(own):
            trails[gid] = trail
    return trails
