"""Lay out a story's speech as a script: to read, for a program, or for a second reader.

**A script is verbatim comic dialogue and never leaves this machine.** It is the same material
the prelim files keep in a private repo; see ``docs/vision-pass.md``.
"""

import json
from collections.abc import Callable, Sequence

from barks_fantagraphics.barks_titles import STR_TITLE_TO_ENUM

from barks_ocr.utils.speech_table import Balloon
from barks_ocr.utils.story_cast import story_characters

# Types that are not someone speaking. Shown as a marker so a script reads
# honestly rather than turning a shop sign into a character's line.
NON_SPEECH_TYPES = frozenset({"sound_effect", "background"})

TEXT_FORMAT = "text"
JSON_FORMAT = "json"
# One line per group, with the story's tagged cast: what the text-only second read is
# given (`docs/script-read-brief.md`).
READER_FORMAT = "reader"
READER_LINE_FORMAT = "page panel group | speaker [type] | text ( / = line break)"
FORMAT_SUFFIXES = {TEXT_FORMAT: ".txt", JSON_FORMAT: ".json", READER_FORMAT: ".txt"}

HEADER_RULE = "=" * 78

# Stamped on every script, in every format. The publication class is a property
# of the data (see `utils/vision_schema.py`), so it travels with the artifact
# rather than living only in the documentation.
LOCAL_ONLY_NOTE = "Verbatim comic dialogue. Local-only -- do not publish or redistribute."

# What every page is read from, as the scripts name it.
_ENGINE = "easyocr"


def _format_text(title: str, balloons: Sequence[Balloon]) -> str:
    """Return the script as an indented, page-and-panel document."""
    width = max(len(balloon.speaker) for balloon in balloons)
    pages = len({balloon.image for balloon in balloons})
    counts = f"{pages} page(s), {len(balloons)} line(s)"
    out = [
        HEADER_RULE,
        title,
        f"Fantagraphics volume {balloons[0].volume} - {_ENGINE} - {counts}",
        "",
        LOCAL_ONLY_NOTE,
        HEADER_RULE,
    ]

    page = panel = None
    for balloon in balloons:
        if balloon.image != page:
            page = balloon.image
            panel = None
            out += ["", f"-- page {page} " + "-" * 58]
        if balloon.panel != panel:
            panel = balloon.panel
            out += ["", f"  panel {panel}"]

        marker = f" [{balloon.type}]" if balloon.type in NON_SPEECH_TYPES else ""
        prefix = f"    {balloon.speaker.ljust(width)}  "
        first, *rest = balloon.text.splitlines() or [""]
        out.append(f"{prefix}{first}{marker}")
        # Continuation lines hang under the first, so a multi-line balloon stays
        # one visual block rather than reading as several separate lines.
        out += [" " * len(prefix) + part for part in rest]

    return "\n".join(out) + "\n"


def _format_json(title: str, balloons: Sequence[Balloon]) -> str:
    """Return the script as machine-readable JSON."""
    payload = {
        "title": title,
        "volume": balloons[0].volume,
        "engine": _ENGINE,
        "publication_class": "VERBATIM",
        "note": LOCAL_ONLY_NOTE,
        "lines": [
            {
                "page": balloon.image,
                "panel": balloon.panel,
                "group_id": balloon.group_id,
                "speaker": balloon.speaker,
                "type": balloon.type,
                "text": balloon.text,
            }
            for balloon in balloons
        ],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def _format_reader(title: str, balloons: Sequence[Balloon]) -> str:
    """Return the script one line per group, for a reader looking for mistakes in it."""
    cast = ", ".join(story_characters(STR_TITLE_TO_ENUM[title])) or "none beyond the main cast"
    out = [
        f"# {title} (Vol. {balloons[0].volume})  -- line format: {READER_LINE_FORMAT}",
        f"# tagged cast, written plain (never behind other:): {cast}",
        f"# {LOCAL_ONLY_NOTE}",
        "",
    ]
    for balloon in balloons:
        text = " / ".join(balloon.text.split("\n"))
        place = f"{balloon.image} p{balloon.panel} g{balloon.group_id}"
        out.append(f"{place} | {balloon.speaker} [{balloon.type}] | {text}")
    return "\n".join(out) + "\n"


# Each takes a title and its groups, at least one, in reading order.
RENDERERS: dict[str, Callable[[str, Sequence[Balloon]], str]] = {
    TEXT_FORMAT: _format_text,
    JSON_FORMAT: _format_json,
    READER_FORMAT: _format_reader,
}


def get_file_stem(title: str) -> str:
    """Return a title as a file name can have it: "lost-in-the-andes"."""
    keep = [c.lower() if c.isalnum() else "-" for c in title]
    return "-".join(filter(None, "".join(keep).split("-")))
