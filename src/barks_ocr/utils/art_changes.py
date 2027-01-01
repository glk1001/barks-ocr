"""The changes a reading against the art calls for, and making them once they are ticked.

The changes are written down once, in a JSON list. The page to tick and the edits to the
speech are both made from it, so what is ticked is what is done. Each change is an object::

    {"at": "090 g10",                 a group, or "073 p1" for lettering that has none
     "text": ["GOB", "GOOSE"],        what to put in place of what; only the part that changes
     "type": ["thought", "dialogue"],
     "speaker": ["Louie", "nephews"],
     "cap": ["green", null],
     "identified_by": ["balloon-tail"],
     "note": "Two tails ...",         the group's new vision note; needed with a type or speaker
     "add": [{"text": "90°", "box": [802, 657, 865, 695], "note": "..."}],
     "why": "The balloon has two tails.",      for the page
     "ask": true}                     left alone unless ticked; otherwise made unless ticked

Every ``[before, after]`` pair is checked against the group before anything is changed.
"""

import json
import re
from collections import Counter
from collections.abc import Collection, Iterable, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from barks_fantagraphics.speech_groupers import _group_sort_key
from barks_fantagraphics.speech_markup import validate_markup

from barks_ocr.utils.group_checks import is_short_text, set_acknowledged
from barks_ocr.utils.vision_schema import (
    CAP_COLOUR_KEY,
    CAP_COLOUR_OPTIONS,
    CAP_COLOUR_WAS_KEY,
    DEFAULT_GROUP_STYLE,
    GROUP_TYPES,
    IDENTIFIED_BY_KEY,
    NO_SPEAKER,
    REVIEWED_CONFIDENCE,
    SPEAKER_CONFIDENCE_KEY,
    SPEAKER_KEY,
    SPEAKER_REVIEWED_DATE_KEY,
    SPEAKER_REVIEWED_KEY,
    SPEAKER_WAS_KEY,
    TYPE_KEY,
    TYPE_REVIEWED_DATE_KEY,
    TYPE_REVIEWED_KEY,
    TYPE_WAS_KEY,
    VISION_ADDED_KEY,
    VISION_CORRECTED_TEXT_KEY,
    VISION_NOTE_KEY,
    VISION_TEXT_OK_KEY,
    invalid_identified_by,
    is_valid_speaker,
    narration_mismatch,
)

YES, WRONG, OTHER = "yes", "wrong", "other"

_PLACE = re.compile(r"(\d{3}) ([gp])(\d+)")
_TICK = re.compile(r"(\d+)/(.+?) (yes|wrong|other)(?:\s+\(.*\))?(?:\s+->\s+(.*))?")
_PAIRS = ("text", "type", "speaker", "cap")
_KEYS = frozenset({"at", "identified_by", "note", "add", "why", "ask", *_PAIRS})
_BOX_CORNERS = 4


@dataclass(frozen=True, slots=True)
class NewSign:
    """Lettering to add, which is no balloon and has no speaker."""

    text: str
    box: tuple[int, int, int, int]
    note: str


@dataclass(frozen=True, slots=True)
class Change:
    """One entry of the changes file.

    Attributes:
        key: What the page to tick calls it: "090 g10" or "073 p1 sign".
        page: The scan's number.
        group_id: The group to change, or None when it only adds.
        panel: The panel to add to, or None when it changes a group.
        pairs: What to put in place of what, by "text", "type", "speaker" and "cap".
        identified_by: What tells the new speaker, or None to leave that as it is.
        note: The group's new vision note, or "".
        add: The lettering to add.
        why: What to tell the person who ticks.
        ask: Whether it is left alone unless ticked.

    """

    key: str
    page: str
    group_id: str | None
    panel: int | None
    pairs: Mapping[str, tuple[str | None, str | None]] = field(default_factory=dict)
    identified_by: tuple[str, ...] | None = None
    note: str = ""
    add: tuple[NewSign, ...] = ()
    why: str = ""
    ask: bool = False


@dataclass(frozen=True, slots=True)
class Tick:
    """One line of the list copied from the page: the box ticked, and what was typed."""

    answer: str
    text: str = ""


def _fail(where: str, what: str) -> None:
    msg = f"{where}: {what}"
    raise ValueError(msg)


def _read_change(entry: Mapping[str, Any]) -> Change:
    at = str(entry.get("at"))
    place = _PLACE.fullmatch(at)
    if not place:
        _fail(at, 'not a place, as "090 g10" or "073 p1"')
    assert place
    if unknown := set(entry) - _KEYS:
        _fail(at, f"unknown: {', '.join(sorted(unknown))}")
    pairs = {name: tuple(entry[name]) for name in _PAIRS if name in entry}
    if any(len(pair) != 2 or pair[0] == pair[1] for pair in pairs.values()):  # noqa: PLR2004
        _fail(at, "each change is [before, after], and the two differ")
    is_group = place[2] == "g"
    if is_group == bool(entry.get("add")) or is_group != bool(pairs):
        _fail(at, "a group has something to change, and a panel something to add")
    if {"type", "speaker"} & set(pairs) and not entry.get("note"):
        _fail(at, "a new type or speaker needs a note, for the old one tells of the old")
    signs = []
    for sign in entry.get("add", ()):
        box = tuple(sign["box"])
        if len(box) != _BOX_CORNERS or box[0] >= box[2] or box[1] >= box[3]:
            _fail(at, f"not a box: {box}")
        signs.append(NewSign(sign["text"], box, sign["note"]))
    how = entry.get("identified_by")
    return Change(
        key=at if is_group else f"{at} sign",
        page=place[1],
        group_id=place[3] if is_group else None,
        panel=None if is_group else int(place[3]),
        pairs=pairs,
        identified_by=None if how is None else tuple(how),
        note=entry.get("note", ""),
        add=tuple(signs),
        why=entry.get("why", ""),
        ask=bool(entry.get("ask")),
    )


def load_changes(file: Path) -> list[Change]:
    """Return the changes in a file.

    Args:
        file: The JSON list of changes.

    Returns:
        The changes, in the order written.

    Raises:
        ValueError: An entry is not as the module describes, or two are at one place.

    """
    changes = [_read_change(entry) for entry in json.loads(file.read_text(encoding="utf-8"))]
    twice = [key for key, count in Counter(change.key for change in changes).items() if count > 1]
    if twice:
        _fail(", ".join(twice), "more than one entry; put them in one")
    return changes


def parse_ticks(lines: Iterable[str], volume: int, changes: Collection[Change]) -> dict[str, Tick]:
    """Return what was ticked, by the key of its change.

    Args:
        lines: The list as copied from the page.
        volume: The volume the changes are in.
        changes: The changes the page was made from.

    Returns:
        The ticks.

    Raises:
        ValueError: A line is not one the page writes, or is for something not on it.

    """
    answers = {change.key: {YES, OTHER} if change.ask else {WRONG} for change in changes}
    ticks: dict[str, Tick] = {}
    for line in filter(None, map(str.strip, lines)):
        match = _TICK.fullmatch(line)
        if not match or int(match[1]) != volume or match[3] not in answers.get(match[2], ()):
            _fail(line, "not a line of this page")
        assert match
        if match[2] in ticks:
            _fail(line, "ticked twice")
        ticks[match[2]] = Tick(match[3], (match[4] or "").strip())
    return ticks


def is_approved(change: Change, ticks: Mapping[str, Tick]) -> bool:
    """Return whether the change is to be made, as the page was ticked."""
    tick = ticks.get(change.key)
    return tick is not None and tick.answer == YES if change.ask else tick is None


def _set_reviewed(group: dict, key: str, was_key: str, value: str | None) -> None:
    # The `was` key keeps the first value there was, and goes when that one is back.
    if group.get(key) is not None:
        group.setdefault(was_key, group[key])
    group[key] = value
    if group.get(was_key) == value:
        group.pop(was_key, None)


def _change_group(group: dict, change: Change, day: str) -> None:
    for name, (before, after) in change.pairs.items():
        if name == "text":
            if group["ai_text"].count(before) != 1:
                _fail(change.key, f"{before!r} is not there once, in {group['ai_text']!r}")
            group["ai_text"] = group["ai_text"].replace(before, after)
            continue
        key = {"type": TYPE_KEY, "speaker": SPEAKER_KEY, "cap": CAP_COLOUR_KEY}[name]
        if group.get(key) != before:
            _fail(change.key, f"its {name} is {group.get(key)!r}, not {before!r}")
        if name == "type":
            _set_reviewed(group, key, TYPE_WAS_KEY, after)
            group |= {TYPE_REVIEWED_KEY: True, TYPE_REVIEWED_DATE_KEY: day}
        elif name == "speaker":
            _set_reviewed(group, key, SPEAKER_WAS_KEY, after)
            group |= {SPEAKER_REVIEWED_KEY: True, SPEAKER_REVIEWED_DATE_KEY: day}
            group[SPEAKER_CONFIDENCE_KEY] = REVIEWED_CONFIDENCE
        else:
            _set_reviewed(group, key, CAP_COLOUR_WAS_KEY, after)
    if change.identified_by is not None:
        group[IDENTIFIED_BY_KEY] = list(change.identified_by) or None
    if change.note:
        group[VISION_NOTE_KEY] = change.note


def _make_group(sign: NewSign, panel: int, day: str) -> dict:
    left, top, right, bottom = sign.box
    group = {
        "panel_id": str(panel),
        "panel_num": panel,
        "text_box": [[left, top], [right, top], [right, bottom], [left, bottom]],
        "ocr_text": "",
        "ai_text": sign.text,
        TYPE_KEY: "background",
        "style": DEFAULT_GROUP_STYLE,
        "notes": "",
        "cleaned_box_texts": {},
        SPEAKER_KEY: NO_SPEAKER,
        SPEAKER_CONFIDENCE_KEY: REVIEWED_CONFIDENCE,
        CAP_COLOUR_KEY: None,
        IDENTIFIED_BY_KEY: None,
        VISION_NOTE_KEY: sign.note,
        VISION_TEXT_OK_KEY: True,
        VISION_CORRECTED_TEXT_KEY: None,
        VISION_ADDED_KEY: True,
        TYPE_REVIEWED_KEY: True,
        TYPE_REVIEWED_DATE_KEY: day,
        SPEAKER_REVIEWED_KEY: True,
        SPEAKER_REVIEWED_DATE_KEY: day,
    }
    if is_short_text(group):
        set_acknowledged(group, ["short_text"])  # a label of a letter or two, seen in the art
    return group


def _check_group(group: Mapping, where: str, cast: Collection[str]) -> None:
    if problems := validate_markup(group["ai_text"]):
        _fail(where, "; ".join(problems))
    if group[TYPE_KEY] not in GROUP_TYPES:
        _fail(where, f"no such type: {group[TYPE_KEY]}")
    if not is_valid_speaker(group[SPEAKER_KEY], cast):
        _fail(where, f"not a speaker of this story: {group[SPEAKER_KEY]}")
    if narration_mismatch(group[TYPE_KEY], group[SPEAKER_KEY]):
        _fail(where, "narration and the narrator go together")
    if group.get(CAP_COLOUR_KEY) not in {None, *CAP_COLOUR_OPTIONS}:
        _fail(where, f"no such cap: {group[CAP_COLOUR_KEY]}")
    if kinds := invalid_identified_by(group.get(IDENTIFIED_BY_KEY) or ()):
        _fail(where, f"no such evidence: {', '.join(kinds)}")


def change_page(
    groups: Mapping[str, dict], changes: Iterable[Change], cast: Collection[str], day: str
) -> dict[str, dict]:
    """Return a page's groups with the changes made.

    Args:
        groups: The page's groups, which are left as they are.
        changes: The changes to that page.
        cast: The story's tagged characters, besides the main cast.
        day: The date of the review, as YYYY-MM-DD.

    Returns:
        The groups, numbered in reading order if any were added.

    Raises:
        ValueError: A group is not as a change says it was, or a change would leave something
            that the speech does not allow.

    """
    changed = deepcopy(dict(groups))
    added = []
    for change in changes:
        if change.group_id is None:
            assert change.panel is not None
            new = [_make_group(sign, change.panel, day) for sign in change.add]
            for group in new:
                _check_group(group, change.key, cast)
            added += new
        elif change.group_id not in changed:
            _fail(change.key, "no such group")
        else:
            _change_group(changed[change.group_id], change, day)
            _check_group(changed[change.group_id], change.key, cast)
    if not added:
        return changed
    old = list(changed.values())
    in_order = sorted([*old, *added], key=_group_sort_key)
    if [group for group in in_order if not any(group is new for new in added)] != old:
        msg = "The page's groups are not in reading order, so adding one would move others."
        raise ValueError(msg)
    return {str(i): group for i, group in enumerate(in_order)}
