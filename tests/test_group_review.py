"""What the kivy editor's panel shows for a group, and when that can be stored."""

from typing import Any

import pytest

from barks_ocr.utils.group_review import GroupReview, SpeakerChoice

GROUP: dict[str, Any] = {
    "type": "thought",
    "speaker": "Huey",
    "cap_colour": "red",
    "identified_by": ["cap-colour", "balloon-tail"],
}


def _choice(speaker: str, *identified_by: str) -> SpeakerChoice:
    return SpeakerChoice(speaker, None, identified_by, "")


class TestFromGroup:
    def test_the_stored_values(self) -> None:
        review = GroupReview.from_group(GROUP, ())

        assert review.type_name == "thought"
        assert review.speaker == SpeakerChoice("Huey", "red", ("balloon-tail", "cap-colour"), "")

    def test_a_group_the_vision_pass_never_saw(self) -> None:
        assert GroupReview.from_group({}, ()) == GroupReview("dialogue", _choice(""))

    def test_a_cast_name_stored_behind_the_prefix_is_that_name(self) -> None:
        group = {"speaker": "other:Goldie O'Gilt"}

        assert GroupReview.from_group(group, ["Goldie O'Gilt"]).speaker.speaker == "Goldie O'Gilt"
        assert GroupReview.from_group(group, ()).speaker.speaker == "other:Goldie O'Gilt"


class TestGetProblem:
    @pytest.mark.parametrize("choice", [_choice("Huey", "cap-colour"), _choice("none")])
    def test_a_whole_call_has_none(self, choice: SpeakerChoice) -> None:
        assert choice.get_problem() == ""

    @pytest.mark.parametrize(
        ("choice", "problem"),
        [
            (_choice("", "hat"), "Pick a speaker"),
            (_choice("other:", "hat"), "Type a name"),
            (_choice("Huey"), "no evidence"),
        ],
    )
    def test_what_is_missing(self, choice: SpeakerChoice, problem: str) -> None:
        assert problem in choice.get_problem()


class TestWithSpeaker:
    BLUE_DEWEY = SpeakerChoice("Dewey", "blue", ("balloon-tail", "cap-colour"), "a note")

    @pytest.mark.parametrize("speaker", ["Huey", "Louie", "nephews"])
    def test_a_nephew_keeps_the_cap(self, speaker: str) -> None:
        assert self.BLUE_DEWEY.with_speaker(speaker) == SpeakerChoice(
            speaker, "blue", ("balloon-tail", "cap-colour"), "a note"
        )

    @pytest.mark.parametrize(
        "speaker", ["Daisy", "Grandma Duck", "other:a Duckburgian", "other:Donald and Huey"]
    )
    def test_anybody_else_drops_the_cap_and_its_evidence(self, speaker: str) -> None:
        assert self.BLUE_DEWEY.with_speaker(speaker) == SpeakerChoice(
            speaker, None, ("balloon-tail",), "a note"
        )

    def test_a_call_resting_on_the_cap_alone_asks_for_evidence(self) -> None:
        choice = SpeakerChoice("Huey", "red", ("cap-colour",), "").with_speaker("Donald")

        assert "no evidence" in choice.get_problem()
