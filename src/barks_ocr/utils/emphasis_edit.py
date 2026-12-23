"""Editing speech text that has emphasis tags in it."""

import re
from difflib import SequenceMatcher

_TAG = re.compile(r"\[(/?)([bi])\]")
_BOLD = ("[b]", "[/b]")
# The order tags are nested in: `[i]` marks a whole slanted face, and `[b]` words in it.
_NESTING = "ib"

type _Styled = tuple[str, list[frozenset[str]]]


def carry_emphasis(stored: str, corrected: str) -> str:
    """Return *corrected* with the emphasis that *stored* has on the same words.

    A proposed correction is the lettering alone, so taking it as it stands would lose
    the bold of a group that has some.

    Args:
        stored: The group's text, with any tags.
        corrected: The text to replace it. If it has tags of its own it is returned as is.

    Returns:
        The corrected text, with tags. A changed letter takes the emphasis of the
        letters it replaces, or, where it is added, of those on both sides.

    """
    if _TAG.search(corrected):
        return corrected
    plain, styles = _read_styles(stored)
    carried: list[frozenset[str]] = []
    matcher = SequenceMatcher(None, plain, corrected, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            carried += styles[i1:i2]
        else:
            replaced = styles[i1:i2] or styles[max(i1 - 1, 0) : i1 + 1]
            both_ends = i1 != i2 or 0 < i1 < len(styles)
            common = frozenset.intersection(*replaced) if replaced and both_ends else frozenset()
            carried += [common] * (j2 - j1)
    return _write_styles(corrected, carried)


def toggle_bold(text: str, start: int, end: int) -> tuple[str, int, int]:
    """Make part of a text bold, or no longer bold if it is exactly what is.

    Args:
        text: The text, with any tags.
        start: Where the part starts.
        end: Where it ends. If this is *start*, the part is the word there.

    Returns:
        The new text, and where the same part starts and ends in it.

    """
    start, end = min(start, end), max(start, end)
    if start == end:
        while start > 0 and not text[start - 1].isspace():
            start -= 1
        while end < len(text) and not text[end].isspace():
            end += 1
    opening, closing = _BOLD
    if text[start:end].startswith(opening) and text[start:end].endswith(closing):
        start, end = start + len(opening), end - len(closing)
    if start >= end:
        return text, start, end
    before, part, after = text[:start], text[start:end], text[end:]
    if before.endswith(opening) and after.startswith(closing):
        before, after = before[: -len(opening)], after[len(closing) :]
    else:
        before, after = before + opening, closing + after
    return before + part + after, len(before), len(before) + len(part)


def _read_styles(text: str) -> _Styled:
    """Return a text without its tags, and the tags in force at each character."""
    plain: list[str] = []
    styles: list[frozenset[str]] = []
    now: frozenset[str] = frozenset()
    position = 0
    for match in _TAG.finditer(text):
        run = text[position : match.start()]
        plain.append(run)
        styles += [now] * len(run)
        now = now - {match[2]} if match[1] else now | {match[2]}
        position = match.end()
    plain.append(text[position:])
    styles += [now] * (len(text) - position)
    return "".join(plain), styles


def _write_styles(plain: str, styles: list[frozenset[str]]) -> str:
    out: list[str] = []
    open_tags = ""
    for char, style in zip(plain, styles, strict=True):
        wanted = "".join(tag for tag in _NESTING if tag in style)
        if wanted != open_tags:
            out.append(_change_tags(open_tags, wanted))
            open_tags = wanted
        out.append(char)
    out.append(_change_tags(open_tags, ""))
    return "".join(out)


def _change_tags(old: str, new: str) -> str:
    """Return the tags that go from one nesting to another, keeping what they share."""
    shared = 0
    while shared < min(len(old), len(new)) and old[shared] == new[shared]:
        shared += 1
    closing = "".join(f"[/{tag}]" for tag in reversed(old[shared:]))
    return closing + "".join(f"[{tag}]" for tag in new[shared:])
