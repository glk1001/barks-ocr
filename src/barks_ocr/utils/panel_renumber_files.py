"""Apply a page's panel renumbering to its OCR groups and page capture on disk.

The rules are in ``barks_ocr.utils.panel_renumber``; this finds the files, changes them
and says what it did. A one-pager's panel tags are kept under its page in the "All
One-Pagers" collection and its OCR under its page in its own volume, so a collection page
is renumbered in its own volume's OCR. Each file is copied into the prelim backup tree before it is
written, as every other writer of those files does.
"""

import json
import shutil
from pathlib import Path
from typing import Any

from barks_fantagraphics.barks_titles import STR_TITLE_TO_ENUM
from barks_fantagraphics.comic_book_info import get_panel_override_home
from barks_fantagraphics.comics_database import ComicsDatabase
from barks_fantagraphics.comics_helpers import get_title_from_volume_page
from barks_fantagraphics.comics_utils import get_backup_file
from barks_fantagraphics.ocr_file_paths import OCR_PRELIM_BACKUP_DIR, OCR_PRELIM_DIR
from barks_fantagraphics.speech_groupers import (
    OcrTypes,
    get_ocr_prelim_groups_json_file,
    get_speech_page_group,
)
from comic_utils.panel_segmentation import RawPanel, get_panel_outlines

from barks_ocr.utils.panel_renumber import (
    PanelNumbers,
    Renumbering,
    renumber_capture,
    renumber_groups,
)

CAPTURE_FILE_SUFFIX = "-page-capture.json"


def _backup(file: Path) -> None:
    """Copy a prelim file into the backup tree, under a timestamped name."""
    backup_file = Path(
        str(get_backup_file(file)).replace(str(OCR_PRELIM_DIR), str(OCR_PRELIM_BACKUP_DIR))
    )
    backup_file.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(file, backup_file)


def _lines(what: str, result: Renumbering, *, written: bool) -> list[str]:
    """Return a file's changes and open questions as lines to print."""
    how = "" if written else " (not written)"
    return [f"{what}: {change}{how}" for change in result.changes] + [
        f"{what}: TO CHECK: {question}" for question in result.to_review
    ]


def get_ocr_page(volume: int, fanta_page: str) -> tuple[int, str]:
    """Return the volume and page a page's OCR files are kept under.

    That is the page itself, but for a one-pager's page in the "All One-Pagers"
    collection: its OCR is kept under its page in its own volume, as every one-pager's is.
    Vol. 1 page 504 is Vol. 6 page 038.

    Args:
        volume: The Fantagraphics volume.
        fanta_page: The page's number in the volume, e.g. ``"504"``.

    Returns:
        The volume and the page's number, as ``fanta_page`` is given.

    """
    if not fanta_page.isdigit():
        return volume, fanta_page
    home_volume, home_page = get_panel_override_home(volume, int(fanta_page))
    if (home_volume, home_page) == (volume, int(fanta_page)):
        return volume, fanta_page
    return home_volume, f"{home_page:03d}"


def _renumber_groups_file(  # noqa: PLR0913 -- one page's inputs, all distinct.
    comics_database: ComicsDatabase,
    volume: int,
    fanta_page: str,
    ocr_type: OcrTypes,
    numbers: PanelNumbers,
    segments: dict[str, Any],
    *,
    write: bool,
) -> list[str]:
    """Renumber one engine's prelim groups of a page; return what to print."""
    title_str, comic_page = get_title_from_volume_page(comics_database, volume, fanta_page)
    what = f"OCR groups ({ocr_type.value})"
    if not title_str:
        return [f"{what}: TO CHECK: no title has this page, so its groups were left alone"]

    page_group = get_speech_page_group(
        comics_database,
        volume,
        STR_TITLE_TO_ENUM[title_str],
        ocr_type,
        fanta_page,
        str(comic_page),
    )
    result = renumber_groups(
        page_group.speech_page_json.get("groups", {}),
        numbers,
        segments["panels"],
        get_panel_outlines(segments),
    )
    if result.changes and write:
        try:
            # Groups are kept in reading order, panel first, and are numbered by it.
            page_group.renumber_groups()
        except ValueError as exc:
            result.to_review.append(f"the groups could not be put back in order: {exc}")
        file = page_group.ocr_prelim_groups_json_file
        _backup(file)
        page_group.save_json()

    return _lines(what, result, written=write)


def renumber_page_ocr(  # noqa: PLR0913 -- one page's inputs, all distinct.
    comics_database: ComicsDatabase,
    volume: int,
    fanta_page: str,
    numbers: PanelNumbers,
    old_panels: list[RawPanel],
    segments_file: Path,
    *,
    write: bool,
) -> list[str]:
    """Bring a page's OCR groups and page capture into step with its renumbered panels.

    Args:
        comics_database: The comics database, which knows where the prelim files are.
        volume: The Fantagraphics volume the page is in.
        fanta_page: The page's number in the volume, e.g. ``"024"``. A page of the "All
            One-Pagers" collection is renumbered in its own volume, where its OCR is.
        numbers: How the page's panel numbers changed.
        old_panels: The page's boxes as they were, each ``[x, y, w, h]``.
        segments_file: The page's panel segments file as it is now.
        write: Whether to write the files, or only say what would change.

    Returns:
        One line per number that changed or needs a person to look, each starting with
        the file it is in. Empty if nothing names a renumbered panel.

    """
    if numbers.is_unchanged:
        return []

    volume, fanta_page = get_ocr_page(volume, fanta_page)
    segments = json.loads(segments_file.read_text())
    lines: list[str] = []
    prelim_dir: Path | None = None
    for ocr_type in OcrTypes:
        groups_file = get_ocr_prelim_groups_json_file(comics_database, volume, fanta_page, ocr_type)
        prelim_dir = groups_file.parent
        if groups_file.is_file():
            lines += _renumber_groups_file(
                comics_database, volume, fanta_page, ocr_type, numbers, segments, write=write
            )

    if prelim_dir is None:
        return lines
    capture_file = prelim_dir / (fanta_page + CAPTURE_FILE_SUFFIX)
    if capture_file.is_file():
        capture = json.loads(capture_file.read_text(encoding="utf-8"))
        result = renumber_capture(capture, numbers, old_panels, segments["panels"])
        if result.changes and write:
            _backup(capture_file)
            capture_file.write_text(json.dumps(capture, indent=2, ensure_ascii=False) + "\n")
        lines += _lines("page capture", result, written=write)

    return lines
