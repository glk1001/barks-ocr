# ruff: noqa: INP001 -- a standalone script, not a package module.
"""Show every volume against every check: what stands between each one and *finished*.

    uv run --offline python scripts/vision/speech_grid.py            # all 31, half a minute
    uv run --offline python scripts/vision/speech_grid.py 12-14
    uv run --offline python scripts/vision/speech_grid.py --due script
    uv run --offline python scripts/vision/speech_grid.py 14 --record bold --note "TEXT"

A volume is finished when nothing fails, no warning is unanswered, and every page has been
read against the art as it is now.

THE CHECKS are ``volume_audit.py``'s, run again each time. A number is how many findings are
open, red when one of them fails the volume. ``?N`` is pages the check could not judge, so
that finding nothing there means nothing. A check with neither, in any volume shown, has no
column and is named below the grid. For the findings themselves, run ``volume_audit.py``.

THE READINGS take a person or a model hours and cannot be run again, so ``speech-reads.txt``
records them:

  text-only read    each story read as a script, without the art (docs/script-read-brief.md)
  bold              ``bold_check.py``, every sheet looked at
  balloon type      ``bubble_trails.py``, every sheet looked at
  read against art  ``art_read.py``: every balloon read from the art, and then compared

``N old`` is pages where what that reading looks at has changed since, ``N new`` is pages it
never took in, and ``never`` is all of them. The vision pass is not counted as a reading
against the art: it did not compare the bold, and thousands of groups have changed since.

``--due`` lists the pages that a reading is due on, and runs no check.

``--record`` adds a line for a reading just finished, at the speech repo's last commit. That
is the only thing here that writes.
"""

import argparse
from collections import Counter
from dataclasses import dataclass
from multiprocessing import Pool
from pathlib import Path

import volume_audit
from barks_fantagraphics.comics_database import ComicsDatabase
from barks_fantagraphics.ocr_file_paths import OCR_PRELIM_DIR
from barks_fantagraphics.speech_groupers import SpeechGroups
from intspan import intspan
from loguru import logger
from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text
from volume_audit import CHECKS, FAIL, GATE, VolumeAudit

from barks_ocr.utils.speech_reads import (
    ALL_PAGES,
    READINGS,
    READS_FILE,
    ReadRecord,
    ReadState,
    get_commit_to_record,
    get_read_states,
    load_read_records,
)

ALL_VOLUMES = "1-31"
CLEAN = "·"
# Not run here: it opens every page image. `volume_audit.py --padding` does it.
NOT_RUN = "padding"
MIN_WIDTH = 160  # when the output is a file, which has no width of its own


@dataclass(frozen=True)
class Row:
    """One volume: what its audit found, and how far its readings hold."""

    audit: VolumeAudit
    reads: dict[str, ReadState]

    def open_findings(self) -> Counter[str]:
        """Return how many findings each check has."""
        return Counter(finding.check for finding in self.audit.findings)

    def not_judged(self) -> Counter[str]:
        """Return how many pages each check could not judge."""
        return Counter(skip.check for skip in self.audit.not_judged)

    def is_finished(self) -> bool:
        """Return whether nothing is open and every page is read against the art as it is."""
        return bool(self.audit.groups) and not self.audit.findings and self.reads["art"].is_done()


class _Worker:
    """What one process needs to audit a volume, made once."""

    def __init__(self) -> None:
        logger.remove()
        self._comics_database = ComicsDatabase()
        self._speech_groups = SpeechGroups(self._comics_database)
        self._ocr = volume_audit.OcrChecks(self._comics_database, padding=False)
        self._rare = volume_audit.RareWords()
        self._records = load_read_records()

    def get_row(self, volume: int) -> Row:
        """Return the volume's row."""
        audit = volume_audit.audit_volume(
            self._comics_database, self._speech_groups, self._ocr, self._rare, volume
        )
        return Row(audit, get_reads(volume, self._records))


_workers: list[_Worker] = []  # in a pool's process, its one worker


def _start_worker() -> None:
    _workers.append(_Worker())


def _get_row(volume: int) -> Row:
    return _workers[0].get_row(volume)


def get_reads(volume: int, records: list[ReadRecord]) -> dict[str, ReadState]:
    """Return how far each reading of the volume still holds."""
    folder = get_folder(volume)
    return get_read_states(folder.parent, folder.name, volume, records)


def get_folder(volume: int) -> Path:
    """Return the volume's folder of the speech repo, or stop if it has none."""
    folders = list(Path(OCR_PRELIM_DIR).glob(f"Carl Barks Vol. {volume} - *"))
    if len(folders) != 1:
        msg = f"Vol. {volume} has {len(folders)} folders in {OCR_PRELIM_DIR}"
        raise SystemExit(msg)
    return folders[0]


def check_cell(key: str, found: int, skipped: int) -> Text:
    """Return a check's cell: its open findings, and the pages it could not judge."""
    cell = Text(str(found), "bold red" if GATE[key] == FAIL else "yellow") if found else Text()
    if skipped:
        cell.append(f"{' ' if found else ''}?{skipped}", "cyan")
    return cell or Text(CLEAN, "dim")


def read_cell(state: ReadState) -> Text:
    """Return a reading's cell: done, never done, or how many pages are due again."""
    if state.is_done():
        return Text(CLEAN, "dim")
    if not state.current and not state.changed:
        return Text("never", "magenta")
    due = [(state.changed, "old"), (state.unread, "new")]
    return Text(" ".join(f"{len(pages)} {word}" for pages, word in due if pages), "yellow")


def print_grid(rows: list[Row], console: Console) -> None:
    """Print the grid, then what has no column in it."""
    found = {row.audit.volume: row.open_findings() for row in rows}
    skipped = {row.audit.volume: row.not_judged() for row in rows}
    totals, skips = Counter[str](), Counter[str]()
    for row in rows:
        totals += found[row.audit.volume]
        skips += skipped[row.audit.volume]
    shown = [(key, label) for key, label, _ in CHECKS if totals[key] or skips[key]]
    clean = [label for key, label, _ in CHECKS if key != NOT_RUN and (key, label) not in shown]

    table = Table(header_style="bold", box=box.SIMPLE_HEAD, padding=(0, 1, 0, 0))
    labels = ["Vol.", "pages", "open"]
    labels += [label for _, label in shown] + [reading.label for reading in READINGS.values()]
    for label in (*labels, "finished"):
        stacked = label.replace(" ", "\n").replace("-", "-\n")
        table.add_column(stacked, justify="right", vertical="bottom", no_wrap=True)
    for row in rows:
        audit = row.audit
        table.add_row(
            str(audit.volume),
            str(audit.pages),
            str(len(audit.findings)),
            *(
                check_cell(key, found[audit.volume][key], skipped[audit.volume][key])
                for key, _ in shown
            ),
            *(read_cell(row.reads[key]) for key in READINGS),
            Text("yes", "bold green") if row.is_finished() else Text("no", "dim"),
        )
    table.add_section()
    table.add_row(
        "all",
        str(sum(row.audit.pages for row in rows)),
        str(sum(totals.values())),
        *(check_cell(key, totals[key], skips[key]) for key, _ in shown),
        *(f"{sum(row.reads[key].is_done() for row in rows)}/{len(rows)}" for key in READINGS),
        f"{sum(row.is_finished() for row in rows)}/{len(rows)}",
    )
    console.print(table)
    console.print(f"Nothing open in any volume: {', '.join(clean)}.")
    console.print(f"Not run: {NOT_RUN} (volume_audit.py --padding).")
    console.print(f"{CLEAN} clean   ?N not judged   N old: changed since   N new: not read")


def print_due(reading: str, volumes: list[int], console: Console) -> None:
    """Print the pages a reading is due on, changed since it or never read."""
    records = load_read_records()
    for volume in volumes:
        state = get_reads(volume, records)[reading]
        if state.is_done():
            continue
        if not state.current and not state.changed:
            console.print(f"Vol. {volume}: never read")
            continue
        for why, pages in (("changed", state.changed), ("not read", state.unread)):
            if pages:
                console.print(f"Vol. {volume}, {why}: {' '.join(pages)}", highlight=False)


def record(reading: str, volumes: list[int], pages: str, note: str) -> None:
    """Add a line to the record for each volume, at the speech repo's last commit."""
    lines = []
    for volume in volumes:
        folder = get_folder(volume)
        try:
            commit = get_commit_to_record(folder.parent, folder.name)
        except ValueError as e:
            raise SystemExit(str(e)) from e
        lines.append(f"{reading} {volume} {pages} {commit}" + (f"  # {note}" if note else ""))
    with READS_FILE.open("a", encoding="utf-8") as f:
        f.writelines(f"{line}\n" for line in lines)
    Console().print("\n".join(lines), markup=False, highlight=False)


def main() -> None:
    """Print the grid, or record a reading."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("volumes", nargs="?", default=ALL_VOLUMES, help="as intspan: 12 or 1-24")
    parser.add_argument("--jobs", type=int, default=8, help="processes to run")
    parser.add_argument("--due", choices=READINGS, help="list the pages this reading is due on")
    parser.add_argument("--record", choices=READINGS, help="record this reading as just done")
    parser.add_argument("--pages", default=ALL_PAGES, help="with --record: the pages read")
    parser.add_argument("--note", default="", help="with --record: who or what read it")
    args = parser.parse_args()
    volumes = list(intspan(args.volumes))
    if args.record:
        record(args.record, volumes, args.pages, args.note)
        return
    if args.due:
        print_due(args.due, volumes, Console())
        return
    with Pool(min(args.jobs, len(volumes)), _start_worker) as pool:
        rows = pool.map(_get_row, volumes, chunksize=1)
    console = Console()
    print_grid(rows, console if console.is_terminal else Console(width=MIN_WIDTH))


if __name__ == "__main__":
    main()
