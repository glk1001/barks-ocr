# ruff: noqa: INP001, T201 -- a standalone script, not a package module, and printing
# what it would change is the whole point of running it.
"""Write each story's tagged cast bare, in speakers and page captures; dry run by default.

    uv run --offline python scripts/vision/unwrap_cast_speakers.py --report <file>
    uv run --offline python scripts/vision/unwrap_cast_speakers.py --report <file> --write
    ... --renames scripts/vision/speaker-renames.tsv       # also the per-story renames

WHY THIS EXISTS. A story-cast name is stored bare (ruled 2026-10-07): `Gus Goose`,
never `other:Gus Goose`. The editor and `vision_apply` write it that way through
`normalize_speaker`, but only for names the database tagged at the time. When the
reader repo adds character tags (375 of them on 2026-12-26, barks-compleat-reader
c0cc0c90), every line already written behind `other:` for those characters is left
non-canonical at once, and `barks-ocr-speaker-census` lists it under "Not in
canonical form". This brings the corpus back into line, by the census's own rule:
each value becomes `normalize_speaker(value, story_characters(title))`, judged
against the cast of the story that owns the page, so a bare `Butch` can only come
from a story whose tags have that Butch.

What it changes: the `speaker` of each groups file's groups, and the `characters`
list of each page capture, on every page a title owns (the prelim root honours
`BARKS_OCR_PRELIM_DIR`). What it leaves alone: `speaker_was`, which is the pass's
original answer and is kept as written for provenance; every review stamp and date,
because rewriting a spelling is not a review; a capture's `setting`, whose
`other:` is a place, not a person.

RENAMES. A name stored behind `other:` that the tags call something else (Foxy Pete
is Black Pete in Frozen Gold) is not an unwrap, and `normalize_speaker` does not make
it. `--renames` takes a table of them (`speaker-renames.tsv` beside this script), each
row good in ONE story, because one stored name can be different characters in
different stories. The table is refused whole if a story is unknown, a row repeats,
an old value is not an `other:` name, or a new name is not in its story's tagged
cast. The report also lists each row that matched nothing, and every other story
where an old value still occurs, which the table leaves alone.

Safety, checked on every file before anything is written:
  * a file it would change round-trips -- a groups file as `json.dumps(indent=4)`
    with no trailing newline, a capture as `json.dumps(indent=2,
    ensure_ascii=False)` with one -- so a one-name edit cannot reformat it. A
    mis-formatted file with nothing to change is not its business: two captures
    were found written at indent=4 (Vol. 2 159, Vol. 8 185, 2026-12-26);
  * after the edit, the file differs from before in those two fields and nowhere
    else;
  * a page is judged only as part of a title that owns it (`title_pages`): the raw
    page walk reaches past a story into its neighbours -- Sheriff of Bullet Valley
    comes back with three one-pagers' pages -- and would judge them against the
    wrong cast. The one-pagers are walked too, since the story list leaves them out;
  * no file is claimed by two titles, whose casts could disagree;
  * every row of a rename table checks out against the tags, as above.
Any failure aborts the whole run with nothing written. Git is the backup: commit
the result one volume at a time, and stage explicit paths, never a glob.
"""

import copy
import json
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from barks_fantagraphics.barks_titles import ENUM_TO_STR_TITLE, STR_TITLE_TO_ENUM
from barks_fantagraphics.comic_book_info import ONE_PAGERS
from barks_fantagraphics.comics_database import ComicsDatabase
from barks_fantagraphics.ocr_file_paths import OCR_PRELIM_DIR
from barks_fantagraphics.speech_groupers import OcrTypes, SpeechGroups

from barks_ocr.utils.story_cast import story_characters
from barks_ocr.utils.title_selection import resolve_titles, title_pages
from barks_ocr.utils.vision_schema import OTHER_PREFIX, ROSTER, SPEAKER_KEY, normalize_speaker

CHARACTERS_KEY = "characters"
CAPTURE_SUFFIX = "-page-capture.json"
GROUPS_GLOB = "*/*-easyocr-gemini-prelim-groups.json"


@dataclass
class Plan:
    """What a run would write, and anything that makes it unsafe."""

    writes: dict[Path, str] = field(default_factory=dict)
    report: list[str] = field(default_factory=list)
    by_volume: Counter[int] = field(default_factory=Counter)
    files_by_volume: dict[int, set[Path]] = field(default_factory=lambda: defaultdict(set))
    kinds: Counter[str] = field(default_factory=Counter)
    owner: dict[Path, str] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    # How often each rename row's old value was seen, per story, applied or not.
    seen: Counter[tuple[str, str]] = field(default_factory=Counter)
    # Titles whose pages could not be resolved, and so were not walked.
    unresolved: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Story:
    """What a name is judged against: the story's tagged cast and its own renames."""

    title: str
    cast: frozenset[str]
    renames: dict[str, str]


def _rewrite(old: str, story: Story, olds: frozenset[str], plan: Plan) -> str:
    """Return the stored form of ``old`` in ``story``: renamed if a row says so, then unwrapped."""
    if old in olds:
        plan.seen[story.title, old] += 1
    return normalize_speaker(story.renames.get(old, old), story.cast)


def _groups_text(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=4)


def _capture_text(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _kind(old: str, new: str, story: Story) -> str:
    """Return what sort of rewrite ``old`` -> ``new`` is, for the summary."""
    if old in story.renames:
        return "renamed"
    if old.startswith(OTHER_PREFIX) and new in story.cast:
        return "unwrapped to the story cast"
    if old.startswith(OTHER_PREFIX) and new in ROSTER:
        return "unwrapped to the roster"
    return "respelled"


def _without(data: dict[str, Any], strip: str) -> dict[str, Any]:
    """Return a copy of ``data`` with the field this tool may change taken out."""
    rest = copy.deepcopy(data)
    if strip == SPEAKER_KEY:
        for group in rest.get("groups", {}).values():
            group.pop(SPEAKER_KEY, None)
    else:
        rest.pop(CHARACTERS_KEY, None)
    return rest


def _claim(plan: Plan, path: Path, title: str) -> bool:
    """Record ``title`` as the owner of ``path``; False if another title owns it."""
    owner = plan.owner.setdefault(path, title)
    if owner != title:
        plan.problems.append(f"{path}: claimed by both {owner!r} and {title!r}")
        return False
    return True


def _plan_groups(path: Path, where: str, story: Story, olds: frozenset[str], plan: Plan) -> int:
    """Rewrite one groups file's speakers in memory. Returns how many changed."""
    raw = path.read_text(encoding="utf-8")
    data = json.loads(raw)
    before = copy.deepcopy(data)
    changed = 0
    for group_id, group in data.get("groups", {}).items():
        old = group.get(SPEAKER_KEY)
        if not isinstance(old, str) or not old:
            continue
        new = _rewrite(old, story, olds, plan)
        if new != old:
            group[SPEAKER_KEY] = new
            changed += 1
            plan.kinds[_kind(old, new, story)] += 1
            plan.report.append(f"{where} g{group_id} speaker: {old!r} -> {new!r}")
    if changed:
        if _groups_text(before) != raw:
            plan.problems.append(f"{path}: does not round-trip as json.dumps(indent=4)")
        if _without(data, SPEAKER_KEY) != _without(before, SPEAKER_KEY):
            plan.problems.append(f"{path}: changed outside the speaker field")
        plan.writes[path] = _groups_text(data)
    return changed


def _plan_capture(path: Path, where: str, story: Story, olds: frozenset[str], plan: Plan) -> int:
    """Rewrite one page capture's characters list in memory. Returns how many changed."""
    raw = path.read_text(encoding="utf-8")
    data = json.loads(raw)
    names = data.get(CHARACTERS_KEY)
    if not isinstance(names, list):
        return 0
    before = copy.deepcopy(data)
    new_names: list[Any] = []
    unwrapped: set[str] = set()
    changed = 0
    for old in names:
        new = _rewrite(old, story, olds, plan) if isinstance(old, str) else old
        if new != old:
            changed += 1
            unwrapped.add(new)
            plan.kinds[f"capture: {_kind(old, new, story)}"] += 1
            plan.report.append(f"{where} capture characters: {old!r} -> {new!r}")
        # `Gus Goose` beside `other:Gus Goose` is one character listed twice once
        # unwrapped, so the second goes. A duplicate the file already had, which no
        # unwrap made, is not this tool's to tidy.
        if new in new_names and new in unwrapped:
            plan.kinds["capture: duplicate dropped"] += 1
            plan.report.append(f"{where} capture characters: duplicate {new!r} dropped")
            continue
        new_names.append(new)
    if changed:
        data[CHARACTERS_KEY] = new_names
        if _capture_text(before) != raw:
            plan.problems.append(f"{path}: does not round-trip as indent=2, ensure_ascii=False")
        if _without(data, CHARACTERS_KEY) != _without(before, CHARACTERS_KEY):
            plan.problems.append(f"{path}: changed outside the characters list")
        plan.writes[path] = _capture_text(data)
    return changed


def _load_renames(path: Path, plan: Plan) -> dict[str, dict[str, str]]:
    """Return the rename table as {story: {old: new}}, refusing any row that does not check."""
    table: dict[str, dict[str, str]] = defaultdict(dict)
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        where = f"{path.name}:{number}"
        parts = line.split("\t")
        if len(parts) != 3:  # noqa: PLR2004 -- old, new, story
            plan.problems.append(f"{where}: want 3 tab-separated fields, got {len(parts)}")
            continue
        old, new, title = parts
        if title not in STR_TITLE_TO_ENUM:
            plan.problems.append(f"{where}: no story called {title!r}")
            continue
        if not old.startswith(OTHER_PREFIX):
            plan.problems.append(f"{where}: {old!r} is not an {OTHER_PREFIX!r} name")
        if old in table[title]:
            plan.problems.append(f"{where}: {old!r} already renamed in {title!r}")
        cast = story_characters(STR_TITLE_TO_ENUM[title])
        if new not in cast and new not in ROSTER:
            plan.problems.append(f"{where}: {new!r} is not in the tagged cast of {title!r}")
        table[title][old] = new
    return table


def _report_renames(table: dict[str, dict[str, str]], plan: Plan) -> list[str]:
    """Return the lines saying which rows matched nothing and where an old value is left."""
    lines = []
    for title, renames in sorted(table.items()):
        lines.extend(
            f"  row matched nothing: {old!r} -> {new!r} in {title}"
            for old, new in renames.items()
            if not plan.seen[title, old]
        )
    lines.extend(
        f"  left alone, no row for this story: {old!r} x{count} in {title}"
        for (title, old), count in sorted(plan.seen.items())
        if old not in table.get(title, {})
    )
    return lines


def _build_plan(table: dict[str, dict[str, str]]) -> Plan:
    plan = Plan()
    olds = frozenset(old for renames in table.values() for old in renames)
    comics_database = ComicsDatabase()
    speech_groups = SpeechGroups(comics_database)
    titles = resolve_titles(comics_database, "", "")
    titles += [ENUM_TO_STR_TITLE[t] for t in ONE_PAGERS if ENUM_TO_STR_TITLE[t] not in titles]
    for title_str in titles:
        title = STR_TITLE_TO_ENUM[title_str]
        story = Story(title_str, frozenset(story_characters(title)), table.get(title_str, {}))
        try:
            volume = comics_database.get_fanta_volume_int(title_str)
            owned = set(
                title_pages(comics_database, speech_groups, title_str, OcrTypes.EASYOCR, warn=False)
            )
        except Exception:  # noqa: BLE001 -- a title that cannot be placed is reported, not fatal
            plan.unresolved.append(title_str)
            continue
        for page_group in speech_groups.get_speech_page_groups(title, skip_missing=True):
            if page_group.ocr_index != OcrTypes.EASYOCR or page_group.fanta_page not in owned:
                continue
            groups_path = page_group.ocr_prelim_groups_json_file
            capture_path = groups_path.parent / f"{page_group.fanta_page}{CAPTURE_SUFFIX}"
            where = f"Vol. {volume} | {title_str} | {page_group.fanta_page}"
            for path, plan_file in ((groups_path, _plan_groups), (capture_path, _plan_capture)):
                if not path.is_file() or not _claim(plan, path, title_str):
                    continue
                if changed := plan_file(path, where, story, olds, plan):
                    plan.by_volume[volume] += changed
                    plan.files_by_volume[volume].add(path)
    return plan


USAGE = "usage: unwrap_cast_speakers.py --report <file> [--renames <tsv>] [--write]"


def _option(args: list[str], name: str) -> Path | None:
    """Return the path given after ``name``, None if it is absent; exit if it has no value."""
    if name not in args:
        return None
    if args.index(name) + 1 >= len(args):
        sys.exit(USAGE)
    return Path(args[args.index(name) + 1])


def _read_table(path: Path) -> dict[str, dict[str, str]]:
    """Return the checked rename table; exit, reading nothing, if any row fails a check."""
    loading = Plan()
    table = _load_renames(path, loading)
    if loading.problems:
        print(f"{len(loading.problems)} PROBLEM(S) in the rename table -- nothing read:")
        for problem in loading.problems:
            print(f"  {problem}")
        sys.exit(1)
    return table


def main() -> None:
    """Report, or with --write apply, the unwrap of story-cast names."""
    args = sys.argv[1:]
    write = "--write" in args
    report_path = _option(args, "--report")
    if report_path is None:
        sys.exit(USAGE)
    renames_path = _option(args, "--renames")
    table = _read_table(renames_path) if renames_path else {}

    plan = _build_plan(table)
    report_path.write_text("\n".join(plan.report) + "\n", encoding="utf-8")

    print(f"{len(plan.report)} change(s) in {len(plan.writes)} file(s); listed in {report_path}")
    for kind, count in sorted(plan.kinds.items()):
        print(f"  {kind:45} {count:6d}")
    print("By volume (changes, files):")
    for volume in sorted(plan.by_volume):
        files = len(plan.files_by_volume[volume])
        print(f"  Vol. {volume:2d}  {plan.by_volume[volume]:5d}  {files:4d}")
    on_disk = {p.resolve() for p in Path(OCR_PRELIM_DIR).glob(GROUPS_GLOB)}
    walked = {p.resolve() for p in plan.owner if p.name.endswith("-gemini-prelim-groups.json")}
    print(f"Groups files walked: {len(walked & on_disk)} of {len(on_disk)} on disk.")
    if plan.unresolved:
        print(f"Titles not placed, so not walked ({len(plan.unresolved)}): {plan.unresolved}")
    if table and (rename_lines := _report_renames(table, plan)):
        print("Rename table:")
        print("\n".join(rename_lines))
    if plan.problems:
        print(f"\n{len(plan.problems)} PROBLEM(S) -- nothing written:")
        for problem in plan.problems:
            print(f"  {problem}")
        sys.exit(1)
    if not write:
        print("\nDRY RUN -- nothing written. Re-run with --write.")
        return
    for path, text in plan.writes.items():
        path.write_text(text, encoding="utf-8")
    print(f"\nWrote {len(plan.writes)} file(s).")


if __name__ == "__main__":
    main()
