"""The speech of every volume in one table, made from the prelim files, to search.

It is the `speech` table of the Barks data export (`barks-data export --with-speech` in
barks-compleat-reader), with the pages and titles it belongs to. The prelim files stay the
source: this is a copy, made again by itself whenever one of them has changed.

**The copy is verbatim comic dialogue and never leaves this machine.** It is kept in the
user's cache folder, outside every repo.
"""

import hashlib
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import barks_fantagraphics
from barks_fantagraphics.barks_titles import STR_TITLE_TO_ENUM
from barks_fantagraphics.comics_database import ComicsDatabase
from barks_fantagraphics.data_export.schema import Release
from barks_fantagraphics.data_export.sqlite_file import write_sqlite
from barks_fantagraphics.data_export.tables import get_tables
from barks_fantagraphics.ocr_file_paths import get_ocr_prelim_groups_json_filename
from barks_fantagraphics.speech_groupers import OcrTypes
from barks_fantagraphics.speech_speakers import NO_SPEAKER, UNKNOWN_SPEAKER
from loguru import logger

SPEECH_TABLE_FILE: Final = Path.home() / ".cache" / "barks-ocr" / "speech.sqlite"

# What `speech` refers to, and what that refers to.
_TABLE_NAMES: Final = frozenset({"issues", "titles", "volumes", "pages", "panels", "speech"})

_QUERY: Final = """
    SELECT title, coalesce(substr(submitted, 1, 4), '') AS year, volume, image, story_page, panel,
           balloon_number, speech.type, speaker, confidence, identified_by, speaker_reviewed,
           type_reviewed, text, group_id
    FROM speech JOIN pages USING (volume, image) JOIN titles USING (title)
"""


@dataclass(frozen=True, slots=True)
class Balloon:
    """One speech group: a balloon, a caption, a sign, a sound effect or a title.

    Attributes:
        title: The story or one-pager it is in.
        year: The year Barks sent that in, or 0 if it is not known.
        volume: The Fantagraphics volume.
        image: The scan's number: "040".
        story_page: The page of the story; "" for a one-pager.
        panel: The panel, from 1.
        number: Its place in the panel as read, from 1.
        type: What it is, as the prelim files have it: "sound_effect".
        speaker: The stored speaker, "unknown" where nobody could tell.
        confidence: How sure that is, or "".
        identified_by: What told us the speaker, or "".
        speaker_reviewed: Whether a person has passed the speaker.
        type_reviewed: Whether a person has passed the type.
        text: The words without markup, a word split over two lines made whole.
        group_id: Its id in the prelim file.

    """

    title: str
    year: int
    volume: int
    image: str
    story_page: str
    panel: int
    number: int
    type: str
    speaker: str
    confidence: str
    identified_by: str
    speaker_reviewed: bool
    type_reviewed: bool
    text: str
    group_id: str

    @property
    def one_line_text(self) -> str:
        """The words on one line."""
        return " ".join(self.text.split())

    @property
    def is_spoken(self) -> bool:
        """Whether it has a speaker: a character, the narrator or somebody unknown."""
        return self.speaker != NO_SPEAKER

    @property
    def reading_order(self) -> tuple[int, int, str, int, int]:
        """Sorts balloons by title, in the order Barks wrote them, and then as read."""
        return STR_TITLE_TO_ENUM[self.title], self.volume, self.image, self.panel, self.number


def _iter_source_files() -> Iterator[Path]:
    """Yield what the table is made from: the page files, and the data and code of the export."""
    database = ComicsDatabase(for_building_comics=False)
    groups_file = get_ocr_prelim_groups_json_filename("*", OcrTypes.EASYOCR)
    yield from database.get_fantagraphics_restored_ocr_prelim_root_dir().glob(f"*/{groups_file}")
    yield from database.get_fantagraphics_panel_segments_root_dir().glob("*/*.json")
    package = Path(barks_fantagraphics.__file__).parent
    yield from package.rglob("*.py")
    yield from database.get_story_titles_dir().glob("*.ini")


def _get_stamp() -> str:
    """Return a mark that is different once any file the table is made from has changed."""
    marks = []
    for file in _iter_source_files():
        stat = file.stat()
        marks.append(f"{file}\t{stat.st_mtime_ns}\t{stat.st_size}")
    return hashlib.sha256("\n".join(sorted(marks)).encode()).hexdigest()


def _is_made_from(stamp: str, table_file: Path) -> bool:
    if not table_file.is_file():
        return False
    try:
        with closing(sqlite3.connect(table_file)) as connection:
            return connection.execute("SELECT stamp FROM made_from").fetchone() == (stamp,)
    except sqlite3.DatabaseError:
        return False


def _write_table(stamp: str, table_file: Path) -> None:
    """Write the table to a folder of its own first, as two sessions may do so at once."""
    table_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tables = [
        table
        for table in get_tables(Release.PRIVATE, with_speech=True)
        if table.name in _TABLE_NAMES
    ]
    with tempfile.TemporaryDirectory(dir=table_file.parent) as folder:
        new_file = Path(folder) / table_file.name
        write_sqlite(tables, new_file)
        with closing(sqlite3.connect(new_file)) as connection:
            connection.execute("CREATE TABLE made_from (stamp TEXT NOT NULL) STRICT")
            connection.execute("INSERT INTO made_from VALUES (?)", (stamp,))
            connection.commit()
        new_file.chmod(0o600)
        new_file.replace(table_file)


def load_balloons(table_file: Path = SPEECH_TABLE_FILE) -> list[Balloon]:
    """Return every speech group of every volume, in reading order.

    The table is made first if there is none, or if a prelim file has changed since: that
    takes a few seconds.

    Args:
        table_file: Where the table is kept.

    Returns:
        The groups, title by title in the order Barks wrote them.

    Raises:
        ExportError: The prelim files break a rule of the table: a group in no panel, say.

    """
    # It logs each story it looks up.
    logger.disable("barks_fantagraphics.comics_database")
    try:
        stamp = _get_stamp()
        if not _is_made_from(stamp, table_file):
            _write_table(stamp, table_file)
    finally:
        logger.enable("barks_fantagraphics.comics_database")

    with closing(sqlite3.connect(table_file)) as connection:
        connection.row_factory = sqlite3.Row
        balloons = [_get_balloon(row) for row in connection.execute(_QUERY)]
    return sorted(balloons, key=lambda balloon: balloon.reading_order)


def _get_balloon(row: sqlite3.Row) -> Balloon:
    return Balloon(
        title=row["title"],
        year=int(row["year"] or 0),
        volume=row["volume"],
        image=row["image"],
        story_page=row["story_page"] or "",
        panel=row["panel"],
        number=row["balloon_number"],
        type=row["type"].replace(" ", "_"),
        speaker=row["speaker"] or UNKNOWN_SPEAKER,
        confidence=row["confidence"] or "",
        identified_by=row["identified_by"] or "",
        speaker_reviewed=bool(row["speaker_reviewed"]),
        type_reviewed=bool(row["type_reviewed"]),
        text=row["text"],
        group_id=row["group_id"],
    )
