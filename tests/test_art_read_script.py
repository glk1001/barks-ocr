"""The script round the reading: cutting a page, the brief, and making ticked changes."""

import json
import re
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import art_read
import numpy as np
import pytest
from art_read import DrawnPage, Volume, apply, diff, find_cut, place_label, write_brief
from intspan import intspan
from PIL import Image

from barks_ocr.utils.art_read import Kind
from barks_ocr.utils.speech_reads import GROUPS_SUFFIX
from barks_ocr.utils.speech_replace import get_page_text
from barks_ocr.utils.tick_page import Card, Choice, Section, render_tick_page

TITLE = "The Custard Gun"


def _group(text: str, top: int, kind: str = "background", speaker: str = "none") -> dict:
    corners = [[10, top], [90, top], [90, top + 20], [10, top + 20]]
    group = {"panel_num": 1, "text_box": corners, "ai_text": text, "type": kind}
    return group | {"speaker": speaker}


@pytest.fixture
def volume(tmp_path: Path) -> Iterator[Volume]:
    """Return a volume of two pages, drawn and read, with one sign cut short on the second."""
    speech = tmp_path / "speech"
    speech.mkdir()
    pages = {
        "090": {"0": _group("FEATHERS", 100)},
        "091": {"0": _group("FEATHERS", 100), "1": _group("HI!", 300, "dialogue", "Donald")},
    }
    made = Volume(17, tmp_path / "vol")
    made.readings.mkdir(parents=True)
    drawn = {}
    for page, groups in pages.items():
        (speech / f"{page}{GROUPS_SUFFIX}").write_text(get_page_text({"groups": groups}))
        boxes = {k: [10, g["text_box"][0][1], 90, g["text_box"][2][1]] for k, g in groups.items()}
        drawn[page] = {"title": TITLE, "boxes": boxes}
        read = {
            k: {"t": g["ai_text"], "k": g["type"], "f": "-", "s": g["speaker"]}
            for k, g in groups.items()
        }
        if page == "091":
            read["0"]["t"], read["1"]["f"] = "FEATHER", "point"
        (made.readings / f"{page}.json").write_text(json.dumps({"boxes": read, "unboxed": ["Z"]}))
    made.drawn_file.write_text(json.dumps(drawn))
    with patch.object(art_read, "get_folder", return_value=speech):
        yield made


def test_a_page_is_cut_on_paper_between_the_boxes() -> None:
    gray = np.zeros((1000, 100), np.uint8)
    gray[520:530] = 255
    assert 520 <= find_cut(gray, []) < 530  # noqa: PLR2004
    assert not 455 < find_cut(gray, [(0, 500, 50, 560)]) < 568  # noqa: PLR2004


def test_a_number_is_drawn_off_the_lettering() -> None:
    gray = np.full((400, 400), 255, dtype=np.uint8)
    box = (100, 100, 200, 150)

    assert place_label(gray, box, 30, [box], 390)[1] < 100  # noqa: PLR2004
    above = (80, 50, 220, 95)
    label = place_label(gray, box, 30, [box, above], 390)
    assert label[1] >= 100  # noqa: PLR2004
    gray[100:200, 200:300] = 0
    assert place_label(gray, box, 30, [box, above], 390)[2] <= 100  # noqa: PLR2004


def test_a_sign_that_differs_is_shown_with_the_same_one_elsewhere(
    volume: Volume, capsys: pytest.CaptureFixture[str]
) -> None:
    diff(volume, intspan("91"), {Kind.WORDS})
    out = capsys.readouterr().out
    assert "words 091 g0: stored 'FEATHERS' | read 'FEATHER'" in out
    assert "elsewhere in the story: FEATHERS (page 090, panel 1)\n" in out
    assert "2 boxes: 1 words, 0 marks, 0 bold, 0 type, 0 speaker, 1 unboxed, 0 odd" in out


def test_nothing_is_compared_until_every_box_is_read(
    volume: Volume, capsys: pytest.CaptureFixture[str]
) -> None:
    (volume.readings / "091.json").write_text("{")
    (volume.readings / "090.json").unlink()
    with pytest.raises(SystemExit):
        diff(volume, None, set())
    out = capsys.readouterr().out
    assert "090: no reading" in out
    assert "091: not JSON" in out


def test_changes_are_written_only_when_asked_and_all_together(
    volume: Volume, capsys: pytest.CaptureFixture[str]
) -> None:
    def write_changes(after: str) -> None:
        changes = [
            {"at": "090 g0", "text": ["FEATHERS", "DOWN"]},
            {"at": "091 g0", "text": [after, "UP"], "ask": True},
            {"at": "091 g1", "text": ["HI", "HO"], "ask": True},
        ]
        volume.changes_file.write_text(json.dumps(changes))

    def words() -> list[str]:
        pages = [volume.load_groups(page) for page in ("090", "091")]
        return [group["ai_text"] for page in pages for group in page.values()]

    ticks = volume.folder / "ticks.txt"
    ticks.write_text("17/091 g0 yes\n17/091 g1 other -> HEY\n")
    with (
        patch.object(art_read, "ComicsDatabase"),
        patch.object(art_read, "get_title_from_volume_page", return_value=(TITLE, 1)),
    ):
        write_changes("NOT THERE")
        with pytest.raises(ValueError, match="091 g0"):
            apply(volume, ticks, write=True)
        assert words() == ["FEATHERS", "FEATHERS", "HI!"]
        write_changes("FEATHERS")
        apply(volume, ticks, write=False)
        assert words() == ["FEATHERS", "FEATHERS", "HI!"]
        apply(volume, ticks, write=True)
    assert words() == ["DOWN", "UP", "HI!"]
    assert "091 g1: FOR YOU TO DO, answered 'HEY'" in capsys.readouterr().out


def test_the_brief_is_filled_in_and_tells_nothing_of_the_steps_round_it(tmp_path: Path) -> None:
    volume = Volume(17, tmp_path)
    write_brief(volume, {page: DrawnPage(TITLE, {}) for page in ("090", "091", "140")})
    brief = (tmp_path / "brief.md").read_text(encoding="utf-8")
    assert brief.startswith("# Blind read")
    assert f"{tmp_path}/read/NNN.json" in brief
    assert f"check 17 --dir {tmp_path}" in brief
    assert "- pages 90-91,140: " in brief
    assert not re.search(r"\{[A-Z]+\}", brief)


def test_the_page_shows_bold_and_escapes_the_rest() -> None:
    picture = Image.new("RGB", (4, 4))
    lines = ["Stored: [b]BUY[/b] <NOW> &amp; [i]SAVE[/i]"]
    choices = [Choice("yes", "Yes, do it"), Choice("other", "Something else", asks=True)]
    card = Card("17/090 g10", "Page 090", picture, "A sign", lines, choices)
    sections = [Section("You decide", "Tick one.", [card]), Section("Not here", "", [])]
    page = render_tick_page("A title", "An intro", sections, "a-store")
    assert "Stored: <b>BUY</b> &lt;NOW&gt; &amp; SAVE" in page
    assert 'data-key="17/090 g10 yes">' in page
    assert 'data-key="17/090 g10 other" data-ask=1>' in page
    assert "You decide (1)" in page
    assert "Not here" not in page
    assert 'data-store="a-store"' in page
