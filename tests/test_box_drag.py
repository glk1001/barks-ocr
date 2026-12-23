"""Which part of a box a drag takes hold of, and what the drag makes of the box."""

import pytest

from barks_ocr.utils.box_drag import Box, get_sides_at, is_smaller_than, move_sides

BOX: Box = (100, 100, 300, 200)
SIZE = (1000.0, 800.0)
LEFT, TOP, RIGHT, BOTTOM = range(4)


@pytest.mark.parametrize(
    ("x", "y", "sides"),
    [
        (100, 100, {LEFT, TOP}),
        (307, 207, {RIGHT, BOTTOM}),
        (296, 104, {RIGHT, TOP}),
        (95, 150, {LEFT}),
        (305, 150, {RIGHT}),
        (200, 106, {TOP}),
        (200, 194, {BOTTOM}),
        (200, 150, set()),
        (85, 150, set()),
        (320, 90, set()),
    ],
)
def test_what_a_point_takes_hold_of(x: float, y: float, sides: set[int]) -> None:
    assert get_sides_at(BOX, x, y, corner_reach=14, side_reach=8) == sides


def test_a_small_box_can_still_be_moved() -> None:
    small: Box = (100, 100, 160, 112)
    assert not get_sides_at(small, 130, 106, corner_reach=14, side_reach=8)


def test_one_side_moves_by_itself() -> None:
    assert move_sides(BOX, frozenset({RIGHT}), 25, 40, SIZE) == (100, 100, 325, 200)


def test_a_corner_moves_two_sides() -> None:
    assert move_sides(BOX, frozenset({LEFT, BOTTOM}), -10, 20, SIZE) == (90, 100, 300, 220)


def test_a_side_taken_past_the_other_leaves_a_proper_box() -> None:
    assert move_sides(BOX, frozenset({LEFT}), 250, 0, SIZE) == (300, 100, 350, 200)


def test_a_side_stops_at_the_edge_of_the_image() -> None:
    assert move_sides(BOX, frozenset({RIGHT, BOTTOM}), 5000, 5000, SIZE) == (100, 100, 1000, 800)


def test_a_new_box_can_be_drawn_in_any_direction() -> None:
    corners = frozenset({RIGHT, BOTTOM})
    assert move_sides((50, 60, 50, 60), corners, -20, 30, SIZE) == (30, 60, 50, 90)


def test_thin_is_small_however_long() -> None:
    assert is_smaller_than((0, 0, 500, 5), 10)
    assert not is_smaller_than((0, 0, 10, 10), 10)
