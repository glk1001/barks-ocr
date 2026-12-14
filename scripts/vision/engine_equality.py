# ruff: noqa: INP001, T201 -- a standalone script, not a package module, and
# printing the verdict is the whole point of running it.
"""Prove the two engines' prelim files hold the same reviewed data, page for page.

    uv run python scripts/vision/engine_equality.py

Read-only. This is the check the single-engine collapse rests on: once every
volume is reviewed and mirrored, the paddleocr prelim file of a page should say
nothing the easyocr file does not, so keeping easyocr alone loses nothing. It
walks the prelim root on disk -- every ``*-gemini-prelim-groups.json``, not only
the pages of configured titles -- and compares each page's two files.

Three things gate, and any one of them makes the exit status 1:

  unpaired pages      a page with one engine's file and not the other's.
  group ids differ    the two files do not carry the same group ids.
  reviewed fields     a group differs on a field that is not listed below.
                      Empty and absent compare equal, as ``engine_compare`` has it.

Everything a group may differ on is named in ``DISCARDED_FIELDS``, and the run
prints how many groups differ on each, because that table is exactly what
removing paddleocr throws away: the engine's own OCR residue, two Gemini
labels nobody reviewed, and each file's private edit history. A field that
is not in the list is gated, so a new field cannot be discarded by default.

It assumes the prelim layout ``<root>/Carl Barks Vol. N - .../NNN-<engine>-
gemini-prelim-groups.json`` and honours ``BARKS_OCR_PRELIM_DIR``. Once the
paddleocr files are gone it has nothing left to compare and should be deleted
with the rest of the two-engine code.
"""

import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from barks_fantagraphics.ocr_file_paths import (
    get_ocr_prelim_dir,
    get_ocr_prelim_groups_json_filename,
)
from barks_fantagraphics.speech_groupers import OcrTypes

from barks_ocr.utils.engine_compare import (
    ENGINE_LOCAL_FIELDS,
    UNVALIDATED_FIELDS,
    normalized_attr,
)

KEEP = OcrTypes.EASYOCR
DROP = OcrTypes.PADDLEOCR

# What a group may differ on. `text_box` is engine-local to `engine_compare`,
# which compares boxes with a tolerance; here it must match exactly.
DISCARDED_FIELDS: frozenset[str] = (ENGINE_LOCAL_FIELDS - {"text_box"}) | UNVALIDATED_FIELDS

# Page-level keys outside `groups` that may differ: the seed marker lives on the
# copy alone, and `use_as_final` chose an engine for a step that no longer needs to.
DISCARDED_PAGE_KEYS: frozenset[str] = frozenset({"copied_from_engine", "use_as_final"})

GROUPS_KEY = "groups"
VOLUME_DIR = re.compile(r"Carl Barks Vol\. (\d+) ")
KEEP_SUFFIX = get_ocr_prelim_groups_json_filename("", KEEP)
DROP_SUFFIX = get_ocr_prelim_groups_json_filename("", DROP)
MAX_DETAIL_LINES = 40


def _page_label(keep_file: Path) -> str:
    """Return ``<volume> <page>`` for a prelim file, as the queue files write it."""
    volume = VOLUME_DIR.match(keep_file.parent.name)
    page = keep_file.name.removesuffix(KEEP_SUFFIX)
    return f"{volume.group(1) if volume else '?'} {page}"


@dataclass
class Tally:
    """What the comparison has found so far, across every page."""

    pages: int = 0
    groups: int = 0
    id_pages: list[str] = field(default_factory=list)
    reviewed: list[str] = field(default_factory=list)
    reviewed_pages: set[str] = field(default_factory=set)
    discarded: Counter[str] = field(default_factory=Counter)
    discarded_pages: dict[str, set[str]] = field(default_factory=dict)
    page_keys: Counter[str] = field(default_factory=Counter)

    def gate(self, label: str, line: str) -> None:
        """Record one gating difference on the page *label*."""
        self.reviewed.append(line)
        self.reviewed_pages.add(label)


def _unpaired(prelim_dir: Path) -> list[str]:
    """Return every prelim file whose other-engine partner is missing."""
    lone: list[str] = []
    for suffix, other in ((KEEP_SUFFIX, DROP_SUFFIX), (DROP_SUFFIX, KEEP_SUFFIX)):
        lone.extend(
            f"{file.parent.name}/{file.name}"
            for file in sorted(prelim_dir.glob(f"*/*{suffix}"))
            if not file.with_name(file.name.removesuffix(suffix) + other).is_file()
        )
    return lone


def _differing(kept: dict[str, Any], dropped: dict[str, Any]) -> list[str]:
    """Return the keys on which two dicts differ, empty and absent comparing equal."""
    return sorted(
        key
        for key in set(kept) | set(dropped)
        if normalized_attr(kept.get(key)) != normalized_attr(dropped.get(key))
    )


def _compare_groups(
    label: str, kept: dict[str, Any], dropped: dict[str, Any], tally: Tally
) -> None:
    """Compare one page's groups, id for id, and add what differs to *tally*."""
    if set(kept) != set(dropped):
        tally.id_pages.append(f"  {label}: {len(kept)} against {len(dropped)} group(s)")
        return
    for gid in sorted(kept, key=int):
        tally.groups += 1
        fields = _differing(kept[gid], dropped[gid])
        for name in fields:
            if name in DISCARDED_FIELDS:
                tally.discarded[name] += 1
                tally.discarded_pages.setdefault(name, set()).add(label)
        gated = [name for name in fields if name not in DISCARDED_FIELDS]
        if gated:
            tally.gate(label, f"  {label} g{gid}: {', '.join(gated)}")


def _compare_page(keep_file: Path, drop_file: Path, tally: Tally) -> None:
    """Compare one page's two prelim files and add what differs to *tally*."""
    tally.pages += 1
    label = _page_label(keep_file)
    kept = json.loads(keep_file.read_text(encoding="utf-8"))
    dropped = json.loads(drop_file.read_text(encoding="utf-8"))
    for key in _differing(
        {k: v for k, v in kept.items() if k != GROUPS_KEY},
        {k: v for k, v in dropped.items() if k != GROUPS_KEY},
    ):
        if key in DISCARDED_PAGE_KEYS:
            tally.page_keys[key] += 1
        else:
            tally.gate(label, f"  {label} page key: {key}")
    _compare_groups(label, kept[GROUPS_KEY], dropped[GROUPS_KEY], tally)


def _print_section(title: str, lines: list[str]) -> None:
    """Print one gating section: its count line, then its first detail lines."""
    print(title)
    for line in lines[:MAX_DETAIL_LINES]:
        print(line if line.startswith("  ") else f"  {line}")
    if len(lines) > MAX_DETAIL_LINES:
        print(f"  ... and {len(lines) - MAX_DETAIL_LINES} more")


def _report(prelim_dir: Path, unpaired: list[str], tally: Tally) -> bool:
    """Print the whole report; return True when anything gating was found."""
    print(f"prelim root: {prelim_dir}")
    print(f"pages compared: {tally.pages}, groups compared: {tally.groups}")
    _print_section(f"unpaired pages: {len(unpaired)}", unpaired)
    _print_section(f"group ids differ: {len(tally.id_pages)} page(s)", tally.id_pages)
    _print_section(
        f"reviewed fields differ: {len(tally.reviewed)} group(s)"
        f" on {len(tally.reviewed_pages)} page(s)",
        tally.reviewed,
    )

    print(f"\ndiscarded with {DROP.value} -- fields a group may differ on:")
    for name in sorted(DISCARDED_FIELDS, key=lambda f: -tally.discarded[f]):
        on_pages = len(tally.discarded_pages.get(name, ()))
        print(f"  {name:<20}{tally.discarded[name]:>7} group(s) on {on_pages:>5} page(s)")
    for key in sorted(DISCARDED_PAGE_KEYS):
        print(f"  {key:<20}{tally.page_keys[key]:>7} page(s)  (page-level)")

    dirty = bool(unpaired or tally.id_pages or tally.reviewed)
    print(f"\n{'NOT EQUAL' if dirty else 'EQUAL'}: {KEEP.value} alone ", end="")
    print("would lose reviewed data." if dirty else "holds everything that was reviewed.")
    return dirty


def main() -> None:
    """Compare every page's two prelim files and print the verdict."""
    prelim_dir = get_ocr_prelim_dir()
    tally = Tally()
    for keep_file in sorted(prelim_dir.glob(f"*/*{KEEP_SUFFIX}")):
        drop_file = keep_file.with_name(keep_file.name.removesuffix(KEEP_SUFFIX) + DROP_SUFFIX)
        if drop_file.is_file():
            _compare_page(keep_file, drop_file, tally)
    sys.exit(1 if _report(prelim_dir, _unpaired(prelim_dir), tally) else 0)


if __name__ == "__main__":
    main()
