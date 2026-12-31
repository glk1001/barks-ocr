# ruff: noqa: INP001, T201 -- a standalone script, not a package module, and
# printing the report is the whole point of running it.
"""Audit finished volumes: every page read, reviewed and transcribed faithfully.

    uv run --offline python scripts/vision/volume_audit.py VOLUMES [-o QUEUE] [--details N]
        [--padding]

    uv run --offline python scripts/vision/volume_audit.py 12 -o ~/barks-vision/audit-12.txt
    uv run --offline python scripts/vision/volume_audit.py 1-24,30

The per-title close-out (``scripts/closeout.sh --stage review``) runs most of these
checks when a title closes, but a volume keeps changing after that -- adds, merges,
re-sorts, corpus sweeps -- and running the close-out per title spawns a process per
check, which over a volume of titles takes hours. This runs every check once, in one
process, over whole volumes, and READS ONLY: it writes nothing but the queue file.

It prints how much of each volume it looked at, one row per check per volume and a verdict
per volume, then the pages a check could not judge and up to
``--details`` findings per check, and with ``-o`` writes every finding as a kivy-editor
queue (``volume page engine group kind [detail]``; the editor shows the detail in its
info line). A finding about a page rather than a group
is parked on the page's first group, as the missed-text queues are.

A PASS SPEAKS ONLY FOR WHAT WAS LOOKED AT. A check that cannot judge a page finds
nothing there, which reads the same as a clean page, so each such page is counted under
``not judged`` and listed with its reason. It does not fail the volume. A volume with no
groups at all does: until 2026-12-30 that was a PASS. Exits 1 when any volume fails.

SILENCING A WARN THAT IS RIGHT. A near typo goes in ``near-typos-ok.txt``, which accepts
the word in that one place, a broken word in ``rare-word-allow.txt``, and near misses and
raw text in ``missed-text-ignore.txt``. A printed slip that is itself a word
(``WERE`` for ``WE'RE``) raises no warn at all, and is recorded in ``printed-slips.txt``
so that it is neither corrected nor raised again. The glyph, self-named and voiced-sound
checks have no word to list, so they are dismissed on the group instead, with the
editor's Mark OK popup (``glyphs-are-right``, ``speaker-names-self``,
``noise-is-not-a-voice``), which their queue lines pre-tick.

ONE ENGINE. Since the prelim repo's ``two-engines-final`` tag (2026-12-14) the easyocr
file is the only copy of a page that is edited, so this reads easyocr alone and reports
each finding once. The checks that compared the engines -- engine speakers, seed copy,
engine text diff, and ``ocr_check``'s cross-engine issues -- went with the second copy.

THE TWO KINDS OF CHECK.

A **FAIL** check measures completeness: a volume with any count there is not
finished. A **WARN** check is a heuristic, and its count is a list to read, not a
defect total -- every one of them flags some correct lettering. Which is which was
ruled 2026-10-12:

FAIL
  unread pages         a page with groups but no ``vision_note`` on any of them: the
                       vision pass never ran there. Counts one-pagers, which
                       ``vision-status`` deliberately skips (``one_pager_todo.py``).
  corrections          a text or type correction still outstanding (``vision-corrections``).
  unreviewed speakers  a speaker never ticked reviewed.
  missed text          lettering in the page capture that no group covers, not on
                       ``missed-text-ignore.txt``.
  structure            ``ocr_check``'s structural faults: a malformed box, an invalid
                       type or markup, empty text, groups out of order, a bad panel_num.
  panel tags           a page whose panel tags are not on the panels it has now: its
                       segments were made again, or a panel was renumbered by hand, and
                       the tags did not follow. Nothing in the editor fixes it, so it
                       is not written to the queue. Run ``barks-ocr-panel-tags rebox
                       --volume N --write --renumber``, which moves the page's OCR
                       groups and capture notes too, and can only do so while the tags
                       still hold the old boxes. It leaves alone a page that lost a
                       panel and rows numbered wrongly on the right boxes: those are
                       put right by hand. A volume with no tags has nothing to find.
                       Also a page with panel outlines whose irregular-panels label is
                       not ``yes``: a gentle slant scores nothing on the pixel measure,
                       so such a page never reaches the review. Label it with
                       ``barks-ocr-panel-tags irregular-label --volume N --add PAGE``.
  outline cut          lettering a panel's box holds and its outline leaves out, with
                       no other panel holding it either: the outline was traced round
                       a balloon touching the frame line as if it were outside the
                       panel. ``box_outside_panel`` misses it, the outline running a
                       few pixels from every corner of the box. Re-trace the outline;
                       nothing in the editor fixes it, so it is not written to the
                       queue.

WARN
  art cut              a panel whose outline goes round a pocket of its own art and
                       leaves it out: the trace leaked in through a break in the frame
                       line. ``outline cut`` is about lettering and misses it. Look at
                       the page with ``just show-panel-bounds``, then close the break on
                       a copy of it and trace that (``just outline-page N PAGE --panels P
                       --force --image COPY``, both in ``barks-comic-building``). Not
                       written to the queue, for the reason ``outline cut`` is not.
  near-missed text     capture lettering a group nearly matches -- usually the capture
                       off by a letter, sometimes a truncated group.
  raw text             text the raw OCR read inside a panel, where no group's box is
                       (``barks_ocr.utils.raw_text``). It does not need the capture to
                       have listed the lettering, which ``missed text`` does. Often a
                       plate or a sign cut short by its box.
  end logo             a story whose last page has no ``the End`` group, and is not in
                       ``no-end-logo.txt``, the pages whose art has none. One-pagers are
                       skipped: a gag page rarely carries the logo, and 18 of Vol. 12's
                       27 hits were one-pagers.
  census               an off-roster speaker, or one written in a non-canonical form;
                       or a ``REPRINTED_PAGES`` entry whose page is not filed where
                       the entry says.
  untagged cast        an ``other:`` speaker whose name is a database character tag the
                       story does not carry -- Grandma Duck in a story not tagged with
                       her. The name is right and the tag is missing, so the fix is in
                       the reader's ``barks_tags_data.py``, after which the name is
                       written bare. A page that reprints another story's page is
                       not a missing tag: it goes in ``REPRINTED_PAGES``
                       (``story_cast.py``), which lends its owner the cast. An unnamed
                       member of a troop (``other:a Junior Woodchuck``) in a story not
                       tagged with the troop is reported here too.
  hidden cast          an ``other:`` speaker that is one of this story's tagged cast
                       give or take a title or an article -- ``other:Professor
                       McFiendy`` in a story tagged Argus McFiendy -- or an unnamed
                       member of a troop the story is tagged with (``other:a Junior
                       Woodchuck``; ``vision_schema.TROOPS``). Write the tag's name
                       plain. A label that says more than the name
                       (``other:Magica's raven``) is somebody else and is not listed,
                       and neither is a character behind a description that never
                       uses the name (``other:the firebug cop``): only reading the
                       dialogue finds that one.
  layout               ``ocr_check``'s other issues: fit, line packing, box size, panel
                       overhang, the dismissable checks.
  padding              (``--padding`` only) ``box_too_tight``/``box_too_loose`` against
                       the ink. Reads every page image: about a minute a volume.
  split word           a rare word that only makes sense joined to its neighbour --
                       a word broken across a line that lost its hyphen, or gained a space.
                       Two halves lettered with a hyphen on one line (``GATE-CRASHERS``)
                       are a spelling, not a break, and pass -- unless the corpus writes
                       the joined word elsewhere, which is how ``ELE-PHANT`` still shows.
                       A faithful one of those goes in ``rare-word-allow.txt`` as the pair.
  line hyphen          a plain hyphen at a line end inside a word the corpus writes as
                       one -- ``WOOD-`` / ``CHUCKS``. The house mark for a broken word is
                       a soft hyphen, which is what lets a search find the joined word;
                       a plain one indexes it as two. A compound that really is
                       hyphenated goes in ``rare-word-allow.txt`` as ``OUT-WORN``.
  near typo            a rare word one edit from a common word the corpus uses
                       elsewhere -- ``HORNING`` for MORNING, but also faithful dialect,
                       ``HISSELF``. Look at the art, and copy a faithful one to
                       ``near-typos-ok.txt`` as it is shown here, ``CUT [IM] TO`` after its
                       volume and page. It is accepted there and nowhere else, since
                       allowing ``'IM`` everywhere would hide an ``I'M`` read without its
                       apostrophe.
  glyphs               a digit inside a word, lowercase in all-capitals lettering, a
                       ``|``, unbalanced brackets, a doubled small word (``THE THE``).
                       Mark OK as ``glyphs-are-right`` when it is what is printed.
  placeholder          a description standing in for lettering nobody can transcribe,
                       in a wording other than ``vision_schema.LETTERING_PLACEHOLDERS``:
                       a bracketed run with lowercase in it, a listed placeholder in
                       the wrong case, or a parenthesised sentence about symbols or
                       script. Printed brackets hold capitals and are left alone.
  printed slip         an entry in ``printed-slips.txt`` -- an artist's slip kept as
                       printed -- whose printed wording is no longer on its page, or
                       whose page the volume does not have. The first usually means
                       somebody corrected it: put the printed wording back, or delete
                       the entry if the art turns out to agree with the correction.
  self-named speaker   a roster speaker whose own name is in their line -- the
                       cheapest sign of a swapped pair, though Barks's characters do
                       announce themselves. Mark OK as ``speaker-names-self``.
  speaker/type         dialogue or thought with no speaker, or with ``none``. Narration
                       against the narrator is the ``narration`` FAIL row instead.
                       Read pages only.
  voiced sound         a ``sound_effect`` that looks like a voice, which makes it
                       ``dialogue``: it has a speaker and sits in a balloon, or it is a
                       cry, a laugh or an animal's call however it is lettered
                       (``barks_ocr.utils.voiced_sounds``, which says what each test
                       misses). Flute and horn notes are left alone. The one check but
                       ``padding`` that opens page images, and only those of pages with
                       such a noise. A burst, a machine or a toy is Marked OK as
                       ``noise-is-not-a-voice``.

``narration`` is the one speaker/type pairing that FAILS: a group typed narration whose
speaker is not the narrator, or the narrator on any other type. The reviewer ruled on
2026-12-15 that the two always go together, after all 37 groups that broke it proved
wrong. Fix it in the editor -- the caption takes the narrator, or the balloon takes
``dialogue`` -- and ``vision_apply`` refuses the pair from a new pass. Read pages only.

THE RARE-WORD CHECKS count words over the WHOLE corpus, not the volume asked for, so
a word is rare only if Barks rarely uses it. Dictionary: enchant ``en_US`` and
``en_GB`` plus ``src/barks_ocr/resources/batch-ocr-barks-words.txt`` and
``scripts/vision/rare-word-allow.txt``. Sound effects, signs and titles are skipped,
and so are dialect ``-IN'`` endings whose ``-ING`` form is a word and runs of three
repeated letters (a growl). Measured 2026-10-12 over the corpus: 92 split-word
candidates and 457 near typos, mixed real misreads and faithful dialect. All 435 left on 2026-12-30
were compared with the art: one was a misread.

THE LINE-HYPHEN CHECK uses the same counts but reads every type of group, since a sign
breaks a word as a balloon does. It reports a break only when the joined word (or its
plural or singular) is used at least twice elsewhere and the corpus never writes the
two halves with a hyphen inside a line. That is deliberately narrow: a rare compound
broken at its own hyphen cannot be told from a broken word, and 60 such were left out
when the check was built (2026-12-14, after 11 real ones were found and fixed).

Assumes the barks-ocr repo as the working directory, so the barks path dependencies
and the sibling scripts in ``scripts/vision`` import. The prelim directory is
``OCR_PRELIM_DIR``; ``BARKS_OCR_PRELIM_DIR`` moves it.
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import cache
from itertools import pairwise
from pathlib import Path

import audit_missed_text as missed
import enchant
import numpy as np
from barks_fantagraphics.barks_titles import STR_TITLE_TO_ENUM, Titles
from barks_fantagraphics.comics_database import ComicsDatabase
from barks_fantagraphics.comics_helpers import get_title_from_volume_page, get_titles
from barks_fantagraphics.ocr_file_paths import OCR_PRELIM_DIR, OCR_RAW_DIR
from barks_fantagraphics.panel_boxes import TitlePanelBoxes
from barks_fantagraphics.speech_groupers import OcrTypes, SpeechGroups, SpeechPageGroup
from barks_fantagraphics.speech_markup import strip_markup
from comic_utils.panel_segmentation import get_panel_outlines
from comic_utils.pil_image_utils import load_pil_image_for_reading
from intspan import intspan
from loguru import logger
from spellchecker import SpellChecker

from barks_ocr.tools.ocr_check import (
    LineHeightLimits,
    OcrChecker,
    _page_median_line_height,
)
from barks_ocr.tools.panel_tags import (
    IRREGULAR,
    get_panel_tags_root,
    load_segments,
    tagged_pages,
)
from barks_ocr.tools.vision_corrections import _type_correction
from barks_ocr.utils.box_padding import judge_padding, page_image_file
from barks_ocr.utils.end_logo import is_end_logo, load_pages_without_end_logo
from barks_ocr.utils.group_checks import (
    GLYPHS_OK_ISSUE,
    NOT_A_VOICE_ISSUE,
    SELF_NAMED_OK_ISSUE,
    is_acknowledged,
)
from barks_ocr.utils.outline_cuts import find_art_cuts, find_outline_cut
from barks_ocr.utils.panel_tag_rows import describe_out_of_step, describe_unlabelled_outlines
from barks_ocr.utils.raw_text import find_unboxed, load_raw_pieces
from barks_ocr.utils.story_cast import REPRINTED_PAGES, all_character_tags, story_characters
from barks_ocr.utils.text_correction import get_text_correction
from barks_ocr.utils.vision_schema import (
    LETTERING_PLACEHOLDERS,
    OTHER_PREFIX,
    ROSTER,
    SPEAKER_KEY,
    SPEAKER_REVIEWED_KEY,
    VISION_NOTE_KEY,
    hidden_cast_name,
    narration_mismatch,
    normalize_speaker,
    troop_of_member,
)
from barks_ocr.utils.voiced_sounds import find_cry, is_in_balloon, is_instrument

GROUPS_SUFFIX = "-gemini-prelim-groups.json"
EASY = OcrTypes.EASYOCR.value  # the one engine whose prelim files are still edited
ALLOW_FILE = Path(__file__).with_name("rare-word-allow.txt")
NEAR_TYPOS_OK_FILE = Path(__file__).with_name("near-typos-ok.txt")
SLIPS_FILE = Path(__file__).with_name("printed-slips.txt")
BARKS_WORDS = Path(__file__).parents[2] / "src/barks_ocr/resources/batch-ocr-barks-words.txt"

FAIL, WARN = "FAIL", "WARN"
# (key, label, gate), in report order.
CHECKS: tuple[tuple[str, str, str], ...] = (
    ("unread", "unread pages", FAIL),
    ("corrections", "corrections", FAIL),
    ("unreviewed", "unreviewed speakers", FAIL),
    ("missed", "missed text", FAIL),
    ("structure", "structure", FAIL),
    ("narration", "narration", FAIL),
    ("panel_tags", "panel tags", FAIL),
    ("outline_cut", "outline cut", FAIL),
    ("art_cut", "art cut", WARN),
    ("near_missed", "near-missed text", WARN),
    ("raw_text", "raw text", WARN),
    ("end_logo", "end logo", WARN),
    ("census", "census", WARN),
    ("untagged_cast", "untagged cast", WARN),
    ("hidden_cast", "hidden cast", WARN),
    ("layout", "layout", WARN),
    ("padding", "padding", WARN),
    ("split_word", "split word", WARN),
    ("line_hyphen", "line hyphen", WARN),
    ("near_typo", "near typo", WARN),
    ("glyphs", "glyphs", WARN),
    ("placeholder", "placeholder", WARN),
    ("printed_slip", "printed slip", WARN),
    ("self_named", "self-named speaker", WARN),
    ("speaker_type", "speaker/type", WARN),
    ("voiced_sound", "voiced sound", WARN),
)
GATE = {key: gate for key, _, gate in CHECKS}

# ocr_check issue types that mean the stored data is malformed rather than doubtful.
STRUCTURAL_ISSUES = frozenset(
    {
        "bad_text_box",
        "invalid_markup",
        "invalid_type",
        "empty_text",
        "groups_out_of_order",
        "panel_unassigned",
        "panel_num_fixable",
        "panel_num_out_of_range",
        "panel_num_mismatch",
    }
)
PADDING_ISSUES = frozenset({"box_too_tight", "box_too_tight_deep", "box_too_loose"})

BALLOON_TYPES = frozenset({"dialogue", "thought", "narration"})
SPOKEN_TYPES = frozenset({"dialogue", "thought"})
NO_SPEAKER = "none"

# The names a roster speaker could be addressed by in their own line.
SELF_NAMES: dict[str, tuple[str, ...]] = {
    "Donald": ("DONALD",),
    "Scrooge": ("SCROOGE", "MCDUCK"),
    "Huey": ("HUEY",),
    "Dewey": ("DEWEY",),
    "Louie": ("LOUIE",),
    "Daisy": ("DAISY",),
    "Gladstone": ("GLADSTONE",),
    "Gyro": ("GYRO", "GEARLOOSE"),
}

# A Latin letter, accented ones too: an ASCII class cuts a Spanish word at its accent
# (Vol. 14 016 g7), and the split-word check then offers the front half joined to the
# back. Not `\w` less the digits, which also takes the subscript in `CO₂` and the Greek
# in a sum.
_L = r"[A-Za-z\u00C0-\u00D6\u00D8-\u00F6\u00F8-\u017F]"
WORD = re.compile(rf"{_L}(?:{_L}|')*{_L}|{_L}")
ENTITY = re.compile(r"&[a-z]+;")
SOFT_HYPHEN_BREAK = re.compile("\u00ad\\s*")  # as `name_grep` joins it
TRIPLE_LETTER = re.compile(r"(.)\1\1")
# A word written with hyphens inside one line, and a plain hyphen at a line's end with
# a letter on each side of the break. `_plain` has already joined the soft-hyphen breaks.
HYPHENATED = re.compile(rf"(?:{_L}|')+(?:-(?:{_L}|')+)+")
LINE_END_HYPHEN = re.compile(rf"((?:{_L}|')+)-\n((?:{_L}|')+)")
LINE_HYPHEN_MIN_JOINED = 2  # the joined word must be used this often elsewhere
RARE_MAX_COUNT = 2  # a word used this many times or fewer across the corpus is rare
TYPO_MIN_ENGLISH_FREQ = (
    50_000  # the spellchecker package's frequency of the word it is one edit from...
)
TYPO_MIN_CORPUS_COUNT = 3  # ...which the corpus must also use this often
CAPITALS_SHARE = 0.9  # a group this upper-case is all-capitals lettering
DIGIT_IN_WORD = re.compile(r"\b(?=[A-Z0-9']*[A-Z])(?=[A-Z0-9']*[0-9])[A-Z0-9']+\b")
# A run in literal square brackets, and one in parentheses that describes lettering
# instead of transcribing it. `strip_markup` has turned `&bl;`/`&br;` back into brackets.
BRACKETED = re.compile(r"\[([^\[\]]*)\]")
DESCRIBES_LETTERING = re.compile(
    r"\([^()]*\b(symbols?|glyphs?|script|unintelligible|illegible|hieroglyph\w*|formulas?)\b[^()]*\)",
    re.IGNORECASE,
)
SLIP_LINE = re.compile(r"(\d+)\s+(\d{3})\s+(\S.*?)\s+->\s+(\S.*)")
ORDINAL_OR_CODE = re.compile(r"^\d+(ST|ND|RD|TH|S|'S)$|^[A-Z]-?\d+$|^\d+[A-Z]$")
LOWER_WORD = re.compile(r"\b\w*[a-z]\w*\b")
MC_NAME = re.compile(r"^Mc[A-Z]")
DOUBLED = re.compile(r"\b([A-Z]+)\s+\1\b")
FUNCTION_WORDS = frozenset(
    [
        "THE",
        "A",
        "AN",
        "TO",
        "OF",
        "AND",
        "IS",
        "IN",
        "IT",
        "I",
        "YOU",
        "WE",
        "HE",
        "SHE",
        "THEY",
        "THAT",
        "THIS",
        "FOR",
        "ON",
        "AT",
        "BE",
        "WITH",
        "MY",
        "YOUR",
        "ARE",
        "WAS",
    ]
)


@dataclass(frozen=True)
class Finding:
    """One thing the audit found, and where."""

    check: str
    volume: int
    page: str
    engine: str | None  # None: the finding is about the page, not one engine's file
    group_id: str | None  # None: the finding is about the page, not a group
    detail: str


@dataclass(frozen=True)
class NotJudged:
    """A page one check could not judge, so that finding nothing there means nothing."""

    check: str
    volume: int
    page: str
    reason: str


@dataclass(frozen=True)
class VolumeAudit:
    """One volume's findings, and how much of the volume they speak for."""

    volume: int
    pages: int
    groups: int
    findings: list[Finding]
    not_judged: list[NotJudged]

    def failing(self) -> list[str]:
        """Return why the volume is not finished: nothing to look at, or its FAIL checks."""
        if not self.groups:
            return ["nothing to audit"]
        found = {f.check for f in self.findings}
        return [label for key, label, gate in CHECKS if gate == FAIL and key in found]


@dataclass
class Page:
    """One page of one volume, its groups file as stored."""

    volume: int
    page: str
    title: str
    engines: dict[str, dict] = field(default_factory=dict)  # engine -> page JSON

    def groups(self, engine: str) -> dict[str, dict]:
        """Return one engine's groups, or an empty dict when it has none."""
        return self.engines.get(engine, {}).get("groups", {})

    def first_group(self) -> str | None:
        """Return the lowest group id on the page, to park a page-level finding on."""
        ids = {int(g) for e in self.engines for g in self.groups(e)}
        return str(min(ids)) if ids else None

    def is_read(self) -> bool:
        """Return whether the vision pass ran here: ``vision_status``'s own definition."""
        return any(VISION_NOTE_KEY in g for g in self.groups(EASY).values())


def _rect(text_box: list) -> tuple[int, int, int, int]:
    xs, ys = ([int(point[axis]) for point in text_box] for axis in (0, 1))
    return min(xs), min(ys), max(xs), max(ys)


def _plain(group: dict) -> str:
    # A soft hyphen is the corpus's mark for one word broken across lines, so join it
    # before anything splits into words: left in, each half of a broken word reads as
    # its own rare non-word and the split-word check reports correct lettering.
    text = SOFT_HYPHEN_BREAK.sub("", strip_markup(group.get("ai_text") or ""))
    return ENTITY.sub(" ", text)


# ── Loading ───────────────────────────────────────────────────────────────────


def _volume_dir(volume: int) -> Path | None:
    hits = sorted(OCR_PRELIM_DIR.glob(f"Carl Barks Vol. {volume} - *"))
    return hits[0] if hits else None


def load_pages(comics_database: ComicsDatabase, volume: int) -> list[Page]:
    """Load every easyocr groups file in the volume's prelim directory, keyed by page.

    The volume's own files rather than its titles' page maps, so one-pagers are
    included and no page is counted under two titles.
    """
    vol_dir = _volume_dir(volume)
    if vol_dir is None:
        return []
    pages: dict[str, Page] = {}
    for path in sorted(vol_dir.glob(f"*-{EASY}{GROUPS_SUFFIX}")):
        page, engine = path.name[:3], path.name.split("-")[1]
        if page not in pages:
            title, _ = get_title_from_volume_page(comics_database, volume, page)
            pages[page] = Page(volume, page, title or "")
        pages[page].engines[engine] = json.loads(path.read_text())
    return [pages[p] for p in sorted(pages)]


# ── Page-level checks ─────────────────────────────────────────────────────────


def check_unread(page: Page) -> list[Finding]:
    """Return the page as a finding when it has groups but the pass never ran there."""
    if not page.groups(EASY) or page.is_read():
        return []
    n = len(page.groups(EASY))
    return [Finding("unread", page.volume, page.page, None, page.first_group(), f"{n} groups")]


def check_corrections(page: Page) -> list[Finding]:
    """Return every outstanding text or type correction."""
    out = []
    for engine in page.engines:
        for gid, group in page.groups(engine).items():
            if (text := get_text_correction(group)) is not None:
                out.append(
                    Finding(
                        "corrections", page.volume, page.page, engine, gid, f"text: {text[1]!r}"
                    )
                )
            if (kind := _type_correction(group)) is not None:
                out.append(
                    Finding(
                        "corrections",
                        page.volume,
                        page.page,
                        engine,
                        gid,
                        f"type: {kind[0]} -> {kind[1]}",
                    )
                )
    return out


def check_unreviewed(page: Page) -> list[Finding]:
    """Return every speaker not ticked reviewed (``barks-speech find --unreviewed``)."""
    return [
        Finding("unreviewed", page.volume, page.page, engine, gid, group[SPEAKER_KEY])
        for engine in page.engines
        for gid, group in page.groups(engine).items()
        if group.get(SPEAKER_KEY) and not group.get(SPEAKER_REVIEWED_KEY)
    ]


def check_speaker_type(page: Page) -> list[Finding]:
    """Return groups whose speaker does not suit their type, on read pages only."""
    if not page.is_read():
        return []
    out = []
    for engine in page.engines:
        for gid, group in page.groups(engine).items():
            kind, speaker = group.get("type"), group.get(SPEAKER_KEY) or ""
            # Narration against the narrator, either way round, is a rule with no
            # exception and fails the volume; the rest is doubtful and only warns.
            if narration_mismatch(kind, speaker):
                check = "narration"
            elif kind in SPOKEN_TYPES and speaker in ("", NO_SPEAKER):
                check = "speaker_type"
            else:
                continue
            out.append(
                Finding(
                    check,
                    page.volume,
                    page.page,
                    engine,
                    gid,
                    f"{kind} by {speaker or '(no speaker)'}",
                )
            )
    return out


def check_self_named(page: Page) -> list[Finding]:
    """Return groups whose roster speaker is named in their own line."""
    out = []
    for engine in page.engines:
        for gid, group in page.groups(engine).items():
            if is_acknowledged(group, SELF_NAMED_OK_ISSUE):
                continue
            names = SELF_NAMES.get(group.get(SPEAKER_KEY) or "")
            text = _plain(group).upper()
            if names and any(re.search(rf"\b{n}\b", text) for n in names):
                out.append(
                    Finding(
                        "self_named",
                        page.volume,
                        page.page,
                        engine,
                        gid,
                        f"{group[SPEAKER_KEY]}: {text[:50]!r}",
                    )
                )
    return out


def check_glyphs(page: Page) -> list[Finding]:
    """Return groups with an implausible glyph sequence."""
    out = []
    for engine in page.engines:
        for gid, group in page.groups(engine).items():
            if is_acknowledged(group, GLYPHS_OK_ISSUE):
                continue
            raw = _plain(group)
            letters = [c for c in raw if c.isalpha()]
            capitals = (
                letters and sum(c.isupper() for c in letters) / len(letters) >= CAPITALS_SHARE
            )
            why = []
            if capitals:
                why += [
                    f"digit in {t}"
                    for t in DIGIT_IN_WORD.findall(raw)
                    if not ORDINAL_OR_CODE.match(t)
                ]
                why += [f"lowercase {w}" for w in LOWER_WORD.findall(raw) if not MC_NAME.match(w)]
            if "|" in raw:
                why.append("a |")
            if raw.count("(") != raw.count(")"):
                why.append("unbalanced brackets")
            why += [
                f"doubled {m.group(0)!r}"
                for m in DOUBLED.finditer(raw)
                if m.group(1) in FUNCTION_WORDS
            ]
            if why:
                out.append(
                    Finding("glyphs", page.volume, page.page, engine, gid, "; ".join(why)[:80])
                )
    return out


def check_placeholder(page: Page) -> list[Finding]:
    """Return groups whose stand-in for unreadable lettering is not a listed placeholder."""
    out = []
    for engine in page.engines:
        for gid, group in page.groups(engine).items():
            text = strip_markup(group.get("ai_text") or "")
            why = []
            for inside in BRACKETED.findall(text):
                wording = " ".join(inside.split())
                if wording in LETTERING_PLACEHOLDERS:
                    continue
                if wording.lower() in LETTERING_PLACEHOLDERS or any(c.islower() for c in wording):
                    why.append(f"[{wording}] is not a listed placeholder")
            why += [
                f"{' '.join(match.group(0).split())} describes lettering"
                for match in DESCRIBES_LETTERING.finditer(text)
                if any(c.islower() for c in match.group(0))
            ]
            if why:
                out.append(
                    Finding(
                        "placeholder", page.volume, page.page, engine, gid, "; ".join(why)[:120]
                    )
                )
    return out


# ── Voiced sounds ─────────────────────────────────────────────────────────────


def check_voiced_sounds(
    comics_database: ComicsDatabase, pages: list[Page]
) -> tuple[list[Finding], list[NotJudged]]:
    """Return the sound effects that a voice seems to make, by their words or their balloon."""
    out = []
    not_judged = []
    for page in pages:
        in_question = {}
        for gid, group in page.groups(EASY).items():
            if group.get("type") != "sound_effect" or is_acknowledged(group, NOT_A_VOICE_ISSUE):
                continue
            text, speaker = group.get("ai_text") or "", group.get(SPEAKER_KEY) or NO_SPEAKER
            if cry := find_cry(text, speaker):
                detail = f"{cry} by {speaker} is a voice's word"
                out.append(Finding("voiced_sound", page.volume, page.page, EASY, gid, detail))
            elif speaker != NO_SPEAKER and group.get("text_box") and not is_instrument(text):
                in_question[gid] = group
        if not in_question:
            continue
        try:
            image_file = page_image_file(comics_database, STR_TITLE_TO_ENUM[page.title], page.page)
            image = np.asarray(load_pil_image_for_reading(image_file).convert("RGB"))
        except (OSError, ValueError, KeyError, IndexError) as e:
            why = f"no page image ({e})"
            not_judged.append(NotJudged("voiced_sound", page.volume, page.page, why))
            continue
        for gid, group in in_question.items():
            if is_in_balloon(image, _rect(group["text_box"])):
                detail = f"{_plain(group)[:30]!r} by {group[SPEAKER_KEY]} is in a balloon"
                out.append(Finding("voiced_sound", page.volume, page.page, EASY, gid, detail))
    return out, not_judged


# ── Raw text ──────────────────────────────────────────────────────────────────


def check_raw_text(
    comics_database: ComicsDatabase, volume: int, pages: list[Page]
) -> tuple[list[Finding], list[NotJudged]]:
    """Return the pages with raw OCR text inside a panel and outside every group's box."""
    out = []
    not_judged = []
    vol_dir = _volume_dir(volume)
    if vol_dir is None:
        return [], []
    segments_dir = comics_database.get_fantagraphics_panel_segments_volume_dir(volume)
    ignores = missed.load_ignores()
    for page in pages:
        segments_file = segments_dir / f"{page.page}.json"
        pieces = load_raw_pieces(OCR_RAW_DIR / vol_dir.name, page.page)
        if pieces is None or not segments_file.is_file():
            why = "no raw OCR file" if pieces is None else "no panel segments file"
            not_judged.append(NotJudged("raw_text", volume, page.page, why))
            continue
        boxes = [_rect(g["text_box"]) for g in page.groups(EASY).values() if g.get("text_box")]
        unboxed = find_unboxed(pieces, boxes, json.loads(segments_file.read_text())["panels"])
        if unboxed is None:
            why = "the raw OCR is of another version of the page"
            not_judged.append(NotJudged("raw_text", volume, page.page, why))
            continue
        texts = {
            piece.text: f"{piece.text!r} at x{piece.x:.0f} y{piece.y:.0f}"
            for piece in unboxed
            if not missed.ignored(ignores, (page.title, volume, page.page, piece.text, ""))
        }
        if texts:
            detail = "; ".join(texts.values())
            out.append(Finding("raw_text", volume, page.page, None, page.first_group(), detail))
    return out, not_judged


# ── Printed slips ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class PrintedSlip:
    """One slip printed in the art: where it is, what is printed, and what was meant."""

    volume: int
    page: str
    printed: str
    meant: str


def _one_line(text: str) -> str:
    return " ".join(text.upper().split())


@cache
def load_printed_slips() -> tuple[PrintedSlip, ...]:
    """Return every entry of ``printed-slips.txt``.

    Raises:
        ValueError: A line is not ``VOLUME PAGE  PRINTED -> MEANT``, or says the same
            thing on both sides of the arrow.

    """
    if not SLIPS_FILE.is_file():
        return ()
    slips = []
    for number, raw in enumerate(SLIPS_FILE.read_text().splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        match = SLIP_LINE.fullmatch(line)
        if match is None:
            msg = f"{SLIPS_FILE.name}:{number}: not 'VOLUME PAGE  PRINTED -> MEANT': {raw!r}"
            raise ValueError(msg)
        printed, meant = _one_line(match.group(3)), _one_line(match.group(4))
        if printed == meant:
            msg = f"{SLIPS_FILE.name}:{number}: printed and meant wording are the same: {raw!r}"
            raise ValueError(msg)
        slips.append(PrintedSlip(int(match.group(1)), match.group(2), printed, meant))
    return tuple(slips)


def _has_wording(text: str, wording: str) -> bool:
    # Whole words only, so that LIFE'S SAVING is not found inside LIFE'S SAVINGS.
    return re.search(rf"(?<![A-Z']){re.escape(wording)}(?![A-Z'])", text) is not None


def check_printed_slips(page: Page) -> list[Finding]:
    """Return the listed slips whose printed wording is no longer on this page."""
    out = []
    texts: dict[str, str] | None = None
    for slip in load_printed_slips():
        if (slip.volume, slip.page) != (page.volume, page.page):
            continue
        if texts is None:
            texts = {gid: _one_line(_plain(g)) for gid, g in page.groups(EASY).items()}
        if any(_has_wording(text, slip.printed) for text in texts.values()):
            continue
        corrected = next((g for g, t in texts.items() if _has_wording(t, slip.meant)), None)
        state = "the group now reads as meant" if corrected else "it is not on the page"
        out.append(
            Finding(
                "printed_slip",
                page.volume,
                page.page,
                EASY,
                corrected or page.first_group(),
                f"{slip.printed} is listed as printed (for {slip.meant}) but {state}",
            )
        )
    return out


def slips_on_no_page(volume: int, pages: list[Page]) -> list[Finding]:
    """Return the listed slips of this volume that name a page it does not have."""
    on_disk = {page.page for page in pages}
    return [
        Finding(
            "printed_slip",
            volume,
            slip.page,
            None,
            None,
            f"{slip.printed}: {SLIPS_FILE.name} names a page Vol. {volume} does not have",
        )
        for slip in load_printed_slips()
        if slip.volume == volume and slip.page not in on_disk
    ]


# ── Panel tags ────────────────────────────────────────────────────────────────


def check_panel_tags(comics_database: ComicsDatabase, volume: int) -> list[Finding]:
    """Return the volume's pages whose panel tags are not in step with their segments.

    Either the tags are not on the panels the page has now, or the page has panel
    outlines and is not labelled as having irregular panels. By the tags files on disk
    and not by the groups files, so a page with tags and no lettering is looked at too.
    """
    out = []
    tags_root = get_panel_tags_root(comics_database)
    for page in tagged_pages(comics_database, tags_root, str(volume), ""):
        if page.segments_file.is_file():
            tags = json.loads(page.tags_file.read_text())
            segments = json.loads(page.segments_file.read_text())
            label = tags.get("page", {}).get(IRREGULAR, {}).get("label")
            wrong = describe_out_of_step(tags["panels"], load_segments(page.segments_file))
            wrong = wrong or describe_unlabelled_outlines(label, get_panel_outlines(segments))
        else:
            wrong = "the page has tags but no panel segments file"
        if wrong is not None:
            out.append(Finding("panel_tags", volume, page.fanta_page, None, None, wrong))
    return out


def check_outline_cuts(
    comics_database: ComicsDatabase, volume: int, pages: list[Page]
) -> list[Finding]:
    """Return the groups a panel's outline cuts out of the panel whose box holds them.

    Page-level findings naming the group, like ``check_panel_tags``'s: the fix is in the
    panel segments, which the editor does not touch.
    """
    out = []
    segments_dir = comics_database.get_fantagraphics_panel_segments_volume_dir(volume)
    for page in pages:
        segments_file = segments_dir / f"{page.page}.json"
        if not segments_file.is_file():
            continue
        segments = json.loads(segments_file.read_text())
        outlines = get_panel_outlines(segments)
        if all(outline is None for outline in outlines):
            continue
        for gid, group in page.groups(EASY).items():
            points = group.get("text_box") or []
            if not points:
                continue
            xs, ys = [p[0] for p in points], [p[1] for p in points]
            rect = (min(xs), min(ys), max(xs), max(ys))
            if (cut := find_outline_cut(segments["panels"], outlines, rect)) is not None:
                number, share = cut
                detail = f"g{gid} is {share:.0%} inside panel {number}'s outline but in its box"
                out.append(Finding("outline_cut", volume, page.page, None, None, detail))
    return out


def check_art_cuts(comics_database: ComicsDatabase, volume: int) -> list[Finding]:
    """Return the volume's panels whose outline leaves out a pocket of their own art.

    By the segments files on disk and not by the groups files, so a page with no
    lettering is looked at too.
    """
    out = []
    segments_dir = comics_database.get_fantagraphics_panel_segments_volume_dir(volume)
    for segments_file in sorted(segments_dir.glob("*.json")):
        segments = json.loads(segments_file.read_text())
        outlines = get_panel_outlines(segments)
        if all(outline is None for outline in outlines):
            continue
        for number, share in find_art_cuts(segments["panels"], outlines):
            detail = f"panel {number}'s outline leaves out art, {share:.0%} of its box"
            out.append(Finding("art_cut", volume, segments_file.stem, None, None, detail))
    return out


# ── Rare words ────────────────────────────────────────────────────────────────


def load_near_typos_ok(path: Path = NEAR_TYPOS_OK_FILE) -> set[tuple[int, str, str]]:
    """Return the near typos that are right as printed, each in its one place.

    Args:
        path: The list, one ``<volume> <page> <before> [<word>] <after>`` a line, with ``#``
            starting a comment.

    Returns:
        The places, as (volume, page, the word in brackets between its neighbours).

    Raises:
        ValueError: If a line has no page, or no word in brackets.

    """
    places = set()
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not (entry := line.partition("#")[0].split()):
            continue
        volume, page, words = entry[0], "".join(entry[1:2]), entry[2:]
        if not volume.isdigit() or sum(w[0] + w[-1] == "[]" for w in words) != 1:
            msg = f"{path.name}:{number}: not '<volume> <page> <before> [<word>] <after>': {line}"
            raise ValueError(msg)
        places.add((int(volume), page, " ".join(words)))
    return places


class RareWords:
    """The corpus's word counts and dictionary, for the split-word and near-typo checks."""

    def __init__(self) -> None:
        self._us = enchant.DictWithPWL("en_US", str(BARKS_WORDS))
        self._gb = enchant.Dict("en_GB")
        self._allow = self._load_allow()
        self._near_typos_ok = load_near_typos_ok()
        self._english = SpellChecker(distance=1)
        self.counts: Counter[str] = Counter()
        self.hyphenated: Counter[str] = Counter()  # "WEB-FOOTED", written inside one line
        for path in OCR_PRELIM_DIR.glob(f"*/*-{EASY}{GROUPS_SUFFIX}"):
            for group in json.loads(path.read_text()).get("groups", {}).values():
                self.counts.update(w for w in self.words(group) if w)
                self.hyphenated.update(self.hyphen_pairs(group))

    @staticmethod
    def _load_allow() -> set[str]:
        if not ALLOW_FILE.is_file():
            return set()
        lines = (line.split("#", 1)[0].strip() for line in ALLOW_FILE.read_text().splitlines())
        return {line.upper() for line in lines if line}

    @staticmethod
    def words(group: dict) -> list[str]:
        """Return the group's words, upper-cased, apostrophes trimmed at the ends."""
        return [w.strip("'").upper() for w in WORD.findall(_plain(group))]

    @staticmethod
    def hyphen_pairs(group: dict) -> list[str]:
        """Return each ``LEFT-RIGHT`` pair the group writes with a hyphen inside a line."""
        pairs = []
        for line in _plain(group).split("\n"):
            for compound in HYPHENATED.findall(line):
                parts = [part.strip("'").upper() for part in compound.split("-")]
                pairs += [f"{left}-{right}" for left, right in pairwise(parts)]
        return pairs

    def joined_count(self, joined: str) -> int:
        """Return how often the corpus uses the word, its plural or its singular."""
        other = joined[:-1] if joined.endswith("S") else joined + "S"
        return self.counts[joined] + self.counts[other]

    def line_hyphens(self, page: Page) -> list[Finding]:
        """Return the page's words broken at a line end with a plain hyphen.

        Args:
            page: The page to read.

        Returns:
            One ``line_hyphen`` finding per break, on any type of group.

        """
        out = []
        for engine in page.engines:
            for gid, group in page.groups(engine).items():
                for match in LINE_END_HYPHEN.finditer(_plain(group)):
                    left, right = (part.strip("'").upper() for part in match.groups())
                    joined = left + right
                    if left == right or TRIPLE_LETTER.search(joined):
                        continue  # a reduplication or a growl, not one word
                    pair = f"{left}-{right}"
                    if pair in self._allow or self.hyphenated[pair]:
                        continue
                    count = self.joined_count(joined)
                    if count < LINE_HYPHEN_MIN_JOINED:
                        continue
                    out.append(
                        Finding(
                            "line_hyphen",
                            page.volume,
                            page.page,
                            engine,
                            gid,
                            f"{left}- / {right} -> {joined} (joined x{count} elsewhere)",
                        )
                    )
        return out

    def known(self, word: str) -> bool:
        """Return whether the word is English, British English, or allowed."""
        if word in self._allow:
            return True
        return any(
            d.check(x)
            for d in (self._us, self._gb)
            for x in (word, word.lower(), word.capitalize())
        )

    def rare_unknown(self, word: str) -> bool:
        """Return whether the word is rare in the corpus and in no dictionary."""
        if not word or self.counts[word] > RARE_MAX_COUNT or TRIPLE_LETTER.search(word):
            return False
        if word.endswith("IN") and self.known(word + "G"):
            return False  # dialect: an -IN' ending
        return not self.known(word)

    def typo_for(self, word: str) -> str | None:
        """Return the common word this one is a single edit from, if the corpus uses it too."""
        lower = word.lower().replace("'", "")
        found = [
            w
            for w in self._english.edit_distance_1(lower)
            if w in self._english.word_frequency.dictionary
        ]
        if not found:
            return None
        best = max(found, key=lambda w: self._english.word_frequency[w])
        if self._english.word_frequency[best] < TYPO_MIN_ENGLISH_FREQ:
            return None
        return best.upper() if self.counts[best.upper()] >= TYPO_MIN_CORPUS_COUNT else None

    def _near_typo(self, page: Page, word: str, before: str, after: str) -> str | None:
        # What to say of the word, unless it is right as printed in this place.
        place = f"{before} [{word}] {after}".strip()
        if (page.volume, page.page, place) in self._near_typos_ok:
            return None
        typo = self.typo_for(word)
        return f"{word} -> {typo}? in {place}" if typo else None

    def check(self, page: Page) -> list[Finding]:
        """Return the page's split-word and near-typo findings."""
        out = []
        for engine in page.engines:
            for gid, group in page.groups(engine).items():
                if group.get("type") not in BALLOON_TYPES:
                    continue
                words = self.words(group)
                lettered = set(self.hyphen_pairs(group))
                for i, word in enumerate(words):
                    if not self.rare_unknown(word):
                        continue
                    before = words[i - 1] if i else ""
                    after = words[i + 1] if i + 1 < len(words) else ""
                    if (before and self.known(before + word)) or (
                        after and self.known(word + after)
                    ):
                        left, right = (
                            (before, word)
                            if before and self.known(before + word)
                            else (word, after)
                        )
                        joined = left + right
                        why = f"{word} -> {joined}"
                        if (pair := f"{left}-{right}") in lettered:
                            count = self.joined_count(joined)
                            if pair in self._allow or count < LINE_HYPHEN_MIN_JOINED:
                                continue  # a hyphenated spelling, not a broken word
                            why += f" (hyphenated here, joined x{count} elsewhere)"
                        out.append(Finding("split_word", page.volume, page.page, engine, gid, why))
                    elif why := self._near_typo(page, word, before, after):
                        out.append(Finding("near_typo", page.volume, page.page, engine, gid, why))
        return out


# ── Title-level checks ────────────────────────────────────────────────────────


def _title_pages(pages: list[Page]) -> dict[str, list[Page]]:
    by_title: dict[str, list[Page]] = defaultdict(list)
    for page in pages:
        if page.title:
            by_title[page.title].append(page)
    return by_title


def check_missed(
    comics_database: ComicsDatabase, speech_groups: SpeechGroups, title: str, pages: list[Page]
) -> tuple[list[Finding], list[NotJudged]]:
    """Return the missed-text audit's findings for one title, minus the ignore list."""
    own = {p.page: p for p in pages}
    audit = missed.audit_title(comics_database, speech_groups, title)
    not_judged = [
        NotJudged(
            "missed", p.volume, p.page, audit.not_judged.get(p.page, "its title did not load it")
        )
        for p in pages
        if p.page not in audit.judged
    ]
    ignores = missed.load_ignores()
    out = []
    for finding in audit.findings:
        _, volume, page, item, line, engines = finding
        if page not in own or missed.ignored(ignores, finding):
            continue
        who = " (only " + ", ".join(e.value for e in engines) + ")" if engines else ""
        # `line` is the lettering plus the audit's reason for raising it -- `[quoted
        # aloud, not boxed]`, `[2 in the art, 1 grouped]` -- or the lettering alone
        # when nothing covers it. Keep the reason outside the 50-character cut: it
        # is what tells a reviewer whether there is a group to add at all.
        why = line[len(item) :].strip() if line.startswith(item) else ""
        detail = f"{item[:50]!r}{' ' + why if why else ''}{who}"
        out.append(Finding("missed", volume, page, None, own[page].first_group(), detail))
    for near_miss in audit.near_misses:
        _, volume, page, item, close = near_miss
        if page in own and not missed.ignored(ignores, near_miss):
            out.append(
                Finding(
                    "near_missed",
                    volume,
                    page,
                    None,
                    own[page].first_group(),
                    f"{item[:40]!r} ~ {close[:30]!r}",
                )
            )
    return out, not_judged


def check_end_logo(title: str, pages: list[Page]) -> list[Finding]:
    """Return the title's last page when it has no ``the End`` group and may need one."""
    if len(pages) < 2:  # noqa: PLR2004 -- a one-pager
        return []
    last = max(pages, key=lambda p: p.page)
    if (last.volume, last.page) in load_pages_without_end_logo():
        return []
    texts = [g.get("ai_text") or "" for e in last.engines for g in last.groups(e).values()]
    if any(is_end_logo(text) for text in texts):
        return []
    return [
        Finding(
            "end_logo", last.volume, last.page, None, last.first_group(), f"{title}: no 'the End'"
        )
    ]


def reprints_misfiled(volume: int, pages: list[Page]) -> list[Finding]:
    """Return this volume's ``REPRINTED_PAGES`` entries whose page is not filed as they say."""
    filed = {page.page: page.title for page in pages}
    return [
        Finding(
            "census",
            volume,
            entry.page,
            None,
            None,
            f"REPRINTED_PAGES files this page under {entry.filed_under.name}, "
            f"but it is {filed.get(entry.page) or 'not a page of the volume'}",
        )
        for entry in REPRINTED_PAGES
        if entry.volume == volume
        and STR_TITLE_TO_ENUM.get(filed.get(entry.page, "")) != entry.filed_under
    ]


@cache
def _character_tags() -> dict[str, str]:
    """Return every character name the database tags, keyed by its case-folded form."""
    return {name.casefold(): name for name in all_character_tags()}


def check_census(title: str, pages: list[Page]) -> list[Finding]:
    """Return speakers off the roster and story cast, non-canonical, hidden or untagged.

    Hidden is an ``other:`` label that is one of this story's cast give or take a
    title or an article, or an unnamed member of a troop the story is tagged with.
    Untagged is an ``other:`` name that is a character tag somewhere in the database
    but not on this story, or a troop member in a story not tagged with the troop. A
    name in this story's own cast written exactly never reaches either:
    ``normalize_speaker`` unwraps that one, and it is reported as non-canonical.
    """
    cast = frozenset(story_characters(STR_TITLE_TO_ENUM[title]))
    out = []
    for page in pages:
        for engine in page.engines:
            for gid, group in page.groups(engine).items():
                speaker = group.get(SPEAKER_KEY)
                if not speaker:
                    continue
                if (
                    speaker not in ROSTER
                    and not speaker.startswith(OTHER_PREFIX)
                    and speaker not in cast
                ):
                    out.append(
                        Finding(
                            "census",
                            page.volume,
                            page.page,
                            engine,
                            gid,
                            f"off the roster: {speaker}",
                        )
                    )
                elif (canonical := normalize_speaker(speaker, cast)) != speaker:
                    out.append(
                        Finding(
                            "census",
                            page.volume,
                            page.page,
                            engine,
                            gid,
                            f"{speaker!r} -> {canonical!r}",
                        )
                    )
                elif hidden := hidden_cast_name(speaker, cast):
                    out.append(
                        Finding(
                            "hidden_cast",
                            page.volume,
                            page.page,
                            engine,
                            gid,
                            f"{speaker!r} is {hidden}, tagged on {title}: write the name plain",
                        )
                    )
                elif speaker.startswith(OTHER_PREFIX) and (
                    tagged := _character_tags().get(
                        speaker.removeprefix(OTHER_PREFIX).strip().casefold()
                    )
                    or troop_of_member(speaker)
                ):
                    out.append(
                        Finding(
                            "untagged_cast",
                            page.volume,
                            page.page,
                            engine,
                            gid,
                            f"{speaker!r}: {title} does not carry the {tagged} tag",
                        )
                    )
    return out


class OcrChecks:
    """``ocr_check``'s issues for a title, without its printing or queue file."""

    def __init__(self, comics_database: ComicsDatabase, *, padding: bool) -> None:
        self._checker = OcrChecker(
            comics_database, line_height_limits=LineHeightLimits(), check_padding=False
        )
        self._speech_groups = SpeechGroups(comics_database)
        self._panel_boxes = TitlePanelBoxes(comics_database)
        self._comics_database = comics_database
        self._padding = padding
        self.not_judged: list[NotJudged] = []

    def check(self, title: str, own_pages: set[str]) -> list[Finding]:
        """Return the title's issues on its own pages, structural and layout apart."""
        enum = STR_TITLE_TO_ENUM[title]
        pages: dict[str, SpeechPageGroup] = {
            page_group.fanta_page: page_group
            for page_group in self._speech_groups.get_speech_page_groups(enum, skip_missing=True)
            if page_group.fanta_page in own_pages
        }
        if not pages:
            return []
        panel_boxes = self._panel_boxes.get_page_panel_boxes(enum)
        self.not_judged += [
            NotJudged("structure", page_group.fanta_vol, page, "no panel boxes")
            for page, page_group in pages.items()
            if page not in panel_boxes.pages
        ]
        issues, _ = self._checker._check_title_to_convergence(title, pages, panel_boxes)  # noqa: SLF001
        out = []
        for issue in issues:
            check = "structure" if issue.issue_type in STRUCTURAL_ISSUES else "layout"
            # ocr_check appends its own reason after the group's notes, so the tail is
            # the part that says what is wrong.
            tail = issue.notes[-70:] if issue.notes else ""
            note = f"{issue.issue_type}" + (f": ...{tail}" if tail else "")
            out.append(
                Finding(check, issue.volume, issue.fanta_page, issue.engine, issue.group_id, note)
            )
        if self._padding:
            out += self._padding_findings(enum, pages)
        return out

    def _padding_findings(self, enum: Titles, pages: dict[str, SpeechPageGroup]) -> list[Finding]:
        out = []
        for fanta_page, page_group in sorted(pages.items()):
            try:
                image = page_image_file(self._comics_database, enum, fanta_page)
                gray = np.asarray(load_pil_image_for_reading(image).convert("L"))
            except (OSError, ValueError, KeyError, IndexError) as e:
                why = f"no page image ({e})"
                self.not_judged.append(NotJudged("padding", page_group.fanta_vol, fanta_page, why))
                continue
            groups = page_group.speech_page_json.get("groups", {})
            line_height = _page_median_line_height(groups)
            for gid, group in groups.items():
                verdict = judge_padding(gray, group, line_height)
                if verdict is not None and verdict.issue_type in (
                    "box_too_tight",
                    "box_too_loose",
                ):
                    out.append(
                        Finding(
                            "padding",
                            page_group.fanta_vol,
                            fanta_page,
                            page_group.ocr_index.value,
                            gid,
                            f"{verdict.issue_type}: {verdict.note}",
                        )
                    )
        return out


# ── Running and reporting ─────────────────────────────────────────────────────


PAGE_CHECKS = (
    check_unread,
    check_corrections,
    check_unreviewed,
    check_speaker_type,
    check_self_named,
    check_glyphs,
    check_placeholder,
    check_printed_slips,
)


def audit_volume(
    comics_database: ComicsDatabase,
    speech_groups: SpeechGroups,
    ocr: OcrChecks,
    rare: RareWords,
    volume: int,
) -> VolumeAudit:
    """Run every check over one volume and return what they found and could not judge."""
    pages = load_pages(comics_database, volume)
    groups = sum(len(page.groups(EASY)) for page in pages)
    if not groups:
        return VolumeAudit(volume, len(pages), 0, [], [])
    findings: list[Finding] = slips_on_no_page(volume, pages) + reprints_misfiled(volume, pages)
    findings += check_panel_tags(comics_database, volume)
    findings += check_outline_cuts(comics_database, volume, pages)
    findings += check_art_cuts(comics_database, volume)
    voiced, not_judged = check_voiced_sounds(comics_database, pages)
    raw, raw_not_judged = check_raw_text(comics_database, volume, pages)
    findings += voiced + raw
    not_judged += raw_not_judged
    not_judged += [
        NotJudged("missed", volume, page.page, "a page of no title")
        for page in pages
        if not page.title
    ]
    for page in pages:
        for check in PAGE_CHECKS:
            findings += check(page)
        findings += rare.check(page)
        findings += rare.line_hyphens(page)

    by_title = _title_pages(pages)
    configured = set(get_titles(comics_database, [volume], "", exclude_non_comics=True))
    for title in sorted(set(by_title) | (configured & set(by_title))):
        title_pages = by_title[title]
        own = {p.page for p in title_pages}
        try:
            found, unseen = check_missed(comics_database, speech_groups, title, title_pages)
            findings += found
            not_judged += unseen
            findings += check_census(title, title_pages)
            findings += check_end_logo(title, title_pages)
            findings += ocr.check(title, own)
        except (RuntimeError, FileNotFoundError, KeyError) as e:
            logger.error(f'Vol {volume} "{title}": a title-level check could not run ({e}).')
            findings.append(
                Finding(
                    "structure",
                    volume,
                    title_pages[0].page,
                    None,
                    title_pages[0].first_group(),
                    f"{title}: check failed: {e}",
                )
            )
    not_judged += [skip for skip in ocr.not_judged if skip.volume == volume]
    ordered = sorted(
        set(findings),
        key=lambda f: (f.volume, f.page, int(f.group_id or -1), f.engine or "", f.check),
    )
    return VolumeAudit(volume, len(pages), groups, ordered, not_judged)


def print_report(audits: list[VolumeAudit], details: int, *, padding: bool) -> None:
    """Print what was looked at, the check table, the verdicts, and some detail per check."""
    width = max(len(label) for _, label, _ in CHECKS)
    print_looked_at(audits, width)
    print()
    counts: Counter[tuple[str, int]] = Counter(
        (f.check, f.volume) for audit in audits for f in audit.findings
    )
    print(f"{'check':<{width}}  gate  " + "".join(f"{f'Vol. {a.volume}':>9}" for a in audits))
    for key, label, gate in CHECKS:
        if key == "padding" and not padding:
            continue
        row = "".join(f"{counts[key, audit.volume]:>9}" for audit in audits)
        print(f"{label:<{width}}  {gate}  {row}")
    print()
    for audit in audits:
        failing = audit.failing()
        print(f"Vol. {audit.volume}: {'FAIL -- ' + ', '.join(failing) if failing else 'PASS'}")
    if details > 0:
        print_not_judged([skip for audit in audits for skip in audit.not_judged], details)
        print_findings([f for audit in audits for f in audit.findings], details)


def print_looked_at(audits: list[VolumeAudit], width: int) -> None:
    """Print each volume's pages and groups, and how many pages each check could not judge."""
    margin = " " * len("  gate  ")
    print(f"{'looked at':<{width}}{margin}" + "".join(f"{f'Vol. {a.volume}':>9}" for a in audits))
    print(f"{'pages':<{width}}{margin}" + "".join(f"{audit.pages:>9}" for audit in audits))
    print(f"{'groups':<{width}}{margin}" + "".join(f"{audit.groups:>9}" for audit in audits))
    skips = Counter((skip.check, skip.volume) for audit in audits for skip in audit.not_judged)
    if skips:
        print("pages not judged for")
    for key, label, _ in CHECKS:
        counts = [skips[key, audit.volume] for audit in audits]
        if any(counts):
            row = "".join(f"{count:>9}" for count in counts)
            print(f"  {label:<{width - 2}}{margin}{row}")


def print_not_judged(not_judged: list[NotJudged], details: int) -> None:
    """Print the pages each check could not judge, by reason, up to *details* pages of each."""
    by_reason: dict[tuple[str, str], list[str]] = defaultdict(list)
    for skip in sorted(not_judged, key=lambda s: (s.volume, s.page)):
        by_reason[skip.check, skip.reason].append(f"{skip.volume}/{skip.page}")
    for key, label, _ in CHECKS:
        for (check, reason), pages in sorted(by_reason.items()):
            if check != key:
                continue
            more = f" ... and {len(pages) - details} more" if len(pages) > details else ""
            print(f"\n{label} not judged -- {reason} ({len(pages)}):")
            print(f"  {' '.join(pages[:details])}{more}")


def print_findings(findings: list[Finding], details: int) -> None:
    """Print up to *details* findings of each check."""
    for key, label, gate in CHECKS:
        rows = [f for f in findings if f.check == key]
        if not rows:
            continue
        print(f"\n{label} ({gate}, {len(rows)}):")
        for f in rows[:details]:
            where = (
                f"Vol. {f.volume} {f.page}"
                + (f" {f.engine}" if f.engine else "")
                + (f" g{f.group_id}" if f.group_id else "")
            )
            print(f"  {where}: {f.detail}")
        if len(rows) > details:
            print(f"  ... and {len(rows) - details} more")


# Checks a reviewer can Mark OK on the group in the kivy editor. Their queue lines
# carry the acknowledgement's own name as the kind, so the editor's Mark OK popup
# opens with it pre-ticked; every other check's kind is `audit-<check>`.
ACKNOWLEDGE_AS = {
    "self_named": SELF_NAMED_OK_ISSUE,
    "glyphs": GLYPHS_OK_ISSUE,
    "voiced_sound": NOT_A_VOICE_ISSUE,
}


def write_queue(findings: list[Finding], dest: Path) -> int:
    """Write every finding with a group as a kivy-editor queue line; return the line count."""
    # One line per (page, group, engine, kind), carrying every finding's detail
    # after the kind. The editor shows that tail in its info line, and for a
    # missed-text entry -- parked on the page's first group, with no box to point
    # at -- it is the only way the reviewer learns which lettering to look for.
    lines: dict[tuple[int, str, int, str, str], list[str]] = {}
    for f in findings:
        if f.group_id is None:
            continue
        kind = ACKNOWLEDGE_AS.get(f.check, f"audit-{f.check}")
        details = lines.setdefault((f.volume, f.page, int(f.group_id), f.engine or EASY, kind), [])
        detail = " ".join(f.detail.split())  # a queue entry is one line
        if detail and detail not in details:
            details.append(detail)
    ordered = sorted(lines, key=lambda r: (r[0], r[1], r[2], r[3]))
    with dest.open("w") as queue:
        queue.write(f"# volume_audit: {len(ordered)} entries\n")
        for key in ordered:
            volume, page, gid, engine, kind = key
            note = "; ".join(lines[key])
            queue.write(f"{volume} {page} {engine} {gid} {kind}{' ' + note if note else ''}\n")
    return len(ordered)


def main() -> None:
    """Audit the volumes named on the command line, and exit 1 if any of them fails."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("volumes", help="volumes, as intspan: 12 or 1-24,30")
    parser.add_argument("-o", "--output", type=Path, help="write every finding to this queue file")
    parser.add_argument(
        "--details", type=int, default=10, help="findings shown per check (0: none)"
    )
    parser.add_argument(
        "--padding", action="store_true", help="also judge balloon boxes against the ink"
    )
    args = parser.parse_args()

    logger.remove()
    logger.add(lambda m: print(m, end=""), level="ERROR")
    volumes = list(intspan(args.volumes))
    comics_database = ComicsDatabase()
    speech_groups = SpeechGroups(comics_database)
    ocr = OcrChecks(comics_database, padding=args.padding)
    rare = RareWords()

    audits = [audit_volume(comics_database, speech_groups, ocr, rare, v) for v in volumes]
    print_report(audits, args.details, padding=args.padding)
    if args.output:
        findings = [f for audit in audits for f in audit.findings]
        print(f"\nqueue: {write_queue(findings, args.output)} entries -> {args.output}")
    if not audits or any(audit.failing() for audit in audits):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
