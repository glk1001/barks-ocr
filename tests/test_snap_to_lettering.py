"""Fitting a roughly drawn box to the lettering inside a balloon."""

import cv2
import numpy as np
import pytest

from barks_ocr.utils.box_padding import HOUSE_PADDING_PX, snap_to_lettering

PAPER = 245
ART = 120
LETTER_LEFT, LETTER_TOP = 180, 170
LETTER_W, LETTER_H, LETTER_STEP, LINE_STEP = 16, 24, 24, 36
LETTERS = 8
LINES = 2
INK = (
    LETTER_LEFT,
    LETTER_TOP,
    LETTER_LEFT + (LETTERS - 1) * LETTER_STEP + LETTER_W,
    LETTER_TOP + LINE_STEP + LETTER_H,
)


def _corners(x0: int, y0: int, x1: int, y1: int) -> list[list[int]]:
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


@pytest.fixture
def page() -> np.ndarray:
    """Return a balloon of two lines of block letters, on a mid-grey ground."""
    image = np.full((400, 560), ART, np.uint8)
    centre = ((INK[0] + INK[2]) // 2, (INK[1] + INK[3]) // 2)
    cv2.ellipse(image, centre, (190, 100), 0, 0, 360, (PAPER,), -1)
    cv2.ellipse(image, centre, (190, 100), 0, 0, 360, (0,), 4)
    for line in range(LINES):
        for i in range(LETTERS):
            x, y = LETTER_LEFT + i * LETTER_STEP, LETTER_TOP + line * LINE_STEP
            image[y : y + LETTER_H, x : x + LETTER_W] = 0
    return image


@pytest.mark.parametrize(
    "drawn",
    [
        (INK[0] - 30, INK[1] - 25, INK[2] + 35, INK[3] + 20),  # well outside
        (INK[0] + 6, INK[1] + 5, INK[2] - 5, INK[3] - 6),  # cutting into every side
        (INK[0] - 7, INK[1] - 7, INK[2] + 7, INK[3] + 7),  # already right
    ],
)
def test_every_side_goes_to_the_house_padding(
    page: np.ndarray, drawn: tuple[int, int, int, int]
) -> None:
    pad = HOUSE_PADDING_PX
    expected = _corners(INK[0] - pad, INK[1] - pad, INK[2] + pad, INK[3] + pad)
    assert snap_to_lettering(page, _corners(*drawn), LINES) == expected


def test_a_box_with_no_lettering_is_refused(page: np.ndarray) -> None:
    assert snap_to_lettering(page, _corners(5, 5, 60, 45), 1) is None


def test_a_box_with_no_height_is_refused(page: np.ndarray) -> None:
    assert snap_to_lettering(page, _corners(200, 180, 300, 180), 1) is None
