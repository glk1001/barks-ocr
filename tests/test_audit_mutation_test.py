"""Finding old mistakes in a page's history, and putting them back."""

from typing import Any

from audit_mutation_test import Groups, Mistake, find_mistakes, put_back


def _group(at: int, text: str = "HELLO!", **fields: Any) -> dict[str, Any]:  # noqa: ANN401 -- raw JSON.
    box = [[at, 0], [at + 90, 0], [at + 90, 50], [at, 50]]
    group = {"text_box": box, "ai_text": text, "type": "dialogue", "speaker": "Donald"}
    return group | {"panel_num": 1, "speaker_reviewed": True} | fields


def _page(*groups: dict[str, Any]) -> Groups:
    return {str(i): group for i, group in enumerate(groups)}


def _kinds(old: Groups, new: Groups) -> list[str]:
    return [m.kind for m in find_mistakes(old, new, "a file", "2026-12-30")]


class TestFindMistakes:
    def test_each_kind_of_change_is_told_apart(self) -> None:
        old = _page(_group(0, "THE HORNING SUN"))

        assert _kinds(old, _page(_group(0, "THE MORNING SUN"))) == ["wording"]
        assert _kinds(old, _page(_group(0, "THE HORNING SUN!"))) == ["punctuation"]
        assert _kinds(old, _page(_group(0, "THE [b]HORNING[/b] SUN"))) == ["bold"]
        assert _kinds(old, _page(_group(0, "THE HORNING SUN", type="thought"))) == ["type"]
        assert _kinds(old, _page(_group(0, "THE HORNING SUN", speaker="Daisy"))) == ["speaker"]
        assert _kinds(old, _page(_group(0, "THE HORNING SUN", panel_num=2))) == ["panel"]

    def test_a_new_line_break_or_a_name_written_another_way_is_no_mistake(self) -> None:
        old = _page(_group(0, "THE MORNING SUN", speaker="other:the Moose"))

        assert _kinds(old, _page(_group(0, "THE\nMORNING SUN", speaker="Moose"))) == []

    def test_a_group_not_yet_reviewed_is_left_out(self) -> None:
        old = _page(_group(0, "HORNING", speaker_reviewed=False))

        assert _kinds(old, _page(_group(0, "MORNING"))) == []

    def test_an_added_group_and_a_new_order(self) -> None:
        a, b, c = _group(0, "A"), _group(100, "B"), _group(200, "C")

        assert _kinds(_page(a, b), _page(a, c, b)) == ["missing"]
        assert _kinds(_page(a, b), _page(b, a)) == ["order"]


class TestPutBack:
    def _undo(self, old: Groups, new: Groups, today: Groups | None = None) -> Groups | None:
        (mistake,) = find_mistakes(old, new, "a file", "2026-12-30")
        return put_back(today or new, mistake)

    def test_the_mistake_is_there_again_and_nothing_else_moved(self) -> None:
        a, b, c = _group(0, "A"), _group(100, "B"), _group(200, "C")
        for wrong, right in (
            (_page(_group(0, "HORNING"), b), _page(_group(0, "MORNING"), b)),
            (_page(a, c), _page(a, b, c)),
            (_page(a, b), _page(b, a)),
        ):
            assert self._undo(wrong, right) == wrong

    def test_a_page_changed_again_since_is_left_alone(self) -> None:
        old, new = _page(_group(0, "HORNING")), _page(_group(0, "MORNING"))

        assert self._undo(old, new, _page(_group(0, "GOOD MORNING"))) is None

    def test_the_only_group_on_a_page_is_not_taken_away(self) -> None:
        group = _group(0)

        assert put_back(_page(group), Mistake("missing", "a file", "", None, group)) is None
