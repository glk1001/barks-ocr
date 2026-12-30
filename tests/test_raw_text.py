"""Which raw OCR text counts as lettering that no group covers."""

import json
from pathlib import Path

from barks_ocr.utils.raw_text import RawPiece, find_unboxed, load_raw_pieces

PANELS = [[100, 300, 1000, 1000]]
BALLOON = (200.0, 400.0, 500.0, 500.0)


def _raw(text: str, confidence: float, x: int = 300) -> list:
    return [[x, 400, x + 100, 400, x + 100, 440, x, 440], text, text, confidence]


class TestLoadRawPieces:
    def test_a_page_with_no_file_is_not_a_page_with_no_text(self, tmp_path: Path) -> None:
        (tmp_path / "013.easyocr.json").write_text("[]")

        assert load_raw_pieces(tmp_path, "012") is None
        assert load_raw_pieces(tmp_path, "013") == []

    def test_only_words_read_with_confidence_count(self, tmp_path: Path) -> None:
        read = [_raw("REWARD", 0.9), _raw("POSTER", 0.5), _raw("OW!", 0.9), _raw("rrrrrr", 0.9)]
        (tmp_path / "012.easyocr.json").write_text(json.dumps(read))
        (tmp_path / "012.paddleocr.json").write_text(json.dumps([_raw("LAST CHANCE", 0.95, 700)]))

        assert load_raw_pieces(tmp_path, "012") == [
            RawPiece("REWARD", 350, 420),
            RawPiece("LAST CHANCE", 750, 420),
        ]


class TestFindUnboxed:
    def test_text_in_a_group_or_just_past_its_edge_is_covered(self) -> None:
        pieces = [RawPiece("INSIDE", 300, 450), RawPiece("EDGE", 510, 450)]

        assert find_unboxed(pieces, [BALLOON], PANELS) == []

    def test_text_in_a_panel_and_in_no_group_is_found(self) -> None:
        sign = RawPiece("REWARD", 800, 900)

        assert find_unboxed([RawPiece("INSIDE", 300, 450), sign], [BALLOON], PANELS) == [sign]

    def test_the_running_title_above_the_panels_is_left_out(self) -> None:
        assert find_unboxed([RawPiece("DONALD DUCK", 500, 250)], [BALLOON], PANELS) == []

    def test_a_raw_file_that_mostly_misses_the_boxes_is_out_of_date(self) -> None:
        moved = [RawPiece(f"LINE {i}", 800, 600 + 20 * i) for i in range(6)]

        assert find_unboxed(moved, [BALLOON], PANELS) is None

    def test_many_signs_on_a_page_of_many_balloons_are_not(self) -> None:
        signs = [RawPiece(f"SIGN {i}", 800, 600 + 20 * i) for i in range(6)]
        spoken = [RawPiece(f"WORD {i}", 300, 450) for i in range(20)]

        assert find_unboxed([*spoken, *signs], [BALLOON], PANELS) == signs
