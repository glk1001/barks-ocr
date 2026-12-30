"""Which groups are a story's `the End`, and the list of stories without one."""

from pathlib import Path

import pytest

from barks_ocr.utils.end_logo import is_end_logo, load_pages_without_end_logo


@pytest.mark.parametrize("text", ["the End", "THE END.", "[b]THE\nEND![/b]", "YE END"])
def test_an_end_logo(text: str) -> None:
    assert is_end_logo(text)


@pytest.mark.parametrize("text", ["THIS IS THE END!", "COMES THE END OF A PERFECT DAY!", ""])
def test_speech_is_not_an_end_logo(text: str) -> None:
    assert not is_end_logo(text)


def test_the_list_takes_comments_and_blank_lines(tmp_path: Path) -> None:
    path = tmp_path / "list.txt"
    path.write_text("# header\n\n3 049  # A Story\n12 101\n")
    assert load_pages_without_end_logo(path) == {(3, "049"), (12, "101")}


def test_the_shipped_list_loads() -> None:
    assert load_pages_without_end_logo()
