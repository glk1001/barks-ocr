"""Tests for the troops: a group's plain name covers any member who cannot be told apart."""

import pytest
from barks_fantagraphics.barks_tags import BARKS_TAGGED_TITLES, Tags
from barks_fantagraphics.barks_titles import Titles

from barks_ocr.utils.story_cast import all_character_tags, story_characters
from barks_ocr.utils.vision_schema import (
    HARPIES,
    TROOPS,
    hidden_cast_name,
    is_valid_speaker,
    roster_text,
)

SISTERS = ("Harpie Agnes", "Harpie Bessie", "Harpie Fay", "Harpie Ila", "Harpie Inez")


def test_a_story_with_the_sisters_has_the_harpies_too() -> None:
    cast = story_characters(Titles.GOLDEN_FLEECING_THE)

    assert set(SISTERS) <= set(cast)
    assert HARPIES in cast
    assert is_valid_speaker(HARPIES, cast)


def test_no_other_story_has_the_harpies() -> None:
    cast = story_characters(Titles.TERROR_OF_THE_BEAGLE_BOYS)

    assert HARPIES not in cast
    assert not is_valid_speaker(HARPIES, cast)


def test_the_named_members_of_a_troop_are_tags() -> None:
    """A tag renamed in the reader would leave its troop out of every story, silently."""
    tags = set(all_character_tags())

    assert {name for troop in TROOPS for name in troop.named} <= tags


def test_a_troop_without_named_members_is_a_tag_itself() -> None:
    tags = {tag.value for tag in BARKS_TAGGED_TITLES if isinstance(tag, Tags)}

    assert {troop.name for troop in TROOPS if not troop.named} <= tags


@pytest.mark.parametrize("label", ["other:a harpie", "other:the Harpies", "other:a harpy"])
def test_an_unnamed_harpie_is_the_harpies(label: str) -> None:
    assert hidden_cast_name(label, story_characters(Titles.GOLDEN_FLEECING_THE)) == HARPIES


def test_an_unnamed_harpie_elsewhere_hides_nobody() -> None:
    assert hidden_cast_name("other:a harpie", ["The Beagle Boys"]) is None


def test_a_harpie_with_a_name_is_still_found() -> None:
    cast = story_characters(Titles.GOLDEN_FLEECING_THE)

    assert hidden_cast_name("other:Agnes", cast) == "Harpie Agnes"


def test_the_roster_gives_the_rule_only_where_the_troop_is() -> None:
    rule = f"`{HARPIES}` ALSO NAMES ONE HARPIE"

    assert rule in roster_text(story_characters(Titles.GOLDEN_FLEECING_THE))
    assert rule not in roster_text(["The Beagle Boys"])
