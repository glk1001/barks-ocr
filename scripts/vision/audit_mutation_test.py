# ruff: noqa: INP001, T201 -- a standalone script, not a package module, and printing
# the table is the whole point.
"""Measure the volume audit: put old mistakes back in a copy, and see which it notices.

    uv run --offline python scripts/vision/audit_mutation_test.py WORK_DIR
        [--since 2026-10-01] [--per-kind 150] [--seed N]

A green audit says nothing about what it cannot see. The prelim repo's history holds every
mistake that got past a speaker review and was put right later, so this takes a sample of
them, puts each back into a copy of the corpus, at most one a page, runs ``volume_audit``
over the copy with and without them, and prints how many of each kind made a new finding.
Run it before and after changing a check.

It READS the real corpus and its history and writes only under WORK_DIR, which must be new
or empty and needs about 800 MB. Takes about a minute and a half. The mistakes and what became of
them are left in ``WORK_DIR/mistakes.json``.

READ THE TABLE WITH CARE. Many of these mistakes were found by a check or a sweep in the
first place, so that check scores well here on its own work. ``speaker`` counts only a
change of person, not of the way a name is written. ``bold`` and most of ``type`` belong to
``bold_check.py`` and ``bubble_trails.py``, which the volume audit does not run.
"""

import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from multiprocessing import Pool
from pathlib import Path
from typing import Any

from barks_fantagraphics.ocr_file_paths import OCR_PRELIM_DIR, OCR_PRELIM_DIR_ENV_VAR
from barks_fantagraphics.speech_markup import strip_markup

GROUPS_SUFFIX = "-easyocr-gemini-prelim-groups.json"
CAPTURE_SUFFIX = "-page-capture.json"
VOLUMES = range(1, 32)
AUDIT_PROCESSES = 7  # each holds the whole corpus's word counts
MINE_PROCESSES = 10

# The kinds of mistake, rarest first, since a page takes only one.
KINDS = ("wording", "missing", "order", "panel", "speaker", "type", "punctuation", "bold")
FIELDS = {"type": "type", "speaker": "speaker", "panel": "panel_num"}  # the rest: ai_text
TEXT_STATE_KEYS = ("vision_corrected_text", "vision_text_reviewed", "type_was", "type_reviewed")

Group = dict[str, Any]
Groups = dict[str, Group]


@dataclass
class Mistake:
    """One mistake in the history: a group before and after it was put right."""

    kind: str
    path: str  # of the groups file, in the prelim repo
    date: str
    old: Any  # the group; for ``order`` the boxes in their old order; None if missing
    new: Any
    result: str = ""


def box_key(group: Group) -> str:
    """Return what tells a group from the others on its page whatever its id is."""
    return json.dumps(group.get("text_box"))


def in_order(groups: Groups) -> list[Group]:
    """Return a page's groups by id."""
    return [groups[gid] for gid in sorted(groups, key=int)]


def _letters(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper().replace("\u00ad", ""))


def _person(speaker: str | None) -> str:
    return re.sub(r"^other:|\bthe\b|\W", "", (speaker or "").lower())


def changed_kinds(old: Group, new: Group) -> list[str]:
    """Return the ways two states of one group differ, as kinds of mistake.

    A change of layout alone is not one, nor is a speaker's name written another way.
    """
    kinds = []
    before, after = old.get("ai_text") or "", new.get("ai_text") or ""
    if before != after:
        plain = strip_markup(before), strip_markup(after)
        if plain[0] == plain[1]:
            kinds.append("bold")
        elif plain[0].split() != plain[1].split():
            same = _letters(plain[0]) == _letters(plain[1])
            kinds.append("punctuation" if same else "wording")
    if old.get("type") != new.get("type"):
        kinds.append("type")
    if _person(old.get("speaker")) != _person(new.get("speaker")):
        kinds.append("speaker")
    if old.get("panel_num") != new.get("panel_num"):
        kinds.append("panel")
    return kinds


def find_mistakes(old: Groups, new: Groups, path: str, date: str) -> list[Mistake]:
    """Return the mistakes one commit put right on a page that had been reviewed.

    Args:
        old: The page's groups before the commit.
        new: The groups after it.
        path: The page's groups file.
        date: The commit's date.

    Returns:
        A mistake for each group changed in one way only, each group added, and one if
        the same groups were put in another order.

    """
    now = {box_key(g): g for g in new.values()}
    mistakes = []
    for group in old.values():
        after = now.get(box_key(group))
        if after is None or not group.get("speaker_reviewed"):
            continue
        kinds = changed_kinds(group, after)
        if len(kinds) == 1:
            mistakes.append(Mistake(kinds[0], path, date, group, after))
    if not old or not all(g.get("speaker_reviewed") for g in old.values()):
        return mistakes
    before = [box_key(g) for g in in_order(old)]
    order = [box_key(g) for g in in_order(new)]
    if len(new) > len(old):
        texts = {strip_markup(g.get("ai_text") or "") for g in old.values()}
        mistakes += [
            Mistake("missing", path, date, None, g)
            for g in new.values()
            if box_key(g) not in before and strip_markup(g.get("ai_text") or "") not in texts
        ]
    elif before != order and sorted(before) == sorted(order):
        mistakes.append(Mistake("order", path, date, before, order))
    return mistakes


def put_back(groups: Groups, mistake: Mistake) -> Groups | None:
    """Return a page's groups with a mistake in them again.

    Args:
        groups: The page's groups today.
        mistake: What to put back.

    Returns:
        The groups, or None when the page has changed since and the mistake no longer fits.

    """
    today = in_order(groups)
    if mistake.kind == "order":
        by_box = {box_key(g): g for g in today}
        if [box_key(g) for g in today] != mistake.new or len(by_box) != len(today):
            return None
        return {str(i): by_box[box] for i, box in enumerate(mistake.old)}
    held = [gid for gid, g in groups.items() if box_key(g) == box_key(mistake.new)]
    field = FIELDS.get(mistake.kind, "ai_text")
    if len(held) != 1 or groups[held[0]].get(field) != mistake.new.get(field):
        return None
    group = groups[held[0]]
    if mistake.kind == "missing":
        rest = [g for g in today if g is not group]
        return {str(i): g for i, g in enumerate(rest)} if rest else None
    group = {k: v for k, v in group.items() if k not in TEXT_STATE_KEYS or field == "panel_num"}
    group[field] = mistake.old.get(field)
    if field != "panel_num":  # leave no correction pending that was not pending then
        group |= {k: mistake.old[k] for k in TEXT_STATE_KEYS if k in mistake.old}
    return {**groups, held[0]: group}


def _git(*args: str) -> str:
    command = ["git", "-C", str(OCR_PRELIM_DIR), *args]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout  # noqa: S603


def changed_files(since: str) -> list[tuple[str, str, str, str]]:
    """Return the date, path, old blob and new blob of every groups file changed since a date."""
    files = []
    date = ""
    log = _git("log", "--no-merges", "--raw", "--no-abbrev", "--diff-filter=M",
               f"--since={since}", "--format=C %as")  # fmt: skip
    for line in log.splitlines():
        if line.startswith("C "):
            date = line[2:]
        elif line.startswith(":") and line.endswith(GROUPS_SUFFIX):
            meta, path = line.split("\t", 1)
            _, _, old, new, _ = meta.split()
            files.append((date, path, old, new))
    return files


def mine_files(files: list[tuple[str, str, str, str]]) -> list[Mistake]:
    """Return the mistakes put right in some changed files, read through one git process."""
    command = ["git", "-C", str(OCR_PRELIM_DIR), "cat-file", "--batch"]
    wanted = "".join(f"{old}\n{new}\n" for _, _, old, new in files).encode()
    out = subprocess.run(command, input=wanted, check=True, capture_output=True).stdout  # noqa: S603
    pages = []
    at = 0
    while at < len(out):
        end = out.index(b"\n", at)
        size = int(out[at:end].split()[2])
        pages.append(out[end + 1 : end + 1 + size])
        at = end + size + 2
    mistakes = []
    for (date, path, _, _), old, new in zip(files, pages[0::2], pages[1::2], strict=True):
        try:
            groups = json.loads(old)["groups"], json.loads(new)["groups"]
        except (ValueError, KeyError):
            continue
        mistakes += find_mistakes(*groups, path, date)
    return mistakes


def in_parallel(work: Callable, items: Iterable, processes: int) -> list:
    """Return *work*'s results over *items*, run in several processes."""
    with Pool(processes) as pool:
        return pool.map(work, items, chunksize=1)


def make_copies(work_dir: Path, mistakes: list[Mistake], per_kind: int) -> list[Mistake]:
    """Make a clean copy of the corpus and one with mistakes in; return the mistakes used."""
    clean, spoiled = work_dir / "clean", work_dir / "spoiled"
    for vol_dir in sorted(OCR_PRELIM_DIR.glob("Carl Barks Vol. *")):
        (clean / vol_dir.name).mkdir(parents=True)
        for suffix in (GROUPS_SUFFIX, CAPTURE_SUFFIX):
            for file in vol_dir.glob(f"*{suffix}"):
                shutil.copyfile(file, clean / vol_dir.name / file.name)
    shutil.copytree(clean, spoiled)

    by_kind: dict[str, list[Mistake]] = defaultdict(list)
    for mistake in mistakes:
        by_kind[mistake.kind].append(mistake)
    used: list[Mistake] = []
    taken: set[str] = set()
    for kind in KINDS:
        n = 0
        for mistake in by_kind[kind]:
            file = spoiled / mistake.path
            if n == per_kind:
                break
            if mistake.path in taken or not file.is_file():
                continue
            page = json.loads(file.read_text(encoding="utf-8"))
            groups = put_back(page["groups"], mistake)
            if groups is None:
                continue
            file.write_text(json.dumps({**page, "groups": groups}, indent=4), encoding="utf-8")
            taken.add(mistake.path)
            used.append(mistake)
            n += 1
    return used


def audit_one(volume: int) -> list[dict[str, Any]]:
    """Return ``volume_audit``'s findings for one volume of the corpus the environment names."""
    import volume_audit as va  # noqa: PLC0415 -- it reads the corpus's path as it is imported
    from barks_fantagraphics.comics_database import ComicsDatabase  # noqa: PLC0415
    from barks_fantagraphics.speech_groupers import SpeechGroups  # noqa: PLC0415
    from loguru import logger  # noqa: PLC0415

    logger.remove()
    database = ComicsDatabase()
    checks = va.OcrChecks(database, padding=False)
    audit = va.audit_volume(database, SpeechGroups(database), checks, va.RareWords(), volume)
    return [asdict(f) | {"gate": va.GATE[f.check]} for f in audit.findings]


def audit_corpus(prelim_dir: Path) -> list[dict[str, Any]]:
    """Return the audit's findings over every volume of a copy, run in a process of its own."""
    env = {**os.environ, OCR_PRELIM_DIR_ENV_VAR: str(prelim_dir)}
    command = [sys.executable, __file__, "--audit-into", str(prelim_dir.with_suffix(".json"))]
    subprocess.run(command, check=True, env=env)  # noqa: S603
    return json.loads(prelim_dir.with_suffix(".json").read_text(encoding="utf-8"))


def score(used: list[Mistake], clean: list[dict], spoiled: list[dict]) -> None:
    """Set each mistake's result by the findings its page has only with the mistake in it."""

    def key(finding: dict) -> str:
        return json.dumps(finding, sort_keys=True)

    known = {key(f) for f in clean}
    gates: dict[tuple[int, str], set[str]] = defaultdict(set)
    for finding in spoiled:
        if key(finding) not in known:
            gates[finding["volume"], finding["page"]].add(finding["gate"])
    for mistake in used:
        found = re.search(r"Vol\. (\d+) ", mistake.path)
        assert found is not None  # every volume directory is named so
        page = gates[int(found[1]), Path(mistake.path).name[:3]]
        mistake.result = next((gate for gate in ("FAIL", "WARN") if gate in page), "nothing")


def print_table(used: list[Mistake]) -> None:
    """Print how many of each kind of mistake failed a volume, warned, or went unnoticed."""
    counts = Counter((m.kind, m.result) for m in used)
    results = ("FAIL", "WARN", "nothing")
    print(f"\n{'mistake':<14}{'put back':>9}" + "".join(f"{r:>9}" for r in results))
    for kind in KINDS:
        row = [counts[kind, r] for r in results]
        print(f"{kind:<14}{sum(row):>9}" + "".join(f"{n:>9}" for n in row))


def main() -> None:
    """Run the test, or, for its own sub-processes, one audit of one copy."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("work_dir", nargs="?", type=Path, help="a new or empty directory")
    parser.add_argument("--since", default="2026-10-01", help="take mistakes put right since then")
    parser.add_argument("--per-kind", type=int, default=150, help="the most of each kind to use")
    parser.add_argument("--seed", type=int, default=20261230, help="which sample to take")
    parser.add_argument("--audit-into", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()

    if args.audit_into:
        findings = in_parallel(audit_one, VOLUMES, AUDIT_PROCESSES)
        args.audit_into.write_text(json.dumps([f for vol in findings for f in vol]))
        return
    if args.work_dir is None:
        parser.error("name a work directory")
    if args.work_dir.exists() and any(args.work_dir.iterdir()):
        parser.error(f'"{args.work_dir}" is not empty')
    args.work_dir.mkdir(parents=True, exist_ok=True)

    files = changed_files(args.since)
    parts = [files[i :: MINE_PROCESSES * 8] for i in range(MINE_PROCESSES * 8)]
    mined = in_parallel(mine_files, [part for part in parts if part], MINE_PROCESSES)
    mistakes = sorted((m for part in mined for m in part), key=lambda m: (m.path, m.date, m.kind))
    random.Random(args.seed).shuffle(mistakes)
    print(f"{len(files)} changed files since {args.since} hold {len(mistakes)} mistakes.")

    used = make_copies(args.work_dir, mistakes, args.per_kind)
    clean, spoiled = (audit_corpus(args.work_dir / name) for name in ("clean", "spoiled"))
    score(used, clean, spoiled)
    out = args.work_dir / "mistakes.json"
    out.write_text(json.dumps([asdict(m) for m in used], indent=1), encoding="utf-8")
    print(f"{len(clean)} findings without the mistakes, {len(spoiled)} with them.")
    print_table(used)
    print(f"\nEach mistake and its result: {out}")


if __name__ == "__main__":
    main()
