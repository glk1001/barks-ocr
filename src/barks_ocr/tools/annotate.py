import configparser
import json
import subprocess
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2 as cv
import typer
from barks_fantagraphics.barks_titles import ENUM_TO_STR_TITLE
from barks_fantagraphics.comic_book import ComicBook, get_page_str
from barks_fantagraphics.comics_consts import PAGE_NUM_FONT_FILE, PNG_FILE_EXT
from barks_fantagraphics.comics_database import ComicsDatabase
from barks_fantagraphics.comics_helpers import (
    draw_panel_bounds_on_image,
    get_title_from_volume_page,
)
from barks_fantagraphics.panel_boxes import (
    TitlePagesPanelBoxes,
    TitlePanelBoxes,
    check_page_panel_boxes,
)
from barks_fantagraphics.speech_groupers import OcrTypes, SpeechGroups, SpeechPageGroup, SpeechText
from barks_kivy_ui.page_viewer import KivyPageViewer
from comic_utils.common_typer_options import LogLevelArg, TitleArg
from comic_utils.cv_image_utils import get_bw_image_from_alpha, validate_page_bw_image
from kivy.clock import Clock
from kivy.graphics import Color, Line, Rectangle
from kivy.input.motionevent import MotionEvent
from kivy.uix.button import Button
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.label import Label as KivyLabel
from kivy.uix.widget import Widget
from loguru import logger
from PIL import Image, ImageColor, ImageDraw, ImageFont
from PIL.ImageDraw import ImageDraw as PilImageDraw
from PIL.ImageFont import FreeTypeFont

from barks_ocr.cli_setup import init_logging
from barks_ocr.utils.label_placement import LabelSpec, Rect, place_labels
from barks_ocr.utils.ocr_box import OcrBox
from barks_ocr.utils.speech_font import SPEECH_FONT_FILES, Run, markup_lines, register_speech_font

APP_LOGGING_NAME = "anno"

# noinspection SpellCheckingInspection
COLORS = [
    "green",
    "yellow",
    "blue",
    "red",
    "brown",
    "purple",
    "orange",
    "pink",
    "teal",
    "orchid",
    "blueviolet",
    "tan",
    "olive",
    "palegreen",
    "plum",
    "wheat",
    "gold",
    "hotpink",
]

TEXT_TYPE_ABBREV_MAP = {
    "narration": "N",
    "background": "B",
    "dialogue": "D",
    "thought": "T",
    "sound effect": "S",
    "sound_effect": "S",
    "title": "H",
}

# The Reader's speech font, the one the editor shows the text in, with its bold and italic
# faces so the emphasis markup is drawn rather than printed.
TEXT_FONT_NAME = register_speech_font()
TEXT_FONT_SIZE = 28
TEXT_COLOR = "#000000"
TEXT_BOUNDING_BOX_OFFSET = (20, 20)
# The edge between a label's text and its border, in the saved image and in the viewer.
SAVED_LABEL_PADDING = 6
SAVED_LABEL_BORDER = 3
VIEWER_LABEL_PADDING = (5, 3)
VIEWER_LABEL_BORDER = 1.5

INFO_FONT_PATH = PAGE_NUM_FONT_FILE
INFO_FONT_SIZE = 28
INFO_TEXT_COLOR = "blue"
INFO_BOUNDING_BOX_OFFSET = (10, -25)

_INI_PATH = Path.home() / ".config" / "barks-ocr" / "annotate.ini"
_INI_SECTION = "annotate"


def _load_last_state() -> tuple[str, int] | None:
    """Return ``(title, page)`` from the ini file, or ``None`` if unavailable/invalid."""
    if not _INI_PATH.is_file():
        return None
    cfg = configparser.ConfigParser()
    try:
        cfg.read(_INI_PATH)
    except configparser.Error:
        logger.exception(f'Failed to read ini "{_INI_PATH}"')
        return None
    if _INI_SECTION not in cfg:
        return None
    title = cfg[_INI_SECTION].get("title", "")
    page_str = cfg[_INI_SECTION].get("page", "")
    if not title or not page_str:
        return None
    try:
        return title, int(page_str)
    except ValueError:
        return None


def _save_last_state(title: str, page: int) -> None:
    """Persist ``title`` and ``page`` (1-based) to the ini file."""
    cfg = configparser.ConfigParser()
    cfg[_INI_SECTION] = {"title": title, "page": str(page)}
    try:
        _INI_PATH.parent.mkdir(parents=True, exist_ok=True)
        with _INI_PATH.open("w") as f:
            cfg.write(f)
    except OSError:
        logger.exception(f'Failed to write ini "{_INI_PATH}"')


def get_color(group_id: int) -> str:
    return COLORS[group_id % len(COLORS)]


def get_text_type_abbrev(text_type: str) -> str:
    return TEXT_TYPE_ABBREV_MAP.get(text_type, "?")


def get_json_ocr_groups(ocr_file: Path) -> dict[str, Any]:
    if not ocr_file.is_file():
        msg = f'Could not find ocr file "{ocr_file}".'
        raise RuntimeError(msg)

    with ocr_file.open("r") as f:
        return json.load(f)


@dataclass(frozen=True, slots=True)
class SpeechLabel:
    """Spec for a draggable speech-text label in the viewer.

    All positions are in PIL image pixel coords (top-left origin). ``image_xy`` is the
    label's usual top-left, just below its text; it is moved from there if it would cover
    other text or another label. ``text_rect`` and ``tag_rect`` are the group's own text and
    its panel tag. ``color`` is the colour of the group's box, which the label's border repeats.
    ``group_id`` is the OCR speech-group key used by the kivy editor for deep-linking.
    """

    text: str
    image_xy: tuple[int, int]
    group_id: str
    text_rect: Rect
    tag_rect: Rect | None
    color: str


def _build_prelim_annotated_image(
    speech_page_group: SpeechPageGroup, pil_image: Image.Image, save: bool
) -> tuple[Image.Image, Image.Image | None, list[SpeechLabel]]:
    """Compose prelim annotations onto ``pil_image``.

    Returns:
        display_image: ``pil_image`` with OCR boxes and info-tag baked in but the speech
            text drawn separately (shown as movable Kivy labels by the viewer).
        save_image: full annotation with speech text also baked in, or ``None`` when
            ``save`` is False.
        speech_labels: position/text specs for the viewer to render as draggable labels.

    """
    speech_groups_map = speech_page_group.speech_groups

    display_overlay = Image.new("RGBA", pil_image.size, (0, 0, 0, 0))
    display_draw = ImageDraw.Draw(display_overlay)
    text_overlay = Image.new("RGBA", pil_image.size, (0, 0, 0, 0)) if save else None
    text_draw = ImageDraw.Draw(text_overlay) if text_overlay is not None else None

    text_fonts = {
        face: ImageFont.truetype(str(path), TEXT_FONT_SIZE)
        for face, path in SPEECH_FONT_FILES.items()
    }
    info_font = ImageFont.truetype(str(INFO_FONT_PATH), int(1.35 * INFO_FONT_SIZE))

    speech_labels: list[SpeechLabel] = []
    color_index = 0
    for group_id, speech_text in speech_groups_map.items():
        logger.debug(f'Annotating group "{group_id}".')

        ocr_box, text_top_left = draw_speech_box(color_index, display_draw, speech_text)
        tag_rect = (
            draw_info_text(display_draw, ocr_box, speech_text, info_font)
            if speech_text.panel_num != -1
            else None
        )

        speech_labels.append(
            SpeechLabel(
                text=speech_text.raw_ai_text,
                image_xy=text_top_left,
                group_id=group_id,
                text_rect=_get_bounding_rect(ocr_box),
                tag_rect=tag_rect,
                color=COLORS[color_index],
            )
        )

        color_index += 1
        if color_index == len(COLORS):
            color_index = 0

    if text_draw is not None:
        bake_speech_labels(text_draw, pil_image.size, speech_labels, text_fonts)

    display_image = Image.alpha_composite(pil_image, display_overlay)
    save_image = (
        Image.alpha_composite(display_image, text_overlay) if text_overlay is not None else None
    )
    return display_image, save_image, speech_labels


def draw_speech_box(
    color_index: int, draw: PilImageDraw, speech_text: SpeechText
) -> tuple[OcrBox, tuple[int, int]]:
    """Draw the coloured rectangle around the OCR box. Returns the box and text top-left."""
    ocr_box = OcrBox(
        speech_text.text_box,
        speech_text.raw_ai_text,
        1.0,
        speech_text.raw_ai_text,
    )
    bbox_color = (*ImageColor.getrgb(COLORS[color_index]), 255)
    draw.rectangle(ocr_box.min_rotated_rectangle, outline=bbox_color, width=7)

    text_top_left = (
        int(ocr_box.min_rotated_rectangle[0][0]) + TEXT_BOUNDING_BOX_OFFSET[0],
        int(ocr_box.min_rotated_rectangle[1][1]) + TEXT_BOUNDING_BOX_OFFSET[1],
    )
    return ocr_box, text_top_left


def _get_bounding_rect(ocr_box: OcrBox) -> Rect:
    """Return the upright rectangle round an OCR box, which may itself be tilted."""
    xs = [x for x, _ in ocr_box.min_rotated_rectangle]
    ys = [y for _, y in ocr_box.min_rotated_rectangle]
    return min(xs), min(ys), max(xs), max(ys)


def bake_speech_labels(
    draw: PilImageDraw,
    page_size: tuple[int, int],
    speech_labels: list[SpeechLabel],
    text_fonts: dict[tuple[bool, bool], FreeTypeFont],
) -> None:
    """Draw every speech label onto ``draw`` (for save mode), clear of the text and each other.

    Args:
        draw: Where to draw.
        page_size: The page's width and height in pixels.
        speech_labels: The page's labels.
        text_fonts: The speech font's faces, keyed by (bold, italic).

    """
    line_height = sum(text_fonts[False, False].getmetrics())  # cspell:disable-line
    label_lines = [markup_lines(label.text) for label in speech_labels]
    specs = []
    for label, lines in zip(speech_labels, label_lines, strict=True):
        widths = [sum(text_fonts[b, i].getlength(text) for text, b, i in line) for line in lines]
        size = (
            max(widths, default=0) + 2 * SAVED_LABEL_PADDING,
            line_height * len(lines) + 2 * SAVED_LABEL_PADDING,
        )
        specs.append(LabelSpec(label.text_rect, label.image_xy, size, label.tag_rect))

    places = place_labels(specs, (0, 0, *page_size))
    for label, lines, spec, (x, y) in zip(speech_labels, label_lines, specs, places, strict=True):
        rect = (x, y, x + spec.size[0], y + spec.size[1])
        draw.rectangle(
            rect, fill=(255, 255, 255, 255), outline=label.color, width=SAVED_LABEL_BORDER
        )
        text_top_left = (x + SAVED_LABEL_PADDING, y + SAVED_LABEL_PADDING)
        _draw_markup_lines(draw, text_top_left, lines, line_height, text_fonts)


def _draw_markup_lines(
    draw: PilImageDraw,
    top_left: tuple[float, float],
    lines: list[list[Run]],
    line_height: int,
    text_fonts: dict[tuple[bool, bool], FreeTypeFont],
) -> None:
    """Draw lines of speech text.

    The emphasis markup is rendered, each run in its own face, as the viewer's Kivy
    labels render it; the tags themselves are not drawn.

    Args:
        draw: Where to draw.
        top_left: The text's top left corner, in page pixels.
        lines: The text's lines, each split into runs of one face.
        line_height: The height of a line in pixels.
        text_fonts: The speech font's faces, keyed by (bold, italic).

    """
    x0, y0 = top_left
    for n, line in enumerate(lines):
        x = x0
        for text, bold, italic in line:
            font = text_fonts[bold, italic]
            draw.text((x, y0 + n * line_height), text, fill=TEXT_COLOR, font=font)
            x += font.getlength(text)


def draw_info_text(
    draw: PilImageDraw, ocr_text_box: OcrBox, speech_text: SpeechText, info_font: FreeTypeFont
) -> Rect:
    """Draw a group's panel number and text type by its box. Returns the area drawn on."""
    info_text = f"{speech_text.panel_num}:{get_text_type_abbrev(speech_text.type)}"
    top_left = ocr_text_box.min_rotated_rectangle[0]
    top_left = (
        top_left[0] + INFO_BOUNDING_BOX_OFFSET[0],
        top_left[1] + INFO_BOUNDING_BOX_OFFSET[1],
    )
    info_box = draw.textbbox(top_left, info_text, font=info_font, align="left")
    draw.rectangle(info_box, fill=(0, 255, 255, 80))
    draw.text(
        top_left,
        info_text,
        fill=INFO_TEXT_COLOR,
        font=info_font,
        align="left",
        stroke_width=1.5,
    )
    return info_box


def _draw_individual_boxes_on_image(pil_image: Image.Image, ocr_file: Path) -> None:
    """Mutate ``pil_image`` in place: draw individual OCR box outlines from ``ocr_file``."""
    json_ocr_groups = get_json_ocr_groups(ocr_file)["groups"]
    draw = ImageDraw.Draw(pil_image)

    for group in json_ocr_groups:
        group_id = int(group)

        for box_id in json_ocr_groups[group]["cleaned_box_texts"]:
            text_data = json_ocr_groups[group]["cleaned_box_texts"][box_id]

            text_box = text_data["text_box"]
            if text_box is None:
                logger.warning(f"No text box found for group {group_id} and box_id {box_id}.")
                continue

            try:
                ocr_box = OcrBox(
                    text_box,
                    text_data["text_frag"],
                    0.0,
                    "N/A",
                )
            except Exception:
                logger.exception(f"OcrBox error occurred for text_data: {text_data}")
                raise

            if ocr_box.is_approx_rect:
                draw.rectangle(ocr_box.min_rotated_rectangle, outline=get_color(group_id), width=4)
            else:
                box = [item for point in ocr_box.min_rotated_rectangle for item in point]
                draw.polygon(box, outline=get_color(group_id), width=2)


def _save_if_outdated(image: Image.Image, dst_file: Path, src_file: Path, label: str) -> None:
    """Save ``image`` to ``dst_file`` unless ``dst_file`` is already newer than ``src_file``."""
    if dst_file.is_file() and dst_file.stat().st_mtime > src_file.stat().st_mtime:
        logger.info(f'Found {label} file - skipping: "{dst_file}".')
        return

    dst_file.parent.mkdir(parents=True, exist_ok=True)
    logger.info(f'Saving {label} image to "{dst_file}".')
    image.save(dst_file)


def _process_one_page(
    speech_page_group: SpeechPageGroup,
    comic: ComicBook,
    title_pages_panel_boxes: TitlePagesPanelBoxes,
    engine: OcrTypes,
    save: bool,
) -> tuple[str, Image.Image, list[SpeechLabel]]:
    fanta_page = speech_page_group.fanta_page

    svg_file = comic.get_srce_restored_svg_story_file(fanta_page)
    png_file = Path(str(svg_file) + PNG_FILE_EXT)
    if not png_file.is_file():
        msg = f'Page PNG not found: "{png_file}".'
        raise FileNotFoundError(msg)

    bw_image = get_bw_image_from_alpha(png_file)
    validate_page_bw_image(bw_image, png_file)
    pil_image = Image.fromarray(cv.merge([bw_image, bw_image, bw_image])).convert("RGBA")

    page_panel_boxes = title_pages_panel_boxes.pages[fanta_page]
    check_page_panel_boxes(pil_image.size, page_panel_boxes)
    draw_panel_bounds_on_image(pil_image, page_panel_boxes, bounds_color=(0, 128, 0, 100))

    display_image, save_image, speech_labels = _build_prelim_annotated_image(
        speech_page_group, pil_image, save
    )

    if save:
        assert save_image is not None
        ocr_group_file = comic.get_ocr_prelim_groups_json_file(fanta_page, engine)
        prelim_file = comic.get_ocr_prelim_annotated_file(fanta_page, engine)
        boxes_file = comic.get_ocr_boxes_annotated_file(fanta_page, engine)
        _save_if_outdated(save_image, prelim_file, ocr_group_file, "prelim annotated")
        _draw_individual_boxes_on_image(pil_image, ocr_group_file)
        _save_if_outdated(pil_image, boxes_file, ocr_group_file, "boxes annotated")

    return fanta_page, display_image, speech_labels


def _build_one_page(
    comics_database: ComicsDatabase,
    title: str,
    engine: OcrTypes,
    fanta_page: str,
    save: bool,
) -> tuple[str, Image.Image, list[SpeechLabel]] | None:
    """Re-read OCR data and rebuild a single annotated page (used for live refresh)."""
    speech_groups = SpeechGroups(comics_database)
    title_panel_boxes = TitlePanelBoxes(comics_database)
    comic = comics_database.get_comic_book(title)
    title_enum = comic.get_title_enum()
    matching = next(
        (
            g
            for g in speech_groups.get_speech_page_groups(title_enum, skip_missing=True)
            if g.ocr_index == engine and g.fanta_page == fanta_page
        ),
        None,
    )
    if matching is None:
        logger.warning(f'No speech-page-group for "{fanta_page}".')
        return None
    title_pages_panel_boxes = title_panel_boxes.get_page_panel_boxes(title_enum)
    return _process_one_page(matching, comic, title_pages_panel_boxes, engine, save)


def _build_annotated_pages(
    speech_groups: SpeechGroups,
    title_panel_boxes: TitlePanelBoxes,
    comic: ComicBook,
    engine: OcrTypes,
    save: bool,
) -> list[tuple[str, Image.Image, list[SpeechLabel]]]:
    title_enum = comic.get_title_enum()
    title_speech_page_groups = speech_groups.get_speech_page_groups(title_enum, skip_missing=True)
    title_pages_panel_boxes = title_panel_boxes.get_page_panel_boxes(title_enum)

    filtered = [g for g in title_speech_page_groups if g.ocr_index == engine]

    with ThreadPoolExecutor() as executor:
        return list(
            executor.map(
                lambda g: _process_one_page(g, comic, title_pages_panel_boxes, engine, save),
                filtered,
            )
        )


class _DraggableLabel(KivyLabel):
    """Kivy Label with a yellow background and a border in its text box's colour.

    Drag-movable; fires ``on_touched`` on single press and ``on_double_tapped`` on double-click.
    """

    def __init__(
        self,
        spec: SpeechLabel,
        on_touched: Callable[[], None] | None = None,
        on_double_tapped: Callable[[], None] | None = None,
        **kwargs,  # noqa: ANN003
    ) -> None:
        super().__init__(**kwargs)
        self.spec = spec
        self.dragged = False
        self._drag_offset = (0.0, 0.0)
        self._on_touched = on_touched
        self._on_double_tapped = on_double_tapped
        # Widget.canvas comes from Kivy's compiled base class, which ships no stubs;
        # both checkers read it as possibly-None. It is always set on a live widget.
        # pyrefly: ignore[missing-attribute]
        with self.canvas.before:  # ty: ignore[missing-union-attribute]
            Color(1.0, 0.85, 0.4, 1.0)
            self._bg = Rectangle(pos=self.pos, size=self.size)
            Color(*(c / 255.0 for c in ImageColor.getrgb(spec.color)[:3]), 1.0)
            self._border = Line(rectangle=(*self.pos, *self.size), width=VIEWER_LABEL_BORDER)
        self.bind(pos=self._update_bg, size=self._update_bg)

    def _update_bg(self, *_args: object) -> None:
        self._bg.pos = self.pos
        self._bg.size = self.size
        self._border.rectangle = (*self.pos, *self.size)

    def on_touch_down(self, touch: MotionEvent) -> bool:
        if not self.collide_point(*touch.pos):
            return False
        if getattr(touch, "button", "left") != "left":
            return False
        if getattr(touch, "is_double_tap", False):
            if self._on_double_tapped is not None:
                self._on_double_tapped()
            return True
        touch.grab(self)
        self._drag_offset = (touch.x - self.x, touch.y - self.y)
        if self._on_touched is not None:
            self._on_touched()
        return True

    def on_touch_move(self, touch: MotionEvent) -> bool:
        if touch.grab_current is not self:
            return False
        self.pos = (touch.x - self._drag_offset[0], touch.y - self._drag_offset[1])
        self.dragged = True
        return True

    def on_touch_up(self, touch: MotionEvent) -> bool:
        if touch.grab_current is not self:
            return False
        touch.ungrab(self)
        return True


class _OcrAnnotationsViewer(KivyPageViewer):
    """Page viewer that overlays draggable Kivy labels for the speech text."""

    def __init__(  # noqa: PLR0913
        self,
        *,
        window_title: str,
        pages: list[tuple[str, Image.Image]],
        page_speech_labels: list[list[SpeechLabel]],
        start_page: int,
        volume: int,
        engine: OcrTypes,
        comics_database: ComicsDatabase,
        title: str,
    ) -> None:
        super().__init__(
            window_title=window_title,
            pages=pages,
            start_page=start_page,
        )
        self._page_speech_labels = page_speech_labels
        self._volume = volume
        self._engine = engine
        self._comics_database = comics_database
        self._title = title
        self._last_touched_group_id: str | None = None
        self._overlay: FloatLayout | None = None
        # Where one label goes depends on the size of all of them, so a burst of size
        # changes is answered by one layout, before the next frame is drawn.
        self._layout_labels = Clock.create_trigger(lambda _dt: self._place_labels(), -1)

    def build(self) -> Widget:
        root = super().build()
        # Replace the image widget with a FloatLayout that holds it plus draggable labels.
        assert self._image_widget is not None
        parent = self._image_widget.parent
        assert parent is not None
        parent.remove_widget(self._image_widget)
        self._overlay = FloatLayout(size_hint=(1, 1))
        self._image_widget.size_hint = (1, 1)
        self._image_widget.pos_hint = {"x": 0, "y": 0}
        self._overlay.add_widget(self._image_widget)
        # Top-right "Edit" + "Refresh" buttons.
        edit_btn = Button(
            text="Edit",
            size_hint=(None, None),
            size=(80, 36),
            pos_hint={"right": 0.995, "top": 0.995},
        )
        edit_btn.bind(on_release=lambda _btn: self._launch_kivy_editor())
        self._overlay.add_widget(edit_btn)
        refresh_btn = Button(
            text="Refresh",
            size_hint=(None, None),
            size=(80, 36),
            pos_hint={"right": 0.895, "top": 0.995},
        )
        refresh_btn.bind(on_release=lambda _btn: self._refresh_current_page())
        self._overlay.add_widget(refresh_btn)
        parent.add_widget(self._overlay)
        # When the image widget resizes (initial layout / window resize), refresh labels.
        self._image_widget.bind(size=lambda *_a: self._layout_labels())
        # The overlay didn't exist when super().build() called _show_current(); populate now.
        self._rebuild_labels_for_current_page()
        return root

    def _launch_kivy_editor(self) -> None:
        if not self._pages:
            return
        fanta_page, _ = self._pages[self._index]
        target_id = self._last_touched_group_id or "0"
        cmd = [
            "barks-ocr-kivy-editor",
            "--",
            "--volume",
            str(self._volume),
            "--fanta-page",
            fanta_page,
            "--group-id",
            target_id,
        ]
        logger.info(f"Launching: {' '.join(cmd)}")
        try:
            proc = subprocess.Popen(cmd)  # noqa: S603
        except OSError:
            logger.exception("Failed to launch barks-ocr-kivy-editor")
            return
        threading.Thread(
            target=self._wait_for_editor_then_refresh,
            args=(proc,),
            daemon=True,
        ).start()

    def _wait_for_editor_then_refresh(self, proc: subprocess.Popen) -> None:
        rc = proc.wait()
        logger.info(f"kivy editor exited with code {rc}; scheduling refresh.")
        Clock.schedule_once(lambda _dt: self._refresh_current_page(), 0)

    def _refresh_current_page(self) -> None:
        """Re-read the current page's OCR data from disk and redraw."""
        if not self._pages:
            return
        fanta_page = self._pages[self._index][0]
        logger.info(f'Refreshing page "{fanta_page}" for engine "{self._engine.value}".')
        try:
            result = _build_one_page(
                self._comics_database, self._title, self._engine, fanta_page, save=False
            )
        except (OSError, RuntimeError):
            logger.exception("Refresh failed")
            return
        if result is None:
            return
        _, display_image, speech_labels = result
        self._pages[self._index] = (fanta_page, display_image)
        self._page_speech_labels[self._index] = speech_labels
        self._show_current()

    def _show_current(self) -> None:
        super()._show_current()
        self._rebuild_labels_for_current_page()
        _save_last_state(self._title, self._index + 1)

    def _rebuild_labels_for_current_page(self) -> None:
        if self._overlay is None or self._image_widget is None:
            return
        for child in list(self._overlay.children):
            if isinstance(child, _DraggableLabel):
                self._overlay.remove_widget(child)
        self._last_touched_group_id = None
        rgb = ImageColor.getrgb(TEXT_COLOR)
        text_color_kivy = (rgb[0] / 255.0, rgb[1] / 255.0, rgb[2] / 255.0, 1.0)
        for spec in self._page_speech_labels[self._index]:
            label = _DraggableLabel(
                spec=spec,
                on_touched=lambda gid=spec.group_id: self._mark_touched(gid),
                on_double_tapped=lambda gid=spec.group_id: self._launch_editor_for_group(gid),
                text=spec.text,
                markup=True,
                font_name=TEXT_FONT_NAME,
                font_size=TEXT_FONT_SIZE / 1.9,
                color=text_color_kivy,
                padding=VIEWER_LABEL_PADDING,
                size_hint=(None, None),
            )
            # Size to fit text once the texture renders, and lay the page out afterwards.
            label.bind(texture_size=lambda lbl, val: setattr(lbl, "size", val))
            label.bind(size=lambda *_a: self._layout_labels())
            self._overlay.add_widget(label)
        self._layout_labels()

    def _mark_touched(self, group_id: str) -> None:
        self._last_touched_group_id = group_id

    def _launch_editor_for_group(self, group_id: str) -> None:
        self._last_touched_group_id = group_id
        self._launch_kivy_editor()

    def _place_labels(self) -> None:
        """Put each label by its text, clear of other text and labels; leave dragged ones be."""
        if self._overlay is None or self._image_widget is None or not self._pages:
            return
        _, pil_image = self._pages[self._index]
        src_w, src_h = pil_image.size
        widget_w, widget_h = self._image_widget.size
        if src_w <= 0 or src_h <= 0 or widget_w <= 0 or widget_h <= 0:
            return
        scale = min(widget_w / src_w, widget_h / src_h)
        # The page's top left corner in the window. Placing is done in page pixels at this
        # scale, with y running down; the window's y runs up.
        page_x = self._image_widget.x + (widget_w - src_w * scale) / 2
        page_top = self._image_widget.top - (widget_h - src_h * scale) / 2

        def scaled(rect: Rect) -> Rect:
            return rect[0] * scale, rect[1] * scale, rect[2] * scale, rect[3] * scale

        # Kivy lists children last-added first; the labels are placed in reading order.
        labels = [c for c in reversed(self._overlay.children) if isinstance(c, _DraggableLabel)]
        specs = [
            LabelSpec(
                text_rect=scaled(label.spec.text_rect),
                preferred=(
                    (label.x - page_x, page_top - label.top)
                    if label.dragged
                    else (label.spec.image_xy[0] * scale, label.spec.image_xy[1] * scale)
                ),
                size=(label.width, label.height),
                tag_rect=None if label.spec.tag_rect is None else scaled(label.spec.tag_rect),
                pinned=label.dragged,
            )
            for label in labels
        ]
        places = place_labels(specs, (0, 0, src_w * scale, src_h * scale))
        for label, (x, y) in zip(labels, places, strict=True):
            if not label.dragged:
                label.pos = (page_x + x, page_top - y - label.height)


def show_ocr_annotations(
    comics_database: ComicsDatabase,
    title: str,
    engine: OcrTypes,
    start_page: int,
    save: bool,
) -> None:
    """Display prelim OCR annotations for ``title`` in a Kivy viewer window.

    Args:
        comics_database: The comics database used to resolve the title.
        title: The Barks title to display.
        engine: OCR engine whose prelim annotated images to show.
        start_page: 1-based page index to show first. Clamped to the available range.
        save: When True, also save prelim + boxes annotated PNG files (with mtime skip).

    """
    logger.info(f'Showing OCR annotations [{engine.value}] for "{title}"...')

    speech_groups = SpeechGroups(comics_database)
    title_panel_boxes = TitlePanelBoxes(comics_database)
    comic = comics_database.get_comic_book(title)

    page_entries = _build_annotated_pages(speech_groups, title_panel_boxes, comic, engine, save)
    if not page_entries:
        title_name = ENUM_TO_STR_TITLE[comic.get_title_enum()]
        logger.error(f'No prelim OCR pages for engine "{engine.value}" in title "{title_name}".')
        return

    pages = [(fanta_page, image) for fanta_page, image, _ in page_entries]
    page_speech_labels = [labels for _, _, labels in page_entries]
    volume = comics_database.get_fanta_volume_int(title)

    _OcrAnnotationsViewer(
        window_title=f"OCR annotations [{engine.value}] — {title}",
        pages=pages,
        page_speech_labels=page_speech_labels,
        start_page=start_page,
        volume=volume,
        engine=engine,
        comics_database=comics_database,
        title=title,
    ).run()


app = typer.Typer()


@app.command(help="Show prelim OCR annotated images for a title")
def main(  # noqa: PLR0913
    title_str: TitleArg = "",
    volume: int | None = typer.Option(
        None,
        "--volume",
        "-v",
        help="Fanta volume; use with --page to look up the title. Mutually exclusive with --title.",
    ),
    page: int = typer.Option(1, "--page", "-p", help="Page number to start on (1-based)."),
    save: bool = typer.Option(default=False, help="Also save prelim + boxes annotated PNGs."),
    last_page: bool = typer.Option(
        default=False,
        help="Resume at the last title/page saved in the ini file.",
    ),
    log_level_str: LogLevelArg = "DEBUG",
) -> None:
    init_logging(APP_LOGGING_NAME, "annotate-ocr.log", log_level_str)

    if title_str and volume is not None:
        msg = "Options --title and --volume are mutually exclusive."
        raise typer.BadParameter(msg)

    if last_page:
        state = _load_last_state()
        if state is None:
            msg = f'--last-page requested but no saved state found at "{_INI_PATH}".'
            raise typer.BadParameter(msg)
        title_str, page = state
        logger.info(f'Resuming last state: title="{title_str}", page={page}.')

    comics_database = ComicsDatabase()

    if volume is not None:
        page_str = get_page_str(page)
        title_str, page = get_title_from_volume_page(comics_database, volume, page_str)
        if not title_str:
            msg = f'No title found for volume {volume}, page "{page_str}".'
            raise typer.BadParameter(msg)
        logger.info(
            f'Resolved volume {volume}, page "{page_str}" -> title="{title_str}", page={page}.'
        )

    if not title_str:
        msg = "Must pass --title, --volume with --page, or --last-page with prior saved state."
        raise typer.BadParameter(msg)

    show_ocr_annotations(
        comics_database,
        title_str,
        OcrTypes.EASYOCR,
        page,
        save,
    )


if __name__ == "__main__":
    app()
