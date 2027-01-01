"""The changes a reading calls for: written once, ticked on a page, and made or refused."""

import json
from pathlib import Path
from typing import Any

import pytest

from barks_ocr.utils.art_changes import (
    Change,
    Tick,
    change_page,
    is_approved,
    load_changes,
    parse_ticks,
)

DAY = "2027-01-01"


def _group(text: str, top: int = 100, panel: int = 1, **more: object) -> dict[str, Any]:
    corners = [[10, top], [90, top], [90, top + 20], [10, top + 20]]
    group = {"panel_num": panel, "text_box": corners, "ai_text": text, "type": "dialogue"}
    return group | {"speaker": "Louie", "cap_colour": "green", **more}


def _load(tmp_path: Path, *entries: dict) -> list[Change]:
    file = tmp_path / "changes.json"
    file.write_text(json.dumps(entries), encoding="utf-8")
    return load_changes(file)


def _change(tmp_path: Path, group: dict, **entry: object) -> dict:
    changes = _load(tmp_path, {"at": "090 g0", **entry})
    return change_page({"0": group}, changes, (), DAY)["0"]


def test_words_change_where_they_are_and_nothing_else_does(tmp_path: Path) -> None:
    group = _group("A GOB RIGHT BETWEEN")
    changed = _change(tmp_path, group, text=["GOB RIGHT", "DOWN"])
    assert changed == group | {"ai_text": "A DOWN BETWEEN"}
    assert group["ai_text"] == "A GOB RIGHT BETWEEN"


@pytest.mark.parametrize("before", ["GAB", "O"])
def test_words_that_are_not_there_once_stop_it(tmp_path: Path, before: str) -> None:
    with pytest.raises(ValueError, match="is not there once"):
        _change(tmp_path, _group("GOOSE"), text=[before, "X"])


def test_a_new_type_and_speaker_are_reviewed_and_keep_what_they_were(tmp_path: Path) -> None:
    changed = _change(
        tmp_path,
        _group("HI"),
        type=["dialogue", "thought"],
        speaker=["Louie", "nephews"],
        cap=["green", None],
        identified_by=["balloon-tail"],
        note="Two trails.",
    )
    assert (changed["type"], changed["type_was"]) == ("thought", "dialogue")
    assert (changed["speaker"], changed["speaker_was"]) == ("nephews", "Louie")
    assert (changed["cap_colour"], changed["cap_colour_was"]) == (None, "green")
    assert changed["type_reviewed"]
    assert changed["speaker_reviewed"]
    assert changed["type_reviewed_date"] == changed["speaker_reviewed_date"] == DAY
    assert changed["speaker_confidence"] == "high"
    assert changed["identified_by"] == ["balloon-tail"]
    assert changed["vision_note"] == "Two trails."


def test_the_first_value_is_the_one_kept_and_going_back_to_it_keeps_none(tmp_path: Path) -> None:
    group = _group("HI", speaker_was="Huey")
    changed = _change(tmp_path, group, speaker=["Louie", "Dewey"], note="x")
    assert changed["speaker_was"] == "Huey"
    changed = _change(tmp_path, group, speaker=["Louie", "Huey"], note="x")
    assert "speaker_was" not in changed


@pytest.mark.parametrize(
    ("entry", "why"),
    [
        ({"speaker": ["Donald", "Huey"], "note": "x"}, "its speaker is 'Louie'"),
        ({"speaker": ["Louie", "Nobody"], "note": "x"}, "not a speaker of this story"),
        ({"type": ["dialogue", "speech"], "note": "x"}, "no such type"),
        ({"type": ["dialogue", "narration"], "note": "x"}, "go together"),
        ({"cap": ["green", "pink"]}, "no such cap"),
        ({"text": ["HI", "[b]HI"]}, "090 g0"),
        ({"text": ["HI", "HO"], "identified_by": ["a hunch"]}, "no such evidence"),
    ],
)
def test_what_the_speech_does_not_allow_is_refused(tmp_path: Path, entry: dict, why: str) -> None:
    with pytest.raises(ValueError, match=why):
        _change(tmp_path, _group("HI"), **entry)


def test_a_group_that_is_not_there_stops_it(tmp_path: Path) -> None:
    changes = _load(tmp_path, {"at": "090 g4", "text": ["A", "B"]})
    with pytest.raises(ValueError, match="no such group"):
        change_page({"0": _group("A")}, changes, (), DAY)


def _add(text: str, top: int) -> dict:
    sign = {"text": text, "box": [10, top, 50, top + 20], "note": "On the graph."}
    return {"at": "090 p1", "add": [sign]}


def test_lettering_is_added_in_reading_order_as_a_sign_that_is_reviewed(tmp_path: Path) -> None:
    groups = {"0": _group("ONE", 100), "1": _group("THREE", 500), "2": _group("FOUR", 50, 2)}
    changed = change_page(groups, _load(tmp_path, _add("TWO", 300)), (), DAY)
    assert [group["ai_text"] for group in changed.values()] == ["ONE", "TWO", "THREE", "FOUR"]
    assert list(changed) == ["0", "1", "2", "3"]
    sign = changed["1"]
    assert (sign["type"], sign["speaker"], sign["vision_added"]) == ("background", "none", True)
    assert sign["text_box"] == [[10, 300], [50, 300], [50, 320], [10, 320]]
    assert sign["type_reviewed"]
    assert sign["speaker_reviewed"]
    assert "acknowledged_issues" not in sign


def test_a_noise_is_added_as_one(tmp_path: Path) -> None:
    noise = {"text": "ZIP", "box": [10, 10, 50, 30], "note": "The second.", "type": "sound_effect"}
    groups = {"0": _group("LATER", 500)}
    changed = change_page(groups, _load(tmp_path, {"at": "164 p1", "add": [noise]}), (), DAY)
    assert [(g["ai_text"], g["type"]) for g in changed.values()] == [
        ("ZIP", "sound_effect"),
        ("LATER", "dialogue"),
    ]


def _split(*pieces: tuple[str, str]) -> dict:
    boxes = [[10 + 50 * i, 100, 50 + 50 * i, 120] for i in range(len(pieces))]
    split = [
        {"text": text, "box": box, "note": "Its own tail.", "speaker": speaker}
        for (text, speaker), box in zip(pieces, boxes, strict=True)
    ]
    return {"at": "090 g0", "split": split}


def test_a_group_of_two_balloons_is_split_in_place(tmp_path: Path) -> None:
    groups = {"0": _group("[b]YOU![/b]\nBUT HOW?"), "1": _group("LATER", 500)}
    pieces = _split(("[b]YOU![/b]", "Dewey"), ("BUT\nHOW?", "Louie"))
    changed = change_page(groups, _load(tmp_path, pieces), (), DAY)
    assert [(g["ai_text"], g["speaker"], g["type"]) for g in changed.values()] == [
        ("[b]YOU![/b]", "Dewey", "dialogue"),
        ("BUT\nHOW?", "Louie", "dialogue"),
        ("LATER", "Louie", "dialogue"),
    ]
    assert changed["0"]["identified_by"] == ["balloon-tail"]


def test_a_split_keeps_every_word_and_names_who_says_it(tmp_path: Path) -> None:
    groups = {"0": _group("YOU! BUT HOW?")}
    lost = _load(tmp_path, _split(("YOU!", "Dewey"), ("HOW?", "Louie")))
    with pytest.raises(ValueError, match="do not make up"):
        change_page(groups, lost, (), DAY)
    with pytest.raises(ValueError, match="each with its speaker"):
        _load(tmp_path, _split(("YOU!", "Dewey"), ("BUT HOW?", "none")))
    with pytest.raises(ValueError, match="or is split"):
        _load(tmp_path, _split(("YOU!", "Dewey"), ("BUT HOW?", "Huey")) | {"text": ["A", "B"]})


def test_a_label_of_one_letter_is_marked_as_right(tmp_path: Path) -> None:
    changed = change_page({}, _load(tmp_path, _add("a", 300)), (), DAY)
    assert changed["0"]["acknowledged_issues"] == ["short_text"]


def test_a_change_on_a_page_is_by_the_numbers_it_had(tmp_path: Path) -> None:
    groups = {"0": _group("ONE", 100), "1": _group("THREE", 500)}
    changes = _load(tmp_path, _add("TWO", 300), {"at": "090 g1", "text": ["THREE", "3"]})
    changed = change_page(groups, changes, (), DAY)
    assert [group["ai_text"] for group in changed.values()] == ["ONE", "TWO", "3"]


def test_adding_to_a_page_out_of_order_would_move_others(tmp_path: Path) -> None:
    groups = {"0": _group("TWO", 500), "1": _group("ONE", 100)}
    with pytest.raises(ValueError, match="not in reading order"):
        change_page(groups, _load(tmp_path, _add("X", 300)), (), DAY)


@pytest.mark.parametrize(
    "entry",
    [
        {"at": "90 g1", "text": ["A", "B"]},
        {"at": "090 g1"},
        {"at": "090 g1", "text": ["A", "A"]},
        {"at": "090 g1", "text": ["A"]},
        {"at": "090 g1", "words": ["A", "B"]},
        {"at": "090 g1", "speaker": ["Huey", "Dewey"]},
        {"at": "090 p1", "text": ["A", "B"]},
        {"at": "090 g1", "add": [{"text": "A", "box": [1, 1, 2, 2], "note": ""}]},
        {"at": "090 p1", "add": [{"text": "A", "box": [2, 1, 1, 2], "note": ""}]},
    ],
)
def test_an_entry_that_says_nothing_clear_is_refused(tmp_path: Path, entry: dict) -> None:
    with pytest.raises(ValueError, match=r"090? [gp]1"):
        _load(tmp_path, entry)


def test_two_entries_at_one_place_are_refused(tmp_path: Path) -> None:
    entry = {"at": "090 g1", "text": ["A", "B"]}
    with pytest.raises(ValueError, match="more than one entry"):
        _load(tmp_path, entry, entry)


@pytest.fixture
def changes(tmp_path: Path) -> list[Change]:
    """Return one change to make unless ticked, and two to make only if ticked."""
    asked = {"at": "016 g11", "text": ["A", "B"], "ask": True}
    return _load(tmp_path, {"at": "090 g10", "text": ["A", "B"]}, asked, _add("A", 9) | {"ask": 1})


def test_the_pasted_list_says_what_is_made(changes: list[Change]) -> None:
    def made(*lines: str) -> list[str]:
        ticks = parse_ticks(lines, 17, changes)
        return [change.key for change in changes if is_approved(change, ticks)]

    assert made() == ["090 g10"]
    assert made("17/090 g10 wrong", "") == []
    assert made("17/016 g11 yes  (Yes, do it)", "17/090 p1 sign yes") == [
        "090 g10",
        "016 g11",
        "090 p1 sign",
    ]
    assert made("17/090 p1 sign other -> VITAMINS") == ["090 g10"]


def test_what_was_typed_is_kept(changes: list[Change]) -> None:
    ticks = parse_ticks(["17/090 p1 sign other -> A -> B (or C)"], 17, changes)
    assert ticks == {"090 p1 sign": Tick("other", "A -> B (or C)")}


@pytest.mark.parametrize(
    "line",
    ["16/090 g10 wrong", "17/090 g11 wrong", "17/090 g10 yes", "17/016 g11 wrong", "hello"],
)
def test_a_line_from_another_page_is_refused(changes: list[Change], line: str) -> None:
    with pytest.raises(ValueError, match="not a line of this page"):
        parse_ticks([line], 17, changes)


def test_a_thing_ticked_both_ways_is_refused(changes: list[Change]) -> None:
    with pytest.raises(ValueError, match="ticked twice"):
        parse_ticks(["17/016 g11 yes", "17/016 g11 other"], 17, changes)
