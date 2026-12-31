"""Choose speech groups by their words, speaker, type, title, volume and year."""

import re
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from barks_ocr.utils.speech_table import Balloon
from barks_ocr.utils.vision_schema import OTHER_PREFIX, VISION_SPEAKER_ISSUE, speaker_key

# What a queue line says it is for. The editor offers "Confirm Speaker" on the second kind.
FOUND_ISSUE = "found"

QUEUE_KINDS = (FOUND_ISSUE, VISION_SPEAKER_ISSUE)

_ENGINE = "easyocr"


def get_words_pattern(words: str, *, is_regex: bool = False) -> re.Pattern[str]:
    """Return a pattern that finds words whatever their case.

    Args:
        words: A word, or several in a row; whole ones, so "duck" is not in "ducks".
        is_regex: Take them as a regular expression, which can match a part of a word.

    Returns:
        The pattern, for text on one line.

    Raises:
        re.error: The regular expression is not a valid one.

    """
    if is_regex:
        return re.compile(words, re.IGNORECASE)
    phrase = r"\s+".join(re.escape(word) for word in words.split())
    return re.compile(rf"(?<!\w){phrase}(?!\w)", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Search:
    """What to look for. A field left as it is lets everything through.

    Attributes:
        pattern: What the words must match, on one line.
        speakers: Speakers, as `speaker_key` gives them, with or without "other:" before a
            name that is stored with it. "other:" alone is all of those.
        types: The types, as stored: "sound_effect".
        titles: The titles.
        volumes: The volumes.
        years: The years the stories were sent in.
        confidences: How sure the speaker is, as stored: "low".
        unreviewed: Only those whose speaker nobody has passed.
        missing_evidence: Only speakers with no word of how they were told.

    """

    pattern: re.Pattern[str] | None = None
    speakers: frozenset[str] = frozenset()
    types: frozenset[str] = frozenset()
    titles: frozenset[str] = frozenset()
    volumes: frozenset[int] = frozenset()
    years: frozenset[int] = frozenset()
    confidences: frozenset[str] = frozenset()
    unreviewed: bool = False
    missing_evidence: bool = False

    def _has_speaker(self, balloon: Balloon) -> bool:
        if OTHER_PREFIX in self.speakers and balloon.speaker.startswith(OTHER_PREFIX):
            return True
        key = speaker_key(balloon.speaker)
        return key in self.speakers or key.removeprefix(OTHER_PREFIX) in self.speakers

    def matches(self, balloon: Balloon) -> bool:
        """Return whether a balloon is one of those looked for."""
        return (
            (not self.volumes or balloon.volume in self.volumes)
            and (not self.titles or balloon.title in self.titles)
            and (not self.years or balloon.year in self.years)
            and (not self.types or balloon.type in self.types)
            and (not self.confidences or balloon.confidence in self.confidences)
            and (not self.speakers or self._has_speaker(balloon))
            and not (self.unreviewed and balloon.speaker_reviewed)
            # A sign or a sound has no speaker to be told.
            and not (self.missing_evidence and (balloon.identified_by or not balloon.is_spoken))
            and (self.pattern is None or self.pattern.search(balloon.one_line_text) is not None)
        )


def take_sample(
    balloons: Sequence[Balloon], get_bucket: Callable[[Balloon], str], limit: int
) -> list[Balloon]:
    """Return at most so many balloons of each bucket, spread evenly through it.

    Taking the first few would take them all from one page, which tests one panel.

    Args:
        balloons: The balloons, in reading order.
        get_bucket: What is to be sampled evenly: the speaker, or the title.
        limit: The most to take of each.

    Returns:
        Those taken, in the order they were.

    """
    buckets: defaultdict[str, list[int]] = defaultdict(list)
    for index, balloon in enumerate(balloons):
        buckets[get_bucket(balloon)].append(index)
    taken: set[int] = set()
    for indexes in buckets.values():
        count = min(limit, len(indexes))
        taken.update(indexes[place * len(indexes) // count] for place in range(count))
    return [balloon for index, balloon in enumerate(balloons) if index in taken]


def get_queue_lines(balloons: Iterable[Balloon], kind: str, about: str) -> list[str]:
    """Return a `kivy_editor` queue that stops at each balloon, page by page.

    No words of the comic go in it: a queue can end up anywhere.

    Args:
        balloons: The balloons.
        kind: What the stops are for, of `QUEUE_KINDS`.
        about: How they were come by, for the first line.

    Returns:
        The lines of the file.

    """
    in_order = sorted(balloons, key=lambda b: (b.volume, b.image, b.panel, b.number))
    return [
        f"# barks-speech, {about}: {len(in_order)} queued",
        *(f"{b.volume} {b.image} {_ENGINE} {b.group_id} {kind}" for b in in_order),
    ]
