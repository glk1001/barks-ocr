"""What a Mark OK remembers, and when it lapses."""

import copy

import pytest

from barks_ocr.utils.group_checks import (
    ACKNOWLEDGED_FOR_KEY,
    ACKNOWLEDGED_ISSUES_KEY,
    BOX_MOVE_TOLERANCE,
    BOX_OUTSIDE_PANEL_ISSUE,
    DISMISSABLE_ISSUE_TYPES,
    PANEL_HAS_NO_TEXT_ISSUE,
    SELF_NAMED_OK_ISSUE,
    TEXT_NEVER_FITS_ISSUE,
    acknowledged_issues,
    is_acknowledged,
    lapsed_issues,
    set_acknowledged,
    was_ever_acknowledged,
    with_dash_fixes,
    with_text_fixed,
)

DOT = "dot_at_end_of_sentence"


def _group(**changes: object) -> dict:
    return {
        "ai_text": "GET OFF\nMY LAWN. NOW!",
        "text_box": [[100, 100], [300, 100], [300, 200], [100, 200]],
        "panel_num": 2,
        "speaker": "Donald",
        "notes": "",
    } | changes


def _marked(*issues: str, **changes: object) -> dict:
    group = _group(**changes)
    set_acknowledged(group, list(issues))
    return group


def _moved(by: int) -> list[list[int]]:
    return [[x + by, y] for x, y in _group()["text_box"]]


def test_a_mark_lapses_when_the_text_changes() -> None:
    group = _marked(DOT)
    assert is_acknowledged(group, DOT)
    group["ai_text"] = "GET OFF\nMY LAWN. SOON!"
    assert not is_acknowledged(group, DOT)
    assert lapsed_issues(group) == [DOT]


@pytest.mark.parametrize(
    "text", ["GET [b]OFF[/b]\nMY LAWN. NOW!", "GET OFF MY\nLAWN. NOW!", "GET OFF MY LAWN. NOW!"]
)
def test_emphasis_and_line_breaks_are_not_a_change(text: str) -> None:
    group = _marked(DOT)
    group["ai_text"] = text
    assert is_acknowledged(group, DOT)


def test_a_word_joined_up_at_a_soft_hyphen_is_not_a_change() -> None:
    group = _marked(DOT, ai_text="A SPEED\u00ad\nBOAT. NOW!")
    group["ai_text"] = "A SPEEDBOAT. NOW!"
    assert is_acknowledged(group, DOT)


def test_a_mark_that_recorded_nothing_holds_whatever_changes() -> None:
    group = _group(**{ACKNOWLEDGED_ISSUES_KEY: [DOT, "dash_wrong_space"]})
    group["ai_text"] = "SOMETHING ELSE."
    assert is_acknowledged(group, DOT)
    assert is_acknowledged(group, "em_dash_spacing")


@pytest.mark.parametrize("issue", [TEXT_NEVER_FITS_ISSUE, BOX_OUTSIDE_PANEL_ISSUE])
def test_a_box_mark_lapses_when_the_box_moves_far(issue: str) -> None:
    group = _marked(issue)
    group["text_box"] = _moved(BOX_MOVE_TOLERANCE)
    assert is_acknowledged(group, issue)
    group["text_box"] = _moved(BOX_MOVE_TOLERANCE + 1)
    assert not is_acknowledged(group, issue)


def test_small_moves_add_up() -> None:
    group = _marked(TEXT_NEVER_FITS_ISSUE)
    for by in (15, 30):
        group["text_box"] = _moved(by)
    assert not is_acknowledged(group, TEXT_NEVER_FITS_ISSUE)


def test_a_text_mark_does_not_mind_where_the_box_is() -> None:
    group = _marked(DOT)
    group["text_box"] = _moved(500)
    assert is_acknowledged(group, DOT)


@pytest.mark.parametrize(
    ("issue", "field", "value"),
    [
        (BOX_OUTSIDE_PANEL_ISSUE, "panel_num", 3),
        (SELF_NAMED_OK_ISSUE, "speaker", "Scrooge"),
        ("page_number_notes", "notes", "The page number is boxed."),
        ("invalid_type", "type", "caption"),
        ("whitespace", "ai_text", "GET OFF\nMY  LAWN. NOW!"),
    ],
)
def test_each_mark_minds_what_it_judged(issue: str, field: str, value: object) -> None:
    group = _marked(issue)
    group[field] = value
    assert lapsed_issues(group) == [issue]


def test_a_panel_with_no_text_is_not_about_the_group() -> None:
    group = _marked(PANEL_HAS_NO_TEXT_ISSUE)
    assert ACKNOWLEDGED_FOR_KEY not in group
    group["ai_text"], group["text_box"] = "ANOTHER!", _moved(400)
    assert is_acknowledged(group, PANEL_HAS_NO_TEXT_ISSUE)


def test_every_issue_can_be_marked() -> None:
    group = _marked(*DISMISSABLE_ISSUE_TYPES)
    assert acknowledged_issues(group) == list(DISMISSABLE_ISSUE_TYPES)


class TestSave:
    def test_a_mark_that_holds_is_not_taken_again(self) -> None:
        group = _marked(DOT)
        was = copy.deepcopy(group[ACKNOWLEDGED_FOR_KEY][DOT])
        group["ai_text"] = "GET [b]OFF[/b] MY LAWN. NOW!"
        group[ACKNOWLEDGED_ISSUES_KEY].append("short_text")
        set_acknowledged(group, [DOT, "short_text", "double_hyphen"])
        assert group[ACKNOWLEDGED_FOR_KEY][DOT] == was
        assert "short_text" not in group[ACKNOWLEDGED_FOR_KEY]
        assert "double_hyphen" in group[ACKNOWLEDGED_FOR_KEY]

    def test_a_lapsed_mark_saved_again_is_for_the_new_text(self) -> None:
        group = _marked(DOT)
        group["ai_text"] = "ANOTHER. TEXT!"
        set_acknowledged(group, [DOT])
        assert is_acknowledged(group, DOT)

    def test_clearing_the_last_leaves_no_trace(self) -> None:
        group = _marked(DOT)
        set_acknowledged(group, [])
        assert group == _group()

    def test_the_mark_is_for_what_is_on_screen(self) -> None:
        group = _group()
        set_acknowledged(group, [DOT], group | {"ai_text": "TYPED. NOT SAVED!"})
        assert not is_acknowledged(group, DOT)
        group["ai_text"] = "TYPED. NOT SAVED!"
        assert is_acknowledged(group, DOT)


class TestFixers:
    def test_a_lapsed_mark_still_keeps_the_dash_fixer_off(self) -> None:
        group = _marked("em_dash_spacing", ai_text="WIN — ?")
        group["ai_text"] = "LOSE — ?"
        assert not is_acknowledged(group, "em_dash_spacing")
        assert was_ever_acknowledged(group, "em_dash_spacing")
        assert with_dash_fixes(group["ai_text"], group) == "LOSE — ?"

    def test_a_fixed_text_takes_its_marks_along(self) -> None:
        group = _marked(DOT, ai_text="STOP. WAIT...NOW!")
        with_text_fixed(group, "STOP. WAIT ... NOW!")
        assert is_acknowledged(group, DOT)

    def test_a_fixed_text_does_not_revive_a_lapsed_mark(self) -> None:
        group = _marked(DOT, ai_text="STOP. WAIT...NOW!")
        group["ai_text"] = "HALT. WAIT...NOW!"
        with_text_fixed(group, "HALT. WAIT ... NOW!")
        assert not is_acknowledged(group, DOT)
