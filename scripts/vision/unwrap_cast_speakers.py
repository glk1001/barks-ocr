# ruff: noqa: INP001, T201 -- a standalone script, not a package module, and printing
# what it would change is the whole point of running it.
"""Write each story's tagged cast bare, in speakers and page captures; dry run by default.

    uv run --offline python scripts/vision/unwrap_cast_speakers.py --report <file>
    uv run --offline python scripts/vision/unwrap_cast_speakers.py --report <file> --write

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
`other:` is a place, not a person; and a rename from one name to another (Foxy
Pete to Black Pete), which `normalize_speaker` does not make and needs its own
table.

Safety, checked on every file before anything is written:
  * a file it would change round-trips -- a groups file as `json.dumps(indent=4)`
    with no trailing newline, a capture as `json.dumps(indent=2,
    ensure_ascii=False)` with one -- so a one-name edit cannot reformat it. A
    mis-formatted file with nothing to change is not its business: two captures
    were found written at indent=4 (Vol. 2 159, Vol. 8 185, 2026-12-26);
  * after the edit, the file differs from before in those two fields and nowhere
    else;
  * no file is claimed by two titles, whose casts could disagree.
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

from barks_fantagraphics.barks_titles import STR_TITLE_TO_ENUM
from barks_fantagraphics.comics_database import ComicsDatabase
from barks_fantagraphics.speech_groupers import SpeechGroups

from barks_ocr.utils.story_cast import story_characters
from barks_ocr.utils.title_selection import resolve_titles
from barks_ocr.utils.vision_schema import OTHER_PREFIX, ROSTER, SPEAKER_KEY, normalize_speaker

CHARACTERS_KEY = "characters"
CAPTURE_SUFFIX = "-page-capture.json"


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


def _groups_text(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=4)


def _capture_text(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def _kind(old: str, new: str, cast: frozenset[str]) -> str:
    """Return what sort of rewrite ``old`` -> ``new`` is, for the summary."""
    if old.startswith(OTHER_PREFIX) and new in cast:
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


def _plan_groups(path: Path, where: str, cast: frozenset[str], plan: Plan) -> int:
    """Rewrite one groups file's speakers in memory. Returns how many changed."""
    raw = path.read_text(encoding="utf-8")
    data = json.loads(raw)
    before = copy.deepcopy(data)
    changed = 0
    for group_id, group in data.get("groups", {}).items():
        old = group.get(SPEAKER_KEY)
        if not isinstance(old, str) or not old:
            continue
        new = normalize_speaker(old, cast)
        if new != old:
            group[SPEAKER_KEY] = new
            changed += 1
            plan.kinds[_kind(old, new, cast)] += 1
            plan.report.append(f"{where} g{group_id} speaker: {old!r} -> {new!r}")
    if changed:
        if _groups_text(before) != raw:
            plan.problems.append(f"{path}: does not round-trip as json.dumps(indent=4)")
        if _without(data, SPEAKER_KEY) != _without(before, SPEAKER_KEY):
            plan.problems.append(f"{path}: changed outside the speaker field")
        plan.writes[path] = _groups_text(data)
    return changed


def _plan_capture(path: Path, where: str, cast: frozenset[str], plan: Plan) -> int:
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
        new = normalize_speaker(old, cast) if isinstance(old, str) else old
        if new != old:
            changed += 1
            unwrapped.add(new)
            plan.kinds[f"capture: {_kind(old, new, cast)}"] += 1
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


def _build_plan() -> Plan:
    plan = Plan()
    comics_database = ComicsDatabase()
    speech_groups = SpeechGroups(comics_database)
    for title_str in resolve_titles(comics_database, "", ""):
        title = STR_TITLE_TO_ENUM[title_str]
        cast = frozenset(story_characters(title))
        volume = comics_database.get_fanta_volume_int(title_str)
        for page_group in speech_groups.get_speech_page_groups(title, skip_missing=True):
            groups_path = page_group.ocr_prelim_groups_json_file
            capture_path = groups_path.parent / f"{page_group.fanta_page}{CAPTURE_SUFFIX}"
            where = f"Vol. {volume} | {title_str} | {page_group.fanta_page}"
            for path, plan_file in ((groups_path, _plan_groups), (capture_path, _plan_capture)):
                if not path.is_file() or not _claim(plan, path, title_str):
                    continue
                if changed := plan_file(path, where, cast, plan):
                    plan.by_volume[volume] += changed
                    plan.files_by_volume[volume].add(path)
    return plan


def main() -> None:
    """Report, or with --write apply, the unwrap of story-cast names."""
    args = sys.argv[1:]
    write = "--write" in args
    if "--report" not in args or args.index("--report") + 1 >= len(args):
        sys.exit("usage: unwrap_cast_speakers.py --report <file> [--write]")
    report_path = Path(args[args.index("--report") + 1])

    plan = _build_plan()
    report_path.write_text("\n".join(plan.report) + "\n", encoding="utf-8")

    print(f"{len(plan.report)} change(s) in {len(plan.writes)} file(s); listed in {report_path}")
    for kind, count in sorted(plan.kinds.items()):
        print(f"  {kind:45} {count:6d}")
    print("By volume (changes, files):")
    for volume in sorted(plan.by_volume):
        files = len(plan.files_by_volume[volume])
        print(f"  Vol. {volume:2d}  {plan.by_volume[volume]:5d}  {files:4d}")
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
