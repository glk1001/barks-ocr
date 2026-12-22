"""Placing the annotate tool's speech labels clear of the text and of each other."""

import pytest

from barks_ocr.utils.label_placement import LabelSpec, Rect, place_labels

PAGE: Rect = (0, 0, 900, 1200)


def _spec(text_rect: Rect, *, pinned: bool = False) -> LabelSpec:
    """Return a label as big as its text, usually placed just below it."""
    left, top, right, bottom = text_rect
    size = (right - left, bottom - top)
    return LabelSpec(text_rect, (left + 8, bottom + 8), size, pinned=pinned)


def _label_rect(spec: LabelSpec, place: tuple[float, float]) -> Rect:
    return (*place, place[0] + spec.size[0], place[1] + spec.size[1])


def _overlap(a: Rect, b: Rect) -> float:
    across = min(a[2], b[2]) - max(a[0], b[0])
    down = min(a[3], b[3]) - max(a[1], b[1])
    return max(across, 0) * max(down, 0)


class TestPlaceLabels:
    def test_no_labels(self) -> None:
        assert place_labels([], PAGE) == []

    def test_uncrowded_labels_keep_their_usual_place(self) -> None:
        specs = [_spec((100, 100, 250, 150)), _spec((500, 600, 650, 660))]
        assert place_labels(specs, PAGE) == [s.preferred for s in specs]

    def test_stacked_balloons_leave_all_text_and_labels_clear(self) -> None:
        specs = [_spec((300, top, 450, top + 40)) for top in (300, 350, 400)]
        rects = [_label_rect(s, p) for s, p in zip(specs, place_labels(specs, PAGE), strict=True)]
        for i, rect in enumerate(rects):
            assert all(_overlap(rect, s.text_rect) == 0 for s in specs)
            assert all(_overlap(rect, other) == 0 for other in rects[i + 1 :])

    def test_a_label_stays_on_the_page(self) -> None:
        spec = _spec((780, 1140, 890, 1190))
        left, top, right, bottom = _label_rect(spec, place_labels([spec], PAGE)[0])
        assert left >= 0
        assert top >= 0
        assert right <= PAGE[2]
        assert bottom <= PAGE[3]

    def test_a_pinned_label_stays_and_the_others_avoid_it(self) -> None:
        free = _spec((100, 100, 250, 150))
        pinned = LabelSpec((600, 600, 700, 640), (110, 160), (100, 40), pinned=True)
        places = place_labels([free, pinned], PAGE)
        assert places[1] == pinned.preferred
        assert _overlap(_label_rect(free, places[0]), _label_rect(pinned, places[1])) == 0

    @pytest.mark.parametrize("scale", [0.5, 2.5])
    def test_layout_does_not_depend_on_the_scale(self, scale: float) -> None:
        def scaled(r: Rect) -> Rect:
            return r[0] * scale, r[1] * scale, r[2] * scale, r[3] * scale

        rects: list[Rect] = [(300, top, 450, top + 40) for top in (300, 350, 400)]
        specs = [_spec(r) for r in rects]
        big = [
            LabelSpec(
                scaled(s.text_rect),
                (s.preferred[0] * scale, s.preferred[1] * scale),
                (s.size[0] * scale, s.size[1] * scale),
            )
            for s in specs
        ]
        expected = [(x * scale, y * scale) for x, y in place_labels(specs, PAGE)]
        for got, want in zip(place_labels(big, scaled(PAGE)), expected, strict=True):
            assert got == pytest.approx(want)
