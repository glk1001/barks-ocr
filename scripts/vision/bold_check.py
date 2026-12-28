# ruff: noqa: INP001, T201 -- a standalone script, not a package module, and
# printing the report is the whole point of running it.
"""Find words whose stored ``[b]`` disagrees with how heavy the art draws them.

    uv run --offline python scripts/vision/bold_check.py VOLUMES --sheets DIR [--jobs N]
    uv run --offline python scripts/vision/bold_check.py --found FILE --queue QUEUE

    uv run --offline python scripts/vision/bold_check.py 26 --sheets /tmp/bold-26

``allbold.py`` measures a title that has no emphasis yet. This one is for volumes that are
finished: it compares the tags already stored with the lettering. The first form measures
the stroke width of every word in every balloon, thought and caption, against the plain
words of its own group, and tiles into DIR:

  differs-N.png   a word stored bold is thin (``-WORD``) or one stored plain is heavy
                  (``+WORD``), or a tag sits inside a word (``in-word``)
  unsure-N.png    some words could not be measured; the label gives the stored bold

Each tile is labelled ``VOLUME/PAGE:GROUP``. MANY TILES ARE RIGHT AS STORED -- in Vols. 21
to 24, from a quarter of them to six in seven -- so look at every one. A short word such as
``A`` or ``I`` measures badly, a balloon's one heavy word can make its neighbours look thin,
and a letter of the next balloon inside the box makes the first word look heavy. Large sound
lettering and shouts all measure heavy.

The second form turns what was found into a kivy-editor queue. FILE has a line a group:

  VOLUME/PAGE:GROUP [possible] -WORD +WORD ...   take bold off WORD, or put it on
  VOLUME/PAGE:GROUP [possible] = TEXT            anything else, said in words

``WORD#2`` is the second WORD in the group. Every word is checked against the stored text: one
that is not there, that has the bold it should have already, or that could be either of two,
stops the run. So does a QUEUE that exists.

READS ONLY, but for DIR and QUEUE. The prelim directory is ``OCR_PRELIM_DIR``;
``BARKS_OCR_PRELIM_DIR`` moves it.
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from multiprocessing import Pool
from pathlib import Path
from statistics import median

import numpy as np
from barks_fantagraphics.comics_database import ComicsDatabase
from barks_fantagraphics.ocr_file_paths import OCR_PRELIM_DIR
from bubble_trails import GROUPS_SUFFIX, PageJob, page_jobs
from comic_utils.pil_image_utils import load_pil_image_for_reading
from intspan import intspan
from loguru import logger
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

TYPES = ("dialogue", "narration", "thought")

INK_LEVEL = 115  # the brightest channel of a lettering pixel is under this
MIN_INK = 30  # pixels in a word, or its width means nothing

# Ratios of a word's stroke width to that of the plain words of its group. Over Vols. 21 to 24
# the plain words' 99th percentile was 1.07 to 1.09 where the tags were good.
# At 1.13 two of the wrong groups found there were missed; 1.09 gives a third more tiles.
THIN_BELOW = 1.12
HEAVY_FROM = 1.12
HEAVY_TO = 2.2  # over this it is art, not a word
# The same for a group stored all bold or all plain, against the median group of its page.
GROUP_THIN_BELOW = 1.12
GROUP_HEAVY_FROM = 1.15
GROUP_HEAVY_MAX_WORDS = 13
FEW_WORDS = 4
PAGE_MEDIAN_MIN_WORDS = 5

TAG = re.compile(r"\[/?[bi]\]")
LETTER = re.compile(r"\w")
IN_WORD_TAG = re.compile(r"(?<=[A-Za-z])\[b\]|\[/b\](?=[A-Za-z])")
FOUND_LINE = re.compile(r"(\d+)/(\w+):(\d+)\s+(?:(likely|possible)\s+)?(?:=\s*(.+)|(.+))")
ORDINALS = ("first", "second", "third", "fourth", "fifth", "sixth")

COLUMNS, ROWS = 4, 12  # of a sheet
CELL_WIDTH, CELL_ART_HEIGHT, LABEL_HEIGHT = 470, 190, 22


@dataclass(frozen=True)
class Word:
    """One word of a group, and how heavy it is drawn beside the group's plain words."""

    text: str
    bold: bool
    ratio: float

    @property
    def letters(self) -> int:
        """How many letters and digits it has."""
        return len(LETTER.findall(self.text))


@dataclass(frozen=True)
class Measured:
    """One group's words; ``words`` is empty where none could be measured."""

    job: PageJob
    gid: str
    is_caption: bool
    words: list[Word]
    base: float  # the stroke width of the plain words, in pixels
    unmeasured: int
    stored_bold: list[str]
    in_word_tag: bool

    @property
    def label(self) -> str:
        """The group as the sheets and the found file name it."""
        return f"{self.job.volume}/{self.job.page}:{self.gid}"


def stored_words(text: str) -> list[list[tuple[str, bool]]]:
    """Return the words of each line without their tags, and whether each has any bold."""
    lines, bold = [], False
    for line in text.split("\n"):
        words = []
        for token in line.split():
            has_bold = bold or "[b]" in token
            for tag in re.findall(r"\[/?b\]", token):
                bold = tag == "[b]"
            if word := TAG.sub("", token):
                words.append((word, has_bold))
        if words:
            lines.append(words)
    return lines


def _box(group: dict) -> tuple[int, int, int, int]:
    xs, ys = [int(p[0]) for p in group["text_box"]], [int(p[1]) for p in group["text_box"]]
    return min(xs), min(ys), max(xs), max(ys)


def _printed_width(text: str) -> float:
    return sum(0.45 if c in "I1!.,'" else 1.0 for c in text)


def _letters_by_line(ink: np.ndarray) -> tuple[np.ndarray, list[list[tuple[slice, slice, int]]]]:
    """Return the labelled lettering, and its shapes as (rows, columns, label) line by line."""
    labels, count = ndimage.label(ink, np.ones((3, 3)))
    shapes = [(o[0], o[1], n) for n, o in enumerate(ndimage.find_objects(labels), 1) if o]
    heights = [r.stop - r.start for r, _, _ in shapes if 12 < r.stop - r.start < 90]  # noqa: PLR2004
    if not count or not heights:
        return labels, []
    size, (height, width) = float(np.median(heights)), ink.shape

    def is_lettering(rows: slice, cols: slice) -> bool:
        high, wide = rows.stop - rows.start, cols.stop - cols.start
        at_edge = 0 in (rows.start, cols.start) or rows.stop == height or cols.stop == width
        if high >= 2.2 * size or wide >= 8 * size:
            return False
        return not (at_edge and (high > 1.5 * size or wide > 1.5 * size))

    kept = [s for s in shapes if is_lettering(s[0], s[1])]
    tall = [s for s in kept if s[0].stop - s[0].start > 0.55 * size]  # no commas or stops
    lines: list[list[tuple[slice, slice, int]]] = []
    centre = 0.0
    for shape in sorted(tall, key=lambda s: s[0].start + s[0].stop):
        middle = (shape[0].start + shape[0].stop) / 2
        if lines and middle - centre < 0.5 * size:
            lines[-1].append(shape)
        else:
            lines.append([shape])
        centre = float(np.mean([(r.start + r.stop) / 2 for r, _, _ in lines[-1]]))
    return labels, lines


def _split_line(
    shapes: list[tuple[slice, slice, int]], words: list[tuple[str, bool]]
) -> list[list[int]]:
    """Return the labels of each word's shapes, or nothing if the line will not divide."""
    shapes = sorted(shapes, key=lambda s: s[1].start)
    left, right = shapes[0][1].start, max(s[1].stop for s in shapes)
    gaps, end = [], shapes[0][1].stop
    for i, (_, cols, _) in enumerate(shapes[1:], 1):
        gaps.append((cols.start - end, i))
        end = max(end, cols.stop)

    # Where each space should fall, from the widths of the words, picks out the gaps.
    total = sum(_printed_width(w) + 0.6 for w, _ in words) - 0.6
    expected, so_far = [], 0.0
    for word, _ in words[:-1]:
        so_far += _printed_width(word) + 0.6
        if LETTER.search(word):
            expected.append(left + (so_far - 0.3) / total * (right - left))
    wanted = sum(bool(LETTER.search(w)) for w, _ in words)
    cuts = [0]
    for x in expected[: wanted - 1]:
        choices = [(g - abs(shapes[i][1].start - x) * 0.35, i) for g, i in gaps if i > cuts[-1]]
        if not choices:
            return []
        cuts.append(max(choices)[1])
    if len(cuts) != wanted:
        return []
    ends = [*cuts[1:], len(shapes)]
    return [[n for _, _, n in shapes[a:b]] for a, b in zip(cuts, ends, strict=True)]


def measure_group(page: np.ndarray, job: PageJob, gid: str, group: dict) -> Measured:
    """Measure the stroke width of each word of a group."""
    lines = stored_words(group["ai_text"])
    x0, y0, x1, y1 = _box(group)
    crop = page[max(0, y0 - 6) : y1 + 6, max(0, x0 - 8) : x1 + 8]
    ink = crop.max(axis=2) < INK_LEVEL
    labels, shapes = _letters_by_line(ink)
    while len(shapes) > len(lines):  # scraps of the art or of the next balloon
        shapes.remove(min(shapes, key=lambda line: sum(c.stop - c.start for _, c, _ in line)))

    widths: list[tuple[str, bool, float]] = []
    if len(shapes) == len(lines):
        lettering = np.isin(labels, [n for line in shapes for _, _, n in line])
        depth = ndimage.distance_transform_edt(lettering)
        for line, words in zip(shapes, lines, strict=True):
            real = [w for w in words if LETTER.search(w[0])]
            for (word, bold), numbers in zip(real, _split_line(line, words), strict=False):
                values = depth[np.isin(labels, numbers)]
                if values.size > MIN_INK:
                    widths.append((word, bold, 2 * float(values.mean())))

    plain = [w for _, bold, w in widths if not bold] or [w for _, _, w in widths]
    base = median(plain) if plain else 0.0
    every_word = [w for line in lines for w in line if LETTER.search(w[0])]
    return Measured(
        job=job,
        gid=gid,
        is_caption=group["type"] == "narration",
        words=[Word(text, bold, width / base) for text, bold, width in widths],
        base=base,
        unmeasured=len(every_word) - len(widths),
        stored_bold=[w for w, bold in every_word if bold],
        in_word_tag=bool(IN_WORD_TAG.search(group["ai_text"])),
    )


def measure_page(job: PageJob) -> list[Measured]:
    """Measure every group of a page that has lettering of the kinds that carry emphasis."""
    groups = json.loads(job.groups_file.read_text(encoding="utf-8"))["groups"]
    page = np.asarray(load_pil_image_for_reading(job.image_file).convert("RGB"))
    return [
        measure_group(page, job, gid, group)
        for gid, group in groups.items()
        if group["type"] in TYPES and group.get("text_box") and LETTER.search(group["ai_text"])
    ]


def differences(group: Measured, page_base: float) -> list[str]:
    """Return ``-WORD`` for a word stored bold and drawn thin, ``+WORD`` for the reverse."""
    words = group.words
    if not words:
        return []
    weight = group.base / page_base
    if all(w.bold for w in words):
        return [f"-{w.text}" for w in words] if weight < GROUP_THIN_BELOW else []
    is_plain = not any(w.bold for w in words)
    is_short_balloon = not group.is_caption and len(words) <= GROUP_HEAVY_MAX_WORDS
    if is_plain and is_short_balloon and weight > GROUP_HEAVY_FROM:
        return [f"+{w.text}" for w in words]
    # One heavy word of two or three is half of what it is measured against here, so set it
    # against the page instead: ``OVERBOARD!`` in ``EVERYBODY OVERBOARD!`` came to only 1.11.
    against = weight if is_plain and len(words) <= FEW_WORDS else 1.0
    found = []
    for i, word in enumerate(words):
        is_drop_capital = group.is_caption and i == 0
        is_readable = word.letters > 1 or word.text.strip("!.,?") in ("A", "I")
        is_heavy = HEAVY_FROM <= word.ratio * max(against, 1.0) < HEAVY_TO
        if word.bold and word.ratio < THIN_BELOW:
            found.append(f"-{word.text}")
        elif not word.bold and is_heavy and is_readable and not is_drop_capital:
            found.append(f"+{word.text}")
    return found


def write_sheets(tiles: list[tuple[Measured, str]], kind: str, out_dir: Path) -> int:
    """Tile the groups, labelled with their notes, and return how many sheets it took."""
    font = ImageFont.load_default(14)
    page_file, page = None, Image.new("RGB", (1, 1))
    cells = []
    for group, note in tiles:
        if group.job.image_file != page_file:
            page_file = group.job.image_file
            page = load_pil_image_for_reading(page_file).convert("RGB")
        stored = json.loads(group.job.groups_file.read_text(encoding="utf-8"))["groups"]
        x0, y0, x1, y1 = _box(stored[group.gid])
        art = page.crop((x0 - 10, y0 - 10, x1 + 10, y1 + 10))
        scale = min((CELL_WIDTH - 10) / art.width, CELL_ART_HEIGHT / art.height, 1.1)
        size = (max(1, int(art.width * scale)), max(1, int(art.height * scale)))
        cells.append((f"{group.label}  {note}", art.resize(size, Image.Resampling.LANCZOS)))

    per_sheet = COLUMNS * ROWS
    sheets = [cells[i : i + per_sheet] for i in range(0, len(cells), per_sheet)]
    for number, sheet in enumerate(sheets):
        rows = [sheet[i : i + COLUMNS] for i in range(0, len(sheet), COLUMNS)]
        heights = [max(art.height for _, art in row) + LABEL_HEIGHT + 6 for row in rows]
        out = Image.new("RGB", (CELL_WIDTH * COLUMNS, sum(heights)))
        draw, y = ImageDraw.Draw(out), 0
        for row, height in zip(rows, heights, strict=True):
            for column, (label, art) in enumerate(row):
                draw.text((column * CELL_WIDTH, y + 2), label[:58], font=font, fill="yellow")
                out.paste(art, (column * CELL_WIDTH, y + LABEL_HEIGHT))
            y += height
        out.save(out_dir / f"{kind}-{number:02d}.png")
    return len(sheets)


def scan(volumes: list[int], out_dir: Path, jobs: int) -> None:
    """Measure the volumes and write the contact sheets."""
    comics_database = ComicsDatabase()
    pages = [job for volume in volumes for job in page_jobs(comics_database, volume)]
    out_dir.mkdir(parents=True, exist_ok=True)
    if any(out_dir.iterdir()):
        msg = f"{out_dir} is not empty"
        raise SystemExit(msg)
    with Pool(jobs) as pool:
        groups = [group for page in pool.imap(measure_page, pages, chunksize=4) for group in page]

    page_bases, volume_bases = defaultdict(list), defaultdict(list)
    for group in groups:
        if group.words:
            volume_bases[group.job.volume].append(group.base)
        if len(group.words) >= PAGE_MEDIAN_MIN_WORDS:
            page_bases[group.job.volume, group.job.page].append(group.base)

    differs, unsure = [], []
    for group in groups:
        volume, page = group.job.volume, group.job.page
        bases = page_bases[volume, page] or volume_bases[volume] or [1.0]
        found = ["in-word"] * group.in_word_tag + differences(group, median(bases))
        if found:
            differs.append((group, " ".join(found)))
        elif group.unmeasured:
            unsure.append((group, "bold: " + (" ".join(group.stored_bold) or "none")))

    for volume in volumes:
        mine = [g for g in groups if g.job.volume == volume]
        print(
            f"Vol. {volume}: {len(mine)} groups; {sum(g.job.volume == volume for g, _ in differs)}"
            f" differ, {sum(g.job.volume == volume for g, _ in unsure)} more have words that"
            f" could not be measured ({sum(g.unmeasured for g in mine)} words in all)"
        )
    print(f"{write_sheets(differs, 'differs', out_dir)} differs sheets")
    print(f"{write_sheets(unsure, 'unsure', out_dir)} unsure sheets -> {out_dir}")


def _bare(word: str) -> str:
    return word if word == "S.S." else re.sub(r"^\W+|\W+$", "", word)


def _named(words: list[tuple[str, bool]], places: list[int]) -> str:
    """Name the words at some places, running neighbours together and numbering repeats."""
    runs: list[list[int]] = []
    for place in sorted(places):
        if runs and runs[-1][-1] == place - 1:
            runs[-1].append(place)
        else:
            runs.append([place])
    names = []
    for run in runs:
        name = " ".join(words[i][0] for i in run)
        name = name if name == "S.S." else re.sub(r"^\W+|\W+$", "", name)
        same = [i for i, w in enumerate(words) if _bare(w[0]) == _bare(words[run[0]][0])]
        if len(run) == 1 and len(same) > 1:
            name += f" (the {ORDINALS[same.index(run[0])]} one)"
        names.append(name)
    verb = "is" if len(names) == 1 else "are"
    return f"{', '.join(names[:-1])}{' and ' if names[1:] else ''}{names[-1]} {verb}"


def describe(text: str, changes: str) -> str:
    """Say what is wrong with a group's bold, or raise ValueError if the text disagrees."""
    words = [word for line in stored_words(text) for word in line]
    places: dict[bool, list[int]] = {True: [], False: []}  # by whether it is stored bold
    for change in changes.split():
        sign, (word, _, nth) = change[0], change[1:].partition("#")
        if sign not in "+-":
            msg = f"{change} has no + or -"
            raise ValueError(msg)
        is_bold = sign == "-"
        same = [i for i, w in enumerate(words) if _bare(w[0]) == word]
        hits = same[int(nth) - 1 : int(nth)] if nth else [i for i in same if words[i][1] == is_bold]
        if len(hits) != 1 or words[hits[0]][1] != is_bold or hits[0] in places[is_bold]:
            msg = f"{change} fits {len(hits)} words, or is stored that way already"
            raise ValueError(msg)
        places[is_bold].append(hits[0])
    if len(places[False]) == len(words):
        return "bold: the whole balloon is bold in the art, stored plain"
    parts = []
    if places[True]:
        parts.append(f"{_named(words, places[True])} stored bold but plain in the art")
    if places[False]:
        parts.append(f"{_named(words, places[False])} bold in the art, stored plain")
    return "bold: " + "; ".join(parts)


def _stored_text(volume: str, page: str, gid: str) -> str:
    folders = sorted(OCR_PRELIM_DIR.glob(f"Carl Barks Vol. {volume} - *"))
    if not folders:
        msg = f"no prelim directory for volume {volume}"
        raise ValueError(msg)
    groups = json.loads((folders[0] / f"{page}{GROUPS_SUFFIX}").read_text(encoding="utf-8"))
    return groups["groups"][gid]["ai_text"]


def write_queue(found_file: Path, queue: Path) -> Counter[str]:
    """Write the groups listed as wrong as a kivy-editor queue, and count them by odds."""
    if queue.exists():
        msg = f"{queue} exists"
        raise SystemExit(msg)
    entries: dict[tuple[int, str, int], str] = {}
    odds_count: Counter[str] = Counter()
    for line in found_file.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        match = FOUND_LINE.fullmatch(line.strip())
        try:
            if not match:
                msg = "not VOLUME/PAGE:GROUP [possible] -WORD +WORD, or = TEXT"
                raise ValueError(msg)  # noqa: TRY301 -- reported with its line, like the rest
            volume, page, gid, odds, said, changes = match.groups()
            key = (int(volume), page, int(gid))
            if key in entries:
                msg = "listed twice"
                raise ValueError(msg)  # noqa: TRY301
            text = _stored_text(volume, page, gid)
            detail = said or describe(text, changes)
        except (ValueError, KeyError, OSError) as e:
            msg = f"{line.strip()}: {e!r}"
            raise SystemExit(msg) from e
        odds = odds or "likely"
        odds_count[odds] += 1
        entries[key] = f"{volume} {page} easyocr {gid} script-wording {odds}: {detail}"
    header = (
        f"# Bold checked against the art; {len(entries)} findings"
        f" ({odds_count['likely']} likely, {odds_count['possible']} possible)"
    )
    queue.write_text(
        "\n".join([header, *(entries[key] for key in sorted(entries))]) + "\n", encoding="utf-8"
    )
    return odds_count


def main() -> None:
    """Write the contact sheets, or the queue of what was found on them."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("volumes", nargs="?", help="volumes, as intspan: 26 or 1-14,19-31")
    parser.add_argument("--sheets", type=Path, help="write the contact sheets to this new folder")
    parser.add_argument("--jobs", type=int, default=4, help="pages measured at once")
    parser.add_argument("--found", type=Path, help="the groups whose bold is wrong")
    parser.add_argument("--queue", type=Path, help="write them to this new queue file")
    args = parser.parse_args()
    logger.remove()
    logger.add(lambda m: print(m, end=""), level="ERROR")

    if args.found and args.queue:
        print(f"{write_queue(args.found, args.queue).total()} entries -> {args.queue}")
    elif args.volumes and args.sheets:
        scan(list(intspan(args.volumes)), args.sheets, args.jobs)
    else:
        parser.error("give VOLUMES and --sheets, or --found and --queue")


if __name__ == "__main__":
    main()
