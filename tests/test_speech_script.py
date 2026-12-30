"""Tests for `speech_script`: the order a page's lines are written in."""

from pathlib import Path
from typing import Any

from barks_fantagraphics.barks_titles import Titles
from barks_fantagraphics.speech_groupers import OcrTypes, SpeechPageGroup, SpeechText

from barks_ocr.tools.speech_script import _format_reader, _page_lines


def _group(panel_num: int, x: int, y: int, text: str, **extra: int) -> dict[str, Any]:
    return {
        "panel_num": panel_num,
        "text_box": [[x, y], [x + 200, y], [x + 200, y + 60], [x, y + 60]],
        "ai_text": text,
        "type": "dialogue",
        **extra,
    }


def _page(*groups: dict[str, Any]) -> SpeechPageGroup:
    by_id = {str(i): group for i, group in enumerate(groups)}
    return SpeechPageGroup(
        fanta_vol=3,
        title=Titles.TAMING_THE_RAPIDS,
        ocr_index=OcrTypes.EASYOCR,
        fanta_page="085",
        comic_page="2",
        speech_groups={
            group_id: SpeechText.from_stored(
                group_id=group_id,
                panel_num=group["panel_num"],
                stored_text=group["ai_text"],
                type_=group["type"],
                text_box=group["text_box"],
            )
            for group_id, group in by_id.items()
        },
        speech_page_json={"groups": by_id},
        ocr_prelim_groups_json_file=Path("unused.json"),
    )


def _texts(page: SpeechPageGroup) -> list[str]:
    return [line.text for line in _page_lines(page)]


def test_lines_go_by_panel_then_down_then_across() -> None:
    page = _page(
        _group(-1, 0, 0, "nowhere"),
        _group(2, 0, 0, "next panel"),
        _group(1, 0, 500, "below"),
        _group(1, 600, 110, "right"),
        _group(1, 0, 130, "left"),
    )

    assert _texts(page) == ["left", "right", "below", "next panel", "nowhere"]


def test_a_place_given_by_hand_comes_before_position() -> None:
    page = _page(
        _group(1, 600, 100, "balloon"),
        _group(1, 0, 400, "caption", order_in_panel=1),
    )

    assert _texts(page) == ["caption", "balloon"]


def test_the_reader_gets_one_plain_line_per_group() -> None:
    lines = _page_lines(_page(_group(2, 0, 0, "[b]OH,[/b]\nNO!")))

    out = _format_reader("Taming the Rapids", 3, OcrTypes.EASYOCR, lines).splitlines()

    assert out[-1] == "085 p2 g0 | - [dialogue] | OH, / NO!"  # `-`: no speaker yet
    assert out[1].startswith("# tagged cast")
