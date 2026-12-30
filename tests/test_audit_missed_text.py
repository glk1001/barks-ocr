"""Which pages the missed-text audit can judge, by what their captures hold."""

import json
from pathlib import Path
from typing import Any

import pytest
from audit_missed_text import NO_CAPTURE, NO_LETTERING_LIST, UNREAD_CAPTURE, page_capture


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
