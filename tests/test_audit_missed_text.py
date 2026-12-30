"""What the missed-text audit can judge, and what it takes to be boxed already."""

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from audit_missed_text import (
    NO_CAPTURE,
    NO_LETTERING_LIST,
    UNREAD_CAPTURE,
    PageIndex,
    classify,
    comparable,
    page_capture,
)
from barks_fantagraphics.speech_groupers import OcrTypes


def _capture(tmp_path: Path, **fields: Any) -> Path:  # noqa: ANN401 -- raw JSON.
    file = tmp_path / "012-page-capture.json"
    file.write_text(json.dumps(fields))
    return file


def test_a_capture_that_names_its_model_is_judged(tmp_path: Path) -> None:
    file = _capture(tmp_path, capture_model="a model", visible_text=["REWARD"])

    assert page_capture(file) == (["REWARD"], "")


def test_an_empty_list_is_a_page_read_and_found_to_have_no_lettering(tmp_path: Path) -> None:
    assert page_capture(_capture(tmp_path, capture_model="a model", visible_text=[])) == ([], "")


@pytest.mark.parametrize("visible", [["REWARD"], []])
def test_an_early_capture_that_names_no_model_is_judged_too(
    tmp_path: Path, visible: list[str]
) -> None:
    file = _capture(tmp_path, characters=["Donald"], visible_text=visible)

    assert page_capture(file) == (visible, "")


def test_what_cannot_be_judged_says_why(tmp_path: Path) -> None:
    assert page_capture(tmp_path / "none.json") == ([], NO_CAPTURE)
    assert page_capture(_capture(tmp_path, visible_text=[])) == ([], UNREAD_CAPTURE)
    assert page_capture(_capture(tmp_path, capture_model="a model")) == ([], NO_LETTERING_LIST)


def _verdict(lettering: str, wanted: int, *signs: str, spoken: tuple[str, ...] = ()) -> str:
    engine = OcrTypes.EASYOCR
    lettered = {comparable(text) for text in signs}
    texts = [comparable(text) for text in (*signs, *spoken)]
    index = PageIndex(
        per_engine={engine: set(texts)},
        counts={engine: Counter(texts)},
        lettering={engine: lettered},
        every_text=set(texts),
        logos=set(),
    )
    return classify(comparable(lettering), lettering, wanted, index)[0]


class TestBoxedInARow:
    def test_a_sign_repeated_in_one_group_is_boxed(self) -> None:
        assert _verdict("BILL", 1, "BILL\nBILL\nBILL") == "covered"

    def test_a_row_counts_for_as_many_as_it_holds(self) -> None:
        assert _verdict("BILL", 3, "BILL\nBILL", "BILL") == "covered"
        assert _verdict("BILL", 4, "BILL\nBILL", "BILL") == "missing"

    def test_a_longer_text_with_the_sign_in_it_is_not_a_row(self) -> None:
        assert _verdict("BILL", 1, "BILLBOARD") == "missing"
        assert _verdict("BILL", 1, spoken=("PAY THE BILL!",)) == "missing"


def test_a_cent_sign_is_what_a_capture_writes_as_a_c() -> None:
    assert _verdict("1c", 1, "1\u00a2") == "covered"
