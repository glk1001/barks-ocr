"""Tests for `barks-speech`: what it finds, counts and replaces, on a few made-up balloons."""

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest
from barks_fantagraphics.data_export.errors import ExportError
from typer.testing import CliRunner, Result

from barks_ocr.tools import barks_speech
from barks_ocr.tools.kivy_editor import QueueEntry, load_queue_file
from barks_ocr.utils import speech_table
from barks_ocr.utils.speech_replace import Refusal, get_change, read_page
from barks_ocr.utils.speech_search import Search, get_words_pattern, take_sample
from barks_ocr.utils.speech_table import Balloon, load_balloons
from barks_ocr.utils.vision_schema import speaker_key

ANDES = "Lost in the Andes!"
POSIES = "Donald's Posy Patch"

DONALD = Balloon(
    title=ANDES,
    year=1948,
    volume=7,
    image="014",
    story_page="2",
    panel=3,
    number=1,
    type="dialogue",
    speaker="Donald",
    confidence="high",
    identified_by="balloon-tail",
    speaker_reviewed=True,
    type_reviewed=False,
    text="THAT DUCK HAS\nSQUARE EGGS!",
    group_id="5",
)
NEPHEW = replace(DONALD, number=2, speaker="Huey", text="WHAT DUCKS?", group_id="8")
CROWD = replace(
    DONALD,
    title=POSIES,
    year=1946,
    volume=5,
    image="030",
    speaker="other:the Crowd",
    speaker_reviewed=False,
    identified_by="",
    text="SQUARE\nPOSIES!",
    group_id="2",
)
SOUND = replace(
    CROWD,
    panel=4,
    type="sound_effect",
    speaker="none",
    confidence="low",
    text="BANG!",
    group_id="3",
)
BALLOONS = [CROWD, SOUND, DONALD, NEPHEW]


def _search(search: Search) -> list[Balloon]:
    return [balloon for balloon in BALLOONS if search.matches(balloon)]


class TestSearch:
    def test_nothing_asked_for_is_everything(self) -> None:
        assert _search(Search()) == BALLOONS

    @pytest.mark.parametrize(
        ("words", "is_regex", "found"),
        [
            ("duck", False, [DONALD]),  # Not "DUCKS".
            ("duck", True, [DONALD, NEPHEW]),
            ("has square  eggs", False, [DONALD]),  # Over the line break.
            ("eggs!", False, [DONALD]),
            ("what ducks?", False, [NEPHEW]),
            ("goose", False, []),
        ],
    )
    def test_words(self, words: str, is_regex: bool, found: list[Balloon]) -> None:
        assert _search(Search(pattern=get_words_pattern(words, is_regex=is_regex))) == found

    @pytest.mark.parametrize(
        ("speakers", "found"),
        [
            ({speaker_key("donald")}, [DONALD]),
            ({"other:"}, [CROWD]),
            ({speaker_key("other:The crowd")}, [CROWD]),
            ({speaker_key("the crowd")}, [CROWD]),
            ({"none", speaker_key("Huey")}, [SOUND, NEPHEW]),
        ],
    )
    def test_speakers_in_any_case(self, speakers: set[str], found: list[Balloon]) -> None:
        assert _search(Search(speakers=frozenset(speakers))) == found

    def test_the_rest(self) -> None:
        assert _search(Search(types=frozenset({"sound_effect"}))) == [SOUND]
        assert _search(Search(years=frozenset({1948}))) == [DONALD, NEPHEW]
        assert _search(Search(volumes=frozenset({5}), titles=frozenset({ANDES}))) == []
        assert _search(Search(unreviewed=True)) == [CROWD, SOUND]
        assert _search(Search(confidences=frozenset({"low", "medium"}))) == [SOUND]
        # Nobody made the sound, so there is nothing missing.
        assert _search(Search(missing_evidence=True)) == [CROWD]

    def test_a_sample_is_spread_out(self) -> None:
        many = [replace(DONALD, panel=panel) for panel in range(1, 11)]
        taken = take_sample([*many, CROWD], lambda balloon: balloon.speaker, 2)
        assert taken == [many[0], many[5], CROWD]


@pytest.fixture
def _balloons(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(barks_speech, "load_balloons", lambda: BALLOONS)


def _run(*args: str) -> Result:
    return CliRunner().invoke(barks_speech.app, args)


@pytest.mark.usefixtures("_balloons")
class TestFind:
    def test_it_says_where_and_who(self) -> None:
        result = _run("find", "square eggs", "--title", ANDES.upper())
        assert result.exit_code == 0
        assert f"{ANDES} (1948), volume 7" in result.output
        assert (
            "page 2, image 014, panel 3  Donald: THAT DUCK HAS SQUARE EGGS!  [g5]" in result.output
        )
        assert "1 found in 1 title(s)." in result.output

    def test_it_says_when_there_are_more(self) -> None:
        result = _run("find", "--limit", "1")
        assert "4 found" in result.output
        assert "Only the first 1 are shown" in result.output

    def test_the_editor_can_read_the_queue(self, tmp_path: Path) -> None:
        file = tmp_path / "queue.txt"
        result = _run("find", "square", "--limit", "1", "--queue", str(file))
        assert result.exit_code == 0
        # All of them, whatever is shown, and none of the words.
        assert load_queue_file(file) == [
            QueueEntry(5, 30, "easyocr", 2, "found"),
            QueueEntry(7, 14, "easyocr", 5, "found"),
        ]
        assert "SQUARE" not in file.read_text().upper()

    def test_a_queue_that_is_there_is_left_alone(self, tmp_path: Path) -> None:
        file = tmp_path / "queue.txt"
        file.write_text("half worked")
        assert _run("find", "square", "--queue", str(file)).exit_code != 0
        # Nor is it left to be taken for the queue of a search that found nothing.
        nothing = _run("find", "goose", "--queue", str(file))
        assert "is there already" in " ".join(nothing.output.split())
        assert file.read_text() == "half worked"

    @pytest.mark.parametrize(
        ("args", "kind"),
        [
            (["--unreviewed"], "vision-speaker"),
            (["--confidence", "low,medium"], "vision-speaker"),
            (["--missing-evidence"], "vision-speaker"),
            (["--missing-evidence", "--queue-kind", "found"], "found"),
            (["--type", "dialogue"], "found"),
        ],
    )
    def test_a_queue_of_doubtful_speakers_says_so(
        self, args: list[str], kind: str, tmp_path: Path
    ) -> None:
        # The editor has a "Confirm Speaker" button for these alone.
        file = tmp_path / "queue.txt"
        assert _run("find", *args, "--queue", str(file)).exit_code == 0
        assert {entry.issue_type for entry in load_queue_file(file)} == {kind}

    def test_nothing_found_is_a_failure_and_names_who_is_near(self) -> None:
        result = _run("find", "--speaker", "crowd")
        assert result.exit_code == 1
        assert "These are near: other:the Crowd" in result.output

    @pytest.mark.parametrize(
        ("args", "message"),
        [
            (["--title", "Lost in Andes!"], ANDES),
            (["--type", "shout"], "no type shout"),
            (["--year", "fifties"], "fifties"),
            (["--confidence", "sure"], "high, medium, low"),
            (["(", "--regex"], "not a regular expression"),
        ],
    )
    def test_a_slip_is_explained(self, args: list[str], message: str) -> None:
        result = _run("find", *args)
        assert result.exit_code != 0
        assert message in " ".join(re.sub(r"[│╭╮╰╯─]", " ", result.output).split())


@pytest.mark.usefixtures("_balloons")
class TestStats:
    @pytest.mark.parametrize(
        ("by", "names"),
        [
            ("speaker", ["Donald", "Huey", "none", "other:the Crowd", "all"]),
            ("type", ["dialogue", "sound_effect", "all"]),
            ("volume", ["5", "7", "all"]),
            ("year", ["1946", "1948", "all"]),
        ],
    )
    def test_the_rows(self, by: str, names: list[str]) -> None:
        rows = _run("stats", "--by", by).output.splitlines()[1:]
        assert [re.split(r"  +", row.strip())[0] for row in rows] == names

    def test_the_counts(self) -> None:
        last = _run("stats", "--by", "type").output.splitlines()[-1].split()
        assert last == ["all", "4", "10", "2", "2"]


@pytest.mark.usefixtures("_balloons")
class TestScript:
    def test_it_is_the_whole_story_in_order(self, tmp_path: Path) -> None:
        result = _run("script", "--title", ANDES, "--format", "json", "-o", str(tmp_path))
        assert result.exit_code == 0
        (file,) = tmp_path.iterdir()
        story = json.loads(file.read_text())
        assert (story["title"], story["volume"]) == (ANDES, 7)
        assert [line["group_id"] for line in story["lines"]] == ["5", "8"]

    def test_to_read(self) -> None:
        out = _run("script", "--title", ANDES).output
        assert "Fantagraphics volume 7 - easyocr - 1 page(s), 2 line(s)" in out
        assert "    Donald  THAT DUCK HAS\n            SQUARE EGGS!\n    Huey    WHAT DUCKS?" in out
        assert "BANG! [sound_effect]" in _run("script", "--title", POSIES).output

    def test_for_a_second_reader(self) -> None:
        lines = _run("script", "--title", ANDES, "--format", "reader").output.splitlines()
        assert lines[1].startswith("# tagged cast")
        assert "014 p3 g5 | Donald [dialogue] | THAT DUCK HAS / SQUARE EGGS!" in lines

    def test_it_asks_which(self) -> None:
        assert _run("script").exit_code != 0


def _get_after(stored: str, old: str, new: str) -> str | Refusal | None:
    change = get_change(stored, re.compile(old), new)
    return None if change is None else change.refusal or change.after


class TestGetChange:
    def test_bold_stays_where_it_is(self) -> None:
        assert _get_after("[b]TEH[/b] DUCK", "TEH", "THE") == "[b]THE[/b] DUCK"

    def test_words_that_are_not_there(self) -> None:
        assert _get_after("THE DUCK", "TEH", "THE") is None

    def test_a_tag_inside_the_words_is_left_to_a_person(self) -> None:
        assert _get_after("TEH [b]DUCK[/b]", "TEH DUCK", "THE DUCK") == Refusal.MARKUP

    @pytest.mark.parametrize("stored", ["TEH\nDUCK", "SAW TEH DUCK, TEH\nDUCK", "T\u00ad\nEH DUCK"])
    def test_words_over_a_line_break_are_left_to_a_person(self, stored: str) -> None:
        # Changing only the one that is on one line would look finished.
        assert _get_after(stored, "TEH DUCK", "THE DUCK") == Refusal.LINE_BREAK

    def test_a_line_break_can_be_asked_for(self) -> None:
        assert _get_after("TEH\nDUCK", "TEH\nDUCK", "THE\nDUCK") == "THE\nDUCK"

    def test_a_bracket_put_in_is_not_taken_for_a_tag(self) -> None:
        assert _get_after("[b]SOB[/b]", "SOB", "[SOB]") == "[b]&bl;SOB&br;[/b]"


class TestReplace:
    @pytest.fixture
    def file(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _balloons: None) -> Path:
        file = tmp_path / "014.json"
        groups = {
            "5": {"ai_text": "THAT DUCK HAS\nSQUARE EGGS!", "note": "caf\u00e9"},
            "8": {"ai_text": "WHAT DUCKS?"},
        }
        file.write_text(json.dumps({"groups": groups}, indent=4))
        monkeypatch.setattr(barks_speech, "get_ocr_prelim_groups_json_file", lambda *_args: file)
        return file

    def test_it_only_shows_what_it_would_do(self, file: Path) -> None:
        before = file.read_bytes()
        result = _run("replace", "DUCK", "GOOSE", "--volume", "7")
        assert "+ THAT GOOSE HAS / SQUARE EGGS!" in result.output
        assert "2 balloon(s) would change" in result.output
        assert file.read_bytes() == before

    def test_it_changes_only_those_words(self, file: Path) -> None:
        before = file.read_text()
        result = _run("replace", "DUCK", "GOOSE", "--volume", "7", "--write")
        assert "2 balloon(s) changed, in volume(s) 7." in result.output
        assert file.read_text() == before.replace("DUCK", "GOOSE")
        assert [path.name for path in file.parent.iterdir()] == [file.name]

    def test_it_changes_only_what_was_chosen(self, file: Path) -> None:
        _run("replace", "DUCK", "GOOSE", "--volume", "7", "--speaker", "Huey", "--write")
        texts = [group["ai_text"] for group in read_page(file)["groups"].values()]
        assert texts == ["THAT DUCK HAS\nSQUARE EGGS!", "WHAT GOOSES?"]

    def test_what_is_typed_is_not_a_regular_expression(self, file: Path) -> None:
        _run("replace", "DUCKS?", r"\1\nDUCKS", "--volume", "7", "--write")
        assert read_page(file)["groups"]["8"]["ai_text"] == "WHAT \\1\nDUCKS"

    def test_a_regular_expression_can_keep_a_part(self, file: Path) -> None:
        _run("replace", r"(\w+) EGGS", r"\1 CHICKENS", "--regex", "--volume", "7", "--write")
        assert read_page(file)["groups"]["5"]["ai_text"] == "THAT DUCK HAS\nSQUARE CHICKENS!"

    def test_a_dash_can_be_typed_by_its_number(self, file: Path) -> None:
        _run("replace", r"(\w) DUCKS", r"\1 \u2014 DUCKS", "--regex", "--volume", "7", "--write")
        assert read_page(file)["groups"]["8"]["ai_text"] == "WHAT \u2014 DUCKS?"

    def test_what_it_leaves_can_be_queued(self, file: Path, tmp_path: Path) -> None:
        queue = tmp_path / "left.txt"
        args = ("replace", "HAS SQUARE", "HAS NO", "--volume", "7", "--queue", str(queue))
        result = _run(*args)
        assert "0 balloon(s) would change" in result.output
        assert "1 left as they are" in result.output
        assert load_queue_file(queue) == [QueueEntry(7, 14, "easyocr", 5, "found")]
        assert file.is_file()

    def test_a_file_laid_out_some_other_way_is_left_alone(self, file: Path) -> None:
        file.write_text(json.dumps(json.loads(file.read_text())))
        before = file.read_bytes()
        result = _run("replace", "DUCK", "GOOSE", "--volume", "7", "--write")
        assert isinstance(result.exception, ValueError)
        assert file.read_bytes() == before


class TestLoadBalloons:
    @pytest.fixture
    def stamps(self, monkeypatch: pytest.MonkeyPatch) -> list[str]:
        """Stands in for the page files: the last of these is what they are now."""
        stamps = ["first"]
        monkeypatch.setattr(speech_table, "_get_stamp", lambda: stamps[-1])
        return stamps

    def test_the_table_is_made_again_only_when_a_file_has_changed(
        self, stamps: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        made: list[str] = []
        real_write = speech_table.write_sqlite

        def write(tables: list, file: Path) -> dict[str, int]:
            made.append(stamps[-1])
            empty = [replace(table, get_rows=list) for table in tables]
            return real_write(empty, file)

        monkeypatch.setattr(speech_table, "write_sqlite", write)
        table_file = tmp_path / "cache" / "speech.sqlite"
        assert load_balloons(table_file) == []
        assert load_balloons(table_file) == []
        stamps.append("second")
        assert load_balloons(table_file) == []
        assert made == ["first", "second"]
        assert list(table_file.parent.iterdir()) == [table_file]
        assert table_file.stat().st_mode & 0o077 == 0  # Nobody else's to read.

    def test_a_table_that_cannot_be_made_is_explained(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def fail() -> None:
            message = "Group 9 is in no panel"
            raise ExportError(message)

        monkeypatch.setattr(barks_speech, "load_balloons", fail)
        result = _run("find", "duck")
        assert result.exit_code == 1
        assert "Group 9 is in no panel" in result.output
