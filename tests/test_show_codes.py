"""The kivy editor's "Show Codes" text, there and back."""

import pytest

from barks_ocr.utils.show_codes import read_codes, show_codes


class TestShowCodes:
    def test_the_unseen_and_the_non_ascii_are_escaped(self) -> None:
        assert show_codes("WAIT\u2014NO\nCO\u00adZY") == "WAIT\\u2014NO\nCO\\xadZY"

    @pytest.mark.parametrize(
        "text",
        [
            "",
            "PLAIN\nTEXT",
            "CAF\u00c9 \u2014 \u266a",
            "\U0001f986",
            "A\\nB",
            "\\",
            "\\\\u2014",
            "\t\r",
        ],
    )
    def test_reading_gives_back_what_was_shown(self, text: str) -> None:
        assert read_codes(show_codes(text)) == text


class TestReadCodes:
    @pytest.mark.parametrize("typed", ["CAF\u00c9", "WAIT \u2014 NO", "\u201cHI\u201d", "\u266a"])
    def test_typed_characters_are_themselves(self, typed: str) -> None:
        assert read_codes(typed) == typed

    @pytest.mark.parametrize("typed", ["A\\", "A\\u", "A\\u201", "A\\x", "A\\q", "\\U00110000"])
    def test_a_backslash_that_starts_no_escape_is_a_backslash(self, typed: str) -> None:
        assert read_codes(typed) == typed

    def test_a_typed_escape_is_read(self) -> None:
        assert read_codes("NO\\u2014\\xc9") == "NO\u2014\u00c9"
