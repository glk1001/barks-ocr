"""Lettering the raw OCR read that no group's box covers.

The missed-text audit compares a page's groups with what the vision pass listed, so
lettering the pass did not list either is invisible to it. The raw OCR files are a second
witness, made before any pass, and know nothing of either. Of 135 groups with four or more
letters that a review had to add, the raw OCR had seen 74 (measured 2026-12-30).

A raw file is as old as the OCR run. Where a page was restored again since, its text no
longer sits where the art has it, so most of it falls outside the groups' boxes: such a
page is reported as out of date and not as twenty missed balloons.
"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

RAW_ENGINES = ("easyocr", "paddleocr")

MIN_LETTERS = 4
MIN_CONFIDENCE = 0.8
BOX_SLACK = 15  # pixels a group's box is grown by, each side
# Text lower-case for the most part is texture read as letters: `rrrrrr`.
MAX_LOWER_SHARE = 0.5
# More pieces than this outside the boxes, and more than this share of them, is a raw
# file made from another version of the page.
STALE_MIN_PIECES = 6
STALE_MIN_SHARE = 0.3

Rect = tuple[float, float, float, float]  # x0, y0, x1, y1


@dataclass(frozen=True)
class RawPiece:
    """One piece of text the raw OCR read, and the middle of it."""

    text: str
    x: float
    y: float


def load_raw_pieces(raw_dir: Path, page: str) -> list[RawPiece] | None:
    """Return the text worth asking about on a page: real words, read with confidence.

    Args:
        raw_dir: The volume's raw OCR directory.
        page: The page's three digits.

    Returns:
        The pieces from every engine's file, or None when the page has no file.

    """
    files = [f for engine in RAW_ENGINES if (f := raw_dir / f"{page}.{engine}.json").is_file()]
    if not files:
        return None
    pieces = []
    for file in files:
        for corners, text, *_, confidence in json.loads(file.read_text(encoding="utf-8")):
            letters = re.sub(r"[^A-Za-z]", "", text)
            if len(letters) < MIN_LETTERS or confidence < MIN_CONFIDENCE:
                continue
            if sum(c.islower() for c in letters) >= len(letters) * MAX_LOWER_SHARE:
                continue
            xs, ys = corners[0::2], corners[1::2]
            pieces.append(RawPiece(text, sum(xs) / len(xs), sum(ys) / len(ys)))
    return pieces


def find_unboxed(
    pieces: Sequence[RawPiece], boxes: Sequence[Rect], panels: Sequence[Sequence[int]]
) -> list[RawPiece] | None:
    """Return the pieces inside a panel that no group's box covers.

    Outside the panels there is only the running title, printed on every page.

    Args:
        pieces: The page's raw text.
        boxes: Each group's box: x0, y0, x1, y1.
        panels: The page's panel boxes, each ``[x, y, w, h]``.

    Returns:
        The pieces, or None when the raw file is out of date and they mean nothing.

    """

    def is_in(piece: RawPiece, rect: Rect, slack: float = 0) -> bool:
        x0, y0, x1, y1 = rect
        in_x = x0 - slack <= piece.x <= x1 + slack
        return in_x and y0 - slack <= piece.y <= y1 + slack

    rects = [(x, y, x + w, y + h) for x, y, w, h in panels]
    in_panels = [p for p in pieces if any(is_in(p, rect) for rect in rects)]
    unboxed = [p for p in in_panels if not any(is_in(p, box, BOX_SLACK) for box in boxes)]
    if len(unboxed) >= STALE_MIN_PIECES and len(unboxed) >= len(in_panels) * STALE_MIN_SHARE:
        return None
    return unboxed
