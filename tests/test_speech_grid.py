"""The grid's cells, and what it takes for a volume to be finished."""

from pathlib import Path

import pytest
import speech_grid
from rich.console import Console
from speech_grid import Row, check_cell, print_grid, read_cell
from volume_audit import Finding, NotJudged, VolumeAudit

from barks_ocr.utils.speech_reads import READINGS, ReadState

DONE = ReadState(2, (), ())
NEVER = ReadState(0, (), ("020", "021"))
TYPO = Finding("near_typo", 7, "020", None, "1", "x")


def _row(*findings: Finding, art: ReadState = DONE, skips: int = 0) -> Row:
    not_judged = [NotJudged("missed", 7, "020", "no capture")] * skips
    audit = VolumeAudit(7, 2, 9, list(findings), not_judged)
    return Row(audit, dict.fromkeys(READINGS, DONE) | {"art": art})


def test_a_finished_volume_has_nothing_open_and_is_read_as_it_is() -> None:
    assert _row().is_finished()
    assert not _row(TYPO).is_finished()
    assert not _row(art=NEVER).is_finished()
    assert not _row(art=ReadState(1, ("020",), ())).is_finished()


def test_a_volume_with_nothing_in_it_is_not_finished() -> None:
    assert not Row(VolumeAudit(7, 0, 0, [], []), dict.fromkeys(READINGS, DONE)).is_finished()


@pytest.mark.parametrize(
    ("found", "skipped", "cell"), [(0, 0, "·"), (3, 0, "3"), (0, 5, "?5"), (3, 5, "3 ?5")]
)
def test_a_check_cell(found: int, skipped: int, cell: str) -> None:
    assert check_cell("missed", found, skipped).plain == cell


@pytest.mark.parametrize(
    ("state", "cell"),
    [
        (DONE, "·"),
        (NEVER, "never"),
        (ReadState(1, ("020",), ()), "1 old"),
        (ReadState(0, ("020",), ("021", "022")), "1 old 2 new"),
    ],
)
def test_a_reading_cell(state: ReadState, cell: str) -> None:
    assert read_cell(state).plain == cell


def test_a_check_with_something_to_say_has_a_column_and_the_rest_are_named() -> None:
    console = Console(width=200, record=True, quiet=False)
    print_grid([_row(TYPO, skips=1)], console)
    text = console.export_text()
    grid, _, below = text.partition("Nothing open in any volume:")
    assert "typo" in grid
    assert "missed" in grid
    assert "end logo" in below
    assert "near typo" not in below


def test_recording_adds_a_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    reads = tmp_path / "reads.txt"
    reads.write_text("# header\n")
    monkeypatch.setattr(speech_grid, "READS_FILE", reads)
    monkeypatch.setattr(speech_grid, "get_folder", lambda _volume: tmp_path / "vol")
    monkeypatch.setattr(speech_grid, "get_commit_to_record", lambda _repo, _folder: "abc123456")
    speech_grid.record("bold", [14], "all", "2027-01-02")
    assert reads.read_text() == "# header\nbold 14 all abc123456  # 2027-01-02\n"
