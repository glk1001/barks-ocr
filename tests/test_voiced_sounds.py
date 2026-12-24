"""A voice typed as a sound effect, told by its words and by a balloon on made-up pages."""

# cspell:words CHOOF GAZAZZ SCREEECH TWEETLE FWEE TEETLE FWEET

import cv2
import numpy as np
import pytest

from barks_ocr.utils.bubble_trails import Rect
from barks_ocr.utils.voiced_sounds import find_cry, is_in_balloon, is_instrument

PAPER = (248, 242, 226)
SKY = (176, 216, 224)
INK = (0, 0, 0)
TEXT: Rect = (330, 230, 550, 290)


def make_page(background: tuple[int, int, int] = SKY) -> np.ndarray:
    """Return a page of one colour, with room round the lettering for a balloon."""
    return np.full((900, 1300, 3), background, np.uint8)


def draw_lettering(page: np.ndarray) -> None:
    cv2.putText(page, "HMM! HMM!", (338, 272), cv2.FONT_HERSHEY_SIMPLEX, 1.2, INK, 4)


def draw_balloon(page: np.ndarray, colour: tuple[int, int, int] = PAPER) -> None:
    cv2.ellipse(page, (440, 260), (150, 70), 0, 0, 360, colour, -1)
    cv2.ellipse(page, (440, 260), (150, 70), 0, 0, 360, INK, 3)


class TestFindCry:
    @pytest.mark.parametrize(
        ("text", "word"),
        [
            ("OOPS!", "OOPS"),
            ("COCKADOODLE\nDOO!", "COCKADOODLE"),
            ("[b]YE-E-OW![/b]", "YE-E-OW"),
            ("KA-CHOOF!", "KA-CHOOF"),
            ("HEE\nHEE\nHEE", "HEE"),
            ("BAM! OW!", "OW"),
            ("GAZAZZ!", "GAZAZZ"),
        ],
    )
    def test_a_cry_is_a_voice_whoever_makes_it(self, text: str, word: str) -> None:
        assert find_cry(text, "none") == word
        assert find_cry(text, "Donald") == word

    @pytest.mark.parametrize("text", ["ROAR!", "RRRR", "SNORT", "SCREEECH"])
    def test_an_engines_word_is_a_voice_only_if_somebody_makes_it(self, text: str) -> None:
        assert find_cry(text, "other:the bear")
        assert find_cry(text, "none") is None
        assert find_cry(text, "") is None

    @pytest.mark.parametrize("text", ["BAM!", "CRAK", "KNOCK! KNOCK!", "ZOW", "HONK", "WOOSH"])
    def test_a_noise_is_not_a_cry(self, text: str) -> None:
        assert find_cry(text, "Donald") is None

    @pytest.mark.parametrize(
        "text", ["TWEE TWEETLE", "FEE\nFWEE\nFWEE!", "TEETLE\nTOOT", "TA-RA TA-RA", "FWEET!"]
    )
    def test_instrument_notes_are_left_alone(self, text: str) -> None:
        assert is_instrument(text)
        assert find_cry(text, "Donald") is None


class TestIsInBalloon:
    def test_lettering_in_a_balloon(self) -> None:
        page = make_page()
        draw_balloon(page)
        draw_lettering(page)

        assert is_in_balloon(page, TEXT)

    def test_bare_lettering_on_the_sky(self) -> None:
        page = make_page()
        draw_lettering(page)

        assert not is_in_balloon(page, TEXT)

    def test_bare_lettering_on_a_cream_page(self) -> None:
        page = make_page(PAPER)
        draw_lettering(page)

        assert not is_in_balloon(page, TEXT)

    def test_a_panel_with_a_cream_background_is_too_big(self) -> None:
        page = make_page()
        cv2.rectangle(page, (120, 60), (780, 520), PAPER, -1)
        cv2.rectangle(page, (120, 60), (780, 520), INK, 3)
        draw_lettering(page)

        assert not is_in_balloon(page, TEXT)

    def test_a_balloon_shape_in_the_skys_colour_is_not_paper(self) -> None:
        page = make_page(PAPER)
        draw_balloon(page, SKY)
        draw_lettering(page)

        assert not is_in_balloon(page, TEXT)

    def test_a_balloon_at_the_pages_corner(self) -> None:
        page = make_page()
        draw_balloon(page)
        draw_lettering(page)
        shifted = page[180:, 280:]

        assert is_in_balloon(shifted, (TEXT[0] - 280, TEXT[1] - 180, TEXT[2] - 280, TEXT[3] - 180))
