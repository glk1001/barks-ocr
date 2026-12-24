# ruff: noqa: INP001, T201 -- a standalone script, not a package module, and
# printing the report is the whole point of running it.
"""Find balloons whose foot and stored type disagree, as contact sheets to look at.

    uv run --offline python scripts/vision/bubble_trails.py VOLUMES --sheets DIR [--jobs N]
    uv run --offline python scripts/vision/bubble_trails.py --queue QUEUE --found FILE

    uv run --offline python scripts/vision/bubble_trails.py 1-14,19-31 --sheets /tmp/trails

A thought balloon has a trail of bubbles at its foot and a speech balloon a pointed tail,
and the words do not say which. The first form measures every ``dialogue`` and ``thought``
balloon (``barks_ocr.utils.bubble_trails``) and tiles two lots of them into DIR:

  trail-N.png  typed ``dialogue`` with what may be a trail, cropped round its first bubble
  tail-N.png   typed ``thought`` with no trail found, cropped at the foot of the balloon

Each tile is labelled ``VOLUME/PAGE:GROUP``. MOST TILES ARE RIGHT AS STORED -- a window pane
is as good as a bubble to the measure, and a bare ``?`` in a tiny balloon has a trail too
small to find -- so look at every one and write down those that are not.

The second form turns that list into a kivy-editor queue. FILE has a line for each group,
``VOLUME/PAGE:GROUP TYPE [likely|possible] [note]``, TYPE being the one it should have. A
group that has the type already is left out, and one that does not exist stops the run.

READS ONLY, but for DIR and QUEUE. The prelim directory is ``OCR_PRELIM_DIR``;
``BARKS_OCR_PRELIM_DIR`` moves it.
"""

import argparse
import json
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
from barks_fantagraphics.barks_titles import STR_TITLE_TO_ENUM
from barks_fantagraphics.comics_database import ComicsDatabase
from barks_fantagraphics.comics_helpers import get_title_from_volume_page
from barks_fantagraphics.ocr_file_paths import OCR_PRELIM_DIR
from comic_utils.pil_image_utils import load_pil_image_for_reading
from intspan import intspan
from loguru import logger
from PIL import Image, ImageDraw, ImageFont

from barks_ocr.utils.box_padding import page_image_file
from barks_ocr.utils.bubble_trails import MIN_TRAIL_SCORE, Rect, find_page_trails

GROUPS_SUFFIX = "-easyocr-gemini-prelim-groups.json"
BALLOON_TYPES = ("dialogue", "thought")

SHEET_SIZE = (1900, 1500)
TILE_GAP = 3
LABEL_HEIGHT = 13
LABEL_WIDTH = 84
TRAIL_HALF_SIDE = 85  # of the page cropped round a trail's first bubble
TRAIL_SCALE = 0.5
TAIL_CROP = (60, 25, 60, 125)  # left of, up into, right of and below the text box
TAIL_SCALE = 0.42

FOUND_LINE = re.compile(r"(\d+)/(\w+):(\d+)\s+(\w+)(?:\s+(likely|possible)\b)?\s*(.*)")
FOOT = {"thought": "a trail of bubbles", "dialogue": "a pointed tail"}


@dataclass(frozen=True)
class PageJob:
    """One page to measure."""

    volume: int
    page: str
    groups_file: Path
    image_file: Path


@dataclass(frozen=True)
class Tile:
    """One balloon to look at, already cropped."""

    kind: str  # trail or tail
    label: str
    score: float
    image: Image.Image


def _volume_dir(volume: int) -> Path:
    hits = sorted(OCR_PRELIM_DIR.glob(f"Carl Barks Vol. {volume} - *"))
    if not hits:
        msg = f"no prelim directory for volume {volume}"
        raise SystemExit(msg)
    return hits[0]


def _rect(group: dict) -> Rect:
    xs, ys = [int(p[0]) for p in group["text_box"]], [int(p[1]) for p in group["text_box"]]
    return min(xs), min(ys), max(xs), max(ys)


def page_jobs(comics_database: ComicsDatabase, volume: int) -> list[PageJob]:
    """Return the volume's pages that have groups and an image, and name any that lack one."""
    jobs, missing = [], []
    for groups_file in sorted(_volume_dir(volume).glob(f"*{GROUPS_SUFFIX}")):
        page = groups_file.name.removesuffix(GROUPS_SUFFIX)
        title, _ = get_title_from_volume_page(comics_database, volume, page)
        try:
            image_file = page_image_file(comics_database, STR_TITLE_TO_ENUM[title or ""], page)
        except (OSError, ValueError, KeyError, IndexError):
            missing.append(page)
            continue
        if image_file.exists():
            jobs.append(PageJob(volume, page, groups_file, image_file))
        else:
            missing.append(page)
    if missing:
        print(f"Vol. {volume}: NOT MEASURED, no page image: {', '.join(missing)}")
    return jobs


def measure_page(job: PageJob) -> tuple[int, Counter[str], list[Tile]]:
    """Measure one page's balloons and crop those whose foot and type disagree."""
    cv2.setNumThreads(1)  # the pages are what runs in parallel
    groups = json.loads(job.groups_file.read_text(encoding="utf-8"))["groups"]
    boxes = {gid: _rect(g) for gid, g in groups.items() if g.get("text_box")}
    balloons = {gid: box for gid, box in boxes.items() if groups[gid]["type"] in BALLOON_TYPES}
    counts = Counter(groups[gid]["type"] for gid in balloons)
    if not balloons:
        return job.volume, counts, []

    image = load_pil_image_for_reading(job.image_file).convert("RGB")
    trails = find_page_trails(np.asarray(image), balloons, list(boxes.values()))
    tiles = []
    for gid, (x0, _y0, x1, y1) in balloons.items():
        label, trail = f"{job.volume}/{job.page}:{gid}", trails.get(gid)
        has_trail = trail is not None and trail.score >= MIN_TRAIL_SCORE
        if trail and has_trail and groups[gid]["type"] == "dialogue":
            half = TRAIL_HALF_SIDE
            crop = (trail.x - half, trail.y - half, trail.x + half, trail.y + half)
            tiles.append(Tile("trail", label, trail.score, _tile(image, crop, TRAIL_SCALE, label)))
        elif not has_trail and groups[gid]["type"] == "thought":
            left, up, right, down = TAIL_CROP
            crop = (x0 - left, y1 - up, x1 + right, y1 + down)
            tiles.append(Tile("tail", label, 0.0, _tile(image, crop, TAIL_SCALE, label)))
    return job.volume, counts, tiles


def _tile(page: Image.Image, crop: Rect, scale: float, label: str) -> Image.Image:
    art = page.crop(crop)
    art = art.resize((int(art.width * scale), int(art.height * scale)), Image.Resampling.LANCZOS)
    tile = Image.new("RGB", (max(art.width, LABEL_WIDTH), art.height + LABEL_HEIGHT), "white")
    tile.paste(art, (0, LABEL_HEIGHT))
    font = ImageFont.load_default(11)
    ImageDraw.Draw(tile).text((1, 0), label, fill="red", font=font)
    return tile


def write_sheets(tiles: Iterable[Tile], kind: str, out_dir: Path) -> int:
    """Tile the crops of one kind, in the order given, and return how many sheets it took."""
    width, height = SHEET_SIZE
    sheets: list[Image.Image] = []
    x = y = row = 0
    for tile in tiles:
        if x + tile.image.width > width:
            x, y, row = 0, y + row + TILE_GAP, 0
        if not sheets or y + tile.image.height > height:
            sheets.append(Image.new("RGB", SHEET_SIZE, "gray"))
            x = y = row = 0
        sheets[-1].paste(tile.image, (x, y))
        x, row = x + tile.image.width + TILE_GAP, max(row, tile.image.height)
    for n, sheet in enumerate(sheets):
        sheet.save(out_dir / f"{kind}-{n:02d}.png")
    return len(sheets)


def scan(volumes: list[int], out_dir: Path, jobs: int) -> None:
    """Measure the volumes and write the contact sheets."""
    comics_database = ComicsDatabase()
    pages = [job for volume in volumes for job in page_jobs(comics_database, volume)]
    out_dir.mkdir(parents=True, exist_ok=True)
    if any(out_dir.iterdir()):
        msg = f"{out_dir} is not empty"
        raise SystemExit(msg)

    balloons: dict[int, Counter[str]] = {volume: Counter() for volume in volumes}
    tiles: list[Tile] = []
    with Pool(jobs) as pool:
        for volume, counts, found in pool.imap(measure_page, pages, chunksize=4):
            balloons[volume] += counts
            tiles += found

    for volume in volumes:
        n = Counter(t.kind for t in tiles if t.label.startswith(f"{volume}/"))
        print(
            f"Vol. {volume}: {balloons[volume]['dialogue']} dialogue, {n['trail']} with a possible"
            f" trail; {balloons[volume]['thought']} thought, {n['tail']} with none found"
        )
    trails = sorted((t for t in tiles if t.kind == "trail"), key=lambda t: -t.score)
    print(f"{write_sheets(trails, 'trail', out_dir)} trail sheets, likeliest first")
    tails = [t for t in tiles if t.kind == "tail"]
    print(f"{write_sheets(tails, 'tail', out_dir)} tail sheets -> {out_dir}")


def write_queue(found_file: Path, queue: Path) -> int:
    """Write the groups listed as wrongly typed as a kivy-editor queue."""
    entries: dict[tuple[int, str, int], str] = {}
    for line in found_file.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        match = FOUND_LINE.fullmatch(line.strip())
        if not match or match[4] not in BALLOON_TYPES:
            msg = f"not VOLUME/PAGE:GROUP TYPE [likely|possible] [note]: {line}"
            raise SystemExit(msg)
        volume, page, gid, wanted, odds, note = match.groups()
        groups_file = _volume_dir(int(volume)) / f"{page}{GROUPS_SUFFIX}"
        stored = json.loads(groups_file.read_text(encoding="utf-8"))["groups"][gid]["type"]
        if stored == wanted:
            print(f"{volume}/{page}:{gid} is typed {wanted} already")
            continue
        entries[int(volume), page, int(gid)] = (
            f"{volume} {page} easyocr {gid} script-type {odds or 'likely'}: stored as {stored};"
            f" the balloon's foot is {FOOT[wanted]} -- expect {wanted}{note and f' ({note})'}"
        )
    header = f"# Balloon feet checked against the art; {len(entries)} findings"
    queue.write_text(
        "\n".join([header, *(entries[key] for key in sorted(entries))]) + "\n", encoding="utf-8"
    )
    return len(entries)


def main() -> None:
    """Write the contact sheets, or the queue of what was found on them."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("volumes", nargs="?", help="volumes, as intspan: 12 or 1-14,19-31")
    parser.add_argument("--sheets", type=Path, help="write the contact sheets to this new folder")
    parser.add_argument("--jobs", type=int, default=8, help="pages measured at once")
    parser.add_argument("--found", type=Path, help="the groups that are wrongly typed")
    parser.add_argument("--queue", type=Path, help="write them to this queue file")
    args = parser.parse_args()
    logger.remove()
    logger.add(lambda m: print(m, end=""), level="ERROR")

    if args.found and args.queue:
        print(f"{write_queue(args.found, args.queue)} entries -> {args.queue}")
    elif args.volumes and args.sheets:
        scan(list(intspan(args.volumes)), args.sheets, args.jobs)
    else:
        parser.error("give VOLUMES and --sheets, or --found and --queue")


if __name__ == "__main__":
    main()
