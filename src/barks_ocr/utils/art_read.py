"""Compare a blind reading of a page's art with the speech that is stored for it.

The reader is given the page with a numbered box round each stored piece of lettering, and
never what is stored. What they write for a page is a JSON object, described in
``docs/art-read-brief.md``::

    {"boxes": {"0": {"t": words, "k": type, "f": foot, "s": speaker, "d": doubt}, ...},
     "unboxed": [lettering that has no box], "odd": [anything wrong with the page or a box]}

The speech is stored by house rules that the art does not follow, such as double quotes for
the art's single ones. Those differences are left out, so that nearly all that remains is
worth looking at.
"""

import re
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from difflib import SequenceMatcher
from enum import StrEnum

from barks_fantagraphics.speech_markup import strip_markup, unescape_markup

from barks_ocr.utils.bubble_trails import Rect
from barks_ocr.utils.vision_schema import (
    GROUP_TYPES,
    NO_SPEAKER,
    OTHER_PREFIX,
    SPEAKER_KEY,
    TYPE_KEY,
)

FEET = frozenset({"point", "bubbles", "both", "none", "-"})
_READING_KEYS = frozenset({"t", "k", "f", "s"})
# The feet a stored type can have. A speech balloon's tail can be hidden or left out.
_FEET_OF_TYPE = {"thought": frozenset({"bubbles"}), "dialogue": frozenset({"point", "none"})}

# How often one of the reader's names for a stranger has to fall on one stored name, in a
# story, to be taken as another way of saying it.
_SAME_STRANGER_SHARE = 0.6
# How alike two signs have to be for the second to help read the first.
_ALIKE_SIGN_RATIO = 0.75
_MIN_SIGN_LETTERS = 3

_TAGS = re.compile(r"(\[/?b\])")
_ITALIC_TAGS = re.compile(r"\[/?i\]")
_MARKS_ONLY = re.compile(r"[\s?!$]*")
_OUTER_SINGLE_QUOTE = re.compile(r"(?<![A-Za-z0-9])'|'(?![A-Za-z0-9])")
_SAME_MARKS = str.maketrans(
    {"\u00ad": "-", "\u2014": "-", "\u2013": "-", "\u2019": "'", "\u2018": "'"}
    | {"\u201c": '"', "\u201d": '"'}
)


class Kind(StrEnum):
    """What a difference is about."""

    WORDS = "words"
    MARKS = "marks"
    BOLD = "bold"
    TYPE = "type"
    SPEAKER = "speaker"
    UNBOXED = "unboxed"
    ODD = "odd"


@dataclass(frozen=True, slots=True)
class Difference:
    """One place where the reading and the stored speech do not agree.

    Attributes:
        kind: What it is about.
        page: The scan's number: "090".
        group_id: The stored group, or None for lettering that has none.
        detail: Both versions, to read.
        doubt: What the reader was unsure of there, or "".

    """

    kind: Kind
    page: str
    group_id: str | None
    detail: str
    doubt: str = ""


def get_rect(group: Mapping) -> Rect:
    """Return a group's text box as left, top, right and bottom."""
    xs = [int(point[0]) for point in group["text_box"]]
    ys = [int(point[1]) for point in group["text_box"]]
    return min(xs), min(ys), max(xs), max(ys)


def get_reading_faults(reading: Mapping, box_ids: Collection[str]) -> list[str]:
    """Return what is missing from a page's reading or badly formed in it.

    Args:
        reading: What the reader wrote for the page.
        box_ids: The numbers on the page's boxes.

    Returns:
        One line for each fault; none if the reading is complete.

    """
    boxes = reading.get("boxes")
    if not isinstance(boxes, dict):
        return ["no boxes"]
    faults = []
    if missing := set(box_ids) - set(boxes):
        faults.append(f"not read: {' '.join(sorted(missing, key=int))}")
    if extra := set(boxes) - set(box_ids):
        faults.append(f"no such box: {' '.join(sorted(extra))}")
    for box_id, box in boxes.items():
        if missing_keys := _READING_KEYS - set(box):
            faults.append(f"box {box_id} has no {' '.join(sorted(missing_keys))}")
        elif box["k"] not in GROUP_TYPES or box["f"] not in FEET:
            faults.append(f"box {box_id} has type {box['k']!r} and foot {box['f']!r}")
        elif box["t"].count("[b]") != box["t"].count("[/b]"):
            faults.append(f"box {box_id} has a [b] without its [/b], or the other way round")
    if not isinstance(reading.get("unboxed"), list):
        faults.append("no list of unboxed lettering")
    return faults


def match_boxes(drawn: Mapping[str, Rect], stored: Mapping[str, Rect]) -> dict[str, str]:
    """Return the group each drawn box belongs to now.

    Adding or deleting a group renumbers the page, so a box that is not where it was under
    its own number is looked for by its place.

    Args:
        drawn: The boxes the reader was given, by the number drawn on them.
        stored: The boxes of the page's groups as they are now.

    Returns:
        The group ids by drawn number. A box that is gone is left out.

    """
    places: dict[Rect, list[str]] = defaultdict(list)
    for group_id, rect in stored.items():
        places[rect].append(group_id)
    found = {}
    for box_id, rect in drawn.items():
        if stored.get(box_id) == rect:
            found[box_id] = box_id
        elif len(places[rect]) == 1:
            found[box_id] = places[rect][0]
    return found


def _normalize(text: str) -> str:
    # The text with the differences that the house rules make taken out.
    text = strip_markup(text).translate(_SAME_MARKS).replace("\u2026", "...")
    text = _OUTER_SINGLE_QUOTE.sub('"', re.sub(r"\.{2,}", "..", text))
    return "".join(re.sub(r"-+", "-", text).split())


def _letters(text: str) -> str:
    return "".join(c for c in _normalize(text).upper() if c.isalnum() or c in "$%&+¢♪♫")


def _weigh_letters(text: str) -> list[bool]:
    # Whether each letter and digit is bold.
    weights, bold = [], False
    for part in _TAGS.split(_ITALIC_TAGS.sub("", text)):
        if part in {"[b]", "[/b]"}:
            bold = part == "[b]"
        else:
            weights += [bold for c in unescape_markup(part) if c.isalnum()]
    return weights


def _star_bold(text: str) -> str:
    # The words with a star round each run of bold.
    return _TAGS.sub("*", _ITALIC_TAGS.sub("", text))


def _compare_marks(stored: str, read: str) -> str:
    old, new = _normalize(stored), _normalize(read)
    return "; ".join(
        f"{old[max(0, i - 9) : i]}<{old[i:j]}>{old[j : j + 4]} read <{new[u:v]}>"
        for op, i, j, u, v in SequenceMatcher(None, old, new, autojunk=False).get_opcodes()
        if op != "equal"
    )


def _compare_bold(group: Mapping, read: str) -> str | None:
    stored = _weigh_letters(group["ai_text"])
    seen = _weigh_letters(read)
    if len(stored) != len(seen):
        return None
    if group[TYPE_KEY] == "narration" and stored and not stored[0]:
        seen[0] = False  # a caption's large first letter is not emphasis
    if group[TYPE_KEY] == "sound_effect" and len(set(seen)) <= 1:
        return None  # display lettering, all of one weight
    changed = sum(a != b for a, b in zip(stored, seen, strict=True))
    if not changed:
        return None
    old, new = (" ".join(_star_bold(text).split()) for text in (group["ai_text"], read))
    return f"{changed} letters, stored {old} | read {new}"


def _is_type_different(group: Mapping, box: Mapping[str, str]) -> bool:
    stored, read = group[TYPE_KEY], box["k"]
    if (stored, read) == ("dialogue", "sound_effect"):
        return False  # a noise that somebody's voice makes is stored as speech
    if stored != read:
        return True
    if stored == "thought" and _MARKS_ONLY.fullmatch(strip_markup(group["ai_text"])):
        return False  # a bare ? or ! over a head has no balloon
    return stored in _FEET_OF_TYPE and box["f"] not in _FEET_OF_TYPE[stored]


def find_same_strangers(pairs: Iterable[tuple[str, str]]) -> dict[str, str]:
    """Return the stored name for each of the reader's names for a stranger, in one story.

    Args:
        pairs: The speaker read and the speaker stored, for every box of the story.

    Returns:
        The stored names by the reader's, where one is nearly always the other.

    """
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for read, stored in pairs:
        if read.startswith(OTHER_PREFIX):
            counts[read][stored] += 1
    same = {}
    for read, names in counts.items():
        stored, count = names.most_common(1)[0]
        if stored.startswith(OTHER_PREFIX) and count >= _SAME_STRANGER_SHARE * names.total():
            same[read] = stored
    return same


def compare_box(
    page: str,
    group_id: str,
    group: Mapping,
    box: Mapping[str, str],
    same_strangers: Mapping[str, str],
) -> list[Difference]:
    """Return how one box's reading differs from the group stored for it.

    Args:
        page: The scan's number.
        group_id: The group's id as it is now.
        group: The stored group.
        box: The reading.
        same_strangers: What `find_same_strangers` made of the story.

    Returns:
        The differences, of no more than one kind each.

    """
    stored, read = group["ai_text"], box["t"]
    if group[TYPE_KEY] == "title":
        read = read.replace("$CROOGE", "SCROOGE")  # the S in the logo is a dollar sign
    found: list[tuple[Kind, str]] = []
    if _letters(stored) != _letters(read):
        found.append((Kind.WORDS, f"stored {_star_bold(stored)!r} | read {_star_bold(read)!r}"))
    else:
        old, new = _normalize(stored), _normalize(read)
        if group[TYPE_KEY] == "title":
            old, new = old.upper(), new.upper()
        if old != new:
            found.append((Kind.MARKS, _compare_marks(stored, read)))
        if bold := _compare_bold(group, read):
            found.append((Kind.BOLD, bold))
    start = repr(strip_markup(stored)[:50])
    if _is_type_different(group, box):
        found.append(
            (Kind.TYPE, f"stored {group[TYPE_KEY]} | read {box['k']}, foot {box['f']} | {start}")
        )
    speaker = group.get(SPEAKER_KEY) or NO_SPEAKER
    is_noise_of_nobody = group[TYPE_KEY] == "sound_effect" and box["s"] == NO_SPEAKER
    if same_strangers.get(box["s"], box["s"]) != speaker and not is_noise_of_nobody:
        found.append((Kind.SPEAKER, f"stored {speaker} | read {box['s']} | {start}"))
    return [Difference(kind, page, group_id, text, box.get("d", "")) for kind, text in found]


def find_alike_signs(text: str, others: Mapping[str, str]) -> dict[str, str]:
    """Return the other signs of a story that may be the same one, drawn again.

    A sign that is cut off or worn in one panel is often whole in another.

    Args:
        text: The sign's words.
        others: The words of the story's other signs, by where they are.

    Returns:
        The ones that hold this one's words, are held in them, or are nearly the same.

    """
    letters = _letters(text)
    if len(letters) < _MIN_SIGN_LETTERS:
        return {}
    alike = {}
    for place, other in others.items():
        theirs = _letters(other)
        if len(theirs) < _MIN_SIGN_LETTERS:
            continue
        ratio = SequenceMatcher(None, letters, theirs, autojunk=False).ratio()
        if letters in theirs or theirs in letters or ratio >= _ALIKE_SIGN_RATIO:
            alike[place] = other
    return alike


def split_pages(counts: Mapping[str, int], readers: int) -> list[tuple[str, str]]:
    """Share a volume's pages among readers, each a run of pages with about as many boxes.

    Args:
        counts: The number of boxes on each page, in page order.
        readers: How many readers there are.

    Returns:
        The first and last page of each reader's run.

    """
    total = sum(counts.values()) or 1
    runs: dict[int, list[str]] = defaultdict(list)
    before = 0
    for page, count in counts.items():
        runs[min(readers - 1, int((before + count / 2) * readers / total))].append(page)
        before += count
    return [(pages[0], pages[-1]) for _, pages in sorted(runs.items())]
