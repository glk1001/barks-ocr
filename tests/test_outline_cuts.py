"""Lettering a panel's outline leaves out although the panel's box holds it."""

from barks_ocr.utils.outline_cuts import find_outline_cut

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
