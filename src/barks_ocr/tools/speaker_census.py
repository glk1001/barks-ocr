# ruff: noqa: T201
"""Census of the speaker attributions recorded across the prelim OCR corpus.

``vision_apply`` and the kivy editor both canonicalize what they write, but a
free-form ``other:`` name is still only text: two spellings of one character
remain two speakers and nothing downstream reconciles them.  This walks the
corpus and prints what has actually accumulated — counts per name, spellings
that differ only in case, names whose words sit inside another's, and the names
recurring often enough to be worth promoting into the roster in
``utils/vision_schema.py``.

Read-only.  It reports what a human should decide about; it changes nothing.
"""

from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

import typer
from barks_fantagraphics.barks_titles import STR_TITLE_TO_ENUM
from barks_fantagraphics.comics_database import ComicsDatabase
from barks_fantagraphics.ocr_file_paths import OCR_PRELIM_DIR
from barks_fantagraphics.speech_groupers import SpeechGroups
from comic_utils.common_typer_options import TitleArg, VolumesArg

from barks_ocr.utils.story_cast import story_characters
from barks_ocr.utils.title_selection import owned_page_groups, resolve_titles_with_one_pagers
from barks_ocr.utils.vision_schema import (
    OTHER_PREFIX,
    ROSTER,
    SPEAKER_KEY,
    normalize_speaker,
    speaker_key,
)

app = typer.Typer()

# A free-form name seen this often is no longer a one-off. Promoting it to the
# roster makes it exact-matched, so its spelling can no longer drift.
DEFAULT_PROMOTE_AT = 10

# How many places to name when listing where a spelling was used.
MAX_SHOWN_OCCURRENCES = 4

# Every groups file in the prelim tree, for the coverage line of an unfiltered run.
GROUPS_GLOB = "*/*-easyocr-gemini-prelim-groups.json"

# Dropped from the front of a free-form name before comparing two of them, so
# that `a policeman` and `the policeman` collapse onto one another.
LEADING_ARTICLES = frozenset({"a", "an", "the"})


@dataclass(frozen=True)
class Occurrence:
    """Where one speaker value was found."""

    title: str
    volume: int
    fanta_page: str
    engine: str
    group_id: str

    def __str__(self) -> str:
        """Return the compact 'vol 1 p077 easyocr g3' form used in the report."""
        return f"vol {self.volume} p{self.fanta_page} {self.engine} g{self.group_id}"


@dataclass
class Walk:
    """Every stored speaker value mapped to where it occurs, and what was walked."""

    found: dict[str, list[Occurrence]]
    files: set[Path]
    unplaced: list[str]


def _collect(
    comics_database: ComicsDatabase, speech_groups: SpeechGroups, title_list: list[str]
) -> Walk:
    """Walk each title's own pages and gather every stored speaker value.

    Only pages a title owns are counted (``owned_page_groups``). The page map alone
    reaches into a story's neighbours, which counted a one-pager's lines as the
    story's and judged them against the story's cast.
    """
    walk = Walk(defaultdict(list), set(), [])
    for title_str in title_list:
        try:
            volume = comics_database.get_fanta_volume_int(title_str)
            page_groups = owned_page_groups(comics_database, speech_groups, title_str)
        except Exception:  # noqa: BLE001 -- a title that cannot be placed is reported
            walk.unplaced.append(title_str)
            continue
        for page_group in page_groups:
            walk.files.add(page_group.ocr_prelim_groups_json_file.resolve())
            for group_id, group in page_group.speech_page_json.get("groups", {}).items():
                speaker = group.get(SPEAKER_KEY)
                if isinstance(speaker, str) and speaker:
                    walk.found[speaker].append(
                        Occurrence(
                            title_str,
                            volume,
                            page_group.fanta_page,
                            page_group.ocr_index.value,
                            group_id,
                        )
                    )
    return walk


def _print_counts(heading: str, counts: list[tuple[str, int]]) -> None:
    if not counts:
        return
    print(f"\n{heading}")
    width = max(len(name) for name, _ in counts)
    for name, count in counts:
        print(f"  {name.ljust(width)}  {count:5d}")


def _by_count(pairs: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """Sort by descending count, then by name so equal counts are stable."""
    return sorted(pairs, key=lambda kv: (-kv[1], kv[0]))


def _print_variants(found: dict[str, list[Occurrence]]) -> bool:
    """Print spellings that collapse onto one speaker. Returns whether any exist."""
    by_key: dict[str, list[str]] = defaultdict(list)
    for speaker in found:
        by_key[speaker_key(speaker)].append(speaker)
    variants = {key: spellings for key, spellings in by_key.items() if len(spellings) > 1}
    if not variants:
        return False

    print("\nVariant spellings — one speaker recorded more than one way:")
    for key in sorted(variants):
        print(f'  "{key}"')
        for spelling in sorted(variants[key]):
            places = found[spelling]
            shown = ", ".join(str(o) for o in places[:MAX_SHOWN_OCCURRENCES])
            more = (
                f", +{len(places) - MAX_SHOWN_OCCURRENCES} more"
                if len(places) > MAX_SHOWN_OCCURRENCES
                else ""
            )
            print(f"    {spelling!r:40} {len(places):4d}   {shown}{more}")
    return True


def _content_words(speaker: str) -> frozenset[str]:
    """Return the free-form name's words, lower-cased, with a leading article dropped.

    The article goes because ``a policeman`` and ``the policeman`` are one
    character; nothing else is stemmed, so ``a mine guard`` and ``the mine
    guards`` stay distinct — those singular/plural pairs are usually deliberate
    and flagging them would be noise.

    Args:
        speaker: A free-form speaker value, ``other:`` prefix included.

    Returns:
        The word set used to compare two names for containment.

    """
    words = speaker[len(OTHER_PREFIX) :].casefold().split()
    if words and words[0] in LEADING_ARTICLES:
        words = words[1:]
    return frozenset(words)


def _print_near_duplicates(found: dict[str, list[Occurrence]]) -> bool:
    """Print free-form names whose words sit inside another's. Returns whether any exist.

    This is the gap :func:`_print_variants` leaves: it keys on case alone, so it
    reports ``other:Crows`` against ``other:crows`` and says nothing about
    ``other:the pilot`` sitting beside ``other:the crop-duster pilot``. That pair
    really happened, in Vol. 23's *The Good Deeds*, and survived a full review.

    Suspects, not errors — the caller must read them. A shorter name can be a
    genuinely different character.

    Compared WITHIN a title only. One story should call one character one thing;
    two stories need not, and across the corpus ``a judge`` sits inside ``a
    merit judge`` and ``the contest judge`` without any of them being a fault.
    Pairing across titles turned five volumes into nineteen suspects, nearly all
    of them unrelated people.
    """
    free_form = sorted(s for s in found if s.startswith(OTHER_PREFIX))
    titles_of = {s: {o.title for o in found[s]} for s in free_form}
    pairs: list[tuple[str, str, str]] = []
    for short in free_form:
        short_words = _content_words(short)
        if not short_words:
            continue
        for long in free_form:
            if long == short:
                continue
            shared = titles_of[short] & titles_of[long]
            if not shared:
                continue
            long_words = _content_words(long)
            # A proper subset is the containment case; equal sets are two
            # spellings that differ only by an article, which is the same fault.
            if short_words < long_words or (short_words == long_words and short < long):
                pairs.append((short, long, min(shared)))
    if not pairs:
        return False

    print("\nPossible near-duplicates — within one title, a name whose words sit")
    print("inside another's. NOT errors: read them. Some singular/plural and role")
    print("pairs are deliberate.")
    for short, long, title in pairs:
        print(f"  {title}")
        print(f"    {short[len(OTHER_PREFIX) :]!r:32} {len(found[short]):4d}")
        print(f"      inside {long[len(OTHER_PREFIX) :]!r:25} {len(found[long]):4d}")
    return True


def _story_casts(title_list: list[str]) -> dict[str, frozenset[str]]:
    """Return each title's database-tagged cast, the names it may use without the prefix."""
    return {t: frozenset(story_characters(STR_TITLE_TO_ENUM[t])) for t in title_list}


def _is_story_cast(speaker: str, place: Occurrence, casts: Mapping[str, frozenset[str]]) -> bool:
    """Return whether a bare *speaker* is in the tagged cast of the title it occurs in."""
    return speaker in casts.get(place.title, frozenset())


def _print_anomalies(
    found: dict[str, list[Occurrence]], casts: Mapping[str, frozenset[str]]
) -> bool:
    """Print values that are off-roster or not in canonical form. Returns whether any exist.

    A bare name in the story's tagged cast is legal there and nowhere else, so
    both checks are made per occurrence against its own title's cast. Judged
    against the roster alone, every story-cast name (`The Beagle Boys`, `Goldie
    O'Gilt`) reported as off-roster in every story it was correctly used in.
    """
    off_roster: dict[str, list[Occurrence]] = {}
    non_canonical: dict[tuple[str, str], int] = defaultdict(int)
    for speaker, places in found.items():
        for place in places:
            if (
                speaker not in ROSTER
                and not speaker.startswith(OTHER_PREFIX)
                and not _is_story_cast(speaker, place, casts)
            ):
                off_roster.setdefault(speaker, []).append(place)
            canonical = normalize_speaker(speaker, casts.get(place.title, frozenset()))
            if canonical != speaker:
                non_canonical[speaker, canonical] += 1
    if off_roster:
        print("\nOff-roster values — not a roster name, the story's tagged cast, or 'other:':")
        for speaker, count in _by_count([(s, len(p)) for s, p in off_roster.items()]):
            print(f"  {speaker!r:40} {count:5d}   {off_roster[speaker][0]}")
    if non_canonical:
        print("\nNot in canonical form — written before normalization, or by hand:")
        for (speaker, canonical), count in sorted(non_canonical.items()):
            print(f"  {speaker!r:40} -> {canonical!r}  ({count})")
    return bool(off_roster or non_canonical)


def _report(
    found: dict[str, list[Occurrence]], casts: Mapping[str, frozenset[str]], promote_at: int
) -> None:
    """Print the whole census."""
    total = sum(len(places) for places in found.values())
    if not total:
        print("No speaker attributions recorded yet.")
        return

    by_engine = Counter(o.engine for places in found.values() for o in places)
    engines = ", ".join(f"{count} {engine}" for engine, count in sorted(by_engine.items()))
    print(f"{total} group(s) carry a speaker across {len(found)} distinct value(s): {engines}.")
    print("Both engines are counted — a line annotated on each is counted twice.")

    _print_counts("Roster", _by_count([(s, len(p)) for s, p in found.items() if s in ROSTER]))
    _print_counts(
        "Story cast (tagged in the database for the story)",
        _by_count(
            [
                (s, n)
                for s, p in found.items()
                if s not in ROSTER and (n := sum(_is_story_cast(s, o, casts) for o in p))
            ]
        ),
    )

    free_form = {s: p for s, p in found.items() if s.startswith(OTHER_PREFIX)}
    # Quoted, so a name stored with stray whitespace is visible as such here and
    # not merely mentioned further down.
    _print_counts(
        f'Free-form ("{OTHER_PREFIX}")',
        _by_count([(repr(s[len(OTHER_PREFIX) :]), len(p)) for s, p in free_form.items()]),
    )

    # Totalled across spellings, so a name split three ways still reads as one.
    totals: dict[str, int] = defaultdict(int)
    for speaker, places in free_form.items():
        totals[speaker_key(speaker)] += len(places)
    candidates = _by_count([(k, n) for k, n in totals.items() if n >= promote_at])
    if candidates:
        print(f"\nPromotion candidates (>= {promote_at} uses) — worth a roster entry:")
        for name, count in candidates:
            print(f"  {name[len(OTHER_PREFIX) :]!r:40} {count:5d}")
        print("  Add to SPEAKER_OPTIONS in utils/vision_schema.py; roster.txt regenerates.")

    flagged = _print_variants(found)
    flagged = _print_near_duplicates(found) or flagged
    flagged = _print_anomalies(found, casts) or flagged
    if not flagged:
        print("\nNo variant spellings, no near-duplicates and nothing off-roster.")


@app.command(help="Report the speaker attributions accumulated across the prelim OCR corpus.")
def main(
    volumes_str: VolumesArg = "",
    title_str: TitleArg = "",
    promote_at: Annotated[
        int,
        typer.Option("--promote-at", help="Free-form uses at which to suggest a roster entry."),
    ] = DEFAULT_PROMOTE_AT,
) -> None:
    comics_database = ComicsDatabase()
    title_list = resolve_titles_with_one_pagers(comics_database, volumes_str, title_str)
    speech_groups = SpeechGroups(comics_database)
    walk = _collect(comics_database, speech_groups, title_list)

    print(f"Speaker census over {len(title_list)} title(s), one-pagers included.")
    if walk.unplaced:
        print(f"Not placed, so not counted: {', '.join(walk.unplaced)}.")
    if not volumes_str and not title_str:
        on_disk = {p.resolve() for p in Path(OCR_PRELIM_DIR).glob(GROUPS_GLOB)}
        missed = len(on_disk - walk.files)
        print(f"Groups files walked: {len(walk.files & on_disk)} of {len(on_disk)} on disk.")
        if missed:
            print(f"  {missed} file(s) belong to no title walked: their speakers are not counted.")
    _report(walk.found, _story_casts(title_list), promote_at)


if __name__ == "__main__":
    app()
