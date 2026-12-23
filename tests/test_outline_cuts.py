"""Lettering and art a panel's outline leaves out although the panel holds them."""

from barks_ocr.utils.outline_cuts import find_art_cuts, find_outline_cut

# Two panels with a slanted gutter between them; the right one's box takes in the bottom
# of the gutter.
LEFT_BOX = [0, 0, 601, 401]
LEFT_OUTLINE = [[0, 0], [600, 0], [400, 400], [0, 400]]
RIGHT_BOX = [420, 0, 581, 401]
RIGHT_OUTLINE = [[620, 0], [1000, 0], [1000, 400], [420, 400]]

# The left panel traced round a balloon touching its top frame line, from x 100 to 500
# and down to y 100, as if the balloon were outside it.
CUT_OUTLINE = [[0, 0], [100, 0], [100, 100], [500, 100], [500, 0], [600, 0], [400, 400], [0, 400]]
BALLOON = (110.0, 5.0, 490.0, 95.0)


class TestFindOutlineCut:
    def test_lettering_inside_its_outline_is_not_cut(self) -> None:
        cut = find_outline_cut([LEFT_BOX, RIGHT_BOX], [LEFT_OUTLINE, RIGHT_OUTLINE], BALLOON)

        assert cut is None

    def test_lettering_traced_out_of_its_panel_is_cut(self) -> None:
        cut = find_outline_cut([LEFT_BOX, RIGHT_BOX], [CUT_OUTLINE, RIGHT_OUTLINE], BALLOON)

        assert cut == (1, 0.0)

    def test_lettering_in_the_next_panel_across_a_slant_is_not_cut(self) -> None:
        # Inside the left panel's box, outside its outline, and in the right panel.
        in_right = (560.0, 300.0, 590.0, 390.0)

        cut = find_outline_cut([LEFT_BOX, RIGHT_BOX], [LEFT_OUTLINE, RIGHT_OUTLINE], in_right)

        assert cut is None

    def test_lettering_over_a_gutter_between_boxes_is_not_cut(self) -> None:
        # Half in each of two panels that are their boxes: a balloon over the gutter.
        over_gutter = (550.0, 100.0, 650.0, 150.0)

        cut = find_outline_cut([[0, 0, 600, 400], [600, 0, 400, 400]], [None, None], over_gutter)

        assert cut is None

    def test_a_box_with_no_area_is_not_cut(self) -> None:
        cut = find_outline_cut([LEFT_BOX], [CUT_OUTLINE], (200.0, 50.0, 200.0, 80.0))

        assert cut is None


PANEL = [0, 0, 1000, 600]
WHOLE = [[0, 0], [1000, 0], [1000, 600], [0, 600]]
# Traced in through a break at the bottom left corner and round a patch of sky 200 by 400,
# leaving a sliver of the panel down its left side.
LEAKED = [[0, 0], [1000, 0], [1000, 600], [6, 600], [200, 596], [200, 200], [6, 200], [0, 598]]


class TestFindArtCuts:
    def test_a_whole_outline_cuts_nothing(self) -> None:
        assert find_art_cuts([PANEL], [WHOLE]) == []

    def test_a_panel_that_is_its_box_cuts_nothing(self) -> None:
        assert find_art_cuts([PANEL], [None]) == []

    def test_a_trace_that_leaked_in_is_found(self) -> None:
        cuts = find_art_cuts([[2000, 0, 500, 600], PANEL], [None, LEAKED])

        assert [number for number, _ in cuts] == [2]
        assert 0.1 < cuts[0][1] < 0.15  # noqa: PLR2004

    def test_an_l_shaped_panel_cuts_nothing(self) -> None:
        # As large a corner given up as the leak takes, but open to the page.
        l_shape = [[200, 0], [1000, 0], [1000, 600], [0, 600], [0, 400], [200, 400]]

        assert find_art_cuts([PANEL], [l_shape]) == []

    def test_a_pocket_another_panel_fills_is_not_a_cut(self) -> None:
        inset = [0, 190, 210, 410]

        assert find_art_cuts([PANEL, inset], [LEAKED, None]) == []

    def test_a_nick_is_not_a_cut(self) -> None:
        nick = [*WHOLE[:3], [40, 600], [60, 560], [20, 560], [30, 600], [0, 600]]

        assert find_art_cuts([PANEL], [nick]) == []
