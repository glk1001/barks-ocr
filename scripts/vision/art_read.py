# ruff: noqa: INP001, T201 -- a standalone script, not a package module, and
# printing what it found is the whole point of running it.
"""Read a volume's speech against its art: draw it, compare the reading, and make the changes.

    art_read.py draw VOLUME [--readers 9]        the pages to read, and the brief
    art_read.py check VOLUME [PAGES]             is every box read?
    art_read.py diff VOLUME [PAGES] [--kind words,marks]     where reading and speech differ
    art_read.py show VOLUME OUT.png 090:10 101:1z 073@715-655-1170-835     crops to judge by
    art_read.py page VOLUME                      the page to tick, from changes.json
    art_read.py apply VOLUME [--ticks FILE] [--write]        make what was ticked

(``uv run --offline python scripts/vision/`` before each.) Everything is in one folder for the
volume, ``~/barks-vision/audit/art-read/vol-VOLUME`` or ``--dir``. It holds verbatim dialogue
and never leaves this machine.

1. ``draw`` puts a numbered box round each stored piece of lettering, in two halves a page,
   and fills in the brief (docs/art-read-brief.md) with the folder and the cast. It also
   shares the pages out: give each reader the brief and one run of pages.
2. The readers write ``read/NNN.json`` from the art alone. They never see what is stored,
   and a reading made by somebody who has is worth nothing.
3. ``diff`` prints what is left once the house rules are allowed for. MOST OF IT STILL IS
   NOT A MISTAKE IN THE SPEECH: look at every line in the art, with ``show``. Under a sign
   that differs it lists the signs elsewhere in the story that may be the same one.
4. Write the real ones in ``changes.json`` (``barks_ocr.utils.art_changes`` has the form),
   with ``"ask": true`` for what only the reviewer can settle, and make the ``page``.
5. Save the list the reviewer pastes as ``ticks.txt`` and ``apply`` it, first without
   ``--write``. Anything answered in words is left for you: put it in ``changes.json``, and
   write its tick as ``yes``, or take the ``wrong`` away.
6. Run ``volume_audit.py VOLUME``, commit the speech, and record the reading:
   ``speech_grid.py VOLUME --record art``. Then ``pages/`` can go; it is about 400 MB.

Only ``apply --write`` changes the speech. ``BARKS_OCR_PRELIM_DIR`` moves the speech it uses.
"""

import argparse
import json
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from barks_fantagraphics.barks_titles import STR_TITLE_TO_ENUM
from barks_fantagraphics.comics_database import ComicsDatabase
from barks_fantagraphics.comics_helpers import get_title_from_volume_page
from bubble_trails import PageJob, page_jobs
from comic_utils.pil_image_utils import load_pil_image_for_reading
from intspan import intspan
from loguru import logger
from PIL import Image, ImageDraw, ImageFont
from speech_grid import get_folder

from barks_ocr.utils.art_changes import (
    OTHER,
    WRONG,
    YES,
    Change,
    Tick,
    change_page,
    is_approved,
    load_changes,
    parse_ticks,
)
from barks_ocr.utils.art_read import (
    Difference,
    Kind,
    compare_box,
    find_alike_signs,
    find_same_strangers,
    get_reading_faults,
    get_rect,
    match_boxes,
    split_pages,
)
from barks_ocr.utils.bubble_trails import Rect
from barks_ocr.utils.speech_reads import GROUPS_SUFFIX
from barks_ocr.utils.speech_replace import read_page, write_page
from barks_ocr.utils.story_cast import story_characters
from barks_ocr.utils.tick_page import Card, Choice, Section, render_tick_page
from barks_ocr.utils.vision_schema import NO_SPEAKER, SPEAKER_KEY, TYPE_KEY

AUDIT_DIR = Path.home() / "barks-vision" / "audit"
BRIEF_FILE = Path(__file__).parents[2] / "docs" / "art-read-brief.md"
BRIEF_STARTS = "\n---\n"

MARK = "magenta"
LABEL_SIZE = 34
LABEL_ROOM = 45  # the space a box's number takes above it
LABEL_HEIGHT = 38
FRAME = 7  # from a box to the line drawn round it
MAX_HALF_SIDE = 1800
CUT_RANGE = (0.42, 0.58)  # of the page's height, where it can be cut in two
PAPER = 225
DARK = 110
INK = 20

SHOW_ROOM = (230, 60, 230, 420)  # left of, above, right of and below the boxes
CLOSE_ROOM = (25, 25, 25, 25)
CARD_ROOM = (130, 80, 130, 300)
SIGN_ROOM = (60, 60, 60, 60)
MAX_ZOOM = 3.0
CARD_WIDTH = 640
MIN_CARD_AREA = 760  # of the page's width: the tail of a small balloon can be far from it

Groups = dict[str, dict]


@dataclass(frozen=True)
class DrawnPage:
    """A page as the readers were given it."""

    title: str
    boxes: dict[str, Rect]


@dataclass(frozen=True)
class Volume:
    """One volume's reading: where everything is."""

    number: int
    folder: Path

    @property
    def pictures(self) -> Path:
        """The folder of the page halves."""
        return self.folder / "pages"

    @property
    def readings(self) -> Path:
        """The folder the readers write in."""
        return self.folder / "read"

    @property
    def drawn_file(self) -> Path:
        """What was drawn: each page's title and boxes."""
        return self.folder / "drawn.json"

    @property
    def changes_file(self) -> Path:
        """The changes that the reading calls for."""
        return self.folder / "changes.json"

    def get_groups_file(self, page: str) -> Path:
        """Return the page's file in the speech repo."""
        return get_folder(self.number) / f"{page}{GROUPS_SUFFIX}"

    def load_groups(self, page: str) -> Groups:
        """Return the page's groups as they are now."""
        return json.loads(self.get_groups_file(page).read_text(encoding="utf-8"))["groups"]

    def load_drawn(self, pages: intspan | None = None) -> dict[str, DrawnPage]:
        """Return the pages that were drawn, or those of them that are in *pages*."""
        if not self.drawn_file.exists():
            msg = f"nothing drawn in {self.folder}; run draw first"
            raise SystemExit(msg)
        drawn = json.loads(self.drawn_file.read_text(encoding="utf-8"))
        return {
            page: DrawnPage(entry["title"], {k: tuple(v) for k, v in entry["boxes"].items()})
            for page, entry in drawn.items()
            if pages is None or int(page) in pages
        }

    def load_reading(self, page: str) -> dict | None:
        """Return the page's reading, or None if there is none."""
        file = self.readings / f"{page}.json"
        return json.loads(file.read_text(encoding="utf-8")) if file.exists() else None


def find_cut(gray: np.ndarray, boxes: Iterable[Rect]) -> int:
    """Return the row to cut a page at: near its middle, through as little as can be.

    Args:
        gray: The page in gray.
        boxes: The boxes on it, whose numbers are drawn above them.

    Returns:
        The row. A box that leaves no way round is cut through.

    """
    height = len(gray)
    rows = range(int(height * CUT_RANGE[0]), int(height * CUT_RANGE[1]))
    paper = (gray > PAPER).sum(axis=1)
    rects = list(boxes)

    def cost(row: int) -> tuple[int, int, int]:
        crossed = sum(top - LABEL_ROOM < row < bottom + 8 for _, top, _, bottom in rects)
        return crossed, -int(paper[row]), abs(row - height // 2)

    return min(rows, key=cost)


def _get_overlap(one: Rect, other: Rect) -> int:
    width = min(one[2], other[2]) - max(one[0], other[0])
    height = min(one[3], other[3]) - max(one[1], other[1])
    return max(0, width) * max(0, height)


def place_label(gray: np.ndarray, box: Rect, width: int, taken: Iterable[Rect], cut: int) -> Rect:
    """Return where a box's number goes: against its frame, and off any lettering.

    Args:
        gray: The page in gray.
        box: The box.
        width: The width of the number's label.
        taken: The boxes on the page, and the labels already placed.
        cut: The row the page is cut at, which a label should not cross.

    Returns:
        The label. It is above the box, at the left, unless another place covers less.

    """
    left, top, right, bottom = box
    height, page_width = gray.shape
    above, below = top - FRAME - LABEL_HEIGHT + 2, bottom + FRAME
    before, after = left - FRAME - width, right + FRAME
    places = [(left - FRAME, above), (after - width, above), (before, top), (after, top)]
    places += [(left - FRAME, below), (after - width, below), (before, above), (after, above)]
    rects = list(taken)

    def cost(place: tuple[int, int]) -> tuple[int, int]:
        x, y = place
        label = (x, y, x + width, y + LABEL_HEIGHT)
        outside = x < 0 or y < 0 or label[2] > page_width or label[3] > height
        hidden = sum(_get_overlap(label, rect) for rect in rects)
        ink = int((gray[max(0, y) : label[3], max(0, x) : label[2]] < DARK).sum())
        return outside + (y < cut < label[3]), hidden + ink

    x, y = min(places, key=cost)
    x, y = max(0, min(x, page_width - width)), max(0, min(y, height - LABEL_HEIGHT))
    return x, y, x + width, y + LABEL_HEIGHT


def draw_page(job: PageJob, out_dir: Path) -> dict[str, Rect]:
    """Draw a page's numbered boxes, write its two halves, and return the boxes."""
    groups = json.loads(job.groups_file.read_text(encoding="utf-8"))["groups"]
    boxes = {group_id: get_rect(group) for group_id, group in groups.items()}
    image = load_pil_image_for_reading(job.image_file).convert("RGB")
    gray = np.asarray(image.convert("L"))
    cut = find_cut(gray, boxes.values())
    draw, font = ImageDraw.Draw(image), ImageFont.load_default(LABEL_SIZE)
    taken = list(boxes.values())
    for number, box in boxes.items():
        left, top, right, bottom = box
        frame = (left - FRAME, top - FRAME, right + FRAME, bottom + FRAME)
        draw.rectangle(frame, outline=MARK, width=2)
        label = place_label(gray, box, int(draw.textlength(number, font=font)) + 8, taken, cut)
        taken.append(label)
        draw.rectangle(label, fill=MARK)
        draw.text((label[0] + 4, label[1]), number, fill="white", font=font)
    halves = {"a": (0, 0, image.width, cut), "b": (0, cut, image.width, image.height)}
    for name, area in halves.items():
        half = image.crop(area)
        inked = half.convert("L").point(lambda p: 255 * (p > INK)).getbbox()
        half = half.crop(inked or (0, 0, *half.size))
        half.thumbnail((MAX_HALF_SIDE, MAX_HALF_SIDE), Image.Resampling.LANCZOS)
        half.save(out_dir / f"{job.page}{name}.png")
    return boxes


def write_brief(volume: Volume, drawn: Mapping[str, DrawnPage]) -> None:
    """Write the brief for the volume: where its files are, and who is in each story."""
    pages_of: dict[str, list[str]] = defaultdict(list)
    for page, entry in drawn.items():
        pages_of[entry.title].append(page)
    cast = []
    for title, pages in pages_of.items():
        names = ", ".join(story_characters(STR_TITLE_TO_ENUM[title])) or "nobody more"
        cast.append(f"- pages {intspan(map(int, pages))}: {names}")
    brief = BRIEF_FILE.read_text(encoding="utf-8").split(BRIEF_STARTS, 1)[1].strip()
    for name, value in {
        "{FOLDER}": str(volume.folder),
        "{CAST}": "\n".join(cast),
        "{CHECK}": f"uv run --offline --project {Path(__file__).parents[2]} python"
        f" {Path(__file__).resolve()} check {volume.number} --dir {volume.folder}",
    }.items():
        brief = brief.replace(name, value)
    (volume.folder / "brief.md").write_text(f"{brief}\n", encoding="utf-8")


def draw(volume: Volume, readers: int, jobs: int) -> None:
    """Draw every page of the volume, and write the brief."""
    if volume.folder.exists() and any(volume.folder.iterdir()):
        msg = f"{volume.folder} is not empty"
        raise SystemExit(msg)
    volume.pictures.mkdir(parents=True)
    volume.readings.mkdir()
    database = ComicsDatabase()
    pages = page_jobs(database, volume.number)
    with Pool(jobs) as pool:
        boxes = pool.starmap(draw_page, [(job, volume.pictures) for job in pages], chunksize=4)
    drawn = {
        job.page: DrawnPage(get_title_from_volume_page(database, job.volume, job.page)[0] or "", b)
        for job, b in zip(pages, boxes, strict=True)
    }
    content = {page: {"title": d.title, "boxes": d.boxes} for page, d in drawn.items()}
    volume.drawn_file.write_text(json.dumps(content, indent=1), encoding="utf-8")
    write_brief(volume, drawn)
    counts = {page: len(entry.boxes) for page, entry in drawn.items()}
    print(f"{len(drawn)} pages, {sum(counts.values())} boxes -> {volume.folder}")
    print("Each reader: brief.md, and pages")
    for first, last in split_pages(counts, readers):
        print(f"  {first}-{last}")


def check(volume: Volume, pages: intspan | None) -> bool:
    """Print what is not read yet, and return whether everything is."""
    drawn = volume.load_drawn(pages)
    unfinished = 0
    for page, entry in drawn.items():
        try:
            reading = volume.load_reading(page)
        except json.JSONDecodeError as e:
            faults = [f"not JSON: {e}"]
        else:
            faults = get_reading_faults(reading, entry.boxes) if reading else ["no reading"]
        if faults:
            unfinished += 1
            print(f"{page}: {'; '.join(faults)}")
    print(f"{unfinished} pages to finish" if unfinished else f"complete: {len(drawn)} pages")
    return not unfinished and bool(drawn)


def on_one_line(text: str) -> str:
    """Return a balloon's text on one line, with a stroke for each line break."""
    return " / ".join(text.split("\n"))


def get_story_signs(volume: Volume, pages: Iterable[str]) -> dict[str, str]:
    """Return the words of every sign on the pages, by page, group and panel: "133 g18 p8"."""
    return {
        f"{page} g{group_id} p{group['panel_num']}": group["ai_text"]
        for page in pages
        for group_id, group in volume.load_groups(page).items()
        if group[TYPE_KEY] == "background"
    }


def find_same_sign(volume: Volume, drawn: Mapping[str, DrawnPage], key: str, text: str) -> str:
    """Return where else in its story a sign may be: "FEATHERS (page 133, panel 8)", or ""."""
    page = key[:3]
    if page not in drawn:
        return ""
    story = [p for p, entry in drawn.items() if entry.title == drawn[page].title]
    others = {
        place: words
        for place, words in get_story_signs(volume, story).items()
        if not place.startswith(f"{key} ")
    }
    alike = find_alike_signs(text, others)
    return "; ".join(
        f"{on_one_line(words)} (page {place[:3]}, panel {place.rsplit('p', 1)[1]})"
        for place, words in alike.items()
    )


def compare(volume: Volume, drawn: Mapping[str, DrawnPage]) -> list[Difference]:
    """Return every difference between the readings and the speech as it is now."""
    groups_of, readings, now = {}, {}, {}
    pairs: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for page, entry in drawn.items():
        groups_of[page] = groups = volume.load_groups(page)
        readings[page] = reading = volume.load_reading(page) or {}
        now[page] = match_boxes(entry.boxes, {k: get_rect(g) for k, g in groups.items()})
        for box_id, group_id in now[page].items():
            stored = groups[group_id].get(SPEAKER_KEY) or NO_SPEAKER
            pairs[entry.title].append((reading["boxes"][box_id]["s"], stored))
    strangers = {title: find_same_strangers(found) for title, found in pairs.items()}
    found: list[Difference] = []
    for page, entry in drawn.items():
        groups, reading = groups_of[page], readings[page]
        for box_id, group_id in now[page].items():
            box = reading["boxes"][box_id]
            found += compare_box(page, group_id, groups[group_id], box, strangers[entry.title])
        if gone := set(entry.boxes) - set(now[page]):
            text = f"boxes drawn and not there now: {' '.join(sorted(gone, key=int))}"
            found.append(Difference(Kind.ODD, page, None, text))
        found += [Difference(Kind.UNBOXED, page, None, str(x)) for x in reading["unboxed"]]
        found += [Difference(Kind.ODD, page, None, str(x)) for x in reading.get("odd", ())]
    return found


def diff(volume: Volume, pages: intspan | None, kinds: set[str]) -> None:
    """Print the differences, and how many there are of each kind."""
    if not check(volume, pages):
        raise SystemExit(1)
    everything = volume.load_drawn()
    drawn = volume.load_drawn(pages)
    found = compare(volume, drawn)
    for difference in found:
        if kinds and difference.kind not in kinds:
            continue
        group = f" g{difference.group_id}" if difference.group_id else ""
        doubt = f"   ~{difference.doubt}" if difference.doubt else ""
        print(f"{difference.kind} {difference.page}{group}: {difference.detail}{doubt}")
        if difference.kind == Kind.WORDS and difference.group_id:
            stored = volume.load_groups(difference.page)[difference.group_id]
            if stored[TYPE_KEY] == "background":
                key = f"{difference.page} g{difference.group_id}"
                if same := find_same_sign(volume, everything, key, stored["ai_text"]):
                    print(f"    elsewhere in the story: {same}")
    boxes = sum(len(entry.boxes) for entry in drawn.values())
    counts = Counter(difference.kind for difference in found)
    print(f"{boxes} boxes: " + ", ".join(f"{counts[kind]} {kind}" for kind in Kind))


def crop_round(
    image: Image.Image, boxes: Iterable[Rect], room: tuple[int, int, int, int], *, mark: bool
) -> Image.Image:
    """Return the part of a page round some boxes, with them outlined if asked."""
    rects = list(boxes)
    if mark:
        image = image.copy()
        for left, top, right, bottom in rects:
            outline = (left - 5, top - 5, right + 5, bottom + 5)
            ImageDraw.Draw(image).rectangle(outline, outline=MARK, width=3)
    lefts, tops, rights, bottoms = zip(*rects, strict=True)
    area = (
        max(0, min(lefts) - room[0]),
        max(0, min(tops) - room[1]),
        min(image.width, max(rights) + room[2]),
        min(image.height, max(bottoms) + room[3]),
    )
    return image.crop(area)


def _zoom(image: Image.Image, scale: float) -> Image.Image:
    size = (max(1, int(image.width * scale)), max(1, int(image.height * scale)))
    return image.resize(size, Image.Resampling.LANCZOS)


def show(volume: Volume, out: Path, places: list[str], columns: int, size: int) -> None:
    """Write one picture of several places: PAGE:GROUP[,GROUP][z] or PAGE@X0-Y0-X1-Y1."""
    images = {job.page: job.image_file for job in page_jobs(ComicsDatabase(), volume.number)}
    rows = (len(places) + columns - 1) // columns
    sheet = Image.new("RGB", (columns * size, rows * size))
    for i, place in enumerate(places):
        page = place[:3]
        image = load_pil_image_for_reading(images[page]).convert("RGB")
        if "@" in place:
            left, top, right, bottom = map(int, place.split("@")[1].split("-"))
            art = crop_round(image, [(left, top, right, bottom)], (0, 0, 0, 0), mark=False)
        else:
            close, groups = place.endswith("z"), volume.load_groups(page)
            ids = place.split(":")[1].rstrip("z").split(",")
            room = CLOSE_ROOM if close else SHOW_ROOM
            art = crop_round(image, [get_rect(groups[k]) for k in ids], room, mark=not close)
        art = _zoom(art, min((size - 6) / art.width, (size - 6) / art.height, MAX_ZOOM))
        ImageDraw.Draw(art).text(
            (3, 0),
            place,
            fill="red",
            font=ImageFont.load_default(22),
            stroke_width=3,
            stroke_fill="white",
        )
        sheet.paste(art, (i % columns * size, i // columns * size))
    sheet.save(out)
    print(out)


def describe(change: Change, group: Mapping | None) -> list[str]:
    """Return what the page says under the picture: what is stored, what it would be, and why."""
    lines = []
    if group is not None:
        lines.append(f"Stored: {on_one_line(group['ai_text'])}")
        if "text" in change.pairs:
            before, after = change.pairs["text"]
            lines.append(f"Change to: {on_one_line(group['ai_text'].replace(before, after))}")
    for name, label in (("type", "Type"), ("speaker", "Speaker")):
        if name in change.pairs:
            before, after = change.pairs[name]
            lines.append(f"{label}: {before} \u2192 [b]{after}[/b]".replace("_", " "))
    lines += [f"Add: [b]{on_one_line(sign.text)}[/b]" for sign in change.add]
    lines += [f"Split off: {on_one_line(piece.text)} ({piece.speaker})" for piece in change.split]
    return [*lines, *filter(None, [change.why])]


def get_card_room(box: Rect) -> tuple[int, int, int, int]:
    """Return how much of the page a card shows round a balloon's words."""
    left, above, right, below = CARD_ROOM
    more = (MIN_CARD_AREA - (box[2] - box[0])) // 2
    return max(left, more), above, max(right, more), below


def make_page(volume: Volume, out: Path) -> None:
    """Write the page to tick from the changes file, once every change is sure to work."""
    changes = load_changes(volume.changes_file)
    drawn = volume.load_drawn()
    apply_changes(volume, changes, {}, write=False, everything=True)
    images = {job.page: job.image_file for job in page_jobs(ComicsDatabase(), volume.number)}
    cards: dict[bool, list[Card]] = {False: [], True: []}
    for change in changes:
        image = load_pil_image_for_reading(images[change.page]).convert("RGB")
        group = volume.load_groups(change.page)[change.group_id] if change.group_id else None
        boxes = [get_rect(group)] if group else [sign.box for sign in change.add]
        art = crop_round(image, boxes, get_card_room(boxes[0]) if group else SIGN_ROOM, mark=True)
        lines = describe(change, group)
        sign = group["ai_text"] if group and group[TYPE_KEY] == "background" else ""
        for text in filter(None, [sign, *(new.text for new in change.add)]):
            if same := find_same_sign(volume, drawn, change.key, text):
                lines.append(f"Elsewhere in the story: {same}")
        what = f"balloon {change.group_id}" if group else "not stored yet"
        panel = group["panel_num"] if group else change.panel
        title = drawn[change.page].title
        cards[change.ask].append(
            Card(
                key=f"{volume.number}/{change.key}",
                heading=f"Vol. {volume.number}, page {change.page}, panel {panel}, {what}: {title}",
                picture=_zoom(art, min(MAX_ZOOM, CARD_WIDTH / art.width)),
                alt="The lettering, outlined, in its panel",
                lines=lines,
                choices=[Choice(YES, "Yes, do it"), Choice(OTHER, "Something else", asks=True)]
                if change.ask
                else [Choice(WRONG, "This is wrong", asks=True)],
            )
        )
    boxes = sum(len(entry.boxes) for entry in drawn.values())
    title = f"Vol. {volume.number} read against the art"
    intro = (
        f"Every balloon and sign on {len(drawn)} pages ({boxes:,} in all) was read from the art"
        " without seeing what is stored, and then compared with it. Nothing is written yet."
    )
    will = "Tick \u201cThis is wrong\u201d only where you don't want the change."
    sections = [
        Section("I will change these", will, cards[False]),
        Section("You decide", "Nothing changes for these unless you tick one.", cards[True]),
    ]
    store = f"art-read-{volume.number}-{out.stem}"
    out.write_text(render_tick_page(title, intro, sections, store), encoding="utf-8")
    print(f"{len(cards[False])} to change, {len(cards[True])} to decide -> {out}")


def apply_changes(
    volume: Volume,
    changes: list[Change],
    ticks: Mapping[str, Tick],
    *,
    write: bool,
    everything: bool = False,
) -> tuple[int, int]:
    """Make the approved changes, all of them or none.

    Args:
        volume: The volume.
        changes: The changes.
        ticks: What was ticked.
        write: Write the pages, rather than only see that it can be done.
        everything: Take every change as approved.

    Returns:
        How many changes were made, and on how many pages.

    """
    on_page: dict[str, list[Change]] = defaultdict(list)
    for change in changes:
        if everything or is_approved(change, ticks):
            on_page[change.page].append(change)
    day = datetime.now(tz=UTC).astimezone().strftime("%Y-%m-%d")
    database = ComicsDatabase()
    ready = []
    for page, wanted in sorted(on_page.items()):
        title, _ = get_title_from_volume_page(database, volume.number, page)
        file = volume.get_groups_file(page)
        content = read_page(file)
        cast = story_characters(STR_TITLE_TO_ENUM[title or ""])
        content["groups"] = change_page(content["groups"], wanted, cast, day)
        ready.append((file, content))
    if write:
        for file, content in ready:
            write_page(file, content)
    return sum(map(len, on_page.values())), len(on_page)


def apply(volume: Volume, ticks_file: Path, *, write: bool) -> None:
    """Make what was ticked, and print what was not."""
    changes = load_changes(volume.changes_file)
    lines = ticks_file.read_text(encoding="utf-8").splitlines()
    ticks = parse_ticks(lines, volume.number, changes)
    in_words = {key: tick.text for key, tick in ticks.items() if tick.text or tick.answer == OTHER}
    for change in changes:
        if change.key in in_words:
            print(f"{change.key}: FOR YOU TO DO, answered {in_words[change.key]!r}")
        elif not is_approved(change, ticks):
            print(f"{change.key}: left alone")
    made, pages = apply_changes(volume, changes, ticks, write=write)
    print(f"{made} changes on {pages} pages{' written' if write else ', not written (--write)'}")


def _get_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    commands = parser.add_subparsers(dest="command", required=True)

    def add(name: str, text: str) -> argparse.ArgumentParser:
        command = commands.add_parser(name, help=text, description=text)
        command.add_argument("volume", type=int)
        command.add_argument("--dir", type=Path, help="the volume's folder, if not the usual one")
        return command

    drawing = add("draw", "draw the pages to read, and write the brief")
    drawing.add_argument("--readers", type=int, default=9, help="how many share the pages")
    drawing.add_argument("--jobs", type=int, default=8, help="pages drawn at once")
    add("check", "see whether every box is read").add_argument("pages", nargs="?", type=intspan)
    comparing = add("diff", "print where the reading and the speech differ")
    comparing.add_argument("pages", nargs="?", type=intspan, help="as intspan: 7-20,31")
    comparing.add_argument("--kind", default="", help=f"only these: {','.join(Kind)}")
    showing = add("show", "write crops of the art to one picture")
    showing.add_argument("out", type=Path, help="the picture")
    showing.add_argument("places", nargs="+", help="090:10 or 101:1z (close) or 073@X0-Y0-X1-Y1")
    showing.add_argument("--columns", type=int, default=3)
    showing.add_argument("--size", type=int, default=640, help="of each crop, in pixels")
    add("page", "write the page to tick").add_argument("--out", type=Path)
    applying = add("apply", "make the changes that were ticked")
    applying.add_argument("--ticks", type=Path, help="the pasted list, if not ticks.txt")
    applying.add_argument("--write", action="store_true", help="change the speech")
    return parser


def main() -> None:
    """Run one step of the reading."""
    args = _get_parser().parse_args()
    logger.remove()
    logger.add(lambda m: print(m, end=""), level="ERROR")
    folder = args.dir or AUDIT_DIR / "art-read" / f"vol-{args.volume}"
    volume = Volume(args.volume, folder.absolute())
    commands: dict[str, Callable[[], object]] = {
        "draw": lambda: draw(volume, args.readers, args.jobs),
        "check": lambda: check(volume, args.pages),
        "diff": lambda: diff(volume, args.pages, set(filter(None, args.kind.split(",")))),
        "show": lambda: show(volume, args.out, args.places, args.columns, args.size),
        "page": lambda: make_page(volume, args.out or volume.folder / "changes.html"),
        "apply": lambda: apply(volume, args.ticks or volume.folder / "ticks.txt", write=args.write),
    }
    try:
        commands[args.command]()
    except ValueError as e:
        raise SystemExit(str(e)) from e


if __name__ == "__main__":
    main()
