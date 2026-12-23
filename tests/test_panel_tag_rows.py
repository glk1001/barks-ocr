"""Moving a page's panel-tag rows onto new boxes: what moves, what merges, what is kept."""

import copy
from typing import Any

from barks_ocr.utils.panel_tag_rows import (
    SILHOUETTE,
    THINGS,
    carry_labels,
    clear_scores,
    describe_match,
    describe_out_of_step,
    describe_unlabelled_outlines,
    find_drop_problems,
    row_labels,
    rows_on_new_boxes,
)

# A page of two rows of panels. The segmenter cut the wide panel of the bottom row in two.
TOP_LEFT = [100, 100, 800, 600]
TOP_RIGHT = [1000, 100, 800, 600]
BOTTOM_LEFT_PIECE = [100, 800, 1000, 600]
BOTTOM_RIGHT_PIECE = [1150, 800, 650, 600]
BOTTOM_WHOLE = [100, 798, 1700, 604]


def _silhouette(label: str | None = None, source: str | None = None) -> dict[str, Any]:
    return {
        "label": label,
        "source": source,
        "pixel_score": 0.25,
        "note": "",
        "jev_score": 0.5,
        "jev_parts": {"figure": 0.5, "scenery": 0.1},
        "jev_model": "jev-1",
        "jev_question": "v3",
    }


def _things(**labels: str) -> dict[str, Any]:
    tag: dict[str, Any] = {
        "jev_model": "jev-1",
        "jev": {"vase": 0.9, "car": 0.01},
        "question": {"vase": "v1", "car": "v1"},
        "box": {"camera": [0.1, 0.2, 0.3, 0.4, 0.9]},
    }
    if labels:
        tag["labels"] = dict(labels)
    return tag


def _row(index: int, box: list[int], **labels: str) -> dict[str, Any]:
    return {
        "index": index,
        "box": box,
        "tags": {SILHOUETTE: _silhouette(), THINGS: _things(**labels)},
    }


def _split_page(
    *, kept_labels: dict[str, str], piece_labels: dict[str, str]
) -> list[dict[str, Any]]:
    return [
        _row(1, TOP_LEFT),
        _row(2, TOP_RIGHT),
        _row(3, BOTTOM_LEFT_PIECE, **kept_labels),
        _row(4, BOTTOM_RIGHT_PIECE, **piece_labels),
    ]


class TestRowsThatKeepTheirPanels:
    def test_a_row_whose_box_moved_keeps_everything_else(self) -> None:
        rows = [_row(1, TOP_LEFT, car="yes"), _row(2, TOP_RIGHT)]
        moved = [[104, 97, 795, 606], [1003, 99, 801, 603]]

        new_rows, match, merged_into = rows_on_new_boxes(rows, moved)

        assert match.is_unchanged
        assert merged_into == {}
        assert new_rows == [{**rows[0], "box": moved[0]}, {**rows[1], "box": moved[1]}]

    def test_a_new_panel_gets_an_empty_row_and_the_rest_are_renumbered(self) -> None:
        rows = [_row(1, TOP_LEFT, car="yes"), _row(2, BOTTOM_WHOLE, vase="no")]
        boxes = [TOP_LEFT, TOP_RIGHT, BOTTOM_WHOLE]

        new_rows, match, _ = rows_on_new_boxes(rows, boxes)

        assert not match.is_unchanged
        assert new_rows == [
            rows[0],
            {"index": 2, "box": TOP_RIGHT, "tags": {}},
            {**rows[1], "index": 3},
        ]

    def test_panels_read_in_another_order_take_their_rows_with_them(self) -> None:
        rows = [_row(1, TOP_LEFT, car="yes"), _row(2, TOP_RIGHT, vase="no")]

        new_rows, _, _ = rows_on_new_boxes(rows, [TOP_RIGHT, TOP_LEFT])

        assert new_rows is not None
        assert [row_labels(row) for row in new_rows] == [["vase=no"], ["car=yes"]]
        assert [(row["index"], row["box"]) for row in new_rows] == [(1, TOP_RIGHT), (2, TOP_LEFT)]

    def test_the_rows_handed_in_are_not_changed(self) -> None:
        rows = _split_page(kept_labels={}, piece_labels={"vase": "yes"})
        before = copy.deepcopy(rows)

        rows_on_new_boxes(rows, [TOP_LEFT, TOP_RIGHT, BOTTOM_WHOLE])

        assert rows == before


class TestAPanelThatIsGone:
    def test_the_page_is_not_moved_at_all(self) -> None:
        rows = [_row(1, TOP_LEFT), _row(2, TOP_RIGHT, car="yes")]

        new_rows, match, merged_into = rows_on_new_boxes(rows, [TOP_LEFT])

        assert new_rows is None
        assert match.unmatched_old == (1,)
        assert merged_into == {}
        assert describe_match(rows, match, merged_into) == "1>1 2>nothing (labels: car=yes)"

    def test_one_gone_panel_stops_a_page_that_also_has_a_merged_one(self) -> None:
        rows = [*_split_page(kept_labels={}, piece_labels={}), _row(5, [100, 1600, 800, 600])]

        new_rows, _, merged_into = rows_on_new_boxes(rows, [TOP_LEFT, TOP_RIGHT, BOTTOM_WHOLE])

        assert new_rows is None
        assert merged_into == {3: 2}


class TestAPanelNamedToBeDropped:
    """A filler drawing in the space below a short gag: tagged as a panel, and not one."""

    FILLER = [1000, 1600, 800, 600]  # noqa: RUF012

    def test_its_row_goes_and_the_others_are_as_they_were(self) -> None:
        rows = [_row(1, TOP_LEFT, car="yes"), _row(2, TOP_RIGHT), _row(3, self.FILLER)]

        new_rows, match, merged_into = rows_on_new_boxes(rows, [TOP_LEFT, TOP_RIGHT], drop={3})

        assert new_rows == rows[:2]
        assert describe_match(rows, match, merged_into, {3}) == "1>1 2>2 3>dropped"
        assert find_drop_problems(rows, [TOP_LEFT, TOP_RIGHT], {3}) == []

    def test_the_ones_after_it_are_renumbered(self) -> None:
        rows = [_row(1, TOP_LEFT), _row(2, self.FILLER), _row(3, TOP_RIGHT)]

        new_rows, _, _ = rows_on_new_boxes(rows, [TOP_LEFT, TOP_RIGHT], drop={2})

        assert new_rows == [rows[0], {**rows[2], "index": 2}]

    def test_another_panel_that_is_gone_still_stops_the_page(self) -> None:
        rows = [_row(1, TOP_LEFT), _row(2, TOP_RIGHT), _row(3, self.FILLER)]

        new_rows, match, merged_into = rows_on_new_boxes(rows, [TOP_LEFT], drop={3})

        assert new_rows is None
        assert describe_match(rows, match, merged_into, {3}) == "1>1 2>nothing 3>dropped"

    def test_it_is_not_merged_into_a_panel_whose_box_holds_it(self) -> None:
        rows = _split_page(kept_labels={}, piece_labels={})

        new_rows, _, merged_into = rows_on_new_boxes(
            rows, [TOP_LEFT, TOP_RIGHT, BOTTOM_WHOLE], drop={4}
        )

        assert merged_into == {}
        assert new_rows is not None
        assert new_rows[2]["tags"] == rows[2]["tags"]  # Its scores are not cleared.

    def test_a_panel_still_on_the_page_is_not_dropped(self) -> None:
        rows = [_row(1, TOP_LEFT), _row(2, TOP_RIGHT), _row(3, self.FILLER)]

        assert find_drop_problems(rows, [TOP_LEFT, TOP_RIGHT], {2, 3}) == [
            "panel 2 is still on the page"
        ]

    def test_a_panel_somebody_labelled_is_not_dropped(self) -> None:
        rows = [_row(1, TOP_LEFT), _row(2, self.FILLER, gun="no")]

        assert find_drop_problems(rows, [TOP_LEFT], {2}) == ["panel 2 has labels: gun=no"]

    def test_a_number_the_page_never_had_is_not_dropped(self) -> None:
        rows = [_row(1, TOP_LEFT), _row(2, TOP_RIGHT)]

        assert find_drop_problems(rows, [TOP_LEFT, TOP_RIGHT], {0, 9}) == [
            "panel 0 is not one of the 2 tagged",
            "panel 9 is not one of the 2 tagged",
        ]


class TestAPanelMadeWhole:
    def test_the_piece_is_merged_into_the_whole_panel(self) -> None:
        rows = _split_page(kept_labels={}, piece_labels={})

        new_rows, match, merged_into = rows_on_new_boxes(rows, [TOP_LEFT, TOP_RIGHT, BOTTOM_WHOLE])

        assert new_rows is not None
        assert [(row["index"], row["box"]) for row in new_rows] == [
            (1, TOP_LEFT),
            (2, TOP_RIGHT),
            (3, BOTTOM_WHOLE),
        ]
        assert merged_into == {3: 2}
        assert describe_match(rows, match, merged_into) == "1>1 2>2 3>3 4>part of 3"

    def test_a_yes_on_the_piece_is_a_yes_for_the_panel(self) -> None:
        rows = _split_page(kept_labels={}, piece_labels={"vase": "yes"})

        new_rows, _, _ = rows_on_new_boxes(rows, [TOP_LEFT, TOP_RIGHT, BOTTOM_WHOLE])

        assert new_rows is not None
        assert new_rows[2]["tags"][THINGS]["labels"] == {"vase": "yes"}

    def test_a_yes_on_the_piece_beats_a_no_on_the_rest(self) -> None:
        rows = _split_page(kept_labels={"vase": "no"}, piece_labels={"vase": "yes"})

        new_rows, _, _ = rows_on_new_boxes(rows, [TOP_LEFT, TOP_RIGHT, BOTTOM_WHOLE])

        assert new_rows is not None
        assert new_rows[2]["tags"][THINGS]["labels"] == {"vase": "yes"}

    def test_a_no_on_the_piece_carries_where_the_rest_has_no_answer(self) -> None:
        rows = _split_page(kept_labels={"car": "yes"}, piece_labels={"vase": "no"})

        new_rows, _, _ = rows_on_new_boxes(rows, [TOP_LEFT, TOP_RIGHT, BOTTOM_WHOLE])

        assert new_rows is not None
        assert new_rows[2]["tags"][THINGS]["labels"] == {"car": "yes", "vase": "no"}

    def test_a_no_on_the_piece_does_not_beat_a_yes_on_the_rest(self) -> None:
        rows = _split_page(kept_labels={"vase": "yes"}, piece_labels={"vase": "no"})

        new_rows, _, _ = rows_on_new_boxes(rows, [TOP_LEFT, TOP_RIGHT, BOTTOM_WHOLE])

        assert new_rows is not None
        assert new_rows[2]["tags"][THINGS]["labels"] == {"vase": "yes"}

    def test_the_merged_panels_scores_are_cleared_and_no_others(self) -> None:
        rows = _split_page(kept_labels={}, piece_labels={"vase": "yes"})

        new_rows, _, _ = rows_on_new_boxes(rows, [TOP_LEFT, TOP_RIGHT, BOTTOM_WHOLE])

        assert new_rows is not None
        assert new_rows[0]["tags"] == rows[0]["tags"]
        assert new_rows[1]["tags"] == rows[1]["tags"]
        assert new_rows[2]["tags"] == {
            SILHOUETTE: {
                "label": None,
                "source": None,
                "pixel_score": None,
                "note": "",
                "jev_score": None,
                "jev_parts": None,
                "jev_model": None,
                "jev_question": None,
            },
            THINGS: {
                "jev_model": None,
                "jev": {},
                "question": {},
                "box": {},
                "labels": {"vase": "yes"},
            },
        }

    def test_two_pieces_neither_enough_to_be_the_panel_fill_its_new_row(self) -> None:
        """Volume 1 page 634: both pieces are leftovers, and the whole panel is new."""
        small_left, small_right = [149, 1885, 724, 559], [899, 2033, 1045, 411]
        whole = [148, 1518, 1797, 1032]
        rows = [_row(1, TOP_LEFT), _row(2, small_left, car="no"), _row(3, small_right, vase="yes")]

        new_rows, match, merged_into = rows_on_new_boxes(rows, [TOP_LEFT, whole])

        assert new_rows is not None
        assert merged_into == {1: 1, 2: 1}
        assert new_rows[1] == {
            "index": 2,
            "box": whole,
            "tags": {THINGS: {"jev_model": None, "labels": {"car": "no", "vase": "yes"}}},
        }
        assert (
            describe_match(rows, match, merged_into)
            == "1>1 new>2 2>part of 2 (labels: car=no) 3>part of 2 (labels: vase=yes)"
        )


class TestCarryLabels:
    def test_a_silhouette_label_carries_with_who_gave_it(self) -> None:
        tags = {SILHOUETTE: _silhouette()}

        carry_labels(tags, {SILHOUETTE: _silhouette("yes", "human")})

        assert (tags[SILHOUETTE]["label"], tags[SILHOUETTE]["source"]) == ("yes", "human")

    def test_a_silhouette_no_does_not_replace_an_answer(self) -> None:
        tags = {SILHOUETTE: _silhouette("yes", "human")}

        carry_labels(tags, {SILHOUETTE: _silhouette("no", "claude")})

        assert (tags[SILHOUETTE]["label"], tags[SILHOUETTE]["source"]) == ("yes", "human")

    def test_a_piece_with_no_labels_adds_nothing(self) -> None:
        tags: dict[str, Any] = {}

        carry_labels(tags, {SILHOUETTE: _silhouette(), THINGS: _things()})

        assert tags == {}


class TestClearScores:
    def test_labels_and_notes_are_kept(self) -> None:
        silhouette = _silhouette("no", "human")
        silhouette["note"] = "a shadow, not a silhouette"
        tags = {SILHOUETTE: silhouette, THINGS: _things(car="yes")}

        clear_scores(tags)

        assert row_labels({"tags": tags}) == ["silhouette=no", "car=yes"]
        assert tags[SILHOUETTE]["note"] == "a shadow, not a silhouette"
        assert tags[SILHOUETTE]["source"] == "human"

    def test_a_panel_with_no_tags_stays_that_way(self) -> None:
        tags: dict[str, Any] = {}

        clear_scores(tags)

        assert tags == {}


class TestDescribeOutOfStep:
    def test_a_page_in_step_has_nothing_wrong(self) -> None:
        rows = [_row(1, TOP_LEFT), _row(2, TOP_RIGHT)]

        assert describe_out_of_step(rows, [TOP_LEFT, TOP_RIGHT]) is None

    def test_a_moved_box_is_reported(self) -> None:
        moved = [TOP_LEFT[0] + 5, *TOP_LEFT[1:]]

        wrong = describe_out_of_step([_row(1, TOP_LEFT)], [moved])

        assert wrong == "the panels' boxes moved"

    def test_a_gained_panel_is_reported_with_who_moved_where(self) -> None:
        rows = [_row(1, TOP_LEFT), _row(2, BOTTOM_WHOLE)]

        wrong = describe_out_of_step(rows, [TOP_LEFT, TOP_RIGHT, BOTTOM_WHOLE])

        assert wrong == "2 tagged, 3 on the page: 1>1 new>2 2>3"

    def test_panels_read_in_another_order_are_reported(self) -> None:
        rows = [_row(1, TOP_LEFT), _row(2, TOP_RIGHT)]

        wrong = describe_out_of_step(rows, [TOP_RIGHT, TOP_LEFT])

        assert wrong == "2 tagged, 2 on the page: 2>1 1>2"

    def test_a_panel_that_is_gone_is_reported_with_its_labels(self) -> None:
        rows = [_row(1, TOP_LEFT), _row(2, TOP_RIGHT, vase="yes")]

        wrong = describe_out_of_step(rows, [TOP_LEFT])

        assert wrong is not None
        assert "2>nothing" in wrong
        assert "vase=yes" in wrong

    def test_a_row_renumbered_by_hand_is_reported_though_its_box_matches(self) -> None:
        rows = [_row(2, TOP_LEFT), _row(1, TOP_RIGHT)]

        wrong = describe_out_of_step(rows, [TOP_LEFT, TOP_RIGHT])

        assert wrong == "the boxes match but the rows are numbered [2, 1]"


# A panel whose right edge slants, so its shape is not its box.
SLANTED_OUTLINE = [[100, 100], [900, 100], [850, 700], [100, 700]]


class TestDescribeUnlabelledOutlines:
    def test_a_page_with_no_outlines_has_nothing_wrong(self) -> None:
        assert describe_unlabelled_outlines(None, [None, None]) is None

    def test_an_outlined_page_labelled_yes_has_nothing_wrong(self) -> None:
        assert describe_unlabelled_outlines("yes", [SLANTED_OUTLINE, None]) is None

    def test_an_outlined_page_with_no_label_is_reported(self) -> None:
        wrong = describe_unlabelled_outlines(None, [None, SLANTED_OUTLINE])

        assert wrong == "the page has panel outlines but its irregular-panels label is unset"

    def test_an_outlined_page_labelled_no_is_reported(self) -> None:
        wrong = describe_unlabelled_outlines("no", [SLANTED_OUTLINE])

        assert wrong == "the page has panel outlines but its irregular-panels label is no"
