"""When a reading of the speech is due again, on a speech repo made for the test."""

import json
import subprocess
from pathlib import Path

import pytest

from barks_ocr.utils.speech_reads import (
    GROUPS_SUFFIX,
    ReadRecord,
    ReadState,
    get_commit_to_record,
    get_read_states,
    load_read_records,
)

FOLDER = "Carl Barks Vol. 7 - A Volume"
ALL_READINGS = ("script", "bold", "foot", "art")


def _group(text: str, speaker: str = "Donald", kind: str = "dialogue") -> dict:
    return {"ai_text": text, "speaker": speaker, "type": kind, "panel_num": 1}


HELLO, SIGN = _group("HELLO, [b]BOYS[/b]!"), _group("BANK", "none", "background")
THOUGHT, OOF = _group("I WONDER ...", kind="thought"), _group("OOF!", kind="sound_effect")
PAGE = [HELLO, SIGN, THOUGHT, OOF]


class SpeechRepo:
    """A git repo with one volume in it."""

    def __init__(self, path: Path) -> None:
        self.path = path
        (path / FOLDER).mkdir(parents=True)
        self.git("init", "-q")

    def git(self, *args: str) -> str:
        options = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null"]
        command = ["git", "-C", str(self.path), *options, *args]
        done = subprocess.run(command, capture_output=True, text=True, check=True)  # noqa: S603
        return done.stdout.strip()

    def write(self, page: str, groups: list[dict]) -> None:
        page_json = {"groups": {str(i): group for i, group in enumerate(groups)}}
        (self.path / FOLDER / f"{page}{GROUPS_SUFFIX}").write_text(json.dumps(page_json))

    def commit(self) -> str:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "x")
        return self.git("rev-parse", "HEAD")

    def due(self, commit: str) -> set[str]:
        """Return the readings that are due again, all of them made at *commit*."""
        records = [ReadRecord(reading, 7, None, commit) for reading in ALL_READINGS]
        states = get_read_states(self.path, FOLDER, 7, records)
        return {reading for reading, state in states.items() if not state.is_done()}


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SpeechRepo:
    for name in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX"):
        monkeypatch.delenv(name, raising=False)
    return SpeechRepo(tmp_path / "speech")


@pytest.mark.parametrize(
    ("groups", "due"),
    [
        (PAGE, set()),
        ([_group("HELLO -- [b]BOYS[/b]!"), SIGN, THOUGHT, OOF], {"art"}),
        ([_group("[b]HELLO[/b], BOYS!"), SIGN, THOUGHT, OOF], {"bold", "art"}),
        ([_group("HELLO, [b]BOY[/b]!"), SIGN, THOUGHT, OOF], {"script", "bold", "art"}),
        ([HELLO, SIGN, _group("I WONDER ..."), OOF], {"foot", "art"}),
        ([HELLO, SIGN, THOUGHT, _group("OOF!")], {"bold", "art"}),
        ([HELLO, THOUGHT, SIGN, OOF], {"script", "art"}),
        ([HELLO, SIGN, SIGN, THOUGHT, OOF], {"script", "art"}),
        ([HELLO, HELLO, SIGN, THOUGHT, OOF], {"script", "bold", "foot", "art"}),
    ],
    ids=[
        "nothing",
        "punctuation",
        "bold",
        "a word",
        "a balloon type",
        "a sound retyped",
        "the order",
        "a new sign",
        "a new balloon",
    ],
)
def test_a_reading_is_due_again_for_what_it_looked_at(
    repo: SpeechRepo, groups: list[dict], due: set[str]
) -> None:
    repo.write("020", PAGE)
    commit = repo.commit()
    repo.write("020", groups)
    assert repo.due(commit) == due


def test_a_name_changed_throughout_is_not_a_change_of_speaker(repo: SpeechRepo) -> None:
    repo.write("020", [_group("HA!", "Foxy Pete"), _group("NO!")])
    repo.write("021", [_group("HO!", "other:Foxy Pete")])
    commit = repo.commit()
    repo.write("020", [_group("HA!", "Black Pete"), _group("NO!")])
    repo.write("021", [_group("HO!", "Black Pete")])
    assert repo.due(commit) == set()


def test_a_page_read_again_since_does_not_undo_that(repo: SpeechRepo) -> None:
    for page in ("020", "021", "022"):
        repo.write(page, [_group("HA!", "Foxy Pete"), _group("NO!")])
    first = repo.commit()
    for page in ("020", "021", "022"):
        repo.write(page, [_group("HA!", "Black Pete"), _group("NO!")])
    second = repo.commit()
    records = [
        ReadRecord("script", 7, None, first),
        ReadRecord("script", 7, frozenset({20}), second),
    ]
    assert get_read_states(repo.path, FOLDER, 7, records)["script"].is_done()

    repo.write("020", [_group("HA HA!", "Black Pete"), _group("NO!")])
    assert get_read_states(repo.path, FOLDER, 7, records)["script"].changed == ("020",)


def test_a_name_changed_to_one_already_in_the_volume_is(repo: SpeechRepo) -> None:
    repo.write("020", [_group("HA!", "Foxy Pete")])
    repo.write("021", [_group("HO!", "Black Pete")])
    commit = repo.commit()
    repo.write("020", [_group("HA!", "Black Pete")])
    assert repo.due(commit) == {"script", "art"}


def test_a_line_given_to_somebody_else_is(repo: SpeechRepo) -> None:
    repo.write("020", [_group("HA!", "Huey"), _group("NO!")])
    commit = repo.commit()
    repo.write("020", [_group("HA!"), _group("NO!")])
    assert repo.due(commit) == {"script", "art"}


def test_pages_never_read_and_pages_read_later(repo: SpeechRepo) -> None:
    for page in ("020", "021", "022"):
        repo.write(page, PAGE)
    first = repo.commit()
    repo.write("021", [HELLO])
    repo.write("023", PAGE)
    second = repo.commit()
    records = [
        ReadRecord("art", 7, frozenset({20, 21}), first),
        ReadRecord("art", 8, None, first),
    ]
    state = get_read_states(repo.path, FOLDER, 7, records)["art"]
    assert state == ReadState(1, ("021",), ("022", "023"))

    records.append(ReadRecord("art", 7, frozenset({21, 22, 23}), second))
    assert get_read_states(repo.path, FOLDER, 7, records)["art"].is_done()


def test_a_reading_is_recorded_only_once_its_changes_are_committed(repo: SpeechRepo) -> None:
    repo.write("020", PAGE)
    commit = repo.commit()
    assert commit.startswith(get_commit_to_record(repo.path, FOLDER))
    repo.write("020", [HELLO])
    with pytest.raises(ValueError, match="not committed"):
        get_commit_to_record(repo.path, FOLDER)


class TestTheRecord:
    def test_a_line_is_a_reading_a_volume_its_pages_and_a_commit(self, tmp_path: Path) -> None:
        path = tmp_path / "reads.txt"
        path.write_text("# header\n\nbold 7 all abc123  # 2026-12-29\nart 8 20-22 def456\n")
        assert load_read_records(path) == [
            ReadRecord("bold", 7, None, "abc123"),
            ReadRecord("art", 8, frozenset({20, 21, 22}), "def456"),
        ]

    @pytest.mark.parametrize("line", ["bold 7 abc123", "bald 7 all abc123", "bold x all abc123"])
    def test_a_line_it_cannot_read_stops_it(self, tmp_path: Path, line: str) -> None:
        path = tmp_path / "reads.txt"
        path.write_text(f"{line}\n")
        with pytest.raises(ValueError, match=r"reads\.txt:1"):
            load_read_records(path)

    def test_the_one_in_the_repo_loads(self) -> None:
        assert load_read_records()
