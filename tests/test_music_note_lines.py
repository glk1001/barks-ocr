"""A line of only music notes is not a line of lettering when a balloon is measured.

The notes are drawn below the words and the text box is drawn round the words, so a
counted note line would make a rightly wrapped balloon read as too tightly packed.
"""

import pytest

from barks_ocr.tools.ocr_check import _implied_line_height, _page_median_line_height

BOX = [[0, 0], [200, 0], [200, 80], [0, 80]]
TWO_LINE_HEIGHT = 40


def _height(text: str) -> float | None:
    return _implied_line_height({"ai_text": text, "text_box": BOX, "type": "dialogue"})


@pytest.mark.parametrize("notes", ["♪", "♫ ♪", "♫♪", "♪ ♫\n♫"])
def test_note_lines_are_not_counted(notes: str) -> None:
    assert (
        _height(f"WE'RE OLD\nCOWHANDS\n{notes}")
        == _height("WE'RE OLD\nCOWHANDS")
        == TWO_LINE_HEIGHT
    )


def test_a_note_line_between_words_is_not_counted() -> None:
    assert _height("JINGLE BELLS!\n♫ ♫\nJINGLE BELLS!") == TWO_LINE_HEIGHT


def test_a_line_with_words_and_notes_is_counted() -> None:
    assert _height("LA LA\n♫ LA LA! ♪") == TWO_LINE_HEIGHT


def test_one_line_of_words_and_a_note_line_is_not_judged() -> None:
    assert _height("WAK!\n♪") is None


def test_a_balloon_with_a_note_line_does_not_move_the_page_median() -> None:
    plain = {str(i): {"ai_text": "ONE\nTWO", "text_box": BOX} for i in range(5)}
    tall = [[0, 0], [200, 0], [200, 400], [0, 400]]
    sung = {f"s{i}": {"ai_text": "LA\nLA\n♪", "text_box": tall} for i in range(20)}
    assert _page_median_line_height(plain | sung) == TWO_LINE_HEIGHT
