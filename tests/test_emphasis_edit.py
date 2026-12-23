"""Carrying emphasis over to a corrected text, and switching bold on and off."""

import pytest

from barks_ocr.utils.emphasis_edit import carry_emphasis, toggle_bold


class TestCarryEmphasis:
    @pytest.mark.parametrize(
        ("stored", "corrected", "expected"),
        [
            ("HELO THERE", "HELLO THERE", "HELLO THERE"),
            ("A [b]BIG[/b] DAG", "A BIG DOG", "A [b]BIG[/b] DOG"),
            ("A [b]BOG[/b] DOG", "A BIG DOG", "A [b]BIG[/b] DOG"),
            ("[b]WOW[/b] YES", "OH WOW YES", "OH [b]WOW[/b] YES"),
            ("NO [b]WOW[/b]", "NO WOW!", "NO [b]WOW[/b]!"),
            ("[b]HOT\nDGS[/b]", "HOT\nDOGS", "[b]HOT\nDOGS[/b]"),
            ("[i]THAT [b]BIG[/b] DAY[/i]", "THAT BIG DAY", "[i]THAT [b]BIG[/b] DAY[/i]"),
            ("[b]GONE[/b] HOME", "HOME", "HOME"),
            ("[b]ALL[/b]", "", ""),
            ("", "NEW", "NEW"),
        ],
    )
    def test_the_same_words_keep_it(self, stored: str, corrected: str, expected: str) -> None:
        assert carry_emphasis(stored, corrected) == expected

    def test_a_correction_with_its_own_tags_is_taken_as_it_is(self) -> None:
        assert carry_emphasis("[b]A[/b] B", "A [b]B[/b]") == "A [b]B[/b]"


class TestToggleBold:
    def test_a_selection_goes_bold_and_back(self) -> None:
        text, start, end = toggle_bold("A BIG DOG", 2, 5)

        assert text == "A [b]BIG[/b] DOG"
        assert text[start:end] == "BIG"
        assert toggle_bold(text, start, end) == ("A BIG DOG", 2, 5)

    def test_a_selection_made_backwards(self) -> None:
        assert toggle_bold("A BIG DOG", 5, 2)[0] == "A [b]BIG[/b] DOG"

    def test_no_selection_is_the_word_at_the_cursor(self) -> None:
        text, start, _end = toggle_bold("A BIG! DOG", 3, 3)

        assert text == "A [b]BIG![/b] DOG"
        assert toggle_bold(text, start, start)[0] == "A BIG! DOG"

    def test_no_word_at_the_cursor_changes_nothing(self) -> None:
        assert toggle_bold("A  B", 2, 2) == ("A  B", 2, 2)
