"""Which index the reader ships: the engine it is built from, and where it lives.

Kept apart from ``pipeline/whoosh_index.py`` so that a search does not import the entity
tagger, and with it spaCy, which also loads torch when that is installed.
"""

from pathlib import Path

from barks_fantagraphics.comics_consts import BARKS_ROOT_DIR
from barks_fantagraphics.speech_groupers import OcrTypes

# The one engine whose prelim files are still edited, and so the one the index is
# built from. Until the prelim repo's `two-engines-final` tag (2026-12-14) the
# shipped index was built from paddleocr and an `--ocr-index` option chose.
INDEX_ENGINE = OcrTypes.EASYOCR


def get_volumes_index_dir() -> Path:
    """Return the index dir the reader ships.

    Returns:
        The index directory under the reader files.

    """
    return BARKS_ROOT_DIR / "Compleat Barks Disney Reader/Reader Files/Indexes"
