"""Which proposed text corrections are open, and which of their words are new."""

from typing import Any

import pytest

from barks_ocr.utils.text_correction import get_text_correction, mark_changed_words


def _group(stored: str, proposed: str | None, **more: bool) -> dict[str, Any]:
    return {"ai_text": stored, "vision_corrected_text": proposed, **more}


class TestGetTextCorrection:
    def test_an_open_one(self) -> None:
        assert get_text_correction(_group("HELO", "HELLO")) == ("HELO", "HELLO")

    @pytest.mark.parametrize(
        "group",
        [
            _group("HELLO", None),
            _group("[b]HELLO[/b]", "HELLO"),
            _group("HELO", "HELLO", vision_text_reviewed=True),
        ],
        ids=["none proposed", "taken, with bold", "turned down"],
    )
    def test_nothing_to_decide(self, group: dict[str, Any]) -> None:
        assert get_text_correction(group) is None


class TestMarkChangedWords:
    @pytest.mark.parametrize(
        ("stored", "corrected", "expected"),
        [
            ("A BIG DAG", "A BIG DOG", "A BIG <DOG>"),
            ("A [b]BIG[/b] DOG", "A BIG DOG", "A BIG DOG"),
            ("A DOG", "A VERY BIG\nRED DOG", "A <VERY BIG>\n<RED> DOG"),
            ("A\nDOG", "A DOG", "A DOG"),
            ("", "NEW", "<NEW>"),
        ],
    )
    def test_the_words_not_in_the_stored_text(
        self, stored: str, corrected: str, expected: str
    ) -> None:
        assert mark_changed_words(stored, corrected, "<", ">") == expected
