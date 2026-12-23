"""What a reviewer has chosen for a group in the kivy editor, before it is stored.

Storing a choice stamps the group as reviewed, so what is on the screen is kept apart
from the group until the reviewer saves or moves on, and looking at a group without
changing anything stores nothing.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Self

from barks_ocr.utils.vision_schema import (
    CAP_COLOUR_KEY,
    IDENTIFIED_BY_KEY,
    IDENTIFIED_BY_OPTIONS,
    NO_SPEAKER,
    OTHER_PREFIX,
    SPEAKER_KEY,
    SPEAKER_REVIEW_NOTE_KEY,
    TYPE_KEY,
    normalize_speaker,
)

DEFAULT_TYPE = "dialogue"


@dataclass(frozen=True, slots=True)
class SpeakerChoice:
    """Who says a group's words, and what that rests on.

    Attributes:
        speaker: The speaker as stored, "" where no call has been made. The bare
            ``other:`` prefix means that no name has been typed after it yet.
        cap_colour: The cap's colour, or None.
        identified_by: The kinds of evidence, in the order the schema lists them.
        note: The reviewer's own note.

    """

    speaker: str
    cap_colour: str | None
    identified_by: tuple[str, ...]
    note: str

    def get_problem(self) -> str:
        """Return why this cannot be stored, or "" if it can.

        ``vision_apply`` refuses a speaker with no evidence, so one stored here would be
        signed off, out of every review queue, and then rejected by the next apply.
        """
        if not self.speaker:
            return "Pick a speaker."
        if self.speaker == OTHER_PREFIX:
            return f'Type a name for "{OTHER_PREFIX}", or pick another speaker.'
        if self.speaker != NO_SPEAKER and not self.identified_by:
            return f'"{self.speaker}" has no evidence. Tick what the call rests on.'
        return ""


@dataclass(frozen=True, slots=True)
class GroupReview:
    """A group's type and speaker, as stored or as chosen."""

    type_name: str
    speaker: SpeakerChoice

    @classmethod
    def from_group(cls, group: Mapping[str, Any], story_cast: Iterable[str]) -> Self:
        """Return what is stored on a group.

        Args:
            group: The group's JSON.
            story_cast: The story's own cast names, which are stored without a prefix.

        Returns:
            The review, with the speaker in its canonical form.

        """
        speaker = group.get(SPEAKER_KEY)
        evidence = set(group.get(IDENTIFIED_BY_KEY) or ())
        return cls(
            type_name=group.get(TYPE_KEY) or DEFAULT_TYPE,
            speaker=SpeakerChoice(
                speaker=normalize_speaker(speaker, story_cast) if speaker else "",
                cap_colour=group.get(CAP_COLOUR_KEY) or None,
                identified_by=tuple(k for k in IDENTIFIED_BY_OPTIONS if k in evidence),
                note=(group.get(SPEAKER_REVIEW_NOTE_KEY) or "").strip(),
            ),
        )
