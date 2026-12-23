"""Following a page's OCR groups to the ids a save gives them."""

from barks_ocr.utils.page_group_ids import MovedGroup, PageGroupIds


def _page(*texts: str) -> dict[str, dict]:
    return {str(i): {"ai_text": text} for i, text in enumerate(texts)}


def _renumbered(*groups: dict) -> dict[str, dict]:
    return {str(i): group for i, group in enumerate(groups)}


class TestPageGroupIds:
    def test_an_added_group_pushes_the_later_ones_on(self) -> None:
        page = _page("A", "B", "C")
        ids = PageGroupIds(page)

        moved = ids.get_moved(_renumbered(page["0"], {"ai_text": "NEW"}, page["1"], page["2"]))

        assert {old: m.group_id for old, m in moved.items()} == {"0": "0", "1": "2", "2": "3"}
        assert not any(m.is_stand_in for m in moved.values())

    def test_a_deleted_group_goes_to_its_stand_in(self) -> None:
        page = _page("A", "B", "C")
        ids = PageGroupIds(page)
        ids.delete(page["1"], page["0"])

        moved = ids.get_moved(_renumbered(page["0"], page["2"]))

        assert moved == {
            "0": MovedGroup("0", is_stand_in=False),
            "1": MovedGroup("0", is_stand_in=True),
            "2": MovedGroup("1", is_stand_in=False),
        }

    def test_a_stand_in_deleted_in_turn_is_followed(self) -> None:
        page = _page("A", "B", "C")
        ids = PageGroupIds(page)
        ids.delete(page["2"], page["1"])
        ids.delete(page["1"], page["0"])

        moved = ids.get_moved({"0": page["0"]})

        assert moved["2"] == MovedGroup("0", is_stand_in=True)

    def test_an_id_given_out_again_is_not_the_deleted_group(self) -> None:
        page = _page("A", "B")
        ids = PageGroupIds(page)
        ids.delete(page["1"], page["0"])

        moved = ids.get_moved({"0": page["0"], "1": {"ai_text": "NEW"}})

        assert moved["1"] == MovedGroup("0", is_stand_in=True)

    def test_equal_groups_are_told_apart(self) -> None:
        page = _page("HA!", "HA!")
        ids = PageGroupIds(page)

        moved = ids.get_moved(_renumbered(page["1"], page["0"]))

        assert {old: m.group_id for old, m in moved.items()} == {"0": "1", "1": "0"}

    def test_a_page_left_with_no_groups_moves_nothing(self) -> None:
        page = _page("A")
        ids = PageGroupIds(page)
        ids.delete(page["0"], None)

        assert ids.get_moved({}) == {}
