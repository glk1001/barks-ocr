"""Splitting stored speech markup into runs for a PIL drawing."""

from barks_ocr.utils.speech_font import SPEECH_FONT_FILES, markup_lines


class TestMarkupLines:
    def test_plain_text_is_one_regular_run_per_line(self) -> None:
        assert markup_lines("HELLO,\nDONALD!") == [
            [("HELLO,", False, False)],
            [("DONALD!", False, False)],
        ]

    def test_emphasis_tags_set_the_face_and_are_not_drawn(self) -> None:
        assert markup_lines("I [b]ALSO[/b] [i]WANT[/i] IT!") == [
            [
                ("I ", False, False),
                ("ALSO", True, False),
                (" ", False, False),
                ("WANT", False, True),
                (" IT!", False, False),
            ]
        ]

    def test_emphasis_carries_across_a_line_break(self) -> None:
        assert markup_lines("[b]HOT DOGS\nAND[/b] BEANS!") == [
            [("HOT DOGS", True, False)],
            [("AND", True, False), (" BEANS!", False, False)],
        ]

    def test_nested_tags_give_bold_italic(self) -> None:
        assert markup_lines("[b][i]WOW[/i][/b]") == [[("WOW", True, True)]]

    def test_escapes_are_resolved_to_the_lettering(self) -> None:
        assert markup_lines("FEEDS &amp; SEEDS &bl;1&br;") == [
            [("FEEDS & SEEDS [1]", False, False)]
        ]

    def test_an_empty_line_has_no_runs(self) -> None:
        assert markup_lines("A\n\nB") == [[("A", False, False)], [], [("B", False, False)]]

    def test_every_face_has_a_font_file(self) -> None:
        assert all(path.is_file() for path in SPEECH_FONT_FILES.values())
