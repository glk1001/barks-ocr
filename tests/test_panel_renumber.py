"""Renumbering a page's OCR groups and capture notes when its panels are renumbered."""

from typing import Any

from comic_utils.panel_segmentation import find_absorbing_panels, match_panels

from barks_ocr.utils.panel_renumber import (
    PanelNumbers,
    get_panel_numbers,
    renumber_capture,
    renumber_groups,
)

# A page of two rows. The bottom row was one L-shaped panel with an inset in its corner,
# read as two panels: the L (whose box holds the inset) and the panel to its right.
TOP = [100, 100, 1700, 600]
BOTTOM_L = [100, 800, 1000, 600]
BOTTOM_RIGHT = [1200, 800, 600, 600]
# Segmented again, the inset is a panel of its own between them.
INSET = [800, 800, 300, 250]
BOTTOM_L_OUTLINE = [(100, 800), (790, 800), (790, 1060), (1099, 1060), (1099, 1399), (100, 1399)]

OLD = [TOP, BOTTOM_L, BOTTOM_RIGHT]
NEW = [TOP, BOTTOM_L, INSET, BOTTOM_RIGHT]
NEW_OUTLINES = [None, BOTTOM_L_OUTLINE, None, None]

# Another page: the segmenter cut the wide bottom panel in two, and it is now whole.
LEFT_PIECE = [100, 800, 1000, 600]
RIGHT_PIECE = [1150, 800, 650, 600]
WHOLE = [100, 798, 1700, 604]
LAST = [100, 1500, 1700, 600]


def _numbers(old: list[list[int]], new: list[list[int]]) -> PanelNumbers:
    match = match_panels(old, new)
    return get_panel_numbers(match, find_absorbing_panels(old, new, match))


def _group(panel_num: int, x: int, y: int, text: str = "HELLO!") -> dict[str, Any]:
    return {
        "panel_num": panel_num,
        "text_box": [[x, y], [x + 200, y], [x + 200, y + 60], [x, y + 60]],
        "ai_text": text,
        "speaker": "Donald",
    }


class TestGetPanelNumbers:
    def test_nothing_moved(self) -> None:
        numbers = _numbers(OLD, OLD)

        assert numbers.new_for_old == {1: 1, 2: 2, 3: 3}
        assert numbers.gained == ()
        assert numbers.is_unchanged

    def test_a_gained_panel_pushes_the_later_ones_on(self) -> None:
        numbers = _numbers(OLD, NEW)

        assert numbers.new_for_old == {1: 1, 2: 2, 3: 4}
        assert numbers.gained == (3,)
        assert not numbers.is_unchanged

    def test_a_merged_piece_takes_the_whole_panels_number(self) -> None:
        numbers = _numbers([TOP, LEFT_PIECE, RIGHT_PIECE, LAST], [TOP, WHOLE, LAST])

        assert numbers.new_for_old == {1: 1, 2: 2, 3: 2, 4: 3}
        assert numbers.gained == ()

    def test_a_panel_that_is_gone_has_no_new_number(self) -> None:
        numbers = _numbers([TOP, BOTTOM_L, BOTTOM_RIGHT], [TOP, BOTTOM_L])

        assert numbers.new_for_old == {1: 1, 2: 2}
        assert numbers.gone == (3,)
        # The last panel going changes no number, but a note may still name it.
        assert not numbers.is_unchanged

    def test_a_gained_panel_alone_is_a_change(self) -> None:
        assert not PanelNumbers({1: 1, 2: 2}, gained=(3,)).is_unchanged


class TestRenumberGroups:
    def test_a_group_follows_its_panel(self) -> None:
        groups = {"0": _group(1, 200, 200), "1": _group(3, 1300, 900)}

        result = renumber_groups(groups, _numbers(OLD, NEW), NEW, NEW_OUTLINES)

        assert [g["panel_num"] for g in groups.values()] == [1, 4]
        assert result.changes == ["group 1 ('HELLO!'): panel 3 -> 4"]
        assert result.to_review == []

    def test_lettering_inside_a_gained_panel_moves_to_it(self) -> None:
        groups = {"0": _group(2, 850, 850, "IN!")}

        result = renumber_groups(groups, _numbers(OLD, NEW), NEW, NEW_OUTLINES)

        assert groups["0"]["panel_num"] == 3  # noqa: PLR2004 -- the inset
        assert result.changes == [
            "group 0 ('IN!'): panel 2 -> 3, a new panel its lettering lies inside"
        ]

    def test_lettering_in_a_round_gained_panel_moves_to_it(self) -> None:
        # The inset has cut corners, as a round panel has, and a corner of the balloon's
        # box sticks out of it and grazes the L: not wholly inside, but hardly anywhere else.
        cut_corners = [
            (860, 800),
            (1040, 800),
            (1099, 860),
            (1099, 990),
            (1040, 1049),
            (860, 1049),
            (800, 990),
            (800, 860),
        ]
        groups = {"0": _group(2, 788, 805, "IN!")}

        result = renumber_groups(
            groups, _numbers(OLD, NEW), NEW, [None, BOTTOM_L_OUTLINE, cut_corners, None]
        )

        assert groups["0"]["panel_num"] == 3  # noqa: PLR2004 -- the inset
        expected = (
            "group 0 ('IN!'): panel 2 -> 3, a new panel that holds most of its lettering,"
            " which panel 2 does not"
        )
        assert result.changes == [expected]

    def test_a_given_place_in_the_panel_goes_with_a_renumbered_panel_only(self) -> None:
        # Panel 3 is panel 4 now, and the same panel. The inset is another one.
        followed = _group(3, 1300, 900) | {"order_in_panel": 1}
        moved = _group(2, 850, 850, "IN!") | {"order_in_panel": 2}

        renumber_groups({"0": moved, "1": followed}, _numbers(OLD, NEW), NEW, NEW_OUTLINES)

        assert (followed["panel_num"], followed["order_in_panel"]) == (4, 1)
        assert moved["panel_num"] == 3  # noqa: PLR2004 -- the inset
        assert "order_in_panel" not in moved

    def test_lettering_only_partly_in_a_gained_panel_stays_with_its_own(self) -> None:
        # Its box starts in the L and runs into the inset: somebody gave it to the L.
        groups = {"0": _group(2, 700, 850)}

        result = renumber_groups(groups, _numbers(OLD, NEW), NEW, NEW_OUTLINES)

        assert groups["0"]["panel_num"] == 2  # noqa: PLR2004
        assert result.changes == []

    def test_a_hand_set_panel_is_kept_where_no_panel_was_gained(self) -> None:
        # The lettering lies wholly inside panel 1's box but was given to panel 2.
        old, new = [TOP, LEFT_PIECE, RIGHT_PIECE, LAST], [TOP, WHOLE, LAST]
        groups = {"0": _group(2, 200, 200), "1": _group(3, 1300, 900), "2": _group(4, 200, 1600)}

        result = renumber_groups(groups, _numbers(old, new), new, [None, None, None])

        assert [g["panel_num"] for g in groups.values()] == [2, 2, 3]
        assert len(result.changes) == 2  # noqa: PLR2004 -- the piece, and the last panel

    def test_only_the_panel_number_changes(self) -> None:
        groups = {"0": _group(3, 1300, 900)}
        before = {key: value for key, value in groups["0"].items() if key != "panel_num"}

        renumber_groups(groups, _numbers(OLD, NEW), NEW, NEW_OUTLINES)

        assert {k: v for k, v in groups["0"].items() if k != "panel_num"} == before
        assert list(groups) == ["0"]

    def test_a_group_in_no_panel_is_left_alone(self) -> None:
        groups = {"0": _group(-1, 850, 850)}

        result = renumber_groups(groups, _numbers(OLD, NEW), NEW, NEW_OUTLINES)

        assert groups["0"]["panel_num"] == -1
        assert result.changes == []
        assert result.to_review == []

    def test_a_group_whose_panel_is_gone_is_left_for_a_person(self) -> None:
        groups = {"0": _group(3, 1300, 900, "WHERE AM I?")}

        result = renumber_groups(groups, PanelNumbers({1: 1, 2: 2}, ()), OLD[:2], [None, None])

        assert groups["0"]["panel_num"] == 3  # noqa: PLR2004 -- untouched
        assert result.changes == []
        assert result.to_review == [
            "group 0 ('WHERE AM I?') is in panel 3, which is gone: left as it was"
        ]

    def test_a_group_without_a_text_box_still_follows_its_panel(self) -> None:
        groups: dict[str, dict[str, Any]] = {"0": {"panel_num": 3, "ai_text": "HM"}}

        renumber_groups(groups, _numbers(OLD, NEW), NEW, NEW_OUTLINES)

        assert groups["0"]["panel_num"] == 4  # noqa: PLR2004

    def test_nothing_changes_on_a_page_that_was_not_renumbered(self) -> None:
        groups = {"0": _group(1, 200, 200), "1": _group(3, 1300, 900)}

        result = renumber_groups(groups, _numbers(OLD, OLD), OLD, [None, None, None])

        assert [g["panel_num"] for g in groups.values()] == [1, 3]
        assert result.changes == []


class TestRenumberCapture:
    def test_a_note_follows_its_panel(self) -> None:
        capture = {"panels_of_note": [[1, "a wide view"], [3, "a close-up"]], "setting": "x"}

        result = renumber_capture(capture, _numbers(OLD, NEW), OLD, NEW)

        assert capture["panels_of_note"] == [[1, "a wide view"], [4, "a close-up"]]
        assert capture["setting"] == "x"
        assert result.changes == ["note 'a close-up': panel 3 -> 4"]
        assert result.to_review == []

    def test_a_note_that_may_be_about_a_gained_panel_is_listed_and_not_changed(self) -> None:
        capture = {"panels_of_note": [[2, "a narrow inset of Scrooge alone"]]}

        result = renumber_capture(capture, _numbers(OLD, NEW), OLD, NEW)

        assert capture["panels_of_note"] == [[2, "a narrow inset of Scrooge alone"]]
        assert result.changes == []
        expected = (
            "note on panel 2 may be about new panel 3, which was part of it:"
            " 'a narrow inset of Scrooge alone'"
        )
        assert result.to_review == [expected]

    def test_a_note_on_a_panel_that_only_touches_the_gained_one_is_not_listed(self) -> None:
        # The panel to the right shares a strip a few pixels wide with the inset's box.
        old = [TOP, BOTTOM_L, [1095, 800, 705, 600]]
        new = [TOP, BOTTOM_L, INSET, [1095, 800, 705, 600]]
        capture = {"panels_of_note": [[3, "a close-up"]]}

        result = renumber_capture(capture, _numbers(old, new), old, new)

        assert capture["panels_of_note"] == [[4, "a close-up"]]
        assert result.to_review == []

    def test_a_note_on_a_panel_that_is_gone_is_listed(self) -> None:
        capture = {"panels_of_note": [[3, "a close-up"]]}

        result = renumber_capture(capture, PanelNumbers({1: 1, 2: 2}, ()), OLD, OLD[:2])

        assert capture["panels_of_note"] == [[3, "a close-up"]]
        assert result.to_review == ["note on panel 3, which is gone: 'a close-up'"]

    def test_a_merged_pieces_note_goes_to_the_whole_panel(self) -> None:
        old, new = [TOP, LEFT_PIECE, RIGHT_PIECE, LAST], [TOP, WHOLE, LAST]
        capture = {"panels_of_note": [[3, "the right half"], [4, "the last"]]}

        renumber_capture(capture, _numbers(old, new), old, new)

        assert capture["panels_of_note"] == [[2, "the right half"], [3, "the last"]]

    def test_a_capture_without_notes_is_left_alone(self) -> None:
        for capture in ({}, {"panels_of_note": None}, {"panels_of_note": "none"}):
            before = dict(capture)

            result = renumber_capture(capture, _numbers(OLD, NEW), OLD, NEW)

            assert capture == before
            assert result.changes == []

    def test_a_malformed_note_is_skipped(self) -> None:
        capture = {"panels_of_note": [[3], "x", ["three", "words"], [3, "a close-up"]]}

        renumber_capture(capture, _numbers(OLD, NEW), OLD, NEW)

        assert capture["panels_of_note"] == [[3], "x", ["three", "words"], [4, "a close-up"]]
