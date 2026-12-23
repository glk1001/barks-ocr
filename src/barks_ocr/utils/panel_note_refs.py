"""Bring the panels that a note's words name into step with panels that were renumbered.

A vision note is a sentence about how a group was read, and often says where: "Donald at
the left of panel 5", "the same hat as on 110 p4 and p6". Those numbers are in the prose
and nothing else keeps them, so a page that gains or loses a panel leaves them behind.
This finds them and gives them their new numbers. It reads and writes no files.

What counts as naming a panel: ``panel 3``, ``p3``, ``panels 1, 4 and 5``, ``panels 3-6``
and ``p2/p5/p8``, after a page's three digits (``110 p4``, ``page 110 panel 4``) or before
them (``panel 4 of 110``), or with no page, which means the note's own page. A page named
once holds for the rest of its list, as in ``110 p4 and p6``.

A number is changed only where it is plain which panel it means. Notes are full of other
numbers - "panel 10-578" is a span of pixels - and a wrong change would spoil a note that
was right. These are listed for a person instead, and left as they were:

- a panel with no page of its own, after another page was named in the same sentence:
  "on the next page the boys are out, and panel 2 has them" may mean either page;
- a panel that is gone;
- two panels of one list that are now one panel.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from comic_utils.panel_segmentation import RawPanel

from barks_ocr.utils.panel_renumber import PanelNumbers, was_part_of

# A panel's number: not the start of a longer number, a decimal or a pixel position.
_NUMBER = r"\d{1,2}(?![\dx%]|px|[.,]\d)"
_NAMED = r"(?:(?:panel|Panel)s?\s+|p\.?\s?)"
_JOIN = r"\s*(?:,\s*(?:and\s+)?|/|-|--|&|\band\b|\bto\b|\bor\b)\s*"
_REFERENCE = re.compile(
    rf"""
    (?<![\w\#])
    (?:(?P<page>\d{{3}})(?P<comma>'s\s+|\s+|,\s+))?
    (?P<list>
        (?:
            (?:panels|Panels)\s+{_NUMBER}(?:{_JOIN}(?:{_NAMED})?{_NUMBER})*
          | (?:(?:panel|Panel)\s+|p\.?\s?){_NUMBER}(?:(?:{_JOIN}{_NAMED}|[-/]){_NUMBER})*
        )
    )
    (?!\w)
    (?:\s+(?:of|on|in)\s+(?:page\s+)?(?P<page_after>\d{{3}})(?![\d.,x-]\d|\d|px))?
    """,
    re.VERBOSE,
)
_VOLUME_BEFORE = re.compile(r"(?:\b[Vv]ol(?:ume|\.)?\s*\d{1,2},?\s+(?:page\s+)?|\b\d{1,2}/)$")
# Another page spoken of: by its digits, or as the next one or the last one.
_PAGE_WORDS = re.compile(
    r"\b(?:next|previous|last|facing|opposite|following|preceding|earlier|later|other)\s+pages?\b"
    r"|\bpages?\s+\d+|\b\d{3}(?:'s)?\s+(?:p\.?\s?\d|panels?\b|g\d)"
    r"|\b(?:on|from|of|in|as|with|and|see)\s+\d{3}(?![\w%]|[.,:x-]\d|\s*px)"
)
_SENTENCE_END = re.compile(r"[.!?]['\")]*\s+(?=[A-Z0-9('\"])")


@dataclass(frozen=True, slots=True)
class RenumberedPage:
    """A page whose panels were renumbered, as the notes that name them need it.

    Attributes:
        page: The page's three digits, as notes name it, e.g. ``"110"``.
        numbers: How its panel numbers changed.
        old_count: How many panels it had. A higher number in a note is not a panel.
        split: The old numbers of the panels that a new panel was cut out of. A note that
            names one may be about the new one.

    """

    page: str
    numbers: PanelNumbers
    old_count: int
    split: frozenset[int] = frozenset()


@dataclass(slots=True)
class NoteChange:
    """What renumbering did to one note.

    Attributes:
        text: The note as it should read now.
        changes: Each reference that changed, as ``"panel 4" -> "panel 3"``.
        to_review: Each reference left as it was that a person has to read, and why.

    """

    text: str
    changes: list[str] = field(default_factory=list)
    to_review: list[str] = field(default_factory=list)


def _names_another_page(before: str, page: str) -> bool:
    """Return whether the sentence so far has spoken of a page other than the note's own."""
    ends = [match.end() for match in _SENTENCE_END.finditer(before)]
    sentence = before[ends[-1] :] if ends else before
    return any(page not in match[0] for match in _PAGE_WORDS.finditer(sentence))


def _is_about(match: re.Match[str], page: str, *, is_own_page: bool) -> bool:
    """Return whether a reference is, or may be, to a panel of the page.

    Digits and a comma before it, as in "110, panel 4", may be a page or only a number, so
    in the page's own notes they do not rule it out.
    """
    if match["page_after"]:
        return match["page_after"] == page
    if match["page"] == page:
        return not _VOLUME_BEFORE.search(match.string[: match.start()])
    return is_own_page and (match["page"] is None or match["comma"].startswith(","))


def _get_doubt(
    match: re.Match[str], page: str, olds: Sequence[int], news: Sequence[int | None]
) -> str | None:
    """Return why a reference cannot be given its new numbers, or None if it can."""
    if None in news:
        return f"names panel {olds[news.index(None)]}, which is gone"
    if match["comma"] and match["comma"].startswith(","):
        return "may name a page, or only a number"
    if not (match["page"] or match["page_after"]) and _names_another_page(
        match.string[: match.start()], page
    ):
        return "may be this page's, or another page's"
    if len(set(news)) < len(set(olds)):
        return "names panels that are now one"
    return None


def _with_numbers(words: str, numbers: Sequence[int | None]) -> str:
    """Return a reference's words with other numbers in place of its own, in order."""
    in_order = iter(numbers)
    return re.sub(r"\d+", lambda _: str(next(in_order)), words)


def get_renumbered_page(
    page: str,
    numbers: PanelNumbers,
    old_panels: Sequence[RawPanel],
    panels: Sequence[RawPanel],
) -> RenumberedPage:
    """Return what the notes naming a page's panels need to know of its renumbering.

    Args:
        page: The page's three digits.
        numbers: How its panel numbers changed.
        old_panels: The page's boxes as they were, each ``[x, y, w, h]``.
        panels: The page's boxes as they are now.

    Returns:
        The page, with the old panels that a new one was cut out of worked out.

    """
    split = frozenset(
        at
        for at, old in enumerate(old_panels, start=1)
        if any(was_part_of(panels[gained - 1], old) for gained in numbers.gained)
    )
    return RenumberedPage(page, numbers, len(old_panels), split)


def renumber_note(
    text: str,
    renumbered: RenumberedPage,
    *,
    is_own_page: bool,
    own_panel: tuple[int, int] | None = None,
) -> NoteChange:
    """Give the panels of a renumbered page that a note names the numbers they have now.

    Args:
        text: The note.
        renumbered: The page whose panels were renumbered.
        is_own_page: Whether the note is one of that page's own, so that a panel named
            with no page is that page's.
        own_panel: The old and new number of the panel the note's own group is in. A
            group can go to a new panel that was cut out of its old one, and what its
            note says of its panel goes with it.

    Returns:
        The note as it should read, what changed in it and what to check by hand.

    """
    result = NoteChange(text)
    page = renumbered.page
    new_for_old = dict(renumbered.numbers.new_for_old)
    split = renumbered.split
    if own_panel is not None:
        new_for_old[own_panel[0]] = own_panel[1]
        split -= {own_panel[0]}
    pieces: list[str] = []
    done = 0

    for match in _REFERENCE.finditer(text):
        words = match["list"]
        olds = [int(number) for number in re.findall(r"\d+", words)]
        if not _is_about(match, page, is_own_page=is_own_page) or not (
            1 <= min(olds) <= max(olds) <= renumbered.old_count
        ):
            continue

        quoted = match[0].strip()
        news = [new_for_old.get(old) for old in olds]
        if news != olds:
            doubt = _get_doubt(match, page, olds, news)
            if doubt:
                result.to_review.append(f'"{quoted}" {doubt}')
                continue
            new_words = _with_numbers(words, news)
            pieces += [text[done : match.start("list")], new_words]
            done = match.end("list")
            result.changes.append(f'"{quoted}" -> "{quoted.replace(words, new_words)}"')
        result.to_review += [
            f'"{quoted}" may be about a new panel that was part of panel {old}'
            for old in olds
            if old in split
        ]

    result.text = "".join([*pieces, text[done:]])
    return result
