# ruff: noqa: T201
"""``barks-speech``: search, count, correct and read the speech of all the volumes.

One command on one table (``utils/speech_table.py``), which is made again by itself when a
prelim file changes. Every subcommand takes the same options to choose what it works on::

    barks-speech find "square egg" --speaker Donald
    barks-speech find --speaker other: --per-name 3 --queue ~/barks-vision/others.txt
    barks-speech find --title "Lost in the Andes!" --unreviewed --confidence low,medium
    barks-speech stats --by speaker --year 1950-1955
    barks-speech replace "TEH" "THE" --volume 7            # a dry run; --write to do it
    barks-speech script --title "Lost in the Andes!"

Only ``replace --write`` changes a prelim file, and it commits nothing.

**What it prints is verbatim comic dialogue and never leaves this machine.**
"""

import codecs
import difflib
import re
from collections import defaultdict
from collections.abc import Callable
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from barks_fantagraphics.barks_titles import STR_TITLE_TO_ENUM
from barks_fantagraphics.comics_database import ComicsDatabase
from barks_fantagraphics.data_export.errors import ExportError
from barks_fantagraphics.speech_groupers import OcrTypes, get_ocr_prelim_groups_json_file
from barks_fantagraphics.speech_speakers import speaker_display_name
from intspan import ParseError, intspan

from barks_ocr.utils.speech_replace import Change, get_change, read_page, write_page
from barks_ocr.utils.speech_script import (
    FORMAT_SUFFIXES,
    RENDERERS,
    TEXT_FORMAT,
    get_file_stem,
)
from barks_ocr.utils.speech_search import (
    FOUND_ISSUE,
    QUEUE_KINDS,
    Search,
    get_queue_lines,
    get_words_pattern,
    take_sample,
)
from barks_ocr.utils.speech_table import Balloon, load_balloons
from barks_ocr.utils.vision_schema import (
    CONFIDENCE_OPTIONS,
    GROUP_TYPE_OPTIONS,
    OTHER_PREFIX,
    VISION_SPEAKER_ISSUE,
    speaker_key,
)

app = typer.Typer(
    help="Search, count, correct and read the speech of all the volumes.", no_args_is_help=True
)

DEFAULT_SHOWN = 50

VolumesOpt = Annotated[str, typer.Option("--volume", help="Volumes: 7, or 1-3,9.")]
TitleOpt = Annotated[str, typer.Option("--title", help="A story or one-pager.")]
YearsOpt = Annotated[
    str, typer.Option("--year", help="When Barks sent the story in: 1950, or 1950-1955.")
]
SpeakersOpt = Annotated[
    str,
    typer.Option(
        "--speaker",
        help='With commas: "Donald,nephews". "other:" is everyone stored as other:somebody.',
    ),
]
TypesOpt = Annotated[
    str, typer.Option("--type", help=f"With commas, of: {', '.join(GROUP_TYPE_OPTIONS)}.")
]


def _split(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


def _get_numbers(option: str, text: str) -> frozenset[int]:
    try:
        return frozenset(intspan(text))
    except ParseError as error:
        msg = f'"{text}" is not a number, or a range such as 1-3,9.'
        raise typer.BadParameter(msg, param_hint=option) from error


def _get_title(text: str) -> str:
    """Return the canonical title for what was typed, whatever its case."""
    titles = {title.casefold(): title for title in STR_TITLE_TO_ENUM}
    if title := titles.get(text.casefold()):
        return title
    near = difflib.get_close_matches(text.casefold(), titles, n=3)
    hint = f" Did you mean: {', '.join(titles[name] for name in near)}?" if near else ""
    msg = f'There is no title "{text}".{hint}'
    raise typer.BadParameter(msg, param_hint="--title")


def _get_types(text: str) -> frozenset[str]:
    types = {name.replace(" ", "_") for name in _split(text)}
    if unknown := sorted(types - set(GROUP_TYPE_OPTIONS)):
        msg = (
            f"There is no type {', '.join(unknown)}: it is one of {', '.join(GROUP_TYPE_OPTIONS)}."
        )
        raise typer.BadParameter(msg, param_hint="--type")
    return frozenset(types)


def _get_confidences(text: str) -> frozenset[str]:
    confidences = frozenset(_split(text))
    if unknown := sorted(confidences - set(CONFIDENCE_OPTIONS)):
        msg = f"There is no {', '.join(unknown)}: it is one of {', '.join(CONFIDENCE_OPTIONS)}."
        raise typer.BadParameter(msg, param_hint="--confidence")
    return confidences


def _get_speakers(text: str) -> frozenset[str]:
    return frozenset(name if name == OTHER_PREFIX else speaker_key(name) for name in _split(text))


def _get_pattern(words: str, *, is_regex: bool) -> re.Pattern[str] | None:
    if not words.strip():
        return None
    try:
        return get_words_pattern(words, is_regex=is_regex)
    except re.error as error:
        msg = f'"{words}" is not a regular expression: {error}.'
        raise typer.BadParameter(msg) from error


def _load() -> list[Balloon]:
    try:
        return load_balloons()
    except ExportError as error:
        print(f"The speech table cannot be made: {error}")
        raise typer.Exit(code=1) from error


def _find(search: Search) -> list[Balloon]:
    """Return the balloons a search finds, or stop and say what speakers there are."""
    balloons = _load()
    found = [balloon for balloon in balloons if search.matches(balloon)]
    if found or not search.speakers:
        return found

    stored = {speaker_key(balloon.speaker): balloon.speaker for balloon in balloons}
    plain = {key.removeprefix(OTHER_PREFIX) for key in stored}
    for name in sorted(search.speakers - set(stored) - plain - {OTHER_PREFIX}):
        near = [stored[key] for key in stored if name.removeprefix(OTHER_PREFIX) in key]
        hint = f" These are near: {', '.join(sorted(near)[:8])}." if near else ""
        print(f'Nobody is stored as "{name}".{hint}')
    return found


def _get_place(balloon: Balloon) -> str:
    page = f"page {balloon.story_page}, " if balloon.story_page else ""
    return f"{page}image {balloon.image}, panel {balloon.panel}"


def _print_found(balloons: list[Balloon], limit: int) -> None:
    title = None
    for balloon in balloons[:limit]:
        if balloon.title != title:
            title = balloon.title
            print(f"\n{title} ({balloon.year or 'no date'}), volume {balloon.volume}")
        who = speaker_display_name(balloon.speaker) or balloon.type.replace("_", " ")
        print(f"  {_get_place(balloon)}  {who}: {balloon.one_line_text}  [g{balloon.group_id}]")
    titles = len({balloon.title for balloon in balloons})
    print(f"\n{len(balloons):,} found in {titles:,} title(s).")
    if len(balloons) > limit:
        print(f"Only the first {limit:,} are shown: --limit 0 for all.")


def _check_queue_is_new(file: Path | None) -> None:
    """Stop if there is a queue already: it may be half worked.

    This is asked before anything else, so that a search that finds nothing cannot leave an
    old queue there to be taken for its own.
    """
    if file is not None and file.expanduser().exists():
        msg = f'"{file}" is there already: delete it first, or give another name.'
        raise typer.BadParameter(msg, param_hint="--queue")


def _write_queue(file: Path, balloons: list[Balloon], kind: str, about: str) -> None:
    file = file.expanduser()
    lines = get_queue_lines(balloons, kind, about)
    with file.open("x", encoding="utf-8") as stream:
        stream.write("\n".join(lines) + "\n")
    print(f'\nWrote "{file}".\n  uv run barks-ocr-kivy-editor -- --queue-file "{file}"')


@app.command()
def find(  # noqa: PLR0913
    words: Annotated[
        str, typer.Argument(help="Whole words, in a row, in any case. None for any words.")
    ] = "",
    is_regex: Annotated[
        bool, typer.Option("--regex", help="The words are a regular expression.")
    ] = False,
    speakers: SpeakersOpt = "",
    types: TypesOpt = "",
    title: TitleOpt = "",
    volumes: VolumesOpt = "",
    years: YearsOpt = "",
    unreviewed: Annotated[
        bool, typer.Option("--unreviewed", help="Only speakers nobody has passed.")
    ] = False,
    missing_evidence: Annotated[
        bool, typer.Option("--missing-evidence", help="Only speakers with no word of how we know.")
    ] = False,
    confidences: Annotated[
        str,
        typer.Option(
            "--confidence",
            help=f"How sure the speaker is, with commas, of: {', '.join(CONFIDENCE_OPTIONS)}.",
        ),
    ] = "",
    per_name: Annotated[
        int, typer.Option("--per-name", min=0, help="A sample: so many of each speaker.")
    ] = 0,
    per_title: Annotated[
        int, typer.Option("--per-title", min=0, help="A sample: so many of each title.")
    ] = 0,
    limit: Annotated[
        int, typer.Option("--limit", min=0, help="Show at most so many. 0 for all.")
    ] = DEFAULT_SHOWN,
    queue: Annotated[
        Path | None, typer.Option("--queue", help="Write all of them to a new queue file.")
    ] = None,
    queue_kind: Annotated[
        str,
        typer.Option(
            "--queue-kind",
            help=f"What the queue is for, of: {', '.join(QUEUE_KINDS)}. If not given, it is for"
            " the speakers when they were chosen by their review, evidence or confidence.",
        ),
    ] = "",
) -> None:
    """Find balloons by their words, speaker, type, title or year."""
    _check_queue_is_new(queue)
    if not queue_kind:
        is_of_speakers = unreviewed or missing_evidence or bool(confidences)
        queue_kind = VISION_SPEAKER_ISSUE if is_of_speakers else FOUND_ISSUE
    if queue_kind not in QUEUE_KINDS:
        msg = f"It is one of: {', '.join(QUEUE_KINDS)}."
        raise typer.BadParameter(msg, param_hint="--queue-kind")
    search = Search(
        pattern=_get_pattern(words, is_regex=is_regex),
        speakers=_get_speakers(speakers),
        types=_get_types(types),
        titles=frozenset({_get_title(title)} if title else ()),
        volumes=_get_numbers("--volume", volumes),
        years=_get_numbers("--year", years),
        confidences=_get_confidences(confidences),
        unreviewed=unreviewed,
        missing_evidence=missing_evidence,
    )
    found = _find(search)
    if per_name:
        found = take_sample(found, lambda balloon: balloon.speaker, per_name)
    if per_title:
        found = take_sample(found, lambda balloon: balloon.title, per_title)

    _print_found(found, limit or len(found))
    if not found:
        raise typer.Exit(code=1)
    if queue:
        given = {"speaker": speakers, "type": types, "title": title, "volume": volumes}
        given |= {"year": years, "words": "given" if words else ""}
        about = ", ".join(f"{name} {value}" for name, value in given.items() if value)
        _write_queue(queue, found, queue_kind, f"found by {about or 'nothing in particular'}")


class By(StrEnum):
    """What `stats` can count by."""

    SPEAKER = "speaker"
    TYPE = "type"
    TITLE = "title"
    VOLUME = "volume"
    YEAR = "year"


_GET_GROUP: dict[By, Callable[[Balloon], str]] = {
    By.SPEAKER: lambda balloon: balloon.speaker,
    By.TYPE: lambda balloon: balloon.type,
    By.TITLE: lambda balloon: balloon.title,
    By.VOLUME: lambda balloon: f"{balloon.volume:>2}",
    By.YEAR: lambda balloon: str(balloon.year or "no date"),
}
# These have an order of their own; the others go by how many there are.
_IN_THEIR_ORDER = frozenset({By.TITLE, By.VOLUME, By.YEAR})


def _get_word_count(balloon: Balloon) -> int:
    return len(balloon.text.split())


def _print_stats(balloons: list[Balloon], by: By, limit: int) -> None:
    groups: defaultdict[str, list[Balloon]] = defaultdict(list)
    for balloon in balloons:
        groups[_GET_GROUP[by](balloon)].append(balloon)
    names = list(groups)
    if by == By.YEAR:
        names.sort()
    elif by == By.VOLUME:
        names.sort(key=int)
    elif by not in _IN_THEIR_ORDER:
        names.sort(key=lambda name: (-len(groups[name]), name))

    shown = names[: limit or len(names)]
    width = max((len(name) for name in shown), default=0)
    print(f"{'':{width}}  {'balloons':>8}  {'words':>7}  {'pages':>5}  {'to review':>9}")
    for name in [*shown, "all"]:
        group = balloons if name == "all" else groups[name]
        words = sum(map(_get_word_count, group))
        pages = len({(balloon.volume, balloon.image) for balloon in group})
        unreviewed = sum(not balloon.speaker_reviewed for balloon in group)
        print(f"{name:{width}}  {len(group):>8,}  {words:>7,}  {pages:>5,}  {unreviewed:>9,}")
    if len(shown) < len(names):
        print(f"Only {len(shown):,} of {len(names):,} are shown: --limit 0 for all.")


@app.command()
def stats(  # noqa: PLR0913
    by: Annotated[By, typer.Option("--by", help="What to count by.")] = By.SPEAKER,
    speakers: SpeakersOpt = "",
    types: TypesOpt = "",
    title: TitleOpt = "",
    volumes: VolumesOpt = "",
    years: YearsOpt = "",
    limit: Annotated[
        int, typer.Option("--limit", min=0, help="Show at most so many. 0 for all.")
    ] = DEFAULT_SHOWN,
) -> None:
    """Count balloons, words and pages, by speaker, type, title, volume or year."""
    search = Search(
        speakers=_get_speakers(speakers),
        types=_get_types(types),
        titles=frozenset({_get_title(title)} if title else ()),
        volumes=_get_numbers("--volume", volumes),
        years=_get_numbers("--year", years),
    )
    found = _find(search)
    if not found:
        print("There is nothing to count.")
        raise typer.Exit(code=1)
    _print_stats(found, by, limit)


def _show(text: str) -> str:
    return text.replace("\n", " / ")


def _replace_on_page(
    file: Path, balloons: list[Balloon], pattern: re.Pattern[str], new: str, *, write: bool
) -> list[tuple[Balloon, Change]]:
    """Return the balloons with the words and what becomes of each, and save if told to."""
    page = read_page(file)
    changes: list[tuple[Balloon, Change]] = []
    for balloon in balloons:
        group = page["groups"][balloon.group_id]
        change = get_change(group["ai_text"], pattern, new)
        if change is None:
            continue
        changes.append((balloon, change))
        print(f"volume {balloon.volume}, {_get_place(balloon)}  [g{balloon.group_id}]")
        print(f"  - {_show(change.before)}")
        if change.refusal:
            print(f"  ! left as it is: {change.refusal}")
        else:
            print(f"  + {_show(change.after)}")
            group["ai_text"] = change.after
    if write and any(change.refusal is None for _, change in changes):
        write_page(file, page)
    return changes


@app.command()
def replace(  # noqa: PLR0913
    old: Annotated[str, typer.Argument(help="The words to replace, in just this case.")],
    new: Annotated[str, typer.Argument(help=r"The words to put there. \n is a line break.")],
    is_regex: Annotated[
        bool,
        typer.Option("--regex", help=r"OLD is a regular expression; NEW can have \1 and so on."),
    ] = False,
    write: Annotated[
        bool, typer.Option("--write", help="Do it. Without this, only show what it would do.")
    ] = False,
    speakers: SpeakersOpt = "",
    types: TypesOpt = "",
    title: TitleOpt = "",
    volumes: VolumesOpt = "",
    queue: Annotated[
        Path | None,
        typer.Option("--queue", help="Write those it leaves for the editor to a new queue file."),
    ] = None,
) -> None:
    r"""Replace words in the prelim files: a dry run, unless told to write.

    OLD can be a part of a word, and NEW can be empty. In both, \n is a line break.
    """
    _check_queue_is_new(queue)
    if not old:
        msg = "Give the words to replace."
        raise typer.BadParameter(msg, param_hint="OLD")
    if is_regex:
        # A `\1` is left for `re.sub` to read, but it does not know `\u2014`.
        new = _unescape(new)
        try:
            pattern = re.compile(old)
            pattern.sub(new, "")
        except (re.error, IndexError) as error:
            msg = f"That is not a regular expression and what to put for it: {error}."
            raise typer.BadParameter(msg) from error
    else:
        pattern = re.compile(re.escape(_unescape(old)))
        # `re.sub` reads a backslash as the start of something.
        new = _unescape(new).replace("\\", r"\\")

    search = Search(
        speakers=_get_speakers(speakers),
        types=_get_types(types),
        titles=frozenset({_get_title(title)} if title else ()),
        volumes=_get_numbers("--volume", volumes),
    )
    pages: defaultdict[tuple[int, str], list[Balloon]] = defaultdict(list)
    for balloon in _find(search):
        pages[balloon.volume, balloon.image].append(balloon)

    database = ComicsDatabase(for_building_comics=False)
    changed: list[Balloon] = []
    left: list[Balloon] = []
    for (volume, image), balloons in pages.items():
        file = get_ocr_prelim_groups_json_file(database, volume, image, OcrTypes.EASYOCR)
        for balloon, change in _replace_on_page(file, balloons, pattern, new, write=write):
            (left if change.refusal else changed).append(balloon)

    done = "changed" if write else "would change (a dry run: --write to do it)"
    where = f", in volume(s) {intspan(b.volume for b in changed)}" if changed else ""
    print(f"\n{len(changed):,} balloon(s) {done}{where}.")
    if left:
        print(f"{len(left):,} left as they are, to be done in the editor.")
        if queue:
            _write_queue(queue, left, FOUND_ISSUE, "left by replace")
    if write and changed:
        print("Nothing is committed: look at the difference first, then one volume a commit.")


def _unescape(text: str) -> str:
    r"""Return typed text with \n, \t and \u2014 made what they stand for."""
    return re.sub(
        r"\\(?:n|t|u[0-9a-fA-F]{4})",
        lambda match: codecs.decode(match[0], "unicode_escape"),
        text,
    )


@app.command()
def script(
    title: TitleOpt = "",
    volumes: VolumesOpt = "",
    years: YearsOpt = "",
    out_dir: Annotated[
        Path | None, typer.Option("--out-dir", "-o", help="Write a file for each title here.")
    ] = None,
    out_format: Annotated[
        str, typer.Option("--format", "-f", help=f"One of: {', '.join(FORMAT_SUFFIXES)}.")
    ] = TEXT_FORMAT,
) -> None:
    """Write whole stories as scripts, in the order they are read."""
    if out_format not in FORMAT_SUFFIXES:
        msg = f"It is one of: {', '.join(FORMAT_SUFFIXES)}."
        raise typer.BadParameter(msg, param_hint="--format")
    if not (title or volumes or years):
        msg = "Say which, with --title, --volume or --year."
        raise typer.BadParameter(msg)
    search = Search(
        titles=frozenset({_get_title(title)} if title else ()),
        volumes=_get_numbers("--volume", volumes),
        years=_get_numbers("--year", years),
    )
    stories: defaultdict[str, list[Balloon]] = defaultdict(list)
    for balloon in _find(search):
        stories[balloon.title].append(balloon)
    if not stories:
        print("There is no speech in that.")
        raise typer.Exit(code=1)

    if out_dir:
        out_dir = out_dir.expanduser()
        out_dir.mkdir(parents=True, exist_ok=True)
    for name, balloons in stories.items():
        text = RENDERERS[out_format](name, balloons)
        if out_dir:
            file = out_dir / (get_file_stem(name) + FORMAT_SUFFIXES[out_format])
            file.write_text(text, encoding="utf-8")
        else:
            print(text)
    if out_dir:
        print(f'Wrote {len(stories):,} script(s) to "{out_dir}".')


if __name__ == "__main__":
    app()
