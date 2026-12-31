"""Replace words in the prelim files, without moving a bold or an italic."""

import json
import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from barks_fantagraphics.speech_groupers import join_line_breaks
from barks_fantagraphics.speech_markup import escape_markup, strip_markup, validate_markup


class Refusal(StrEnum):
    """Why a group's words are left for a person to change."""

    MARKUP = "a bold or italic starts or ends inside the words"
    LINE_BREAK = "the words run over a line break"


@dataclass(frozen=True, slots=True)
class Change:
    """What becomes of one group's text, as stored.

    Attributes:
        before: The text now.
        after: The text to be; the same as `before` when it is refused.
        refusal: Why it is refused, or None.

    """

    before: str
    after: str
    refusal: Refusal | None = None


def get_change(stored: str, pattern: re.Pattern[str], replacement: str) -> Change | None:
    """Return what a replacement does to a group's stored text.

    The pattern is written for the words, so it is the plain text that says whether they are
    there. The stored text is then changed only if that comes to the same, which it does not
    where a tag is in the middle of the words.

    Args:
        stored: The text as stored, with its markup.
        pattern: What to look for, in the plain text.
        replacement: What to put there, as `re.sub` takes it.

    Returns:
        The change, or None if the words are not there.

    """
    plain = strip_markup(stored)
    on_one_line = " ".join(strip_markup(join_line_breaks(stored)).split())
    if len(pattern.findall(on_one_line)) > len(pattern.findall(plain)):
        return Change(stored, stored, Refusal.LINE_BREAK)
    new_plain = pattern.sub(replacement, plain)
    if new_plain == plain:
        return None
    after = pattern.sub(escape_markup(replacement), stored)
    if strip_markup(after) != new_plain or validate_markup(after):
        return Change(stored, stored, Refusal.MARKUP)
    return Change(stored, after)


def read_page(file: Path) -> dict[str, Any]:
    """Return a page's prelim JSON, once it is sure to be written back as it was.

    Args:
        file: The prelim groups file.

    Returns:
        What it holds.

    Raises:
        ValueError: It is not laid out as these files are, so saving one change would change
            every line.

    """
    text = file.read_text(encoding="utf-8")
    page = json.loads(text)
    if get_page_text(page) != text:
        msg = f'"{file}" is not laid out as the prelim files are, so it is left alone.'
        raise ValueError(msg)
    return page


def get_page_text(page: dict[str, Any]) -> str:
    """Return a page's JSON as the prelim files have it, with no newline at the end."""
    return json.dumps(page, indent=4)


def write_page(file: Path, page: dict[str, Any]) -> None:
    """Write a page's prelim JSON in place of the one there, whole or not at all."""
    unfinished = file.with_name(f".{file.name}.unfinished")
    try:
        unfinished.write_text(get_page_text(page), encoding="utf-8")
        unfinished.replace(file)
    finally:
        unfinished.unlink(missing_ok=True)
