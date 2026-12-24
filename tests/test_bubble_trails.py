"""A trail of bubbles at a balloon's foot, told from a pointed tail on made-up pages."""

import cv2
import numpy as np

from barks_ocr.utils.bubble_trails import MIN_TRAIL_SCORE, Rect, find_page_trails

PAPER = (248, 242, 226)
SKY = (176, 216, 224)
INK = (0, 0, 0)
TEXT: Rect = (240, 130, 460, 190)


def make_page() -> np.ndarray:
    """Return a sky with one balloon on it, and some lettering in the balloon."""
    page = np.full((600, 900, 3), SKY, np.uint8)
    draw_oval(page, (350, 160), (150, 60))
    cv2.putText(page, "OH, OH!", (250, 175), cv2.FONT_HERSHEY_SIMPLEX, 1.5, INK, 4)
    return page


def draw_oval(page: np.ndarray, centre: tuple[int, int], axes: tuple[int, int]) -> None:
    cv2.ellipse(page, centre, axes, 0, 0, 360, PAPER, -1)
    cv2.ellipse(page, centre, axes, 0, 0, 360, INK, 3)


def draw_trail(page: np.ndarray, x: int, y: int) -> None:
    for down, radius in ((0, 13), (32, 9), (56, 6)):
        draw_oval(page, (x, y + down), (radius + 3, radius))


def has_trail(page: np.ndarray, text: Rect = TEXT) -> bool:
    trail = find_page_trails(page, {"0": text}, [text]).get("0")
    return trail is not None and trail.score >= MIN_TRAIL_SCORE


class TestFindPageTrails:
    def test_bubbles_running_down_from_the_foot_are_a_trail(self) -> None:
        page = make_page()
        draw_trail(page, 350, 240)

        trail = find_page_trails(page, {"0": TEXT}, [TEXT])["0"]

        assert trail.score > 0.9  # noqa: PLR2004
        assert abs(trail.x - 350) <= 1
        assert abs(trail.y - 240) <= 1

    def test_a_pointed_tail_is_not_a_trail(self) -> None:
        page = make_page()
        tail = np.array([[330, 215], [350, 290], [360, 215]])
        cv2.fillPoly(page, [tail], PAPER)
        cv2.polylines(page, [tail], isClosed=False, color=INK, thickness=3)

        assert not has_trail(page)

    def test_the_holes_of_the_balloons_own_letters_are_not_a_trail(self) -> None:
        assert not has_trail(make_page())

    def test_window_panes_are_not_a_trail(self) -> None:
        page = make_page()
        for top in (232, 262, 292):
            cv2.rectangle(page, (340, top), (366, top + 26), PAPER, -1)
            cv2.rectangle(page, (340, top), (366, top + 26), INK, 3)

        assert not has_trail(page)

    def test_a_shape_with_no_outline_is_not_a_bubble(self) -> None:
        page = make_page()
        cv2.ellipse(page, (350, 240), (16, 13), 0, 0, 360, PAPER, -1)

        assert not has_trail(page)

    def test_a_trail_out_of_reach_is_another_balloons(self) -> None:
        page = make_page()
        draw_trail(page, 350, 310)

        assert not has_trail(page)

    def test_a_trail_between_two_balloons_goes_to_the_nearer(self) -> None:
        page = make_page()
        draw_oval(page, (680, 200), (150, 60))
        other: Rect = (570, 170, 790, 230)
        draw_trail(page, 480, 230)

        trails = find_page_trails(page, {"0": TEXT, "1": other}, [TEXT, other])

        assert trails["0"].score >= MIN_TRAIL_SCORE
        assert "1" not in trails or trails["1"].score < MIN_TRAIL_SCORE

    def test_lettering_that_is_not_on_paper_has_none(self) -> None:
        page = np.full((600, 900, 3), INK, np.uint8)

        assert find_page_trails(page, {"0": TEXT}, [TEXT]) == {}
