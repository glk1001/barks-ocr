# ruff: noqa: E402
import copy
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache, partial
from pathlib import Path
from typing import ClassVar

import numpy as np
import typer
from barks_fantagraphics.barks_titles import ENUM_TO_STR_TITLE, STR_TITLE_TO_ENUM, Titles
from barks_fantagraphics.comic_book import get_page_str
from barks_fantagraphics.comic_book_info import ONE_PAGERS, get_one_pager_file
from barks_fantagraphics.comics_consts import PNG_FILE_EXT, SPEECH_FONT, PageType
from barks_fantagraphics.comics_database import ComicsDatabase
from barks_fantagraphics.comics_helpers import get_title_from_volume_page
from barks_fantagraphics.comics_utils import get_backup_file
from barks_fantagraphics.ocr_file_paths import OCR_PRELIM_BACKUP_DIR, OCR_PRELIM_DIR
from barks_fantagraphics.speech_groupers import (
    OcrTypes,
    SpeechPageGroup,
    SpeechText,
    get_speech_page_group,
    move_group_to_panel,
)
from barks_fantagraphics.speech_markup import strip_markup
from barks_fantagraphics.speech_speakers import speaker_call_from_group
from comic_utils.common_typer_options import LogLevelArg
from comic_utils.pil_image_utils import load_pil_image_for_reading
from comic_utils.screen_utils import get_centred_position_on_primary_monitor
from intspan import ParseError, intspan
from kivy.config import Config
from loguru import logger
from PIL import Image as PilImage

from barks_ocr.cli_setup import init_logging
from barks_ocr.utils.box_drag import (
    Box,
    get_sides_at,
    is_in_box,
    is_smaller_than,
    move_sides,
)
from barks_ocr.utils.box_padding import BALLOON_TYPES, snap_to_lettering
from barks_ocr.utils.emphasis_edit import carry_emphasis, toggle_bold
from barks_ocr.utils.group_checks import (
    DISMISSABLE_ISSUE_TYPES,
    DISMISSABLE_PREDICATES,
    panels_with_no_groups,
)
from barks_ocr.utils.group_review import GroupReview, SpeakerChoice
from barks_ocr.utils.page_group_ids import PageGroupIds
from barks_ocr.utils.panel_frames import (
    Point,
    get_frame_points,
    get_label_anchor,
    get_panel_outlines_from_file,
)
from barks_ocr.utils.show_codes import read_codes, show_codes
from barks_ocr.utils.speech_font import register_speech_font
from barks_ocr.utils.story_cast import story_characters
from barks_ocr.utils.text_correction import get_text_correction, mark_changed_words
from barks_ocr.utils.vision_schema import (
    CAP_COLOUR_KEY,
    CAP_COLOUR_WAS_KEY,
    DEFAULT_GROUP_STYLE,
    IDENTIFIED_BY_KEY,
    REVIEWED_CONFIDENCE,
    SEEDED_KEYS,
    SPEAKER_CONFIDENCE_KEY,
    SPEAKER_KEY,
    SPEAKER_REVIEW_NOTE_KEY,
    SPEAKER_REVIEWED_DATE_KEY,
    SPEAKER_REVIEWED_KEY,
    SPEAKER_WAS_KEY,
    TYPE_KEY,
    TYPE_REVIEWED_DATE_KEY,
    TYPE_REVIEWED_KEY,
    TYPE_WAS_KEY,
    UNPLACED_CONFIDENCE,
    UNPLACED_SPEAKER,
    VISION_ADDED_KEY,
    VISION_NOTE_KEY,
    VISION_SPEAKER_ISSUE,
    VISION_TEXT_ISSUE,
    VISION_TEXT_REVIEWED_DATE_KEY,
    VISION_TEXT_REVIEWED_KEY,
    VISION_TYPE_ISSUE,
    normalize_speaker,
)

APP_LOGGING_NAME = "kpoe"

# The art, with the review panel beside it and never over it.
MAIN_WINDOW_WIDTH = 1900
MAIN_WINDOW_HEIGHT = 1330
_MAIN_WINDOW_X, _MAIN_WINDOW_Y = get_centred_position_on_primary_monitor(
    MAIN_WINDOW_WIDTH, MAIN_WINDOW_HEIGHT
)

Config.set("graphics", "position", "custom")  # ty: ignore[missing-union-attribute]
Config.set("graphics", "left", _MAIN_WINDOW_X)  # ty: ignore[missing-union-attribute]
Config.set("graphics", "top", _MAIN_WINDOW_Y)  # ty: ignore[missing-union-attribute]
Config.set("graphics", "width", MAIN_WINDOW_WIDTH)  # ty: ignore[missing-union-attribute]
Config.set("graphics", "height", MAIN_WINDOW_HEIGHT)  # ty: ignore[missing-union-attribute]
# Disable Kivy's right-click/ctrl-click multitouch emulation — laptop touchpads
# can emit spurious events that fire phantom touches (buttons, highlights).
Config.set("input", "mouse", "mouse,disable_multitouch")  # ty: ignore[missing-union-attribute]
# Stop ProbeSysfs from attaching MTD readers to /dev/input/event* for the
# touchpad/touchscreen. Those raw touch events duplicate SDL2's mouse events
# and cause phantom clicks and drag-selects on laptops.
Config.remove_option("input", "%(name)s")  # ty: ignore[missing-union-attribute]

# Kivy 2.3.1 bug: textinput.py calls canvas._remove_group() but Canvas only
# exposes remove_group() (no leading underscore). Patch the alias in.
import inspect as _inspect
import textwrap as _textwrap

import kivy.uix.textinput as _ki_textinput
from kivy.app import App
from kivy.core.text import Label as CoreLabel
from kivy.core.window import Window
from kivy.graphics import Color, Ellipse, InstructionGroup, Line, Rectangle
from kivy.graphics.texture import Texture  # ty:ignore[import-not-found]
from kivy.input.motionevent import MotionEvent
from kivy.properties import (  # ty:ignore[import-not-found]
    BooleanProperty,
    StringProperty,
)
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.checkbox import CheckBox
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput
from kivy.uix.textinput import TextInput as _TextInput
from kivy.uix.widget import Widget

from barks_ocr.tools.review_panel import ReviewPanel

if not hasattr(_TextInput, "_kivy_patch_applied"):
    # Kivy 2.3.1 bug: TextInput._update_graphics_selection calls
    # canvas._remove_group() but Canvas (Cython) only exposes remove_group().
    # Re-compile the method with the correct name.
    _src = _textwrap.dedent(_inspect.getsource(_TextInput._update_graphics_selection))  # noqa: SLF001
    _src = _src.replace("._remove_group(", ".remove_group(")
    _ns: dict = vars(_ki_textinput).copy()
    exec(compile(_src, "<kivy_patch>", "exec"), _ns)  # noqa: S102
    _TextInput._update_graphics_selection = _ns["_update_graphics_selection"]  # noqa: SLF001
    _TextInput._kivy_patch_applied = True  # noqa: SLF001

# TODO: Duplicated in 'font_manager.py'.
# Set up custom fonts.
register_speech_font()

EASY_OCR = "EasyOCR"
MAX_NUM_PANELS = 8

REVIEW_PANEL_WIDTH = 520

# Height of a pane's text slot. Both the editable input and the rendered view
# occupy it, so they swap without the column reflowing.
TEXT_SLOT_HEIGHT = 200

# Height of the box that shows a proposed text correction: its heading and buttons, and
# each line up to as many as leave room for the panel below. A longer one scrolls.
CORRECTION_FRAME_HEIGHT = 68
CORRECTION_LINE_HEIGHT = 22
MAX_CORRECTION_LINES = 6
# Round each word of a proposed correction that the stored text does not have.
_NEW_WORD = ("[color=#ffcc44][b]", "[/b][/color]")

# TextInput's own defaults, repeated so the rendered view can match them. A Label
# has no background of its own and defaults to white text, so left alone it would
# swap a light pane for a dark one.
TEXT_INPUT_BG = (1, 1, 1, 1)
TEXT_INPUT_FG = (0, 0, 0, 1)

# Pixels of context padding around the enlarged crop region
CROP_PADDING = 150
# Extra padding used when panel_num is -1 (unassigned) — shows more page context
CROP_PADDING_UNKNOWN = 400

# (outline, label) for the two numbered-panel overlays. Teal is the existing
# "here are all the panels, which one is it?" overlay; the empty-panel one is
# amber so it reads as a different statement on a canvas that may show both.
_ALL_PANELS_COLOR = ((0.2, 0.8, 0.8, 0.7), (0.2, 1.0, 1.0, 1.0))
_EMPTY_PANEL_COLOR = ((1.0, 0.65, 0.0, 0.9), (1.0, 0.8, 0.3, 1.0))
# The boxes of the groups that are not the current one. Not a colour used above, nor the
# current box's orange, and thin, as a page can have thirty of them.
_OTHER_BOX_COLOR = (0.8, 0.1, 0.9, 0.8)
# Screen-space radius (px) for corner drag handles on the bounding box
HANDLE_RADIUS = 14
# How near a side takes hold of it, and the size of the mark in the middle of each side.
SIDE_REACH = 8
SIDE_MARK_SIZE = 8
# A press that moves less than this, on screen, is a click and not a new box.
MIN_DRAG_DISTANCE = 6
# A box dragged or drawn smaller than this, in page pixels, was a slip, and is not kept.
MIN_BOX_SIZE = 8

# SDL key codes: Enter and the numpad's Enter, and the arrows.
KEYS_ENTER = (13, 271)
KEY_UP = 273
KEY_DOWN = 274
KEY_RIGHT = 275
KEY_LEFT = 276

TITLE_PAGE_DEFAULT_TYPE = "title"
TITLE_PAGE_ISSUE_TYPE = "title_page"
# ocr_check's page-level "this page skips a panel" issue. Landing on one of
# these puts the reviewer on a group in the panel *after* the empty one, and the
# whole job is to look at the empty panel -- which holds no group, so no amount
# of Prev/Next reaches it. The canvas widens to include it instead.
PANEL_GAP_ISSUE_TYPE = "panel_nums_not_contiguous"
FLORENCE_CHECK_ISSUE_TYPE = "florence-check"
# A `--fanta-page` span, worked as a queue of whole pages. Not an issue any
# checker raises -- there is nothing to dismiss and nothing to land on, just a
# page to browse -- so it matches no dismissable type, which is the point.
PAGE_SWEEP_ISSUE_TYPE = "page_sweep"
# Put before a queue entry's note when the group it named has been deleted.
STAND_IN_NOTE = "ITS GROUP WAS DELETED - this is the one beside it"
# The engine names a queue line uses, which are not the display names above.
EASYOCR_ENGINE = "easyocr"
# Only ever met in a queue file written while there were two engines.
PADDLEOCR_ENGINE = "paddleocr"


# ── Data classes ─────────────────────────────────────────────────────────────


@dataclass
class SpeechItem:
    panel_num: int
    group_id: str
    text: str


@dataclass
class QueueEntry:
    """One stop in the editor's queue: a page, and the group to land on.

    ``engine`` is always ``easyocr``: it is the one engine whose prelim files are
    still edited. The field stays because every queue line carries it, and
    ``load_queue_file`` reads an old ``paddleocr`` line as its easyocr twin.
    """

    volume: int
    fanta_page: int
    engine: str  # "easyocr"
    group_id: int
    issue_type: str
    # Whatever follows the kind on a queue line: free text for the reviewer, shown
    # in the info line. An `audit-missed` entry has no group to point at, so this
    # is the only place the editor can say WHICH lettering is missing.
    note: str = ""


class PageNotInVolumeError(ValueError):
    """No title in the volume owns this Fanta page.

    A ``ValueError`` so that it joins the failure ``get_speech_page_group``
    already raises for an unreadable prelim JSON: to the queue both mean the same
    thing -- this page cannot be opened, step over it.
    """


class EnginePane:
    """The mutable state of the editor's one column: the page's groups and its widgets.

    There were two of these, one per OCR engine, side by side. Since the prelim
    repo's ``two-engines-final`` tag (2026-12-14) the easyocr file is the only
    copy of a page, so there is one.
    """

    def __init__(self, name: str, ocr_type: OcrTypes) -> None:
        self.name = name
        self.ocr_type = ocr_type
        self.group_id: str = ""
        self.label: str = ""
        # Always set by _load_page_data() before any method accesses it, so it is
        # annotated non-Optional deliberately to keep every read site clean.
        # pyrefly: ignore[bad-assignment]
        self.page_group: SpeechPageGroup = None  # ty:ignore[invalid-assignment]
        self.speech_groups: dict[str, SpeechText] = {}
        self.canvas: BoundingBoxCanvas | None = None
        self.panel_num_input: TextInput | None = None
        # The text slot holds two widgets and shows one at a time: the editable
        # TextInput while codes are shown, the read-only markup Label while they
        # are rendered. See `EditorApp._sync_text_widgets`.
        self.text_slot: BoxLayout | None = None
        self.text_input: TextInput | None = None
        self.rendered_view: ScrollView | None = None
        self.rendered_label: Label | None = None

    def json_groups(self) -> dict:
        """Return the live JSON ``groups`` dict (mutable), or an empty dict if missing."""
        return self.page_group.speech_page_json.get("groups", {})

    def json_group(self, group_id: str | None = None) -> dict | None:
        """Return the JSON dict for ``group_id`` (defaults to current), or None."""
        gid = self.group_id if group_id is None else group_id
        return self.json_groups().get(gid)


# ── Helper functions ──────────────────────────────────────────────────────────


def load_queue_file(queue_file: Path) -> list[QueueEntry]:
    """Parse a queue file; each line: volume page engine group_id issue_type [note].

    Anything after the fifth field is kept as the entry's ``note`` and shown in
    the editor's info line; it takes no part in locating the group.

    A MISSING FILE IS NOT AN ERROR HERE. The queue tools write no file at all
    when nothing is outstanding, so absence is the ordinary signal for "nothing
    to review" and must not arrive as a traceback out of ``read_text``.

    A ``paddleocr`` line is read as its easyocr twin. Queue files written while
    there were two engines name both, and at the prelim repo's
    ``two-engines-final`` tag (2026-12-14) every page had the same group ids on
    each, so the same number is the same lettering. A twin the file already
    lists under easyocr is dropped rather than visited twice.
    """
    if not queue_file.exists():
        return []
    parsed: list[QueueEntry] = []
    for raw_line in queue_file.read_text().splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        entry = _parse_queue_line(line)
        if entry is None:
            logger.warning(f"Skipping invalid queue line: {line!r}")
        else:
            parsed.append(entry)

    listed = {_queue_key(e) for e in parsed if e.engine == EASYOCR_ENGINE}
    entries: list[QueueEntry] = []
    twins = dropped = 0
    for entry in parsed:
        if entry.engine != EASYOCR_ENGINE:
            if _queue_key(entry) in listed:
                dropped += 1
                continue
            listed.add(_queue_key(entry))
            entry.engine = EASYOCR_ENGINE
            twins += 1
        entries.append(entry)
    if twins or dropped:
        logger.info(
            f"{twins} {PADDLEOCR_ENGINE} line(s) read as their easyocr twins;"
            f" {dropped} dropped as already listed under easyocr."
        )
    return entries


def _parse_queue_line(line: str) -> QueueEntry | None:
    """Return the queue entry one line names, or None if it does not parse."""
    parts = line.split()
    if len(parts) < 5 or parts[2].lower() not in (EASYOCR_ENGINE, PADDLEOCR_ENGINE):  # noqa: PLR2004
        return None
    try:
        return QueueEntry(
            volume=int(parts[0]),
            fanta_page=int(parts[1]),
            engine=parts[2].lower(),
            group_id=int(parts[3]),
            issue_type=parts[4],
            note=" ".join(parts[5:]),
        )
    except ValueError:
        return None


def _queue_key(entry: QueueEntry) -> tuple[int, int, int, str]:
    """Return what makes two queue lines the same stop, whichever engine they name."""
    return entry.volume, entry.fanta_page, entry.group_id, entry.issue_type


def build_page_queue(volume: int, pages: list[int], group_id: int) -> list[QueueEntry]:
    """Turn a multi-page ``--fanta-page`` span into a queue, one entry per page.

    The CLI group id names a group on the page the user was already looking at,
    which is the *first* page of the span and no other -- ids do not carry across
    pages. So it is honoured on the first entry and every later page opens on
    its own first group.

    Args:
        volume: The volume every page belongs to.
        pages: The Fanta page numbers, already expanded from the intspan.
        group_id: Group to land on, first page only.

    Returns:
        One ``QueueEntry`` per page, in the order given.

    """
    return [
        QueueEntry(
            volume=volume,
            fanta_page=page,
            engine=EASYOCR_ENGINE,
            group_id=group_id if i == 0 else 0,
            issue_type=PAGE_SWEEP_ISSUE_TYPE,
        )
        for i, page in enumerate(pages)
    ]


@lru_cache(maxsize=2)
def _read_page_image(image_file: Path, _modified_ns: int) -> PilImage.Image:
    return load_pil_image_for_reading(image_file)


def load_page_image(image_file: Path) -> PilImage.Image:
    """Return a page's image, read once for as long as the editor stays near the page.

    Every step to another group shows a crop of the page, and reading the page is
    nearly all of what a step costs. The file's time is part of what is remembered,
    so a page restored again while the editor is open is read again.

    Args:
        image_file: The restored page image.

    Returns:
        The image. It is shared, so crop it and do not draw on it.

    """
    return _read_page_image(image_file, image_file.stat().st_mtime_ns)


def get_panel_bounds_from_file(
    segments_file: Path, panel_num: int
) -> tuple[int, int, int, int] | None:
    """Return (left, top, right, bottom) of panel in image coords, or None."""
    if not segments_file.is_file() or panel_num <= 0:
        return None
    with segments_file.open() as f:
        info = json.load(f)
    panels = info.get("panels", [])
    if not (0 < panel_num <= len(panels)):
        return None
    pb = panels[panel_num - 1]
    left, top = pb[0], pb[1]
    return left, top, left + pb[2], top + pb[3]


def get_all_panel_bounds_from_file(
    segments_file: Path,
) -> list[tuple[int, int, int, int]]:
    """Return (left, top, right, bottom) for every panel in the segments file."""
    if not segments_file.is_file():
        return []
    with segments_file.open() as f:
        info = json.load(f)
    panels = info.get("panels", [])
    result = []
    for pb in panels:
        left, top = pb[0], pb[1]
        result.append((left, top, left + pb[2], top + pb[3]))
    return result


def compute_crop_region(
    img_w: int,
    img_h: int,
    panel_bounds: tuple[int, int, int, int] | None,
    text_box: list,
    padding: int = CROP_PADDING,
) -> tuple[int, int, int, int]:
    """Return (left, top, right, bottom) crop encompassing panel + text box + padding."""
    xs = [p[0] for p in text_box]
    ys = [p[1] for p in text_box]
    tb_l, tb_t, tb_r, tb_b = min(xs), min(ys), max(xs), max(ys)

    if panel_bounds:
        pl, pt, pr, pb = panel_bounds
        left = min(pl, tb_l)
        top = min(pt, tb_t)
        right = max(pr, tb_r)
        bottom = max(pb, tb_b)
    else:
        left, top, right, bottom = tb_l, tb_t, tb_r, tb_b

    left = max(0, int(left) - padding)
    top = max(0, int(top) - padding)
    right = min(img_w, int(right) + padding)
    bottom = min(img_h, int(bottom) + padding)
    return left, top, right, bottom


def _union_bounds(
    panel_bounds: tuple[int, int, int, int] | None,
    extra: list[tuple[int, tuple[int, int, int, int]]],
) -> tuple[int, int, int, int] | None:
    """Grow *panel_bounds* to also contain *extra*'s bounds, so a crop spans them all."""
    boxes = [b for _num, b in extra]
    if panel_bounds:
        boxes.append(panel_bounds)
    if not boxes:
        return None
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


@dataclass
class BoxDrag:
    """A press on the art that has not been let go.

    Attributes:
        start: Where it began, in crop pixels.
        start_box: The box then.
        sides: The sides of the box it moves. None moves the whole box.
        clicked_group: For a press that draws a new box, the group whose box is under it,
            which is selected if the press turns out to be a click.
        is_new_box: Whether it draws a new box.

    """

    start: tuple[float, float]
    start_box: Box
    sides: frozenset[int] = frozenset()
    clicked_group: str | None = None
    is_new_box: bool = False


# ── BoundingBoxCanvas ─────────────────────────────────────────────────────────


class BoundingBoxCanvas(Widget):
    """Kivy widget showing a cropped image with a draggable/resizable bounding box.

    A drag from a corner or a side moves it, one from inside the box moves the box, and
    one from anywhere else draws the box anew, as does any drag with Shift held. A click
    on another group's box selects that group.

    Image is displayed with fit_mode="contain" letterboxing.  All public
    coordinates are in **full-page PIL space** (y=0 at top).  Internally the
    widget works in crop-local PIL space and converts to/from Kivy screen
    space (y=0 at bottom) for drawing and touch handling.
    """

    def __init__(
        self,
        on_box_changed: Callable[[list], None],
        on_group_clicked: Callable[[str], None],
        **kwargs: object,
    ) -> None:
        super().__init__(**kwargs)
        self._texture = None
        self._img_w = 1
        self._img_h = 1
        self._crop_offset: tuple[int, int] = (0, 0)
        self._text_box: Box | None = None  # crop-local PIL coords
        self._panel_bounds_local: tuple[int, int, int, int] | None = None
        self._panel_num: int | None = None
        # Set when panel_num is -1: all panels drawn as numbered overlays
        self._all_panel_bounds_local: list[tuple[int, int, int, int]] | None = None
        self._empty_panels_local: list[tuple[int, tuple[int, int, int, int]]] | None = None
        # The real shape of each panel that has one, by panel number. A panel not here
        # is framed by its box.
        self._panel_outlines_local: dict[int, list[Point]] = {}

        # The other groups' boxes by group id, as crop-local (left, top, right, bottom)
        self._other_boxes_local: dict[str, tuple[float, float, float, float]] = {}

        self._on_box_changed = on_box_changed
        self._on_group_clicked = on_group_clicked

        # Computed each redraw
        self._scale = 1.0
        self._img_offset_x = 0.0
        self._img_offset_y = 0.0

        self._drag: BoxDrag | None = None

        # Use a managed InstructionGroup so we never call canvas.clear(),
        # which would corrupt Kivy's internal canvas groups used by TextInput.
        self._draw_group = InstructionGroup()
        # Widget.canvas comes from Kivy's compiled base class, which ships no stubs;
        # both checkers read it as possibly-None. It is always set on a live widget.
        # pyrefly: ignore[missing-attribute]
        self.canvas.add(self._draw_group)  # ty: ignore[missing-union-attribute]

        self.bind(size=self._redraw, pos=self._redraw)

    def set_content(  # noqa: PLR0913
        self,
        pil_image: PilImage.Image,
        text_box_full_page: list,
        crop_offset: tuple[int, int],
        panel_bounds_full_page: tuple[int, int, int, int] | None,
        all_panel_bounds_full_page: list[tuple[int, int, int, int]] | None = None,
        panel_num: int | None = None,
        empty_panels_full_page: list[tuple[int, tuple[int, int, int, int]]] | None = None,
        panel_outlines_full_page: dict[int, list[Point]] | None = None,
        other_boxes_full_page: dict[str, list] | None = None,
    ) -> None:
        """Load a new image + bounding box.  All coords in full-page PIL space.

        When all_panel_bounds_full_page is provided the canvas shows numbered
        outlines for every panel instead of a single highlighted panel boundary.
        This is used when panel_num is -1 so the user can identify the panel.

        empty_panels_full_page, as (panel_num, bounds) pairs, is drawn *in
        addition to* the highlighted panel rather than instead of it: the point
        is to see the empty panel next to the one the group is in. It carries
        its own numbers because it is a subset of the page's panels, so a label
        taken from list position would name the wrong panel.

        panel_outlines_full_page, by panel number, is the real shape of each panel
        that has one. Every overlay frames such a panel by its outline: its box
        takes in parts of the panels beside it. The bounds are still wanted for
        it, as they are what the crop was cut from.

        other_boxes_full_page, by group id, is the text box of every other group on
        the page. Those in the crop are outlined, and clicking one selects its group.
        """
        self._img_w, self._img_h = pil_image.size
        self._crop_offset = crop_offset
        # A shortcut can change the group in the middle of a drag of the last one's box.
        self._drag = None
        ox, oy = crop_offset
        self._text_box = self._to_local_rect(text_box_full_page, crop_offset)
        if panel_bounds_full_page:
            pl, pt, pr, pb = panel_bounds_full_page
            self._panel_bounds_local = (pl - ox, pt - oy, pr - ox, pb - oy)
        else:
            self._panel_bounds_local = None
        if all_panel_bounds_full_page:
            self._all_panel_bounds_local = [
                (pl - ox, pt - oy, pr - ox, pb - oy)
                for pl, pt, pr, pb in all_panel_bounds_full_page
            ]
        else:
            self._all_panel_bounds_local = None
        if empty_panels_full_page:
            self._empty_panels_local = [
                (num, (pl - ox, pt - oy, pr - ox, pb - oy))
                for num, (pl, pt, pr, pb) in empty_panels_full_page
            ]
        else:
            self._empty_panels_local = None
        self._panel_num = panel_num
        self._panel_outlines_local = {
            num: [(x - ox, y - oy) for x, y in outline]
            for num, outline in (panel_outlines_full_page or {}).items()
        }

        self._other_boxes_local = self._get_boxes_in_crop(other_boxes_full_page or {})

        # RGBA whatever the page is, as its rows need no padding out to four bytes.
        self._texture = Texture.create(size=pil_image.size, colorfmt="rgba")
        self._texture.blit_buffer(pil_image.convert("RGBA").tobytes(), colorfmt="rgba")
        self._texture.flip_vertical()
        self._redraw()

    def _get_boxes_in_crop(
        self, boxes_full_page: dict[str, list]
    ) -> dict[str, tuple[float, float, float, float]]:
        """Return the part of each box that is in the crop, leaving out those with none."""
        in_crop = {}
        for group_id, box in boxes_full_page.items():
            x0, y0, x1, y1 = self._to_local_rect(box, self._crop_offset)
            left, top = max(x0, 0.0), max(y0, 0.0)
            right, bottom = min(x1, float(self._img_w)), min(y1, float(self._img_h))
            if left < right and top < bottom:
                in_crop[group_id] = (left, top, right, bottom)
        return in_crop

    @staticmethod
    def _to_local_rect(text_box_full_page: list, crop_offset: tuple[int, int]) -> Box:
        """Crop-local axis-aligned rectangle round the box's points."""
        ox, oy = crop_offset
        xs = [float(p[0]) - ox for p in text_box_full_page]
        ys = [float(p[1]) - oy for p in text_box_full_page]
        return min(xs), min(ys), max(xs), max(ys)

    def get_text_box_full_page(self) -> list:
        """Return current text box in full-page PIL coords (rounded to int).

        Its corners are in TL, TR, BR, BL order.
        """
        if self._text_box is None:
            return []
        ox, oy = self._crop_offset
        left, top, right, bottom = self._text_box
        x0, y0, x1, y1 = round(left + ox), round(top + oy), round(right + ox), round(bottom + oy)
        return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]

    # ── coordinate helpers ────────────────────────────────────────────────────

    def _update_layout(self) -> None:
        w, h = self.size
        self._scale = min(w / self._img_w, h / self._img_h)
        disp_w = self._img_w * self._scale
        disp_h = self._img_h * self._scale
        self._img_offset_x = self.x + (w - disp_w) / 2
        self._img_offset_y = self.y + (h - disp_h) / 2

    def _local_to_screen(self, x: float, y: float) -> tuple[float, float]:
        """Crop-local PIL coords -> Kivy screen coords."""
        sx = x * self._scale + self._img_offset_x
        # Flip Y: PIL y=0 is top; Kivy y=0 is bottom
        sy = (self._img_h - y) * self._scale + self._img_offset_y
        return sx, sy

    def _screen_to_local(self, sx: float, sy: float) -> tuple[float, float]:
        """Kivy screen coords -> crop-local PIL coords."""
        x = (sx - self._img_offset_x) / self._scale
        y = self._img_h - (sy - self._img_offset_y) / self._scale
        return x, y

    # ── drawing ───────────────────────────────────────────────────────────────

    def _redraw(self, *_args: object) -> None:
        if self._texture is None:
            return
        self._update_layout()
        g = self._draw_group
        g.clear()
        g.add(Color(1, 1, 1, 1))
        g.add(
            Rectangle(
                texture=self._texture,
                pos=(self._img_offset_x, self._img_offset_y),
                size=(self._img_w * self._scale, self._img_h * self._scale),
            )
        )
        if self._all_panel_bounds_local:
            self._draw_all_panel_bounds(g, self._all_panel_bounds_local)
        elif self._panel_bounds_local:
            self._draw_panel_bounds(g, self._panel_bounds_local)
        # After the highlighted panel, not instead of it — both are wanted here.
        if self._empty_panels_local:
            self._draw_numbered_panels(g, self._empty_panels_local, _EMPTY_PANEL_COLOR)
        self._draw_other_boxes(g)
        if self._text_box:
            self._draw_text_box(g, self._text_box)

    # The three _draw_* helpers take the thing they draw as an argument rather than
    # re-reading the `... | None` attribute: the caller above has already established
    # it is set, and passing it makes that precondition explicit instead of relying on
    # a narrowing the type checkers cannot carry across the call.
    def _screen_frame(
        self, panel_num: int | None, bounds: tuple[int, int, int, int]
    ) -> tuple[list[float], tuple[float, float]]:
        """Return the closed line round a panel and where its number hangs, on screen.

        By the panel's outline where it has one, else by its box.
        """
        outline = None if panel_num is None else self._panel_outlines_local.get(panel_num)
        points = [self._local_to_screen(x, y) for x, y in get_frame_points(bounds, outline)]
        line = [coord for point in [*points, points[0]] for coord in point]
        return line, self._local_to_screen(*get_label_anchor(bounds, outline))

    def _draw_panel_bounds(self, g: InstructionGroup, bounds: tuple[int, int, int, int]) -> None:
        frame, tl = self._screen_frame(self._panel_num, bounds)
        g.add(Color(0.2, 0.5, 1.0, 0.8))
        g.add(Line(points=frame, width=2, dash_offset=6, dash_length=12))
        if self._panel_num is not None:
            lbl = CoreLabel(text=str(self._panel_num), font_size=26, bold=True)
            lbl.refresh()
            texture = lbl.texture
            if texture:
                tx = tl[0] + 4
                ty = tl[1] - texture.height - 4
                g.add(Color(0, 0, 0.6, 0.6))
                g.add(Rectangle(pos=(tx - 2, ty - 2), size=(texture.width + 4, texture.height + 4)))
                g.add(Color(0.2, 1.0, 0.5, 1.0))
                g.add(Rectangle(texture=texture, pos=(tx, ty), size=texture.size))

    def _draw_all_panel_bounds(
        self, g: InstructionGroup, all_bounds: list[tuple[int, int, int, int]]
    ) -> None:
        """Draw all panel outlines with numbered labels (used when panel_num is -1)."""
        self._draw_numbered_panels(g, list(enumerate(all_bounds, start=1)), _ALL_PANELS_COLOR)

    def _draw_numbered_panels(
        self,
        g: InstructionGroup,
        panels: list[tuple[int, tuple[int, int, int, int]]],
        colors: tuple[tuple[float, float, float, float], tuple[float, float, float, float]],
    ) -> None:
        """Outline each (panel_num, bounds) pair and label it with its number.

        The number comes from the pair, not from the loop index: the empty-panel
        overlay draws a *subset* of the page's panels, so numbering by position
        would label panel 3 as "1".
        """
        outline_color, label_color = colors
        for num, bounds in panels:
            frame, tl = self._screen_frame(num, bounds)
            g.add(Color(*outline_color))
            g.add(Line(points=frame, width=1.5, dash_offset=4, dash_length=8))
            # Draw panel number in the top-left corner of each panel
            lbl = CoreLabel(text=str(num), font_size=18, bold=True)
            lbl.refresh()
            texture = lbl.texture
            if texture:
                # tl is the visual top of the panel (high Kivy y); place label inside
                tx = tl[0] + 4
                ty = tl[1] - texture.height - 4
                # Dark background for readability
                g.add(Color(0, 0, 0, 0.6))
                g.add(Rectangle(pos=(tx - 2, ty - 2), size=(texture.width + 4, texture.height + 4)))
                g.add(Color(*label_color))
                g.add(Rectangle(texture=texture, pos=(tx, ty), size=texture.size))

    def _draw_other_boxes(self, g: InstructionGroup) -> None:
        g.add(Color(*_OTHER_BOX_COLOR))
        for left, top, right, bottom in self._other_boxes_local.values():
            x0, y0 = self._local_to_screen(left, bottom)
            x1, y1 = self._local_to_screen(right, top)
            g.add(Line(rectangle=(x0, y0, x1 - x0, y1 - y0), width=1.2))

    def _draw_text_box(self, g: InstructionGroup, text_box: Box) -> None:
        left, top, right, bottom = text_box
        corners = ((left, top), (right, top), (right, bottom), (left, bottom))
        pts = [self._local_to_screen(x, y) for x, y in corners]
        # Box outline
        g.add(Color(1.0, 0.5, 0.0, 1.0))
        flat = [c for pt in pts for c in pt] + list(pts[0])
        g.add(Line(points=flat, width=2.5))
        # Corner handles
        g.add(Color(1.0, 1.0, 0.0, 1.0))
        for pt in pts:
            d = HANDLE_RADIUS
            g.add(Ellipse(pos=(pt[0] - d / 2, pt[1] - d / 2), size=(d, d)))
        for (x0, y0), (x1, y1) in zip(pts, [*pts[1:], pts[0]], strict=True):
            d = SIDE_MARK_SIZE
            g.add(Rectangle(pos=((x0 + x1 - d) / 2, (y0 + y1 - d) / 2), size=(d, d)))

    # ── touch events ─────────────────────────────────────────────────────────

    def on_touch_down(self, touch: MotionEvent) -> bool:
        if not self.collide_point(*touch.pos) or self._text_box is None or touch.is_mouse_scrolling:
            return False
        x, y = self._screen_to_local(touch.x, touch.y)
        drag = BoxDrag((x, y), self._text_box)
        sides = get_sides_at(
            self._text_box, x, y, HANDLE_RADIUS / self._scale, SIDE_REACH / self._scale
        )
        if "shift" in Window.modifiers:
            drag.is_new_box = True
        elif sides:
            drag.sides = sides
        elif not is_in_box(self._text_box, x, y):
            drag.is_new_box = True
            drag.clicked_group = self._get_other_group_at(x, y)
        self._drag = drag
        touch.grab(self)
        return True

    def _get_other_group_at(self, x: float, y: float) -> str | None:
        """Return the group whose box holds a crop-local point: the smallest, if several do."""
        hits = [
            ((right - left) * (bottom - top), group_id)
            for group_id, (left, top, right, bottom) in self._other_boxes_local.items()
            if left <= x <= right and top <= y <= bottom
        ]
        return min(hits)[1] if hits else None

    def on_touch_move(self, touch: MotionEvent) -> bool:
        drag = self._drag
        if touch.grab_current is not self or drag is None:
            return False
        x, y = self._screen_to_local(touch.x, touch.y)
        dx, dy = x - drag.start[0], y - drag.start[1]
        if drag.is_new_box:
            if max(abs(dx), abs(dy)) * self._scale < MIN_DRAG_DISTANCE:
                self._text_box = drag.start_box
            else:
                box, sides = (*drag.start, *drag.start), frozenset({2, 3})
                self._text_box = move_sides(box, sides, dx, dy, (self._img_w, self._img_h))
                # It has been a drag, so letting go is no longer a click.
                drag.clicked_group = None
        elif drag.sides:
            size = (self._img_w, self._img_h)
            self._text_box = move_sides(drag.start_box, drag.sides, dx, dy, size)
        else:
            left, top, right, bottom = drag.start_box
            self._text_box = (left + dx, top + dy, right + dx, bottom + dy)
        self._redraw()
        return True

    def on_touch_up(self, touch: MotionEvent) -> bool:
        if touch.grab_current is not self:
            return False
        touch.ungrab(self)
        drag, self._drag = self._drag, None
        if drag is None or self._text_box is None:
            return True
        if drag.clicked_group is not None:
            self._on_group_clicked(drag.clicked_group)
        elif self._text_box != drag.start_box:
            is_resized = drag.is_new_box or bool(drag.sides)
            if is_resized and is_smaller_than(self._text_box, MIN_BOX_SIZE):
                self._text_box = drag.start_box
                self._redraw()
            else:
                self._on_box_changed(self.get_text_box_full_page())
        return True


class EditorPopup(Popup):
    """A popup the editor knows is open, so its shortcuts can wait for it.

    A Kivy popup blocks clicks on the window behind it but not keys: `Window` hands
    every key to the app's global handler whatever is in front. So Ctrl+K under an
    open Speaker popup used to confirm the group and move the queue on, and the
    popup's Save then wrote its speaker onto the NEXT group.

    Counted from `on_dismiss`, which fires as the popup starts to fade, and not from
    the window's children, where it stays until it has gone: a shortcut pressed right
    after a popup's Save is meant for the editor.
    """

    open_popups: ClassVar[set[Popup]] = set()

    def open(self, *args: object, **kwargs: object) -> None:
        """Show the popup, and hold the editor's shortcuts until it is dismissed."""
        self.open_popups.add(self)
        super().open(*args, **kwargs)

    def on_dismiss(self) -> None:
        """Let the editor's shortcuts through again."""
        self.open_popups.discard(self)


def _make_button(
    text: str, on_press: Callable[[], object], width: int | None = None, height: int | None = None
) -> Button:
    """Return a button that calls *on_press* with nothing, filling any size not given."""
    button = Button(text=text)
    if width is not None:
        button.size_hint_x = None
        button.width = width
    if height is not None:
        button.size_hint_y = None
        button.height = height
    button.bind(on_press=lambda _button: on_press())
    return button


# ── EditorApp ────────────────────────────────────────────────────────────────


class EditorApp(App):
    text_str = StringProperty()
    edit_label = StringProperty(EASY_OCR)
    queue_progress_text = StringProperty()
    is_first_in_queue = BooleanProperty(True)  # noqa: FBT003  # a Kivy property's default

    def __init__(
        self,
        volume: int = 0,
        fanta_page: int = 0,
        group_id: int = 0,
        queue: list[QueueEntry] | None = None,
        queue_index: int = 0,
    ) -> None:
        """Open the editor on one page, or on the first workable entry of a queue.

        Args:
            volume: Volume to open. Single mode only -- a queue entry carries its
                own, and these three are ignored when *queue* is given.
            fanta_page: Fanta page to open.
            group_id: Group to land on.
            queue: The stops to work through, or None for single mode.
            queue_index: Which stop to start at.

        Raises:
            PageNotInVolumeError: If no entry in *queue* names a page that can be
                opened.

        """
        super().__init__()

        self._comics_database = ComicsDatabase()
        self._story_casts: dict[Titles, frozenset[str]] = {}
        self._queue = queue
        self._queue_index = queue_index

        self._pane = EnginePane(EASY_OCR, OcrTypes.EASYOCR)
        # The page's groups by the ids they have on disk, which are the ids a queue
        # entry uses. Started afresh whenever a page is loaded or saved.
        self._ids_on_disk = PageGroupIds({})

        self._info_label: Label | None = None
        self._panel: ReviewPanel | None = None
        self._main_button: Button | None = None
        # The space for a proposed correction, and what goes in it while there is one.
        self._correction_slot: BoxLayout | None = None
        self._correction_box: BoxLayout | None = None
        self._correction_label: Label | None = None
        # The page's groups whose text has been edited by hand, by the identity of their
        # JSON. The main button must not put a proposed correction over an edit.
        self._edited_texts: set[int] = set()
        # Each box change to undo, oldest first: the group's JSON, which stays the same
        # object when a save renumbers it, and its box before the change.
        self._old_boxes: list[tuple[dict, list]] = []
        self._decode_checkbox: CheckBox | None = None
        self._has_changes = False

        # Load the initial page data. In queue mode that is the queue's own
        # job -- it places the pane and steps over a page that will not open --
        # and doing it here as well would only be a second, divergent copy.
        if self._queue:
            if not self._load_queue_entry(queue_index):
                msg = f"No entry in the {len(self._queue)}-entry queue could be opened."
                raise PageNotInVolumeError(msg)
        else:
            self._volume = volume
            self._fanta_page = get_page_str(fanta_page)
            self._load_page_data(volume, self._fanta_page)

            sid = str(group_id)
            if sid not in self._pane.speech_groups:
                sid = next(iter(self._pane.speech_groups), sid)
            self._set_group_id(self._pane, sid)

        Window.bind(on_request_close=self.on_request_close)
        Window.bind(on_key_down=self._on_key_down)

    # ── page / queue loading ──────────────────────────────────────────────────

    def _load_page_data(self, volume: int, fanta_page: str) -> None:
        """Load the speech groups for a given volume + page.

        Args:
            volume: The Fantagraphics volume number.
            fanta_page: The zero-padded Fanta page string.

        Raises:
            PageNotInVolumeError: If no title in the volume owns that page.
            ValueError: If the prelim OCR JSON cannot be read.

        """
        self._volume = volume
        self._fanta_page = fanta_page

        title_str, dest_page = get_title_from_volume_page(self._comics_database, volume, fanta_page)
        # An unowned page comes back as ("", -1), which used to reach the lookup
        # below as KeyError('') -- unreadable, and fatal in the middle of a queue.
        if not title_str:
            msg = f"No title in volume {volume} owns page {fanta_page}."
            raise PageNotInVolumeError(msg)
        self._title = STR_TITLE_TO_ENUM[title_str]
        dest_page_str = get_page_str(dest_page)

        pane = self._pane
        pane.page_group = get_speech_page_group(
            self._comics_database,
            volume,
            self._title,
            pane.ocr_type,
            fanta_page,
            dest_page_str,
        )
        pane.speech_groups = pane.page_group.speech_groups
        self._ids_on_disk = PageGroupIds(pane.json_groups())
        self._edited_texts.clear()
        self._old_boxes.clear()

        self._srce_image_file = self._get_srce_image_file(title_str, fanta_page)
        self._panel_segments_file = self._get_panel_segments_file(title_str, volume, fanta_page)

    def _get_panel_segments_file(self, title_str: str, volume: int, fanta_page: str) -> Path:
        title = STR_TITLE_TO_ENUM[title_str]
        if title in ONE_PAGERS:
            # In the home volume, or - for one no story owns - only in the collection.
            return get_one_pager_file(
                title, self._comics_database.get_fantagraphics_panel_segments_volume_dir, ".json"
            )

        segments_dir = Path(
            self._comics_database.get_fantagraphics_panel_segments_volume_dir(volume)
        )
        return segments_dir / (fanta_page + ".json")

    def _get_srce_image_file(self, title_str: str, fanta_page: str) -> Path:
        title = STR_TITLE_TO_ENUM[title_str]
        if title in ONE_PAGERS:
            # One-pagers have no ini file, so 'get_comic_book' can't resolve them. Their
            # restored page is in the home volume, or - for one no story owns - only in
            # the collection.
            return get_one_pager_file(
                title,
                self._comics_database.get_fantagraphics_restored_volume_image_dir,
                PNG_FILE_EXT,
            )

        comic = self._comics_database.get_comic_book(title_str)
        srce_image_file = comic.get_final_srce_story_file(fanta_page, PageType.BODY)
        return srce_image_file[0]

    def _load_entry_page(self, entry: QueueEntry) -> bool:
        """Load the page a queue entry names; False, with a warning, if unusable.

        A ``--fanta-page`` span is written by hand against a volume that is not a
        solid block of story pages, so a range reaches pages no title owns and
        pages with no prelim OCR; and a wordless page has a JSON with no groups
        in it, which the editor cannot show either -- ``build`` indexes
        ``speech_groups`` by the current id. All three are pages with nothing to
        edit, so all three are reported here rather than raised, and the queue
        steps over them.

        Args:
            entry: The queue stop whose page should be loaded.

        Returns:
            ``True`` if the page's groups are now loaded.

        """
        where = f"volume {entry.volume} page {get_page_str(entry.fanta_page)}"
        try:
            self._load_page_data(entry.volume, get_page_str(entry.fanta_page))
        except ValueError as e:
            logger.warning(f"Skipping {where}: {e}")
            return False
        if not self._pane.speech_groups:
            logger.warning(f"Skipping {where}: no groups on it.")
            return False
        return True

    def _load_queue_entry(self, index: int, direction: int = 1) -> bool:
        """Load the queue entry at *index* and refresh the entire UI.

        Args:
            index: Where to start looking. Entries whose page cannot be opened
                are stepped over, so the entry that loads may be a further one.
            direction: Which way to step over them: 1 for on, -1 for back.

        Returns:
            ``True`` if an entry was loaded, ``False`` if the queue ran out of
            openable pages.

        """
        if self._queue is None:
            return False
        # Bind a local: the narrowing above would not survive the _load_page_data /
        # _set_group_id calls below, which the checkers must assume can reassign it.
        queue = self._queue
        while 0 <= index < len(queue) and not self._load_entry_page(queue[index]):
            index += direction
        if not 0 <= index < len(queue):
            return False

        entry = queue[index]
        self._queue_index = index
        self._has_changes = False

        pane = self._pane
        gid = str(entry.group_id)
        resolved = gid if gid in pane.speech_groups else next(iter(pane.speech_groups), None)
        if resolved:
            self._set_group_id(pane, resolved)

        self.queue_progress_text = f"{index + 1} / {len(queue)}"
        self.is_first_in_queue = index == 0

        if pane.canvas is not None:
            self._load_canvas_content(pane)
        if self._info_label is not None:
            self._info_label.text = self._get_editor_info()
        return True

    # ── canvas / image helpers ────────────────────────────────────────────────

    def _load_canvas_content(self, pane: EnginePane) -> None:
        """Refresh the BoundingBoxCanvas for the pane."""
        panel_num = (pane.json_group() or {}).get("panel_num", -1)
        self._load_engine_canvas_content(pane, panel_num)

    def _load_engine_canvas_content(self, pane: EnginePane, panel_num: int) -> None:
        """Refresh the canvas for the pane's current group, shown in *panel_num*."""
        canvas = pane.canvas
        if canvas is None:
            return

        group_json = pane.json_group()
        if group_json is None:
            logger.warning(f"Group {pane.group_id} not found in JSON for canvas refresh.")
            return

        text_box = group_json.get("text_box", [])
        if not text_box:
            logger.warning(f"Group {pane.group_id} has no text_box.")
            return

        if not self._srce_image_file.is_file():
            logger.warning(f'Source image not found: "{self._srce_image_file}".')
            return

        full_img = load_page_image(self._srce_image_file)
        img_w, img_h = full_img.size
        panel_outlines = get_panel_outlines_from_file(self._panel_segments_file)
        other_boxes = self._get_other_text_boxes(pane)

        if panel_num <= 0:
            # Unknown panel: show wider crop and overlay all panel outlines
            logger.warning(f'Panel num not known for group: "{pane.group_id}".')
            all_panel_bounds = get_all_panel_bounds_from_file(self._panel_segments_file)
            crop_l, crop_t, crop_r, crop_b = compute_crop_region(
                img_w, img_h, None, text_box, padding=CROP_PADDING_UNKNOWN
            )
            cropped = full_img.crop((crop_l, crop_t, crop_r, crop_b))
            canvas.set_content(
                pil_image=cropped,
                text_box_full_page=text_box,
                crop_offset=(crop_l, crop_t),
                panel_bounds_full_page=None,
                all_panel_bounds_full_page=all_panel_bounds or None,
                panel_outlines_full_page=panel_outlines,
                other_boxes_full_page=other_boxes,
            )
        else:
            panel_bounds = get_panel_bounds_from_file(self._panel_segments_file, panel_num)
            empty_panels = self._empty_panels_to_show(pane, panel_num)
            crop_l, crop_t, crop_r, crop_b = compute_crop_region(
                img_w, img_h, _union_bounds(panel_bounds, empty_panels), text_box
            )
            cropped = full_img.crop((crop_l, crop_t, crop_r, crop_b))
            canvas.set_content(
                pil_image=cropped,
                text_box_full_page=text_box,
                crop_offset=(crop_l, crop_t),
                panel_bounds_full_page=panel_bounds,
                panel_num=panel_num,
                empty_panels_full_page=empty_panels or None,
                panel_outlines_full_page=panel_outlines,
                other_boxes_full_page=other_boxes,
            )
            logger.debug(
                f"Panel {panel_num}: text_box = {text_box}, panel_bounds = {panel_bounds}."
            )

    @staticmethod
    def _get_other_text_boxes(pane: EnginePane) -> dict[str, list]:
        """Return the text box of every group the pane can show but the current one."""
        boxes = {
            group_id: (pane.json_group(group_id) or {}).get("text_box")
            for group_id in pane.speech_groups
            if group_id != pane.group_id
        }
        return {group_id: box for group_id, box in boxes.items() if box}

    def _empty_panels_to_show(
        self, pane: EnginePane, panel_num: int
    ) -> list[tuple[int, tuple[int, int, int, int]]]:
        """Return the empty panels just before *panel_num*, for a panel-gap queue entry.

        `ocr_check`'s `panel_nums_not_contiguous` is the one issue whose subject
        has no group in it, so the reviewer is landed on a group in the *next*
        panel and Prev/Next can never reach the panel in question. Widening the
        crop to include it is the whole fix: the verification is "is that panel
        really wordless?", which is a two-second look once it is on screen.

        Scoped tightly on purpose, so no other editing session sees a changed
        crop:

        - Only while the current queue entry is a panel-gap entry. Browsing a
          page, or working any other issue, is untouched.
        - Only the *contiguous run* of empty panels ending at `panel_num - 1`.
          A group elsewhere on the page, including one the reviewer reaches with
          Prev/Next, is not before any hole, so it gets the ordinary crop back.
        - Computed from this pane's own groups, so a hole in one engine only
          widens that engine's pane.
        """
        if not self._queue or self._queue[self._queue_index].issue_type != PANEL_GAP_ISSUE_TYPE:
            return []

        panel_count = len(get_all_panel_bounds_from_file(self._panel_segments_file) or [])
        empty = set(panels_with_no_groups(pane.json_groups(), panel_count))

        run: list[int] = []
        candidate = panel_num - 1
        while candidate in empty:
            run.append(candidate)
            candidate -= 1
        if not run:
            return []

        found: list[tuple[int, tuple[int, int, int, int]]] = []
        for num in sorted(run):
            bounds = get_panel_bounds_from_file(self._panel_segments_file, num)
            if bounds:
                found.append((num, bounds))
        return found

    # ── App lifecycle ─────────────────────────────────────────────────────────

    def build(self) -> Widget:
        pane = self._pane
        self.text_str = pane.speech_groups[pane.group_id].raw_ai_text

        widget = self._create_editor_widget()

        self._load_canvas_content(pane)

        return widget

    @property
    def _has_unsaved_changes(self) -> bool:
        """Whether leaving the page now would lose anything, the panel's picks included."""
        return self._has_changes or (self._panel is not None and self._panel.is_changed)

    def on_request_close(self, *_args: object) -> bool:
        if not self._has_unsaved_changes:
            return False
        self._show_exit_popup()
        return True  # prevent immediate close

    def _on_key_down(
        self,
        _window: object,
        key: int,
        _scancode: int,
        _codepoint: str | None,
        modifier: list[str],
    ) -> bool:
        """Global keyboard shortcuts.

        Ctrl+Enter — What the main button says (queue mode) or Save (single mode).
        Ctrl+S     — Save without advancing.
        Ctrl+K     — Confirm the speaker as shown, and advance (queue mode).
        Ctrl+B     — Bold the selection, or the word at the cursor, or undo that.
        Ctrl+L     — Fit the group's box to its lettering.
        Ctrl+Z     — Undo the last change to the group's box, or, in a text box, to its text.
        Alt+Left   — Previous group on the page.
        Alt+Right  — Next group on the page.
        Alt+Up     — Back to the previous queue entry (queue mode).
        Alt+Down   — Skip to the next queue entry (queue mode).

        A letter or digit on its own picks what the review panel shows it beside,
        unless it is being typed into a text box. Escape leaves a text box.

        None of them acts while a popup is open: see `EditorPopup`.
        """
        if EditorPopup.open_popups:
            return False
        action = self._get_shortcut(key, modifier)
        if action is None:
            return False
        action()
        return True

    def _get_shortcut(self, key: int, modifier: list[str]) -> Callable[[], object] | None:
        """Return what a key does, or None if it is not a shortcut."""
        shortcuts: dict[int, Callable[[], object]] = {}
        if "alt" in modifier:
            shortcuts = {
                KEY_LEFT: lambda: self._handle_step(self._pane, -1),
                KEY_RIGHT: lambda: self._handle_step(self._pane, 1),
            }
            if self._queue:
                shortcuts |= {KEY_UP: self._handle_back, KEY_DOWN: self._handle_skip}
        elif "ctrl" in modifier:
            save = partial(self._handle_save, renumber=True)
            enter = self._handle_main if self._queue else save
            shortcuts = {
                ord("s"): save,
                ord("k"): self._handle_confirm_speaker,
                ord("b"): self._toggle_bold,
                ord("l"): self._snap_box,
                **dict.fromkeys(KEYS_ENTER, enter),
            }
            if not self._is_typing:
                shortcuts[ord("z")] = self._undo_box
        elif "shift" not in modifier and self._panel is not None and not self._is_typing:
            return self._panel.pick_by_key(chr(key))
        return shortcuts.get(key)

    @property
    def _is_typing(self) -> bool:
        """Whether a text box has the focus, so that a letter is only a letter."""
        inputs = [self._pane.text_input, self._pane.panel_num_input]
        if self._panel is not None:
            inputs += self._panel.text_inputs
        return any(box is not None and box.focus for box in inputs)

    def _show_exit_popup(self) -> None:
        self._show_confirm_popup(
            title="Unsaved Changes",
            message="There are unsaved changes.\nAre you sure you want to exit?",
            on_confirm=self.stop,
            confirm_label="Yes, exit",
            cancel_label="No, go back",
            size=(420, 200),
        )

    # ── pane callbacks (text, box, panel_num) ────────────────────────────────

    def _on_text_changed(self, pane: EnginePane, instance: TextInput, _value: str) -> None:
        """Handle text edit in a pane's TextInput."""
        if not instance.focus:
            return
        # A shortcut can change the group while the input has the focus. Its text then
        # changes to the new group's own, which is not an edit.
        speech_group = pane.speech_groups[pane.group_id]
        text = self._get_current_text()
        if text == speech_group.raw_ai_text:
            return
        pane.speech_groups[pane.group_id] = speech_group.with_stored_text(text)
        self._has_changes = True
        self._edited_texts.add(id(pane.json_group()))
        self._refresh_correction()

    def _on_box_changed(self, pane: EnginePane, new_text_box: list) -> None:
        """Handle a bounding box change reported by a canvas."""
        json_group = pane.json_group()
        if json_group is not None:
            self._old_boxes.append((json_group, json_group.get("text_box", [])))
            json_group["text_box"] = new_text_box
        self._has_changes = True
        logger.debug(f"{pane.name} text box updated to: {new_text_box}")

    def _snap_box(self) -> None:
        """Fit the current group's box to its lettering, or say why it cannot be."""
        pane = self._pane
        json_group = pane.json_group()
        if self._panel is None or json_group is None or not self._srce_image_file.is_file():
            return
        problem = ""
        # The type picked, stored or not: a new group starts with its neighbour's.
        if self._panel.choice.type_name not in BALLOON_TYPES:
            problem = f"Snap can only read {', '.join(sorted(BALLOON_TYPES))} lettering."
        else:
            old_box = json_group.get("text_box", [])
            gray = np.asarray(load_page_image(self._srce_image_file).convert("L"))
            num_lines = strip_markup(self._get_current_text()).strip().count("\n") + 1
            new_box = snap_to_lettering(gray, old_box, num_lines)
            if new_box is None:
                problem = "Snap could not make out the lettering in the box."
            elif new_box != old_box:
                self._on_box_changed(pane, new_box)
                self._load_canvas_content(pane)
        self._panel.show_error(problem)

    def _undo_box(self) -> None:
        """Put back the current group's box as it was before the last change to it."""
        json_group = self._pane.json_group()
        for i in reversed(range(len(self._old_boxes))):
            group, old_box = self._old_boxes[i]
            if group is json_group:
                del self._old_boxes[i]
                group["text_box"] = old_box
                self._has_changes = True
                self._load_canvas_content(self._pane)
                return

    def _on_panel_num_confirmed(self, pane: EnginePane, instance: TextInput) -> None:
        """Validate and apply a panel_num TextInput value."""
        json_group = pane.json_group()
        current = json_group.get("panel_num", -1) if json_group else -1
        try:
            new_num = int(instance.text.strip())
        except ValueError:
            instance.text = str(current)
            return
        if new_num != current and json_group is not None:
            move_group_to_panel(json_group, new_num)
            self._load_canvas_content(pane)
            self._has_changes = True

    @staticmethod
    def _update_panel_num_input_color(instance: TextInput, value: str) -> None:
        """Color the panel_num TextInput background red when the value is -1."""
        try:
            is_unassigned = int(value.strip()) < 0
        except ValueError:
            is_unassigned = True
        instance.background_color = (1.0, 0.4, 0.4, 1) if is_unassigned else (1, 1, 1, 1)

    # ── group / panel helpers ─────────────────────────────────────────────────

    def _commit_panel_nums(self) -> None:
        """Flush any pending panel_num TextInput edits to the in-memory JSON.

        Must be called before any navigation or save that changes the current group_id,
        because the focus-loss callback is not guaranteed to fire before on_press.
        """
        pane = self._pane
        if pane.panel_num_input is not None:
            self._on_panel_num_confirmed(pane, pane.panel_num_input)

    def _set_group_id(self, pane: EnginePane, group_id: str) -> None:
        """Switch a pane to show a different group."""
        if group_id not in pane.speech_groups:
            msg = f"Unknown {pane.name} group id '{group_id}'."
            raise ValueError(msg)
        pane.group_id = group_id
        speech_group = pane.speech_groups[group_id]
        self.text_str = (
            show_codes(speech_group.raw_ai_text) if self._decode_on else speech_group.raw_ai_text
        )
        self._show_text_from_top(pane)
        # Read from live JSON, not SpeechText — the dataclass is never updated after load,
        # so returning to a previously-edited group would restore the stale original value.
        panel_num = (pane.json_group(group_id) or {}).get("panel_num", speech_group.panel_num)
        self._set_panel_num(pane, panel_num)
        self._load_review()

    @staticmethod
    def _show_text_from_top(pane: EnginePane) -> None:
        """Scroll the text to its first line.

        A TextInput scrolls to the end of any text it is given, by as much as its size
        at the time calls for, and does not scroll back when it is made bigger.
        """
        if pane.text_input is not None:
            pane.text_input.cursor = (0, 0)
            pane.text_input.scroll_y = 0

    def _set_panel_num(self, pane: EnginePane, panel_num: int) -> None:
        """Update panel_num in the JSON dict and the panel_num input widget."""
        json_group = pane.json_group()
        if json_group is not None:
            move_group_to_panel(json_group, panel_num)
        if pane.panel_num_input is not None:
            pane.panel_num_input.text = str(panel_num)

    def _get_group_label(self, pane: EnginePane) -> str:
        """Return the header: which group this is, of how many, and its speaker and type.

        The speaker and type are the ones the review panel shows, stored yet or not.
        """
        group_ids = list(pane.speech_groups)
        label = f"Group {pane.group_id}"
        if pane.group_id in group_ids:
            label += f"  ({group_ids.index(pane.group_id) + 1} of {len(group_ids)})"
        if self._panel is not None:
            choice = self._panel.choice
            label += f"  |  {choice.speaker.speaker or 'no speaker yet'}  |  {choice.type_name}"
        if self._get_pane_florence_ack(pane):
            label += "  [florence ack]"
        return label

    @staticmethod
    def _get_pane_florence_ack(pane: EnginePane) -> bool:
        group = pane.json_group()
        if group is None:
            return False
        return FLORENCE_CHECK_ISSUE_TYPE in (group.get("acknowledged_issues") or [])

    def _refresh_pane_labels(self) -> None:
        """Re-compute the pane's header label and push it to the label prop."""
        pane = self._pane
        pane.label = self._get_group_label(pane)
        self.edit_label = pane.label

    # ── info text ─────────────────────────────────────────────────────────────

    def _get_editor_info(self) -> str:
        info = (
            f'"{ENUM_TO_STR_TITLE[self._title]}"'
            f"  |  Volume {self._volume} |  Page {self._fanta_page}"
        )
        if self._queue:
            engine = self._queue[self._queue_index].engine
            issue_type = self._queue[self._queue_index].issue_type
            info += f"  |  {engine} - {issue_type}"
            if note := self._queue[self._queue_index].note:
                info += f"  |  {note}"
        return info

    # ── text display ──────────────────────────────────────────────────────────

    def _on_pane_text_set(self, pane: EnginePane) -> None:
        """Mirror a pane text change into the rendered Label, when it is showing."""
        if not self._decode_on:
            self._refresh_rendered_text(pane)

    def _refresh_rendered_text(self, pane: EnginePane) -> None:
        """Push the pane's current text into its rendered Label.

        The stored ``ai_text`` is *already* Kivy markup and is passed through
        untouched: emphasis is written as ``[b]``/``[i]``, and a literal bracket
        or ampersand in the lettering is already written ``&bl; &br; &amp;`` --
        which is why this must not escape anything itself. Escaping again would
        print a shop sign reading ``FEEDS &amp; SEEDS``. Verified over the whole
        prelim corpus (11,120 files): no bare ampersands, no brackets outside the
        four emphasis tags, no unbalanced tags.

        Half-finished markup can only come from an edit in progress, and Kivy
        treats what it cannot parse as ordinary text -- a stray ``[b`` renders as
        ``[b``. There is deliberately no pre-validation here: the render happens
        inside Kivy's draw cycle, so a guard at this point could not catch a
        failure there anyway, and one that looked like it could would be worse
        than none.

        Only called while the rendered view is the visible widget, so editing
        does not pay for markup parsing on every keystroke.
        """
        if pane.rendered_label is not None:
            pane.rendered_label.text = self.text_str

    def _sync_text_widgets(self) -> None:
        """Put the right widget in the pane's text slot for the current mode.

        Codes shown -> the editable ``TextInput``. Codes rendered -> the read-only
        markup ``Label``, because Kivy's ``TextInput`` has no markup support and
        so cannot show bold at all.

        The ``TextInput`` stays alive and bound to the pane's StringProperty while
        it is out of the tree, so an edit made before the switch is still there
        after it.
        """
        pane = self._pane
        slot, text_input, rendered_view = pane.text_slot, pane.text_input, pane.rendered_view
        if slot is None or text_input is None or rendered_view is None:
            return
        if not self._decode_on:
            self._refresh_rendered_text(pane)
        wanted = text_input if self._decode_on else rendered_view
        if slot.children and slot.children[0] is wanted:
            return
        slot.clear_widgets()
        slot.add_widget(wanted)

    @property
    def _decode_on(self) -> bool:
        """Whether the "Show Codes" checkbox is ticked.

        Ticked means unicode escapes and emphasis tags are shown as written and
        the text is editable; clear means both are rendered and it is not.

        The checkbox only exists once `_create_editor_widget()` has run, so read it
        through here rather than off the `CheckBox | None` attribute directly. An
        absent checkbox counts as not ticked, which is its initial state anyway.
        """
        return self._decode_checkbox is not None and self._decode_checkbox.active

    # ── widget construction ───────────────────────────────────────────────────

    def _create_editor_widget(self) -> BoxLayout:
        # Subtitle row — one line at the top of the window
        self._info_label = Label(
            text=self._get_editor_info(),
            size_hint_y=None,
            height=38,
            font_size="16sp",
            halign="center",
            valign="middle",
            color=(1, 1, 0, 1),
            # One row only: a long queue note is cut with an ellipsis, not wrapped
            # out of the 38px the row has.
            shorten=True,
            shorten_from="right",
        )
        self._info_label.bind(size=self._info_label.setter("text_size"))

        body = BoxLayout(spacing=10)
        body.add_widget(self._build_art_column(self._pane))
        body.add_widget(self._build_review_column(self._pane))

        content = BoxLayout(orientation="vertical", spacing=6, padding=10)
        content.add_widget(self._info_label)
        content.add_widget(body)
        return content

    def _build_art_column(self, pane: EnginePane) -> BoxLayout:
        """Build the left column: the group's buttons, the art, and the page's buttons."""
        group_row = BoxLayout(size_hint_y=None, height=36, spacing=6)
        for text, handler in (
            ("Prev (Alt+Left)", self._handle_prev),
            ("Next (Alt+Right)", self._handle_next),
            ("Select", self._show_speech_item_popup_for),
            ("New Group", self._handle_new_group),
            ("Mark OK", self._show_acknowledge_popup),
            ("Delete", self._handle_delete),
        ):
            group_row.add_widget(_make_button(text, partial(handler, pane)))
        group_row.add_widget(_make_button("Snap Box (Ctrl+L)", self._snap_box))
        group_row.add_widget(_make_button("Undo Box (Ctrl+Z)", self._undo_box))

        pane.canvas = BoundingBoxCanvas(
            on_box_changed=lambda tb, p=pane: self._on_box_changed(p, tb),
            on_group_clicked=lambda group_id, p=pane: self._select_group(p, group_id),
            size_hint_y=1,
        )

        column = BoxLayout(orientation="vertical", spacing=6)
        column.add_widget(group_row)
        column.add_widget(pane.canvas)
        column.add_widget(self._build_page_row())
        return column

    def _build_page_row(self) -> BoxLayout:
        """Build the row under the art: Save, and the ways to move on without a verdict."""
        row = BoxLayout(size_hint_y=None, height=44, spacing=10)
        save = partial(self._handle_save, renumber=True)
        row.add_widget(_make_button("Save (Ctrl+S)", save, width=150))
        row.add_widget(Widget())  # spacer
        if self._queue:
            back = _make_button("Back (Alt+Up)", self._handle_back, width=150)
            back.disabled = self.is_first_in_queue
            self.bind(is_first_in_queue=back.setter("disabled"))
            row.add_widget(back)
            row.add_widget(_make_button("Skip (Alt+Down)", self._handle_skip, width=150))
            progress = Label(
                text=self.queue_progress_text,
                size_hint_x=None,
                width=100,
                font_size="15sp",
                bold=True,
            )
            self.bind(queue_progress_text=progress.setter("text"))
            row.add_widget(progress)
        return row

    def _build_review_column(self, pane: EnginePane) -> BoxLayout:
        """Build the right column: everything there is to decide about the group."""
        # First, so that self._decode_checkbox is set before the text slot reads it.
        code_row = BoxLayout(size_hint_y=None, height=32, spacing=6)
        checkbox_layout, self._decode_checkbox = self._add_decode_checkbox()
        code_row.add_widget(checkbox_layout)
        code_row.add_widget(
            Label(text="Ctrl+B: bold the word or selection", font_size="13sp", halign="right")
        )

        self._panel = ReviewPanel(
            on_change=self._on_review_changed,
            on_confirm_type=self._confirm_type,
            on_confirm_speaker=self._confirm_speaker,
        )
        self._main_button = _make_button("", self._handle_main, height=56)
        self._main_button.bold = True
        self._main_button.background_color = (0.3, 0.9, 0.4, 1)

        column = BoxLayout(
            orientation="vertical", spacing=6, size_hint_x=None, width=REVIEW_PANEL_WIDTH
        )
        column.add_widget(self._build_header_row(pane))
        column.add_widget(self._build_text_slot(pane))
        column.add_widget(code_row)
        column.add_widget(self._build_correction_box())
        column.add_widget(self._panel)
        column.add_widget(self._main_button)
        # Fill the pane's text slot for the checkbox's initial state.
        self._sync_text_widgets()
        self._load_review()
        return column

    def _build_correction_box(self) -> BoxLayout:
        """Build the box for a proposed text correction, and the slot it is put in.

        The slot is returned empty: `_refresh_correction()` fills it while there is one.
        """
        self._correction_label = Label(
            markup=True,
            font_name=SPEECH_FONT,
            font_size="18sp",
            halign="left",
            valign="top",
            size_hint_y=None,
        )
        self._correction_label.bind(
            width=lambda label, width: setattr(label, "text_size", (width, None)),
            texture_size=lambda label, size: setattr(label, "height", size[1]),
        )
        text_view = ScrollView(do_scroll_x=False)
        text_view.add_widget(self._correction_label)
        buttons = BoxLayout(size_hint_y=None, height=34, spacing=6)
        # Turning one down changes nothing on the group, so without a button for it
        # the correction would be offered again on every run forever.
        buttons.add_widget(_make_button("Accept", self._accept_correction))
        buttons.add_widget(_make_button("Keep Text", self._keep_text_as_is))

        box = BoxLayout(orientation="vertical", spacing=4)
        box.add_widget(
            Label(
                text="The vision pass read this, with what is new in yellow:",
                font_size="13sp",
                size_hint_y=None,
                height=22,
            )
        )
        box.add_widget(text_view)
        box.add_widget(buttons)
        self._correction_box = box
        self._correction_slot = BoxLayout(size_hint_y=None, height=0)
        return self._correction_slot

    def _build_header_row(self, pane: EnginePane) -> BoxLayout:
        """Build the row that says which group this is, and which panel it is in."""
        header_row = BoxLayout(orientation="horizontal", size_hint_y=None, height=28, spacing=6)
        label_widget = Label(
            text=self.edit_label,
            bold=True,
            font_size="14sp",
            size_hint_x=1,
            halign="left",
            valign="middle",
            # A long speaker is cut in the middle, which keeps the group and the type.
            shorten=True,
            shorten_from="center",
        )
        label_widget.bind(size=label_widget.setter("text_size"))
        self.bind(edit_label=label_widget.setter("text"))
        label_widget.bind(text=self.setter("edit_label"))
        header_row.add_widget(label_widget)
        header_row.add_widget(Label(text="panel:", size_hint_x=None, width=50, font_size="13sp"))
        initial_panel_num = (pane.json_group() or {}).get("panel_num", -1)
        pane.panel_num_input = TextInput(
            text=str(initial_panel_num),
            multiline=False,
            font_size="14sp",
            size_hint_x=None,
            width=55,
            size_hint_y=None,
            height=28,
        )
        pane.panel_num_input.bind(
            on_text_validate=lambda inst, p=pane: self._on_panel_num_confirmed(p, inst)
        )
        pane.panel_num_input.bind(
            focus=lambda inst, focused, p=pane: (
                self._on_panel_num_confirmed(p, inst) if not focused else None
            )
        )
        pane.panel_num_input.bind(text=self._update_panel_num_input_color)
        self._update_panel_num_input_color(pane.panel_num_input, str(initial_panel_num))
        header_row.add_widget(pane.panel_num_input)
        return header_row

    def _build_text_slot(self, pane: EnginePane) -> BoxLayout:
        """Build the space that the editable text and its rendered twin share.

        `_sync_text_widgets()` swaps which of the two is in it.
        """
        text_slot = BoxLayout(orientation="vertical", size_hint_y=None, height=TEXT_SLOT_HEIGHT)

        text_input = TextInput(
            text=self.text_str,
            font_name=SPEECH_FONT,
            font_size="20sp",
            multiline=True,
            padding=10,
            hint_text=f"Edit {pane.name} text here...",
        )
        self.bind(text_str=text_input.setter("text"))
        text_input.bind(text=self.setter("text_str"))
        text_input.bind(text=lambda inst, val, p=pane: self._on_text_changed(p, inst, val))

        text_input.bind(size=lambda _inst, _size, p=pane: self._show_text_from_top(p))

        # Read-only rendered twin. Kivy's TextInput cannot render markup -- only
        # Label can -- so showing real bold means showing a different widget.
        # Scrolled, because a long caption box overflows the slot and a Label,
        # unlike a TextInput, would silently clip it.
        rendered_label = Label(
            text="",
            markup=True,
            font_name=SPEECH_FONT,
            font_size="20sp",
            halign="left",
            valign="top",
            size_hint_y=None,
            padding=(10, 10),
            color=TEXT_INPUT_FG,
        )
        rendered_label.bind(
            width=lambda inst, w: setattr(inst, "text_size", (w - 20, None)),
            texture_size=lambda inst, ts: setattr(inst, "height", ts[1]),
        )
        rendered_view = ScrollView(do_scroll_x=False, do_scroll_y=True)
        rendered_view.add_widget(rendered_label)
        # Paint the same background the TextInput has, so swapping the two does not
        # flip the pane between dark and light. A Label draws no background of its
        # own, so without this the rendered view shows the window behind it.
        # Widget.canvas comes from Kivy's compiled base class, which ships no stubs;
        # both checkers read it as possibly-None. It is always set on a live widget.
        # pyrefly: ignore[missing-attribute]
        with rendered_view.canvas.before:  # ty: ignore[missing-union-attribute]
            Color(*TEXT_INPUT_BG)
            backdrop = Rectangle(pos=rendered_view.pos, size=rendered_view.size)
        rendered_view.bind(
            pos=lambda _inst, val: setattr(backdrop, "pos", val),
            size=lambda _inst, val: setattr(backdrop, "size", val),
        )

        pane.text_slot = text_slot
        pane.text_input = text_input
        pane.rendered_view = rendered_view
        pane.rendered_label = rendered_label

        # Keep the rendered twin current when the text changes underneath it --
        # stepping to another group while codes are rendered goes through the
        # StringProperty, not through the TextInput.
        self.bind(text_str=lambda _inst, _val, p=pane: self._on_pane_text_set(p))

        self.text_str = show_codes(self.text_str)
        return text_slot

    def _add_decode_checkbox(self) -> tuple[BoxLayout, CheckBox]:
        checkbox_layout = BoxLayout(orientation="horizontal", size_hint_y=None, height=30)
        decode_checkbox = CheckBox(active=True, size_hint_x=None, width=30)
        decode_label = Label(text="Show Codes", halign="left", valign="middle")
        decode_label.bind(size=decode_label.setter("text_size"))

        def on_checkbox_active(_instance: CheckBox, value: bool) -> None:
            self.text_str = show_codes(self.text_str) if value else read_codes(self.text_str)
            # After the conversion, not before: the rendered Label is filled from
            # the converted property value.
            self._sync_text_widgets()

        decode_checkbox.bind(active=on_checkbox_active)
        checkbox_layout.add_widget(decode_checkbox)
        checkbox_layout.add_widget(decode_label)
        return checkbox_layout, decode_checkbox

    # ── type popup ────────────────────────────────────────────────────────────

    def _keep_text_as_is(self) -> None:
        """Record that a proposed text correction was read and turned down.

        The asymmetry with the speaker and type reviews is deliberate. Accepting
        a text correction writes itself: the reviewer edits ``ai_text``, and the
        queue closes the item by finding that the stored text now says what the
        proposal says. Rejecting one writes *nothing* -- the whole point is that
        the text does not change -- so it needs somewhere to leave a mark, or the
        correction comes back on every run. Vol. 1 130 g6 is the case that found
        this: a sound effect whose stored spelling the reviewer kept.

        Only a group with a proposal still open is stamped, as the button is not there
        on any other.
        """
        pane = self._pane
        json_group = pane.json_group()
        if json_group is None or self._get_correction() is None:
            return
        json_group[VISION_TEXT_REVIEWED_KEY] = True
        json_group[VISION_TEXT_REVIEWED_DATE_KEY] = _today()
        self._has_changes = True
        self._refresh_pane_labels()
        self._refresh_correction()
        logger.info(f"Text correction turned down on group {pane.group_id}.")

    def _get_correction(self) -> tuple[str, str] | None:
        """Return the current group's text and the correction proposed for it, if one is open."""
        pane = self._pane
        json_group = pane.json_group()
        speech_group = pane.speech_groups.get(pane.group_id)
        if json_group is None or speech_group is None:
            return None
        # The text on the screen, which reaches the JSON only when it is saved.
        return get_text_correction({**json_group, "ai_text": speech_group.raw_ai_text})

    def _refresh_correction(self) -> None:
        """Show the proposed correction while there is one to decide on, and hide it after."""
        slot, box, label = self._correction_slot, self._correction_box, self._correction_label
        if slot is not None and box is not None and label is not None:
            correction = self._get_correction()
            # Taken out, not only hidden: without height its buttons still lie over the
            # "Show Codes" tick box, and even a disabled button swallows a click.
            slot.clear_widgets()
            if correction is not None:
                slot.add_widget(box)
            label.text = "" if correction is None else mark_changed_words(*correction, *_NEW_WORD)
            lines = min(label.text.count("\n") + 1, MAX_CORRECTION_LINES)
            slot.height = (
                0
                if correction is None
                else CORRECTION_FRAME_HEIGHT + lines * CORRECTION_LINE_HEIGHT
            )
        self._refresh_main_button()

    def _accept_correction(self) -> None:
        """Take the proposed text, keeping the emphasis of the words it does not change."""
        pane = self._pane
        correction = self._get_correction()
        if correction is None:
            return
        text = carry_emphasis(*correction)
        pane.speech_groups[pane.group_id] = pane.speech_groups[pane.group_id].with_stored_text(text)
        self.text_str = show_codes(text) if self._decode_on else text
        self._show_text_from_top(pane)
        self._has_changes = True
        self._refresh_correction()
        logger.info(f"Text correction accepted on group {pane.group_id}.")

    def _toggle_bold(self) -> None:
        """Make the word at the cursor, or the selection, bold; or stop it being bold."""
        text_input = self._pane.text_input
        if text_input is None or not text_input.focus:
            return
        start = end = text_input.cursor_index()
        if text_input.selection_text:
            start, end = text_input.selection_from, text_input.selection_to
        text, start, end = toggle_bold(text_input.text, start, end)
        text_input.text = text
        text_input.cursor = text_input.get_cursor_from_index(end)
        text_input.select_text(start, end)

    def _apply_type_to_current_group(self, type_name: str) -> None:
        """Write *type_name*, and stamp the review, on the current group.

        Choosing a type in the popup *is* the review, so the group is stamped
        whether or not the value moved -- a reviewer who opens the popup, sees
        ``sound_effect`` and presses Save has confirmed it just as deliberately
        as one who changes it. Without that, confirmations write nothing and the
        ``vision-type`` queue re-offers them forever, which is the exact failure
        ``type_reviewed`` exists to prevent.

        ``type_was`` is recorded when a human moves a type the vision pass never
        disputed, so a human correction stays as measurable as a pass one.
        """
        json_group = self._pane.json_group()
        if json_group is None:
            return
        previous = json_group.get(TYPE_KEY)
        if previous != type_name:
            if previous is not None and not json_group.get(VISION_ADDED_KEY):
                # Only on the first change: a second edit must not overwrite the
                # original value with the intermediate one. And only when there
                # was a value -- a `type_was` of None would claim a correction
                # that never happened.
                #
                # A hand-made group is excluded for the first of those reasons.
                # Its starting type came from whatever group seeded New Group,
                # not from a grouper looking at this lettering, so there is no
                # considered label for anything to have overruled -- and the
                # editor would render the result as "vision pass overruled:
                # X -> Y" on a group the pass never saw. Measured on volume 8:
                # the group added to 044 as g15 was seeded from a `dialogue`
                # group, set to `background`, and claimed an overrule that never
                # happened.
                json_group.setdefault(TYPE_WAS_KEY, previous)
            json_group[TYPE_KEY] = type_name
        json_group[TYPE_REVIEWED_KEY] = True
        json_group[TYPE_REVIEWED_DATE_KEY] = _today()
        self._has_changes = True
        self._refresh_pane_labels()
        logger.debug(f'Type set to "{type_name}" and stamped reviewed.')

    def _apply_florence_ack_to_current_group(self) -> None:
        """Add ``florence-check`` to acknowledged_issues on the current group."""
        json_group = self._pane.json_group()
        if json_group is None:
            return
        acked = list(json_group.get("acknowledged_issues") or [])
        if FLORENCE_CHECK_ISSUE_TYPE in acked:
            return
        acked.append(FLORENCE_CHECK_ISSUE_TYPE)
        json_group["acknowledged_issues"] = acked
        self._has_changes = True
        self._refresh_pane_labels()
        logger.debug(f"florence-check acknowledged on group {self._pane.group_id}.")

    # ── the review panel ──────────────────────────────────────────────────────

    def _load_review(self) -> None:
        """Show the current group in the review panel, dropping any picks made there."""
        if self._panel is not None:
            self._panel.load(self._pane.json_group() or {}, self._story_cast())
            self._refresh_correction()
        # After the panel is loaded, as the header says what the panel shows.
        self._refresh_pane_labels()

    def _on_review_changed(self) -> None:
        """Bring what depends on the panel's picks into step with a new one."""
        self._refresh_pane_labels()
        self._refresh_main_button()

    def _commit_review(self) -> bool:
        """Store the panel's picks on the current group, if there are any.

        Called on the way out of a group, by a save or by going to another. Only what
        was changed is stored, as storing a type or a speaker stamps it reviewed: a
        group that was only looked at stays in the review queues.

        Returns:
            Whether the group can be left. If not, the panel says what is missing.

        """
        if self._panel is None or not self._panel.is_changed:
            return True
        choice = self._panel.choice
        has_new_speaker = self._panel.is_speaker_changed
        if has_new_speaker and (problem := choice.speaker.get_problem()):
            self._panel.show_error(problem)
            return False
        if self._panel.is_type_changed:
            self._apply_type_to_current_group(choice.type_name)
        if has_new_speaker:
            self._apply_speaker(self._pane, choice.speaker)
        self._load_review()
        return True

    def _confirm_type(self) -> None:
        """Record the type shown as reviewed, whether or not it was changed first."""
        if self._panel is not None:
            type_name = self._panel.choice.type_name
            if self._commit_review():
                self._apply_type_to_current_group(type_name)
                self._load_review()

    def _confirm_speaker(self) -> bool:
        """Record the speaker shown as reviewed; False, saying why, if it cannot be."""
        if self._panel is None:
            return False
        if self._panel.is_speaker_changed:
            return self._commit_review()
        problem = self._confirm_speaker_as_is(self._pane)
        if problem:
            self._panel.show_error(problem)
            return False
        # Only the speaker's part is as stored. A type picked and not yet stored has to
        # go on before the panel is loaded again.
        if not self._commit_review():
            return False
        self._load_review()
        return True

    def _get_verdict(self) -> tuple[str, Callable[[], object]] | None:
        """Return the answer the queue entry is waiting for, as a label and what gives it.

        None if the entry wants no more than looking at and saving: the current group is
        not the one it named, or a pick already made in the panel is the answer.
        """
        pane, panel = self._pane, self._panel
        group = pane.json_group()
        if not self._queue or panel is None or group is None:
            return None
        entry = self._queue[self._queue_index]
        if str(entry.group_id) != pane.group_id:
            return None
        verdicts: dict[str, tuple[bool, str, Callable[[], object]]] = {
            VISION_SPEAKER_ISSUE: (
                bool(group.get(SPEAKER_KEY)) and not panel.is_speaker_changed,
                "Confirm Speaker",
                self._confirm_speaker,
            ),
            VISION_TEXT_ISSUE: (
                self._get_correction() is not None and id(group) not in self._edited_texts,
                "Accept Correction",
                self._accept_correction,
            ),
            VISION_TYPE_ISSUE: (
                bool(group.get(TYPE_WAS_KEY)) and not panel.is_type_changed,
                "Confirm Type",
                self._confirm_type,
            ),
            TITLE_PAGE_ISSUE_TYPE: (
                group.get(TYPE_KEY) != TITLE_PAGE_DEFAULT_TYPE and not panel.is_type_changed,
                f'Set Type to "{TITLE_PAGE_DEFAULT_TYPE}"',
                partial(self._apply_type_to_current_group, TITLE_PAGE_DEFAULT_TYPE),
            ),
            FLORENCE_CHECK_ISSUE_TYPE: (
                not self._get_pane_florence_ack(pane),
                "Mark Florence OK",
                self._apply_florence_ack_to_current_group,
            ),
        }
        is_wanted, label, give = verdicts.get(entry.issue_type, (False, "", bool))
        return (label, give) if is_wanted else None

    def _refresh_main_button(self) -> None:
        """Say on the main button what pressing it would do now."""
        if self._main_button is None:
            return
        if not self._queue:
            self._main_button.text = "Save & Exit"
            return
        verdict = self._get_verdict()
        self._main_button.text = f"{verdict[0] if verdict else 'Save'} & Next  (Ctrl+Enter)"

    def _handle_main(self) -> None:
        """Give the queue entry its answer, save, and go on; or, with no queue, save and exit."""
        if not self._queue:
            if self._handle_save(renumber=True):
                self.stop()
            return
        self._commit_panel_nums()
        # Agreeing with a call changes nothing but its review stamp, and renumbering
        # rewrites ids across the page: too large a side effect for "this one is fine".
        renumber = self._has_unsaved_changes
        verdict = self._get_verdict()
        if verdict is None:
            renumber = True
        elif verdict[1]() is False:
            return
        if self._handle_save(renumber=renumber):
            self._advance_queue()

    def _handle_confirm_speaker(self) -> None:
        """Agree with the speaker shown and, in a queue, save and go on.

        One key for the whole verdict, in any queue. At more than one action to say
        "yes" the cheaper move is to skip, and a skip writes nothing: on disk it is
        the same as a group nobody opened.
        """
        if self._confirm_speaker() and self._queue and self._handle_save():
            self._advance_queue()

    # ── speech item popups ────────────────────────────────────────────────────

    def _show_speech_item_popup_for(self, pane: EnginePane) -> None:
        """Show the group selection popup for a pane."""
        items = [
            SpeechItem(panel_num=data.panel_num, group_id=gid, text=data.raw_ai_text or "")
            for gid, data in pane.speech_groups.items()
        ]
        self._show_speech_item_popup(
            f"Select {pane.name} Speech Item",
            items,
            lambda item, p=pane: self._select_group(p, item.group_id),
        )

    def _select_group(self, pane: EnginePane, group_id: str) -> None:
        """Go to a group on the page, keeping any edits made to the one being left."""
        self._commit_panel_nums()
        if not self._commit_review():
            return
        self._set_group_id(pane, group_id)
        self._load_canvas_content(pane)

    @staticmethod
    def _show_speech_item_popup(
        popup_title: str,
        items: list[SpeechItem],
        on_speech_item_selected: Callable[[SpeechItem], None],
    ) -> None:
        content = BoxLayout(orientation="vertical", spacing=10, padding=10)
        scroll = ScrollView()
        list_layout = BoxLayout(orientation="vertical", size_hint_y=None, spacing=5)
        list_layout.bind(minimum_height=list_layout.setter("height"))
        popup = EditorPopup(title=popup_title, content=content, size_hint=(0.9, 0.8))

        def select_item(selected_item: SpeechItem) -> None:
            popup.dismiss()
            on_speech_item_selected(selected_item)

        for item in items:
            btn_text = f"{item.panel_num}({item.group_id}): {item.text.replace(chr(10), ' ')}"
            btn = Button(text=btn_text, font_name=SPEECH_FONT, size_hint_y=None, height=40)
            btn.bind(on_release=lambda _inst, i=item: select_item(i))
            list_layout.add_widget(btn)

        scroll.add_widget(list_layout)
        content.add_widget(scroll)
        close_btn = Button(text="Close", size_hint_y=None, height=40)
        close_btn.bind(on_press=popup.dismiss)
        content.add_widget(close_btn)
        popup.open()

    # ── save / delete / navigation ────────────────────────────────────────────

    def _get_current_text(self) -> str:
        """Return the pane's current text, decoded."""
        text = self.text_str
        return read_codes(text) if self._decode_on else text

    def _handle_save(self, *, renumber: bool = False) -> bool:
        """Save every change to the page to its prelim JSON file.

        Returns:
            Whether it was saved. It is not if the panel holds a speaker that cannot be
            stored yet, and the panel then says why.

        """
        self._commit_panel_nums()
        if not self._commit_review():
            return False
        self._save_pane(self._pane, renumber=renumber)
        self._has_changes = False
        return True

    def _save_pane(self, pane: EnginePane, *, renumber: bool = False) -> None:
        """Sync in-memory edits to speech_page_json and write to disk.

        panel_num is already synced to speech_page_json via _set_panel_num /
        _on_panel_num_confirmed, so only text and text_box need updating here.
        """
        ocr_file = pane.page_group.ocr_prelim_groups_json_file
        backup_file = self._get_prelim_ocr_backup_file(ocr_file)

        # Sync text for all groups whose raw_ai_text has changed
        changed = False
        for gid, speech_text in pane.speech_groups.items():
            json_group = pane.json_group(gid)
            if json_group is None:
                continue
            if speech_text.raw_ai_text != json_group.get("ai_text"):
                json_group["ai_text"] = speech_text.raw_ai_text
                changed = True

        # Sync text_box from canvas (panel_num already updated in json_group)
        json_group = pane.json_group()
        if json_group is not None and pane.canvas is not None:
            new_text_box = pane.canvas.get_text_box_full_page()
            if new_text_box and new_text_box != json_group.get("text_box"):
                json_group["text_box"] = new_text_box
                changed = True

        if renumber and pane.page_group.renumber_groups():
            changed = True
            self._follow_current_group(pane, json_group)

        # panel_num changes are tracked via _has_changes but already in json_group;
        # save if anything changed or if we have pending panel_num edits.
        if changed or self._has_changes:
            pane.page_group.save_json(backup_file=backup_file)
            logger.info(f'Saved changes to "{ocr_file}". Backup at "{backup_file}".')
            self._follow_queued_groups(pane)
        else:
            logger.debug(f'No changes in "{ocr_file}".')

    def _follow_current_group(self, pane: EnginePane, json_group: dict | None) -> None:
        """Keep the pane on *json_group* under the id a renumber has given it.

        Left on the old id, the pane goes on showing this group while the next edit
        or save writes to whichever group has that id now. The canvas has the other
        groups' ids, for a click on one, so it is loaded again too.
        """
        for group_id, group in pane.json_groups().items():
            if group is json_group:
                pane.group_id = group_id
                self._refresh_pane_labels()
                self._load_canvas_content(pane)
                return

    def _follow_queued_groups(self, pane: EnginePane) -> None:
        """Point the queue's other entries for this page at the ids just saved.

        An entry whose group was deleted goes to the one beside it, and says so: the
        entry may be about lettering that was only parked on that group, so it is
        not dropped.
        """
        moved_groups = self._ids_on_disk.get_moved(pane.json_groups())
        self._ids_on_disk = PageGroupIds(pane.json_groups())
        for entry in self._queue or ():
            if (entry.volume, get_page_str(entry.fanta_page)) != (self._volume, self._fanta_page):
                continue
            moved = moved_groups.get(str(entry.group_id))
            if moved is None:
                continue
            entry.group_id = int(moved.group_id)
            if moved.is_stand_in and not entry.note.startswith(STAND_IN_NOTE):
                entry.note = f"{STAND_IN_NOTE}  {entry.note}".rstrip()

    def _handle_skip(self) -> None:
        self._discard_changes_then("Skip and discard them?", self._advance_queue)

    def _handle_back(self) -> None:
        """Go back to the queue entry before this one, to look again or to put it right."""
        if self._queue and self._queue_index > 0:
            self._discard_changes_then("Go back and discard them?", self._retreat_queue)

    def _discard_changes_then(self, question: str, move: Callable[[], None]) -> None:
        """Make *move*, asking *question* first if there are unsaved changes to lose."""
        if self._has_unsaved_changes:
            self._show_confirm_popup(
                title="Unsaved Changes",
                message=f"You have unsaved changes.\n{question}",
                on_confirm=move,
            )
        else:
            move()

    def _handle_step(self, pane: EnginePane, direction: int) -> None:
        """Step to the previous (direction=-1) or next (direction=+1) group.

        If the current group_id isn't in the list, the step lands on the "edge"
        appropriate for the direction (prev → last group, next → first group).
        """
        group_ids = list(pane.speech_groups.keys())
        if not group_ids:
            return
        try:
            idx = group_ids.index(pane.group_id)
        except ValueError:
            idx = 0 if direction < 0 else -1
        self._select_group(pane, group_ids[(idx + direction) % len(group_ids)])

    def _handle_prev(self, pane: EnginePane) -> None:
        self._handle_step(pane, -1)

    def _handle_next(self, pane: EnginePane) -> None:
        self._handle_step(pane, 1)

    # ── new group ─────────────────────────────────────────────────────────────

    def _handle_new_group(self, target: EnginePane) -> None:
        """Make a new group after the current one, seeded from the current one.

        The only way to add a group by hand. The new group starts with the
        current group's text, box and panel -- see ``_seed_group_from`` for
        exactly what it may inherit -- and the reviewer then retypes the text and
        drags the box onto the lettering nobody grouped.

        It is inserted immediately after the current group_id in both the JSON
        groups dict and the in-memory speech_groups dict so that positional
        ordering is preserved.
        """
        if not self._commit_review():
            return
        seed_id = target.group_id
        source_group = target.json_group()
        if source_group is None:
            logger.warning(f"Seed group {seed_id} not found.")
            return

        target_json_groups = target.json_groups()
        new_id = str(max((int(k) for k in target_json_groups), default=-1) + 1)

        new_group = self._seed_group_from(source_group)

        new_speech_text = SpeechText.from_stored(
            group_id=new_id,
            panel_num=new_group.get("panel_num", -1),
            stored_text=new_group.get("ai_text", ""),
            type_=new_group.get("type", "dialogue"),
            text_box=new_group.get("text_box", []),
            # The seed set `unknown`/`low` on the JSON; the dataclass must agree.
            speaker=speaker_call_from_group(new_group),
        )

        # Rebuild both dicts with the new entry inserted after the target's current group.
        target.page_group.speech_page_json["groups"] = self._insert_after(
            target_json_groups, target.group_id, new_id, new_group
        )
        rebuilt = self._insert_after(target.speech_groups, target.group_id, new_id, new_speech_text)
        target.speech_groups.clear()
        target.speech_groups.update(rebuilt)

        self._commit_panel_nums()
        self._set_group_id(target, new_id)
        self._load_canvas_content(target)
        self._has_changes = True
        logger.info(f"Seeded new group {new_id} from group {seed_id}.")

    @staticmethod
    def _seed_group_from(source_group: dict) -> dict:
        """Build a new group from *source_group*, carrying only what a new group may own.

        A WHITELIST, not a list of things to strip. New Group is the only way to
        make a group by hand, and the seed is an arbitrary group used as a
        template: every judgement on it is about different lettering, and a wrong
        judgement that is *asserted* does far more damage than an empty field the
        reviewer has to fill. (The button was Copy In while there were two engine
        panes, and seeded from the other pane's group.)

        The cost of getting this wrong was measured on Vol. 8 (2026-08-28): eight
        added groups arrived wearing the seed's ``vision_note``, a ``type_was``
        recording an overrule that never happened, and an ``identified_by`` on a
        speaker of ``none``. Earlier rounds saw worse -- ``speaker_reviewed`` came
        across too, so a group nobody had looked at was born signed off and reached
        no review queue at all.

        ``notes`` and ``style`` are reset rather than inherited because the editor
        exposes no control for either, so a wrong value copied in cannot be put
        right from the UI.

        The speaker is set to ``unknown`` rather than left off. ``speaker_queue``
        skips any group with no speaker at all (``if not speaker: continue``), so
        clearing the key outright would keep the new group out of the review queue
        just as effectively as the inherited ``speaker_reviewed`` used to -- the
        same failure wearing the opposite disguise. ``unknown`` is the roster's own
        value for "could not be placed", it is what the group honestly is until
        somebody looks, and at ``low`` it is picked up by both a plain
        ``--unreviewed`` sweep and a ``--confidence low,medium`` one.
        """
        new_group = {
            key: copy.deepcopy(source_group[key]) for key in SEEDED_KEYS if key in source_group
        }
        new_group["ocr_text"] = ""
        new_group["cleaned_box_texts"] = {}
        new_group["notes"] = ""
        new_group["style"] = DEFAULT_GROUP_STYLE
        # Unanswered, and visibly so, rather than absent -- see the docstring.
        new_group[SPEAKER_KEY] = UNPLACED_SPEAKER
        new_group[SPEAKER_CONFIDENCE_KEY] = UNPLACED_CONFIDENCE
        # This group did not come from OCR, whatever it was seeded from.
        new_group[VISION_ADDED_KEY] = True

        dropped = sorted(set(source_group) - set(new_group))
        if dropped:
            logger.info(
                f"New Group: cleared {len(dropped)} field(s) from the seed: {', '.join(dropped)}."
            )
        return new_group

    @staticmethod
    def _insert_after(d: dict, after_key: str, new_key: str, new_value: object) -> dict:
        """Return a new dict with *new_key* inserted right after *after_key*."""
        result: dict = {}
        inserted = False
        for k, v in d.items():
            result[k] = v
            if k == after_key:
                result[new_key] = new_value
                inserted = True
        if not inserted:
            result[new_key] = new_value
        return result

    # ── delete / acknowledge ──────────────────────────────────────────────────

    def _handle_delete(self, pane: EnginePane) -> None:
        """Delete the current group and navigate to the neighbor."""
        # Find the best neighbor (previous, or next if first) before removing.
        group_ids = list(pane.speech_groups.keys())
        try:
            idx = group_ids.index(pane.group_id)
        except ValueError:
            idx = -1
        if idx > 0:
            neighbor_id = group_ids[idx - 1]
        elif idx == 0 and len(group_ids) > 1:
            neighbor_id = group_ids[1]
        else:
            neighbor_id = None

        json_groups = pane.json_groups()
        if pane.group_id in json_groups:
            neighbor = None if neighbor_id is None else json_groups.get(neighbor_id)
            self._ids_on_disk.delete(json_groups[pane.group_id], neighbor)
            del json_groups[pane.group_id]
        pane.speech_groups.pop(pane.group_id, None)
        logger.info(f"Deleted group {pane.group_id} from in-memory data (not yet saved).")

        self._has_changes = True

        if neighbor_id is not None:
            self._set_group_id(pane, neighbor_id)
            self._load_canvas_content(pane)
        else:
            self._show_confirm_popup(
                title="No Groups Remaining",
                message=f"All {pane.name} groups have been deleted.\nClose the editor?",
                on_confirm=self.stop,
            )

    def _show_acknowledge_popup(self, pane: EnginePane) -> None:
        """Toggle which dismissable ocr_check issues are acknowledged on this group.

        Acknowledged types are skipped on future ocr_check runs. The popup
        shows whether each type is currently firing on the live group, but
        does not gate the checkbox — the user may pre-acknowledge or clear a
        stale entry.
        """
        group = pane.json_group()
        if group is None:
            logger.warning(f"Group {pane.group_id} not found for acknowledge popup.")
            return

        current = set(group.get("acknowledged_issues") or [])
        checkboxes: dict[str, CheckBox] = {}

        # In queue mode the popup was opened to deal with one known issue, so
        # pre-tick exactly that one. Only that one: pre-ticking every firing
        # issue is the bug this replaced — a reflexive Save acknowledged all
        # of them.
        #
        # This matches by name, so a `text_does_not_fit` or `too_many_lines`
        # entry does NOT pre-tick `text-will-never-fit`, deliberately: most of
        # both is a fixable box or a stray line break, and that acknowledgement
        # gives up on the group's layout for good. Tick it by hand once the box
        # has been looked at. Likewise a `box_too_big` entry does not pre-tick
        # `lettering-is-large` or `box-is-deliberately-wide`: most of both bands
        # is a box to redraw, and the entry does not say which reading fired.
        queue_issue = ""
        if self._queue:
            entry = self._queue[self._queue_index]
            if str(entry.group_id) == pane.group_id:
                queue_issue = entry.issue_type

        content = BoxLayout(orientation="vertical", padding=10, spacing=8)
        content.add_widget(
            Label(
                text=f"Mark OK — {pane.name} group {pane.group_id}",
                size_hint_y=None,
                height=28,
                bold=True,
            )
        )

        for issue_type in DISMISSABLE_ISSUE_TYPES:
            row = BoxLayout(orientation="horizontal", size_hint_y=None, height=34, spacing=8)
            firing = DISMISSABLE_PREDICATES[issue_type](group)
            cb = CheckBox(
                active=issue_type in current or issue_type == queue_issue,
                size_hint_x=None,
                width=30,
            )
            checkboxes[issue_type] = cb
            status = "firing" if firing else "not firing"
            lbl = Label(text=f"{issue_type}  ({status})", halign="left", valign="middle")
            lbl.bind(size=lbl.setter("text_size"))
            row.add_widget(cb)
            row.add_widget(lbl)
            content.add_widget(row)

        button_layout = BoxLayout(spacing=10, size_hint_y=None, height=44)
        # Size to the content: header + rows + buttons + padding/spacing, plus
        # the popup's own title bar. The old fixed 380 clipped the rows once
        # the registry grew past what it was written for.
        n_rows = len(DISMISSABLE_ISSUE_TYPES)
        content_height = 28 + n_rows * 34 + 44 + 2 * 10 + 8 * (n_rows + 1)
        popup = EditorPopup(
            title="Acknowledge issues",
            content=content,
            size_hint=(None, None),
            size=(480, content_height + 60),
            auto_dismiss=False,
        )

        def on_save(_inst: Button) -> None:
            # Entries outside the registry are legacy names ("dash_wrong_space")
            # that is_acknowledged still honours via its aliases — keep them,
            # or one Save here would silently revive the issues they dismiss.
            legacy = [
                t
                for t in (group.get("acknowledged_issues") or [])
                if t not in DISMISSABLE_ISSUE_TYPES
            ]
            new_list = [t for t in DISMISSABLE_ISSUE_TYPES if checkboxes[t].active] + legacy
            if new_list:
                group["acknowledged_issues"] = new_list
            elif "acknowledged_issues" in group:
                del group["acknowledged_issues"]
            self._has_changes = True
            self._refresh_pane_labels()
            popup.dismiss()

        save_btn = Button(text="Save")
        save_btn.bind(on_press=on_save)
        cancel_btn = Button(text="Cancel")
        cancel_btn.bind(on_press=lambda _: popup.dismiss())
        button_layout.add_widget(save_btn)
        button_layout.add_widget(cancel_btn)
        content.add_widget(button_layout)
        popup.open()

    # ── speaker ───────────────────────────────────────────────────────────────

    def _story_cast(self) -> frozenset[str]:
        """Return the current story's extra cast names, cached per title.

        Each name gets a button of its own after the global roster in the review
        panel, and the cast is also handed to
        ``normalize_speaker``: a story-tagged name like ``Goldie O'Gilt`` typed
        into the free-text box has ``other:`` prepended, and that is what unwraps
        it again, the same way a typed ``other:Donald`` is unwrapped. Without it
        one story ends up with two speakers for one character, which is what
        happened on Back to the Klondike 073 g1.

        A character the story is NOT tagged with has no button and stays behind
        ``other:`` -- the ``untagged cast`` row of ``volume_audit.py`` lists
        those, and the fix is the tag, in the reader's ``barks_tags_data.py``.
        """
        title = getattr(self, "_title", None)
        if title is None:
            return frozenset()
        cached = self._story_casts.get(title)
        if cached is None:
            cached = frozenset(story_characters(title))
            self._story_casts[title] = cached
        return cached

    def _apply_speaker(self, pane: EnginePane, choice: SpeakerChoice) -> None:
        """Write a reviewed speaker attribution to this pane's current group.

        ``speaker_confidence`` becomes ``high`` — a human has now looked at the
        art — and ``speaker_reviewed`` records that it was a human who did, which
        the confidence alone cannot say. The population that was low-confidence
        before review is preserved in the ``--queue-speakers`` file.

        When the review **changes** the call, the pass's own answer is kept
        beside the new one as ``speaker_was`` / ``cap_colour_was``. A review
        outcome is an event rather than a state, and without this the only record
        of it is a scratch directory: every speaker error rate in
        ``docs/vision-pass.md`` was reconstructed by diffing ``~/barks-vision``
        against the corpus, and would vanish with it. Stored here, a reviewed
        group carrying ``speaker_was`` is a correction and one without it is a
        confirmation, so a per-title error rate is computable from the corpus
        alone.

        Each ``_was`` key answers for its own field and is written only when
        *that* field changed. They used to be written as a pair whenever either
        one moved, which broke the very thing they exist for: a speaker-only
        correction stamped ``cap_colour_was`` equal to the unchanged cap, and a
        cap-only correction stamped ``speaker_was`` equal to the unchanged
        speaker, so a confirmation read as a correction and inflated the error
        rate. Found 2026-08-11 across four titles; ``speaker_was == speaker`` is
        the signature, and ``cap_colour_was == cap_colour`` the commoner one.
        """
        group = pane.json_group()
        if group is None:
            return
        cap_colour = choice.cap_colour
        # Canonicalize before storing: the free-text box can produce doubled
        # spaces, and a roster name typed behind "other:" is just that name.
        speaker = normalize_speaker(choice.speaker, self._story_cast())
        was_speaker = group.get(SPEAKER_KEY)
        was_cap = group.get(CAP_COLOUR_KEY)
        # Only on a real change, and only the first time: a second edit of an
        # already-corrected group must not overwrite the pass's original answer
        # with the first reviewer's.
        #
        # Nor, for either key, on a group added in the editor that nobody has
        # answered yet. Its `unknown` is the placeholder `_seed_group_from` writes,
        # not a call, so stamping it made every add read as a correction: four
        # adds across one 2026-09-28 batch review came out `speaker_was:
        # 'unknown'`, and one was counted in a title's error rate. The pass writes
        # a `vision_note` on every group it adds or reads, so an add without one
        # has no pass answer to keep; a pass that genuinely wrote `unknown` still
        # records its correction.
        unanswered_add = (
            was_speaker == UNPLACED_SPEAKER
            and group.get(VISION_ADDED_KEY)
            and VISION_NOTE_KEY not in group
        )
        if (
            was_speaker
            and not unanswered_add
            and normalize_speaker(was_speaker, self._story_cast()) != speaker
            and SPEAKER_WAS_KEY not in group
        ):
            group[SPEAKER_WAS_KEY] = was_speaker
        if not unanswered_add and was_cap != cap_colour and CAP_COLOUR_WAS_KEY not in group:
            group[CAP_COLOUR_WAS_KEY] = was_cap
        group[SPEAKER_KEY] = speaker
        group[SPEAKER_CONFIDENCE_KEY] = REVIEWED_CONFIDENCE
        group[SPEAKER_REVIEWED_KEY] = True
        group[SPEAKER_REVIEWED_DATE_KEY] = _today()
        group[CAP_COLOUR_KEY] = cap_colour
        # A `_was` key must never equal its current value. The guard above keeps
        # the *first* reviewer's answer, so a second edit that puts the call back
        # to what the pass said would strand a key asserting a correction that no
        # longer exists -- which is how 130 g4, 157 g14 and 160 g11 came to read
        # `speaker_was == speaker` with no correction anywhere in their history.
        if SPEAKER_WAS_KEY in group and group[SPEAKER_WAS_KEY] == group[SPEAKER_KEY]:
            del group[SPEAKER_WAS_KEY]
        if CAP_COLOUR_WAS_KEY in group and group[CAP_COLOUR_WAS_KEY] == group[CAP_COLOUR_KEY]:
            del group[CAP_COLOUR_WAS_KEY]
        # What the panel shows is what is stored, so one that has been emptied goes.
        for key, value in (
            (IDENTIFIED_BY_KEY, list(choice.identified_by)),
            (SPEAKER_REVIEW_NOTE_KEY, choice.note),
        ):
            if value:
                group[key] = value
            else:
                group.pop(key, None)
        self._has_changes = True
        self._refresh_pane_labels()
        logger.debug(
            f'{pane.name} group {pane.group_id}: speaker set to "{speaker}" (cap {cap_colour}).'
        )

    def _confirm_speaker_as_is(self, pane: EnginePane) -> str:
        """Stamp this group's existing speaker call as human-reviewed, unchanged.

        ``speaker`` and ``cap_colour`` are left exactly as the vision pass wrote
        them; only ``speaker_reviewed`` and the confidence move. That is the
        whole point: agreeing with a call otherwise writes nothing, so on disk a
        confirmation looks identical to a group nobody ever opened, and the
        denominator of the speaker-review rate cannot be read from the data.

        The confidence goes to ``high`` for the same reason it does in
        ``_apply_speaker`` — a human has now looked at the art — and the
        population that was low-confidence *before* review still survives in the
        ``--queue-speakers`` file, so the error rate stays measurable.

        The evidence guard is here, and not only where picks are stored, because a
        group with no evidence can be confirmed without picking anything.

        Args:
            pane: The engine pane whose current group is being confirmed.

        Returns:
            "" when the call was stamped, otherwise why it was not.

        """
        group = pane.json_group()
        if group is None:
            return "There is no group here."
        problem = GroupReview.from_group(group, self._story_cast()).speaker.get_problem()
        if problem:
            return problem
        group[SPEAKER_CONFIDENCE_KEY] = REVIEWED_CONFIDENCE
        group[SPEAKER_REVIEWED_KEY] = True
        # Deliberately no `speaker_was`: nothing was superseded. Its absence on a
        # reviewed group is what marks this as a confirmation rather than a
        # correction, which is what makes the error rate readable off disk.
        group[SPEAKER_REVIEWED_DATE_KEY] = _today()
        self._has_changes = True
        self._refresh_pane_labels()
        logger.debug(
            f'{pane.name} group {pane.group_id}: speaker "{group[SPEAKER_KEY]}" confirmed as is.'
        )
        return ""

    @staticmethod
    def _show_confirm_popup(  # noqa: PLR0913
        title: str,
        message: str,
        on_confirm: Callable[[], None],
        confirm_label: str = "Yes",
        cancel_label: str | None = "Cancel",
        size: tuple[int, int] = (440, 200),
        auto_dismiss: bool = False,
    ) -> None:
        """Show a confirm popup; ``cancel_label=None`` produces a single-button popup."""
        content = BoxLayout(orientation="vertical", padding=10, spacing=10)
        content.add_widget(Label(text=message))
        button_layout = BoxLayout(spacing=10, size_hint_y=None, height=44)
        popup = EditorPopup(
            title=title,
            content=content,
            size_hint=(None, None),
            size=size,
            auto_dismiss=auto_dismiss,
        )
        yes_btn = Button(text=confirm_label)
        yes_btn.bind(on_press=lambda _: (popup.dismiss(), on_confirm()))
        button_layout.add_widget(yes_btn)
        if cancel_label is not None:
            no_btn = Button(text=cancel_label)
            no_btn.bind(on_press=lambda _: popup.dismiss())
            button_layout.add_widget(no_btn)
        content.add_widget(button_layout)
        popup.open()

    def _advance_queue(self) -> None:
        if not self._move_in_queue(1):
            self._show_queue_done_popup()

    def _retreat_queue(self) -> None:
        self._move_in_queue(-1)

    def _move_in_queue(self, direction: int) -> bool:
        """Go to the nearest entry that opens, on (1) or back (-1); False if there is none."""
        if self._load_queue_entry(self._queue_index + direction, direction):
            return True
        # Trying pages that would not open has unloaded this one.
        if self._queue and 0 <= self._queue_index + direction < len(self._queue):
            self._load_queue_entry(self._queue_index)
        return False

    def _show_queue_done_popup(self) -> None:
        self._show_confirm_popup(
            title="Queue Complete",
            message="All queue entries have been processed.",
            on_confirm=self.stop,
            confirm_label="Close",
            cancel_label=None,
            size=(360, 160),
            auto_dismiss=True,
        )

    @staticmethod
    def _get_prelim_ocr_backup_file(ocr_file: Path) -> Path:
        return Path(
            str(get_backup_file(ocr_file)).replace(str(OCR_PRELIM_DIR), str(OCR_PRELIM_BACKUP_DIR))
        )


# ── CLI ───────────────────────────────────────────────────────────────────────

app = typer.Typer()


def _today() -> str:
    """Return today's date, for stamping when a review happened."""
    return datetime.now().astimezone().date().isoformat()


@app.command(help="Prelim OCR Text Editor")
def main(
    volume: int = typer.Option(0, help="Volume number"),
    fanta_page: str = typer.Option(
        "",
        "--fanta-page",
        help="Fanta page, or an intspan of them ('3-7,12') to work as a queue",
    ),
    group_id: int = typer.Option(
        0,
        "--group-id",
        # The option's name while there were two engine panes; still accepted.
        "--easyocr-group-id",
        help="Group ID to open on (first page only)",
    ),
    queue_file: Path = typer.Option(  # noqa: B008
        None,
        "--queue-file",
        help="Queue file: one 'volume page engine group_id issue_type' per line",
    ),
    log_level_str: LogLevelArg = "DEBUG",
) -> None:
    init_logging(APP_LOGGING_NAME, "kivy-prelim-ocr-editor.log", log_level_str)

    queue: list[QueueEntry] | None = None
    single_page = 0

    if queue_file is not None:
        if fanta_page:
            msg = "Options --queue-file and --fanta-page are mutually exclusive."
            raise typer.BadParameter(msg)
        queue = load_queue_file(queue_file)
        if not queue:
            if queue_file.exists():
                logger.error(f'Queue file "{queue_file}" contains no valid entries.')
            else:
                logger.error(
                    f'No queue file at "{queue_file}". The queue tools write none when'
                    " nothing is outstanding, so there is nothing to review."
                )
            raise typer.Exit(1)
    else:
        if not volume or not fanta_page:
            logger.error("Provide --volume and --fanta-page, or --queue-file.")
            raise typer.Exit(1)
        try:
            pages = list(intspan(fanta_page))
        except ParseError as e:
            logger.error(f'Cannot read --fanta-page "{fanta_page}" as a page span: {e}')
            raise typer.Exit(1) from e
        if not pages:
            logger.error(f'--fanta-page "{fanta_page}" names no pages.')
            raise typer.Exit(1)
        # One page stays single mode -- Save & Exit, no progress counter -- so the
        # long-standing way of opening one page is untouched. Two or more become a
        # queue of whole pages, worked with Save & Next like any other queue.
        if len(pages) > 1:
            queue = build_page_queue(volume, pages, group_id)
        else:
            single_page = pages[0]

    try:
        editor = (
            EditorApp(queue=queue, queue_index=0)
            if queue is not None
            else EditorApp(volume=volume, fanta_page=single_page, group_id=group_id)
        )
    except ValueError as e:
        # A page no title owns, or one with no readable prelim OCR. In single
        # mode that is the whole session, so it is a clean exit and not a stack
        # trace out of a Kivy constructor.
        logger.error(f"Cannot open the editor: {e}")
        raise typer.Exit(1) from e

    editor.run()


if __name__ == "__main__":
    app()
