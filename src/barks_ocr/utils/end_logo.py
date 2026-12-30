"""The `the End` a story closes on: which groups are one, and which stories have none.

Most Barks stories end without one, so a last page with no such group is only worth a
look once. ``NO_END_LOGO_FILE`` lists the last pages whose art has been looked at and
has none.
"""

import re
from pathlib import Path

from barks_fantagraphics.speech_markup import strip_markup

NO_END_LOGO_FILE = Path(__file__).parents[3] / "scripts" / "vision" / "no-end-logo.txt"

# `YE END` is a sign on the last panel of The Ghost of the Grotto.
_END_LOGO_RE = re.compile(r"(the|ye) end[.!]*", re.IGNORECASE)


def is_end_logo(ai_text: str) -> bool:
    """Return whether a group's text is the story's `the End`, and nothing else.

    Args:
        ai_text: The group's text, as stored.

    Returns:
        True for ``the End``, ``THE END!`` and the like, whatever the line breaks.

    """
    return _END_LOGO_RE.fullmatch(" ".join(strip_markup(ai_text).split())) is not None


def load_pages_without_end_logo(path: Path = NO_END_LOGO_FILE) -> set[tuple[int, str]]:
    """Return the last pages known to have no `the End` drawn on them.

    Args:
        path: The list, one ``<volume> <page>`` a line, with ``#`` starting a comment.

    Returns:
        The pages, as (volume, page).

    """
    pages = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if entry := line.partition("#")[0].split():
            volume, page = entry
            pages.add((int(volume), page))
    return pages
