"""The text corrections a vision pass proposes: which are open, and what each changes."""

from collections.abc import Mapping
from difflib import SequenceMatcher
from typing import Any

from barks_fantagraphics.speech_markup import strip_markup

from barks_ocr.utils.vision_schema import VISION_CORRECTED_TEXT_KEY, VISION_TEXT_REVIEWED_KEY


def get_text_correction(group: Mapping[str, Any]) -> tuple[str, str] | None:
    """Return (stored, proposed) when a text correction is still outstanding.

    Two ways out, because a correction can be finished by being taken *or*
    turned down:

    Accepted -- the stored ``ai_text`` now says what the proposal says. Markup
    is stripped from both sides, matching ``vision_apply``: a reviewer applying
    a correction in the editor keeps the emphasis tags, so the stored text
    legitimately carries markup the proposal -- written before the tags existed
    -- never had. Comparing raw would re-offer finished work forever, which is
    exactly what an audit that skipped the stripping reported before this was
    written.

    Rejected -- ``vision_text_reviewed`` is set and the text was deliberately
    left alone. Without this the queue has no way to hear "no", and a
    correction the reviewer disagreed with is offered again on every run.

    Args:
        group: The group's JSON.

    Returns:
        The two texts, or None if there is nothing left to decide.

    """
    proposed = group.get(VISION_CORRECTED_TEXT_KEY)
    if not proposed or group.get(VISION_TEXT_REVIEWED_KEY):
        return None
    stored = group.get("ai_text") or ""
    if strip_markup(stored) == strip_markup(proposed):
        return None
    return stored, proposed


def mark_changed_words(stored: str, corrected: str, opening: str, closing: str) -> str:
    """Return *corrected* with the words that are not in *stored* marked.

    Emphasis is not a change: a proposal is the lettering alone.

    Args:
        stored: The group's text, with any tags.
        corrected: The proposed text.
        opening: What to put before each run of changed words on a line.
        closing: What to put after it.

    Returns:
        The proposed text, line for line.

    """
    old = strip_markup(stored).split()
    lines = [line.split() for line in corrected.split("\n")]
    new = [strip_markup(word) for line in lines for word in line]
    changed = [True] * len(new)
    for _i, j, size in SequenceMatcher(None, old, new, autojunk=False).get_matching_blocks():
        changed[j : j + size] = [False] * size

    flags = iter(changed)
    marked = [
        " ".join(f"{opening}{word}{closing}" if next(flags) else word for word in line)
        for line in lines
    ]
    return "\n".join(marked).replace(f"{closing} {opening}", " ")
