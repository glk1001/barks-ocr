"""Giving the panels that a note's words name the numbers they have now."""

import pytest
from comic_utils.panel_segmentation import find_absorbing_panels, match_panels

from barks_ocr.utils.panel_note_refs import RenumberedPage, get_renumbered_page, renumber_note
from barks_ocr.utils.panel_renumber import PanelNumbers, get_panel_numbers

# Page 110 had its title and first scene as two panels, and they are now one.
MERGED = RenumberedPage(
    "110", PanelNumbers({1: 1, 2: 1, 3: 2, 4: 3, 5: 4, 6: 5, 7: 6, 8: 7}, ()), old_count=8
)


def _own(text: str) -> str:
    return renumber_note(text, MERGED, is_own_page=True).text


def _other(text: str) -> str:
    return renumber_note(text, MERGED, is_own_page=False).text


class TestOwnPage:
    @pytest.mark.parametrize(
        ("note", "expected"),
        [
            ("Panel 4: the tail runs to Donald.", "Panel 3: the tail runs to Donald."),
            ("Donald at the left of panel 5.", "Donald at the left of panel 4."),
            ("panel 3's staging, and panel 1's", "panel 2's staging, and panel 1's"),
            ("the book he carried in p5.", "the book he carried in p4."),
            ("on panels 3, 5 and 8 of this page", "on panels 2, 4 and 7 of this page"),
            ("throughout panels 3 to 7.", "throughout panels 2 to 6."),
            ("as it is on p3, p4, p6 and p7.", "as it is on p2, p3, p5 and p6."),
            ("green on p3/p5/p8", "green on p2/p4/p7"),
            ("the row on 110 p4 and p6", "the row on 110 p3 and p5"),
        ],
    )
    def test_a_panel_takes_its_new_number(self, note: str, expected: str) -> None:
        assert _own(note) == expected

    @pytest.mark.parametrize(
        "note",
        [
            "the balloon (panel 10-578) sits over him",
            "DONALD's head (panel 450-556)",
            "a tip at panel (550,469)",
            "this balloon (panel 5,24-933,174) comes down on him",
            "caps #a04453 5744px, x3-8, step5, 3x",
            "stored as panel_num 3",
            "the plate reads PANEL 4",
            "the same three as on 169 panel 7",
            "the art of 057 p5 and p8",
            "panel 6 of 169 has the same hat",
            "Vol. 6 110 p4 is another page",
        ],
    )
    def test_another_number_is_left_alone(self, note: str) -> None:
        change = renumber_note(note, MERGED, is_own_page=True)

        assert change.text == note
        assert change.changes == []
        assert change.to_review == []

    def test_a_panel_named_after_another_page_is_listed_and_not_changed(self) -> None:
        note = "On the next page the boys are out, and panel 4 has them."

        change = renumber_note(note, MERGED, is_own_page=True)

        assert change.text == note
        assert change.to_review == ["\"panel 4\" may be this page's, or another page's"]

    def test_another_page_in_the_sentence_before_does_not_matter(self) -> None:
        assert _own("Blue on 069 p5. Red in panel 4.") == "Blue on 069 p5. Red in panel 3."

    def test_panels_that_are_now_one_are_listed_and_not_changed(self) -> None:
        change = renumber_note("the same in panels 1 and 2", MERGED, is_own_page=True)

        assert change.text == "the same in panels 1 and 2"
        assert change.to_review == ['"panels 1 and 2" names panels that are now one']

    def test_a_panel_that_is_gone_is_listed_and_not_changed(self) -> None:
        page = RenumberedPage("110", PanelNumbers({1: 1, 3: 2}, ()), old_count=3)

        change = renumber_note("Scrooge in panel 2.", page, is_own_page=True)

        assert change.text == "Scrooge in panel 2."
        assert change.to_review == ['"panel 2" names panel 2, which is gone']

    def test_digits_and_a_comma_before_it_are_listed(self) -> None:
        change = renumber_note("the tip at x 250, panel 3", MERGED, is_own_page=True)

        assert change.text == "the tip at x 250, panel 3"
        assert change.to_review == ['"250, panel 3" may name a page, or only a number']

    def test_what_changed_is_said(self) -> None:
        change = renumber_note("Panel 4 and 110 p6.", MERGED, is_own_page=True)

        assert change.changes == ['"Panel 4" -> "Panel 3"', '"110 p6" -> "110 p5"']


class TestOtherPages:
    @pytest.mark.parametrize(
        ("note", "expected"),
        [
            ("the one drawn on 110 p4, 112 p4", "the one drawn on 110 p3, 112 p4"),
            ("his own line from 110 panel 6.", "his own line from 110 panel 5."),
            ("on page 110's panel 6", "on page 110's panel 5"),
            ("as in panel 6 of 110", "as in panel 5 of 110"),
        ],
    )
    def test_a_note_that_names_the_page_is_changed(self, note: str, expected: str) -> None:
        assert _other(note) == expected

    @pytest.mark.parametrize("note", ["Donald in panel 4.", "as on 111 p4", "110 of them, p4"])
    def test_its_own_panels_are_left_alone(self, note: str) -> None:
        assert _other(note) == note


class TestASplitPanel:
    # The wide second panel is now two, and the third is the fourth.
    OLD = ([0, 0, 1000, 500], [0, 600, 1000, 500], [0, 1200, 1000, 500])
    NEW = ([0, 0, 1000, 500], [0, 600, 600, 500], [620, 600, 380, 500], [0, 1200, 1000, 500])

    def _page(self) -> RenumberedPage:
        old, new = list(self.OLD), list(self.NEW)
        match = match_panels(old, new)
        numbers = get_panel_numbers(match, find_absorbing_panels(old, new, match))
        return get_renumbered_page("110", numbers, old, new)

    def test_a_note_goes_with_its_own_group(self) -> None:
        change = renumber_note(
            "Daisy at the right of panel 2.", self._page(), is_own_page=True, own_panel=(2, 3)
        )

        assert change.text == "Daisy at the right of panel 3."
        assert change.to_review == []

    def test_another_groups_note_on_it_is_listed(self) -> None:
        change = renumber_note(
            "He was in panel 2.", self._page(), is_own_page=True, own_panel=(3, 4)
        )

        assert change.text == "He was in panel 2."
        assert change.to_review == ['"panel 2" may be about a new panel that was part of panel 2']
