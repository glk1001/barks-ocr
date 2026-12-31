# ruff: noqa: INP001, T201 -- a standalone script, not a package module, and printing
# the findings is the whole point.
"""Three integrity sweeps over the stored groups: speaker drift, evidence, residue.

    uv run --offline python scripts/vision/audit_groups.py ["Some Title"]
    uv run --offline python scripts/vision/audit_groups.py --fail-on-findings

Items 4, 5 and 6 of `docs/invariant-suite.md`. All three **report and exit 0 by
default**, because each has a standing backlog that predates the check and a
gate switched on at birth would block the next commit rather than the next
mistake. `--fail-on-findings` is there for once a backlog is cleared; it also fails
when a title could not be checked, or no page was.

Every count below was measured on 2026-09-02 over the 10,716 tracked groups
files, and the measuring is most of what this file is worth: the first cut of
each check was dominated by false positives, and the numbers are what found the
signal.

**`other:` speakers that differ only by an article or case.** Free-text speakers
get no closed-set check, so `other:crowd` and `other:the crowd` are two
characters as far as every tool is concerned. Nine pairs, and they read like
exactly what they are:
crowd/the crowd, shopkeeper/the shopkeeper, a bear/the bear, radio/the radio.

Not flagged: an `other:` used only once. There are 172 of those and they are
the normal case -- a harbour messenger, a fireman, a shark. Flagging singletons
was the plan's suggestion and it is the wrong signal by better than 19 to 1.

**A speaker with no `identified_by`.** `vision_apply` requires evidence wherever
somebody speaks -- `none` is the one speaker that needs none -- but it can only
enforce that going forward. 1,503 stored groups predate it, concentrated in
Vols. 6, 10, 7 and 1, which is the shape of a cohort read before the field
existed rather than of a live fault. `barks-speech find --missing-evidence --queue`
is the queue path for working through them.

**Hand-added groups that duplicate a neighbour.** A group seeded from a
neighbour in the editor is born carrying that neighbour's `ai_text`,
`vision_note`, `type` and `identified_by`.

The plan proposed finding these by duplicated `ai_text` over every group. That
does not work: 2,468 pages carry a repeated string, dropping overlapping boxes
reaches 2,336, and requiring an identical `vision_note` too still leaves 100 --
every visible one of which is real repeated lettering (`SEEDS` on a seed packet,
`D. DUCK` on a mailbox, `CASTOR OIL`, `$100,000`). Duplicated text is not the
signal. The population to look at is the groups actually carrying
`vision_added` (133 when measured): 25 of them duplicated another group's text
on the same page -- the residue shape, on a list short enough to read.

A fourth sweep, for a hand-added group with no counterpart on the other OCR
engine, went when the corpus became one engine (2026-12-14): it existed because
the mirror could not copy a review onto a group it could not pair.
"""

import re
import sys
from collections import Counter, defaultdict
from typing import Any

from barks_fantagraphics.barks_titles import STR_TITLE_TO_ENUM
from barks_fantagraphics.comics_database import ComicsDatabase
from barks_fantagraphics.speech_groupers import SpeechGroups
from barks_fantagraphics.speech_speakers import OTHER_PREFIX

from barks_ocr.utils.title_selection import resolve_titles

ARTICLE_RE = re.compile(r"^(?:the|a|an)\s+")


MIN_DUPLICATE_LEN = 2  # a one-character duplicate says nothing either way
PAIR = 2  # it takes two groups to be a duplicate
MAX_LISTED = 25


def normalise_other(speaker: str) -> str:
    """Reduce an `other:` speaker to a form that ignores case and a leading article."""
    return ARTICLE_RE.sub("", speaker[len(OTHER_PREFIX) :].lower().strip())


def find_drift(others: Counter[str]) -> dict[str, list[str]]:
    """Return the `other:` speakers that differ only by case or an article.

    Args:
        others: How many groups each `other:` speaker has.

    Returns:
        The spellings of each such speaker, sorted, by the form they share.

    """
    buckets: dict[str, list[str]] = defaultdict(list)
    for speaker in others:
        buckets[normalise_other(speaker)].append(speaker)
    return {k: sorted(v) for k, v in buckets.items() if len(v) >= PAIR}


def _bbox(text_box: Any) -> tuple[float, float, float, float]:  # noqa: ANN401 -- raw JSON.
    """Return (x0, y0, x1, y1) for a stored four-corner text box."""
    xs = [p[0] for p in text_box]
    ys = [p[1] for p in text_box]
    return min(xs), min(ys), max(xs), max(ys)


def _overlaps(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    """Say whether two bounding boxes share any area."""
    return not (a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1])


def added_groups(groups: dict[str, dict]) -> dict[str, dict]:
    """Return only the groups carrying `vision_added`, by id."""
    return {gid: g for gid, g in groups.items() if g.get("vision_added")}


def residue_on_page(groups: dict[str, dict]) -> list[tuple[str, str]]:
    """Find hand-added groups whose text duplicates another group on the page.

    Restricted to `vision_added` groups on purpose. Duplicated `ai_text` across
    all groups is repeated lettering far more often than residue; the same test
    against the 133 hand-added groups is a list worth reading.

    Args:
        groups: one page's stored groups, by id.

    Returns:
        (group id, the duplicated text) for each suspect added group.

    """
    texts = Counter(g["ai_text"] for g in groups.values() if g.get("ai_text"))
    return [
        (gid, g["ai_text"])
        for gid, g in added_groups(groups).items()
        if g.get("ai_text") and texts[g["ai_text"]] > 1
    ]


def main() -> None:  # noqa: C901 -- three independent reports, printed in order.
    """Sweep one title or the whole corpus and report all three classes."""
    argv = sys.argv[1:]
    strict = "--fail-on-findings" in argv
    only_title = next((a for a in argv if not a.startswith("-")), "")

    comics_database = ComicsDatabase()
    speech_groups = SpeechGroups(comics_database)
    titles = resolve_titles(comics_database, "", only_title)

    others: Counter[str] = Counter()
    no_evidence: Counter[str] = Counter()
    residue: list[str] = []
    skipped: list[str] = []
    pages = 0

    for title_str in titles:
        title = STR_TITLE_TO_ENUM[title_str]
        try:
            page_groups = speech_groups.get_speech_page_groups(title, skip_missing=True)
        except RuntimeError as exc:
            # The panel-segments mtime gate. Say so rather than reporting clean
            # on a title nobody actually looked at.
            skipped.append(f"{title_str}: {exc}")
            continue

        for page_group in page_groups:
            pages += 1
            groups = page_group.speech_page_json.get("groups", {})
            engine = page_group.ocr_index
            page = page_group.fanta_page

            for group in groups.values():
                speaker = group.get("speaker")
                if not isinstance(speaker, str):
                    continue
                if speaker.startswith(OTHER_PREFIX):
                    others[speaker] += 1
                if speaker != "none" and "identified_by" not in group:
                    no_evidence[title_str] += 1

            for gid, text in residue_on_page(groups):
                snippet = text[:40].replace("\n", "\\n")
                residue.append(f"{title_str} {page} {engine} g{gid}  {snippet!r}")

    drift = find_drift(others)
    _report_drift(drift, others)
    _report_evidence(no_evidence)
    _report_residue(residue)

    if skipped:
        print(f"\n!! {len(skipped)} title(s) NOT checked -- stale panel-segments mtime:")
        for line in skipped[:MAX_LISTED]:
            print(f"     {line}")

    print(f"\nSwept {pages} page(s) across {len(titles)} title(s).")
    if strict and (drift or no_evidence or residue or skipped or not pages):
        raise SystemExit(1)


def _report_drift(drift: dict[str, list[str]], others: Counter[str]) -> None:
    """Print `other:` speakers that collapse onto one another."""
    print(f"=== other: speakers that differ only by case or an article: {len(drift)} ===")
    for _, names in sorted(drift.items())[:MAX_LISTED]:
        counts = ", ".join(f"{n} ({others[n]})" for n in names)
        print(f"     {counts}")
    if drift:
        print("  Pick one spelling and retire the other.")


def _report_evidence(no_evidence: Counter[str]) -> None:
    """Print titles carrying speakers with no recorded evidence."""
    total = sum(no_evidence.values())
    print(f"\n=== speaker set with no identified_by: {total} group(s) ===")
    for title_str, count in no_evidence.most_common(MAX_LISTED):
        print(f"     {count:>5}  {title_str}")
    if total:
        print("  Mostly a cohort read before the field existed.")
        print("  Queue them with: barks-speech find --missing-evidence --queue FILE")


def _report_residue(residue: list[str]) -> None:
    """Print groups that look seeded from a neighbour."""
    print(f"\n=== possible Copy-In residue: {len(residue)} group(s) ===")
    for line in residue[:MAX_LISTED]:
        print(f"     {line}")
    if len(residue) > MAX_LISTED:
        print(f"     ... and {len(residue) - MAX_LISTED} more")
    if residue:
        print("  A hand-added group whose ai_text another group on the page has too.")
        print("  A heuristic: a word the art letters twice is not a fault.")


if __name__ == "__main__":
    main()
