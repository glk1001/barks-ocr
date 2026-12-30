"""The readings no program can repeat: what was read, when, and what has changed since.

A quick check is run again each time, so nothing need remember it. A reading that takes a
person or a model hours cannot be, and until now the only trace of one was a commit message
in the speech repo. ``READS_FILE`` names, for each reading, the commit of that repo it left
behind. Git then has the page as it was read, and a page is due again only when what THAT
reading looked at is different now: new dashes do not undo a check of the bold.
"""

import hashlib
import json
import subprocess
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from barks_fantagraphics.speech_markup import strip_markup
from intspan import intspan

from barks_ocr.utils.vision_schema import OTHER_PREFIX, SPEAKER_KEY, TYPE_KEY

READS_FILE = Path(__file__).parents[3] / "scripts" / "vision" / "speech-reads.txt"
GROUPS_SUFFIX = "-easyocr-gemini-prelim-groups.json"
ALL_PAGES = "all"

_BALLOON_TYPES = ("dialogue", "thought")  # the types with a foot to look at
_WEIGHED_TYPES = ("dialogue", "narration", "thought")


def _letters(text: str) -> str:
    return "".join(c for c in strip_markup(text) if c.isalnum()).upper()


def _bold_letters(text: str) -> tuple[tuple[str, str], ...]:
    # Alternate runs of plain and bold, each as its letters alone.
    runs = []
    for i, part in enumerate(text.split("[b]")):
        bold, closed, plain = part.partition("[/b]")
        if i == 0 and not closed:
            bold, plain = "", part
        runs += [("b", _letters(bold)), ("", _letters(plain))]
    return tuple(run for run in runs if run[1])


def _speaker(group: dict) -> str:
    return (group.get(SPEAKER_KEY) or "").removeprefix(OTHER_PREFIX).strip().casefold()


def _is_same_script(old: list[dict], new: list[dict], renames: dict[str, str]) -> bool:
    # Who says what, in what order. Punctuation is not heard.
    def lines(groups: list[dict]) -> list[tuple[str, str]]:
        return [(_letters(group.get("ai_text") or ""), _speaker(group)) for group in groups]

    was = [(text, renames.get(speaker, speaker)) for text, speaker in lines(old)]
    return was == lines(new)


def _is_same_bold(old: list[dict], new: list[dict], renames: dict[str, str]) -> bool:
    # In any order. `bold_check.py` measures these types and no other.
    del renames

    def words(groups: list[dict]) -> Counter[tuple[tuple[str, str], ...]]:
        return Counter(
            _bold_letters(group.get("ai_text") or "")
            for group in groups
            if group.get(TYPE_KEY) in _WEIGHED_TYPES
        )

    return words(old) == words(new)


def _is_same_foot(old: list[dict], new: list[dict], renames: dict[str, str]) -> bool:
    # A balloon with new words has the foot it had. A sound retyped as speech was judged
    # by its words, and mostly has no balloon. One taken away leaves nothing to look at.
    del renames

    def balloons(groups: list[dict]) -> Counter[tuple[str, str]]:
        return Counter(
            (_letters(group.get("ai_text") or ""), group[TYPE_KEY])
            for group in groups
            if group.get(TYPE_KEY) in _BALLOON_TYPES
        )

    retyped = {
        _letters(group.get("ai_text") or "")
        for group in old
        if group.get(TYPE_KEY) not in _BALLOON_TYPES
    }
    was, now = balloons(old), balloons(new)
    gone = Counter(balloon_type for _, balloon_type in (was - now).elements())
    come = Counter(
        balloon_type for text, balloon_type in (now - was).elements() if text not in retyped
    )
    return not come - gone


def _is_same_art(old: list[dict], new: list[dict], renames: dict[str, str]) -> bool:
    def views(groups: list[dict], names: dict[str, str]) -> list[tuple[object, ...]]:
        return [
            (
                " ".join((group.get("ai_text") or "").split()),
                group.get(TYPE_KEY),
                names.get(_speaker(group), _speaker(group)),
                group.get("panel_num"),
            )
            for group in groups
        ]

    return views(old, renames) == views(new, {})


@dataclass(frozen=True)
class Reading:
    """One kind of reading, and whether a page is still what it read.

    ``is_same`` takes the page's groups then, its groups now, and the speakers the volume has
    renamed throughout.
    """

    label: str
    is_same: Callable[[list[dict], list[dict], dict[str, str]], bool]


READINGS: dict[str, Reading] = {
    "script": Reading("text-only read", _is_same_script),
    "bold": Reading("bold", _is_same_bold),
    "foot": Reading("balloon type", _is_same_foot),
    "art": Reading("read against art", _is_same_art),
}


@dataclass(frozen=True)
class ReadRecord:
    """One reading of a volume, or of some of its pages."""

    reading: str
    volume: int
    pages: frozenset[int] | None  # None: every page the volume had then
    commit: str

    def covers(self, page: str) -> bool:
        """Return whether this reading took in *page*."""
        return self.pages is None or int(page) in self.pages


@dataclass(frozen=True)
class ReadState:
    """How far one reading of a volume still holds."""

    current: int
    changed: tuple[str, ...]  # read, and different since
    unread: tuple[str, ...]

    def is_done(self) -> bool:
        """Return whether every page has been read as it is now."""
        return self.current > 0 and not self.changed and not self.unread


def load_read_records(path: Path = READS_FILE) -> list[ReadRecord]:
    """Return the readings on record, oldest first, as the file has them.

    Args:
        path: The list, one ``<reading> <volume> <pages> <commit>`` a line, ``pages`` being
            a span or ``all``. ``#`` starts a comment.

    Returns:
        The records.

    Raises:
        ValueError: A line is not a reading this module knows.

    """
    records = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        fields = line.partition("#")[0].split()
        if not fields:
            continue
        try:
            reading, volume, pages, commit = fields
            span = None if pages == ALL_PAGES else frozenset(intspan(pages))
            record = ReadRecord(reading, int(volume), span, commit)
        except ValueError as e:
            msg = f"{path.name}:{number}: not '<reading> <volume> <pages> <commit>': {line!r}"
            raise ValueError(msg) from e
        if reading not in READINGS:
            msg = f"{path.name}:{number}: no reading is called {reading!r}"
            raise ValueError(msg)
        records.append(record)
    return records


def _git(repo: Path, *args: str, stdin: str | None = None) -> bytes:
    return subprocess.run(  # noqa: S603
        ["git", "-C", str(repo), *args],  # noqa: S607
        input=None if stdin is None else stdin.encode(),
        capture_output=True,
        check=True,
    ).stdout


def _blobs_at(repo: Path, commit: str, folder: str) -> dict[str, str]:
    # Page -> the id of its groups file at that commit.
    listing = _git(repo, "ls-tree", "-z", commit, "--", f"{folder}/").decode()
    blobs = {}
    for entry in listing.split("\0")[:-1]:
        head, _, name = entry.partition("\t")
        if name.endswith(GROUPS_SUFFIX):
            blobs[Path(name).name.removesuffix(GROUPS_SUFFIX)] = head.split()[2]
    return blobs


def _read_blobs(repo: Path, blobs: Iterable[str]) -> dict[str, dict]:
    wanted = sorted(set(blobs))
    out = _git(repo, "cat-file", "--batch", stdin="".join(f"{blob}\n" for blob in wanted))
    contents, at = {}, 0
    for blob in wanted:
        end = out.index(b"\n", at)
        size = int(out[at:end].split()[2])
        contents[blob] = json.loads(out[end + 1 : end + 1 + size])
        at = end + size + 2
    return contents


def _blob_id(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data, usedforsecurity=False).hexdigest()


def _groups(page_json: dict) -> list[dict]:
    groups = page_json.get("groups", {})
    return [groups[gid] for gid in sorted(groups, key=int)]


def _get_renames(pages: list[tuple[list[dict], list[dict]]], names_now: set[str]) -> dict[str, str]:
    # The names a volume gave up for one new one, wherever they stood: `Foxy Pete` for
    # `Black Pete`. That is not a line given to somebody else, which the reading would mind.
    # The pages are those read at one commit: one read again since has the new name already.
    before = {_speaker(group) for old, _ in pages for group in old}
    became = defaultdict(set)
    for old, new in pages:
        by_text = {_letters(group.get("ai_text") or ""): _speaker(group) for group in new}
        for group in old:
            text = _letters(group.get("ai_text") or "")
            if text in by_text:
                became[_speaker(group)].add(by_text[text])
    return {
        name: next(iter(new_names))
        for name, new_names in became.items()
        if name not in names_now and len(new_names) == 1 and not new_names & before
    }


def get_read_states(
    repo: Path, folder: str, volume: int, records: list[ReadRecord]
) -> dict[str, ReadState]:
    """Return how far each reading of a volume still holds.

    Args:
        repo: The speech repo.
        folder: The volume's folder in it.
        volume: The volume.
        records: Every reading on record; a page counts from the last that took it in.

    Returns:
        The state of each reading, by its key in ``READINGS``.

    """
    now = {
        file.name.removesuffix(GROUPS_SUFFIX): file.read_bytes()
        for file in sorted((repo / folder).glob(f"*{GROUPS_SUFFIX}"))
    }
    ids = {page: _blob_id(data) for page, data in now.items()}
    mine = [record for record in records if record.volume == volume]
    at = {commit: _blobs_at(repo, commit, folder) for commit in {r.commit for r in mine}}

    was: dict[tuple[str, str], str] = {}  # (reading, page) -> the file it was read in
    read_at: dict[tuple[str, str], str] = {}  # and the commit
    for record in mine:
        for page, blob in at[record.commit].items():
            if page in now and record.covers(page):
                was[record.reading, page] = blob
                read_at[record.reading, page] = record.commit
    old = _read_blobs(repo, (blob for (_, page), blob in was.items() if blob != ids[page]))

    groups_now = {page: _groups(json.loads(data)) for page, data in now.items()}
    names_now = {_speaker(group) for groups in groups_now.values() for group in groups}
    states = {}
    for key, reading in READINGS.items():
        then = {
            page: groups if was[key, page] == ids[page] else _groups(old[was[key, page]])
            for page, groups in groups_now.items()
            if (key, page) in was
        }
        read_together = defaultdict(list)
        for page, groups in then.items():
            read_together[read_at[key, page]].append((groups, groups_now[page]))
        renames = {
            commit: _get_renames(pages, names_now) for commit, pages in read_together.items()
        }
        changed = [
            page
            for page, groups in then.items()
            if not reading.is_same(groups, groups_now[page], renames[read_at[key, page]])
        ]
        unread = [page for page in now if page not in then]
        states[key] = ReadState(len(then) - len(changed), tuple(changed), tuple(unread))
    return states


def get_commit_to_record(repo: Path, folder: str) -> str:
    """Return the commit a reading of the volume just finished should be recorded at.

    Args:
        repo: The speech repo.
        folder: The volume's folder in it.

    Returns:
        The last commit, abbreviated.

    Raises:
        ValueError: The folder has changes not yet committed, which no commit has.

    """
    if _git(repo, "status", "--porcelain", "--", f"{folder}/"):
        msg = f"{folder} has changes that are not committed: commit them, then record the reading"
        raise ValueError(msg)
    return _git(repo, "rev-parse", "--short=9", "HEAD").decode().strip()
