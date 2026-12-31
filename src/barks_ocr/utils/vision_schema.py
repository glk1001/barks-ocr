"""The vocabulary the vision pass writes, and that the editor offers back.

``vision_apply`` validates a Claude Code vision result against these names
before writing anything; ``kivy_editor``'s review panel offers the same names
for review. They live here so the two cannot drift — a roster entry the editor
offers but the validator rejects would be a silent trap.

See ``docs/vision-pass.md`` for what each field means.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum

# The speaker vocabulary is defined reader-side, in `barks_fantagraphics.speech_speakers`:
# the reader renders these values, so the definition lives where they are consumed
# last, and this module re-exports them under the names the rest of barks-ocr uses.
from barks_fantagraphics.speech_speakers import (
    CAP_COLOUR_KEY,
    CAP_COLOUR_OPTIONS,
    CONFIDENCE_OPTIONS,
    IDENTIFIED_BY_KEY,
    IDENTIFIED_BY_OPTIONS,
    NEPHEW_NAMES,
    NO_SPEAKER,  # noqa: F401  # re-exported for the editor
    OTHER_PREFIX,
    ROSTER,
    SPEAKER_CONFIDENCE_KEY,
    SPEAKER_KEY,
    SPEAKER_OPTIONS,
    UNKNOWN_SPEAKER,
)

# Ordered, because the editor lays the roster out in this order. Free-form
# speakers are allowed only behind ``OTHER_PREFIX``, so a typo in a main-cast
# name is caught rather than silently becoming a new character.
#
# "nephews" is not a fourth nephew: it is the honest answer when the line is one
# of the three but the art will not say which. It also covers a line the three
# speak together. Prefer it to guessing a name; it is not the same as "unknown",
# which means the speaker could not be placed at all.
#
# It is NOT the answer merely because a story is early. The Huey-red /
# Dewey-blue / Louie-green convention holds from the start, and a cap that
# prints one of the three cleanly names its wearer on a 1943 story as readily as
# on a 1955 one -- reviewed 2026-08-05, when 40 of *Good Deeds*' collective
# calls were named off the cap. What fails on the early titles is the
# *printing*, panel by panel rather than story by story: 085 p3 of the pilot
# gives two nephews the same green, all 64 pages of *Pirate Gold* give all three
# the same blue, and *Mummy's Ring* prints one drawing blue-and-blue on 144 and
# blue-and-green where the back matter reprints that same page as 232. So read
# every cap on its own and let the unreadable ones be collective; do not
# discount a whole story.
#
# `SPEAKER_OPTIONS`, `ROSTER` and `OTHER_PREFIX` are imported above.

# Database character tags that name somebody the roster already carries, under a
# fuller form. Mapped rather than offered alongside: a closed set holding both
# "Daisy" and "Daisy Duck" would make one character into two speakers, which is
# the exact drift the closed set exists to prevent.
#
# The two "not in ... series" entries are not names at all -- they tag where a
# story sits in the Fantagraphics series, and only look like cast because they
# live in the character groups. They map to the character they are about.
DB_CHARACTER_ALIASES: dict[str, str] = {
    "Daisy Duck": "Daisy",
    "Gladstone Gander": "Gladstone",
    "Gyro Gearloose": "Gyro",
    "Gyro not in GG series": "Gyro",
    "Uncle Scrooge not in US series": "Scrooge",
}

# Glosses for the entries that are easy to use wrongly, rendered into the
# roster file the vision pass is handed. The named cast needs no explanation.
SPEAKER_NOTES: dict[str, str] = {
    "nephews": "one of the three but the art will not say which, or all three at once",
    "narrator": "a caption box, not a character",
    "none": "nobody speaks it: a sound effect, a sign, background lettering",
    "unknown": "the speaker could not be placed at all",
}

# Story-cast tags that name a troop rather than a person. The tag says the troop is in
# the story; as a speaker its plain name is the troop speaking together AND any one
# unnamed member, and only a member with an identity of his own -- a name, a rank, a
# role -- keeps the prefix. See `roster_text`, which renders the rule only where the
# story is tagged with the troop, and `hidden_cast_name`, which finds the labels that
# break it.
BEAGLE_BOYS = "The Beagle Boys"
JUNIOR_WOODCHUCKS = "Junior Woodchucks"
HARPIES = "The Harpies"


@dataclass(frozen=True)
class Troop:
    """A story-cast name that covers one unnamed member as well as the whole troop.

    Attributes:
        name: The speaker value for the troop and for one member. It is the troop's tag,
            except where ``named`` is given.
        members: What one unnamed member gets called behind the prefix, singular
            and without an article. A plural or an article makes no difference.
        one: The member, as the roster's rule names him.
        kept: Who is not written so, as the roster's rule lists them.
        named: For a troop with no tag of its own, the tags of its members: a story
            with one of them has the troop in its cast.

    """

    name: str
    members: tuple[str, ...]
    one: str
    kept: str
    named: tuple[str, ...] = ()


TROOPS: tuple[Troop, ...] = (
    # Ruled 2026-10-07: the tag was being kept for the gang only, with
    # `other:a Beagle Boy` for one member, and 1,168 groups were swept back.
    Troop(
        BEAGLE_BOYS,
        ("Beagle Boy", "Beagle"),
        "BEAGLE",
        "a Beagle with his own identity keeps\n"
        f"    `{OTHER_PREFIX}` (Blackheart, Grandpa, the outcast Beagle Boy)",
    ),
    # Ruled 2026-12-15, on the same footing. The nephews are Woodchucks too and are
    # still written as themselves.
    Troop(
        JUNIOR_WOODCHUCKS,
        ("Junior Woodchuck", "Woodchuck trooper", "Woodchuck"),
        "UNNAMED WOODCHUCK",
        "a Woodchuck with a rank or a role keeps\n"
        f"    `{OTHER_PREFIX}` (the chief, the commander, the bugler); the nephews stay themselves",
    ),
    # Ruled 2026-12-31, for *The Golden Fleecing*. Its five sisters each have a tag, but
    # most of what they say is said in silhouette, in flight or in a disguise that tells
    # nobody which is which: 42 groups were `other:a harpie`.
    Troop(
        HARPIES,
        ("Harpie", "Harpy"),
        "HARPIE",
        "a sister who names herself, is named, or can be told\n"
        "    by her dress is written by her own name (Harpie Agnes)",
        named=("Harpie Agnes", "Harpie Bessie", "Harpie Fay", "Harpie Ila", "Harpie Inez"),
    ),
)

CONFIDENCES: frozenset[str] = frozenset(CONFIDENCE_OPTIONS)

# `NEPHEW_NAMES` (the three by name, as distinct from the collective) is imported above.

# Naming an individual nephew rests entirely on the cap-colour convention, so
# being unsure *which* nephew is exactly the case `nephews` exists for. The
# combination is therefore refused rather than merely discouraged.
#
# Measured, not assumed: reviewing the pilot's 18 low-confidence calls found 10
# wrong, and **9 of those 10 were a named nephew that should have been the
# collective** -- three clean triples on 079, 080 and 083. The pass had the rule
# already ("prefer it to guessing a name; a guess is unrecoverable, a collective
# is not") and its own `vision_note`s said the tails were ambiguous. It named one
# anyway. A rule the model states and then breaks needs enforcing, not rewording.
NEPHEW_GUESS_CONFIDENCE = "low"


def nephew_needs_collective(speaker: str, confidence: str) -> bool:
    """Return whether this call must be the collective rather than a name.

    Args:
        speaker: The speaker value.
        confidence: The stated ``speaker_confidence``.

    Returns:
        True when an individual nephew is named at a confidence that does not
        support naming one.

    """
    return speaker in NEPHEW_NAMES and confidence == NEPHEW_GUESS_CONFIDENCE


CAP_COLOUR_SET: frozenset[str] = frozenset(CAP_COLOUR_OPTIONS)

# What the speaker call actually rests on. `cap_colour` records the evidence
# behind a *nephew* call and is what makes one reversible; the five-title trial
# found three separate populations with no equivalent, and every one of them is
# unrecoverable without this field:
#
#   - adults told apart only by hat and shirt colour, where the single confirmed
#     colour-override error in the trial lives (Sheriff 168 g5, whose
#     contradiction with g3 would have been mechanical to catch);
#   - eleven high-confidence calls made from pyjamas and shirt colour, which
#     `cap_colour` has nowhere to put (Plenty of Pets 204, 208);
#   - a call made from the previous balloon rather than from the art at all
#     (Plenty of Pets 208 g20, Sheriff 165 g0).
#
# A list rather than one value, because a real call usually rests on more than
# one thing -- a tail that lands on a figure *and* the cap that figure wears --
# and separating them is what lets a later check ask whether two calls in one
# panel disagree about the same evidence.
IDENTIFIED_BY_SET: frozenset[str] = frozenset(IDENTIFIED_BY_OPTIONS)

IDENTIFIED_BY_NOTES: dict[str, str] = {
    "balloon-tail": "the tail lands on this figure",
    "cap-colour": "the nephew's cap named him -- red Huey, blue Dewey, green Louie",
    "costume": "pyjamas, shirt or other clothing colour",
    "hat": "an adult's hat -- colour or shape",
    "sole-figure": "the only character who could be speaking",
    "dialogue": "what the line says, or what the previous balloon said",
    "caption": "a narration box, not a character",
    "off-panel": "the speaker is not drawn in this panel",
}

# Emphasis is written inline, as `[b]WORD[/b]`, into the group's `ai_text`
# itself; `EMPHASIS_TAGS` in `barks_fantagraphics.speech_markup` is the
# vocabulary and the only definition of it, and `barks_ocr.utils.emphasis`
# says which of its two tags emphasis takes. It used to be a separate
# `emphasis_spans` field of character offsets, which drifted the moment anything
# else edited the text -- see that module for the full argument.
EMPHASIS_MARKUP_KEY = "emphasis_markup"

# Broad, unambiguous categories only. A specific named place -- the Money Bin,
# Plain Awful, Grandma Duck's farm -- arrives behind OTHER_PREFIX exactly as a
# one-off character does, and is promoted here once the census shows it recurs.
# Seeding this list with guesses would be worse than leaving it short: a wrong
# category gets used, and then has to be unpicked across the corpus.
SETTING_OPTIONS: tuple[str, ...] = (
    "indoors",
    "outdoors",
    "street",
    "countryside",
    "wilderness",
    "at sea",
    "underground",
    "unknown",
)
SETTINGS: frozenset[str] = frozenset(SETTING_OPTIONS)

# Separate from `setting` on purpose. Folded into one field, every place would
# need a value per lighting condition -- street-by-day, street-by-night -- and
# the pilot showed time of day carries its own signal anyway: the unreadable cap
# colours on 079 are unreadable *because* it is a night scene. Recorded here, a
# low speaker confidence on a night page is explained rather than just observed.
TIME_OF_DAY_OPTIONS: tuple[str, ...] = ("day", "night", "dusk-or-dawn", "indoors-or-unclear")
TIMES_OF_DAY: frozenset[str] = frozenset(TIME_OF_DAY_OPTIONS)

# Keys written onto a prelim group by `vision_apply` and read back by the editor.
# The four speaker keys are imported above.
VISION_NOTE_KEY = "vision_note"
VISION_TEXT_OK_KEY = "vision_text_ok"
VISION_CORRECTED_TEXT_KEY = "vision_corrected_text"

# Written by the editor only. `speaker_confidence` alone cannot tell a human's
# confirmation from the model's own confident guess, and the difference is the
# whole point of the review pass.
SPEAKER_REVIEWED_KEY = "speaker_reviewed"

# Also written by the editor only, and only when a review *changes* the call:
# the pass's own answer, kept beside the reviewer's.
#
# A review outcome is an event, not a state, and `speaker_reviewed` records only
# that somebody looked. Every speaker error rate in `docs/vision-pass.md` -- the
# pilot's 10 in 14, Sheriff's 1 in 14, Plenty of Pets' 2 in 6, the 5 in 50 audit,
# Big Bin's 0 in 8 -- was reconstructed by diffing scratch files in
# `~/barks-vision` against the corpus, and vanishes with that directory. Storing
# the superseded call on the group makes a per-title error rate computable from
# the corpus alone: a reviewed group carrying `speaker_was` is a correction, one
# without it is a confirmation.
#
# Deliberately not a ledger. The datum belongs with the thing it describes, it
# survives any scratch directory, and a second record of what is on disk could
# only drift away from the disk.
SPEAKER_WAS_KEY = "speaker_was"
CAP_COLOUR_WAS_KEY = "cap_colour_was"
SPEAKER_REVIEWED_DATE_KEY = "speaker_reviewed_date"

# The reviewer's own reasoning, and the only field that can hold it.
#
# `vision_note` is the *pass's* reasoning and nothing supersedes it, so after a
# correction it is left asserting something the data now contradicts -- and it
# reads as authoritative while doing so. The one correction in the `other:` audit
# still says "Both balloons in this panel are hers; Donald and Scrooge are
# silent" on a group whose speaker is now Donald.
#
# Deliberately a *second* note rather than an edit of the first. Overwriting
# `vision_note` would destroy the evidence of how the pass went wrong, which is
# the raw material every finding in `docs/vision-pass.md` was derived from --
# the pilot's ambiguous tails, the 2x enlargements recorded in false precision.
# Both notes are kept and `speaker_was` says which one the data agrees with.
SPEAKER_REVIEW_NOTE_KEY = "speaker_review_note"

# The confidence a reviewed group carries: a human looked at the art.
REVIEWED_CONFIDENCE = "high"

# What kind of lettering a group is. Gemini assigns this at grouping time and
# the vision pass may now correct it, because the pass is the first thing in the
# chain that looks at the art rather than at the text.
#
# Ordered, because the editor lays the radio row out in this order.
#
# Defined here for the same reason the speaker roster is: there were two copies,
# in `group_checks` and in `kivy_editor`, and a vocabulary the validator and the
# editor each keep their own copy of is a silent trap waiting to happen. Nothing
# enforced it against Gemini either, and the corpus carries 27 groups outside
# the set -- "caption", "speech", "dialogtext", "dialogtext_bubble_id", "symbol".
GROUP_TYPE_OPTIONS: tuple[str, ...] = (
    "background",
    "dialogue",
    "narration",
    "sound_effect",
    "thought",
    "title",
)
GROUP_TYPES: frozenset[str] = frozenset(GROUP_TYPE_OPTIONS)

GROUP_TYPE_NOTES: dict[str, str] = {
    "background": "lettering in the scene: signs, labels, newspapers, a name on a hull",
    "dialogue": "somebody's voice: speech or a noise they make, balloon or not",
    "narration": "a caption box in the author's voice",
    "sound_effect": "a noise no character's voice makes: an impact, a machine, the weather",
    "thought": "a thought balloon -- cloud edge and a trail of bubbles, not a tail",
    "title": "the story logo and byline",
}

TYPE_KEY = "type"

# Narration and the narrator go together, in both directions: a caption box is the
# narrator's whoever's voice it is written in, and the narrator has no balloons,
# noises or signs. Ruled by the reviewer on 2026-12-15, when 37 groups in 17 volumes
# broke it and every one of them turned out to be wrong -- 22 were a character's
# balloon typed `narration`. `vision_apply` refuses the mismatch and
# `volume_audit`'s `narration` row fails a volume that holds one.
NARRATION_TYPE = "narration"
NARRATOR_SPEAKER = "narrator"


def narration_mismatch(group_type: str | None, speaker: str | None) -> bool:
    """Return whether a group pairs narration with a non-narrator, or the reverse.

    Args:
        group_type: The group's ``type``.
        speaker: The group's ``speaker``; missing counts as not the narrator.

    Returns:
        True when exactly one of "the type is narration" and "the speaker is the
        narrator" holds.

    """
    return (group_type == NARRATION_TYPE) != (speaker == NARRATOR_SPEAKER)


# The superseded type, written only when the pass changes one -- the same
# bargain `speaker_was` strikes, and for the same reason: a group carrying
# `type_was` is a correction, one without it was never disputed. Without it a
# corrected type is indistinguishable from one Gemini got right, and the rate at
# which the grouper mislabels becomes unmeasurable the moment it is overwritten.
TYPE_WAS_KEY = "type_was"

# Written by the editor only, and the reason type review needs a flag at all
# where text review does not.
#
# A text correction carries its own answer: `vision_apply._correction_applied`
# compares the stored `ai_text` against `vision_corrected_text` and knows the
# work is done. A type correction has no such comparison to make. `type_was` is
# history, not a proposal -- an accepted type correction and one nobody has ever
# looked at are byte-identical -- so without a flag the type queue either
# re-offers all 52 forever or cannot be built at all.
#
# Same bargain as `speaker_reviewed`: absence of `type_was` on a reviewed group
# marks a confirmation, presence marks a correction, so the grouper's error rate
# and the pass's own type-overrule accuracy both stay readable off disk.
# Added 2026-08-06, after an audit found 52 type corrections across Vol. 1 and
# Vol. 2 and no way to tell which had ever been checked.
TYPE_REVIEWED_KEY = "type_reviewed"
TYPE_REVIEWED_DATE_KEY = "type_reviewed_date"

# Written by `vision_apply` whenever the pass supplied a `type` at all, including
# one that agrees with the stored value.
#
# `type_was` cannot carry this: it records a value that was *overruled*, so it is
# absent exactly when the pass confirms the stored type. While the corpus held
# two engines' copies of a page this marker was how a confirmed label reached
# the other copy; it stays as the record that the pass looked at the type at all.
TYPE_ADJUDICATED_KEY = "type_adjudicated"

# Written by the editor only, and only needed for the outcome the text side
# cannot express on its own: a correction the reviewer looked at and *rejected*.
#
# `_correction_applied` closes a text correction by comparing the stored
# `ai_text` against `vision_corrected_text`, which is a complete answer for
# "accepted" and no answer at all for "considered and turned down" -- the two
# strings still differ, so the queue re-offers it on every run, forever. Found
# 2026-08-07 on Vol. 1 130 g6, where the reviewer kept the stored spelling of a
# sound effect over the one the pass proposed and it would not go away.
#
# One flag rather than an explicit accept/reject pair, because the outcome stays
# computable without one: on a reviewed group, `ai_text` matching the proposal
# is an acceptance and `ai_text` unchanged is a rejection. That keeps the pass's
# text accuracy measurable off disk, which is the same bargain `speaker_was` and
# `type_was` strike.
#
# `vision_corrected_text` is deliberately kept on a rejected group rather than
# deleted. It is the evidence of what the pass misread, and this codebase keeps
# superseded values everywhere else for exactly that reason.
VISION_TEXT_REVIEWED_KEY = "vision_text_reviewed"
VISION_TEXT_REVIEWED_DATE_KEY = "vision_text_reviewed_date"

# Queue issue types, shared between the queues `vision_apply` writes and the
# editor's info bar.
VISION_TEXT_ISSUE = "vision-text"
VISION_SPEAKER_ISSUE = "vision-speaker"
VISION_TYPE_ISSUE = "vision-type"

# Top-level keys of the `result.json` the reading session writes, one per page.
#
# Named here, and rendered into the roster, because `title` was neither: it is
# read straight out of the parsed result before validation begins, so a result
# without it aborted the run with a bare KeyError rather than a validation
# message -- after the reading work, which is the failure the roster exists to
# prevent. Found on the first corpus title, 2026-08-04.
RESULT_TITLE_KEY = "title"
RESULT_GROUPS_KEY = "groups"
RESULT_CAPTURE_KEY = "capture"

# The three group keys a result carries under its own name rather than the
# `vision_` one it is stored under -- `vision_apply.APPLIED_KEYS` maps them.
# Named here so the roster documents the same strings the validator reads.
#
# They were missing from the roster for the first fifteen titles, which made
# `text_ok` the sharpest edge in the contract: absent reads as false, and
# `_validate_group` then refuses the whole run for want of a `corrected_text`
# -- after every page has been read. Sessions were working around it by being
# told about it in the prompt instead, which is exactly the failure the roster
# exists to prevent. Added 2026-08-06.
RESULT_TEXT_OK_KEY = "text_ok"
RESULT_CORRECTED_TEXT_KEY = "corrected_text"
RESULT_NOTE_KEY = "note"

# Lettering the OCR never grouped, which the pass can add as a new group.
# Separate from `groups` because that key validates its ids against the page's
# existing groups and these have none yet.
#
# The box is given in PANEL coordinates and converted by `vision_apply`. The
# pass works in panel crops -- that is the frame it can see, and `panel-NN.png`
# shares the `text_box` space -- so asking for full-page coordinates would be
# asking for arithmetic it has no way to check. A wrong box is worse than no
# group: it anchors searchable text to the wrong place and reads as authoritative.
#
# Groups added by hand after a review cost three separate faults on 2026-08-08
# (ids renumbered under stored references, a group seeded from the one beside it
# wearing its annotation, and Copy In carrying the seed's review flag so a wrong
# call was signed off without anyone confirming it). At apply time none of that
# state exists yet, which is the whole reason this lives here. See
# `docs/missed-text.md`.
RESULT_ADDED_GROUPS_KEY = "added_groups"
ADDED_PANEL_KEY = "panel"
ADDED_TEXT_BOX_KEY = "text_box_panel"
ADDED_AI_TEXT_KEY = "ai_text"

# Written on the group so a reviewer can see it did not come from OCR.
VISION_ADDED_KEY = "vision_added"

# The ONLY keys a hand-made group inherits from whatever group seeded it, used
# by the editor's Copy In. A whitelist on purpose: a blacklist has to be updated
# every time a key is added to the group, and the ones that get forgotten are
# annotation keys -- exactly the ones that do harm when they arrive attached to
# different lettering. `notes` and `style` are NOT here: both are on every group
# and both are reset instead, because the editor exposes no control for either
# and a wrong value copied in could not be put right from the UI.
SEEDED_KEYS: tuple[str, ...] = (
    "panel_id",
    "panel_num",
    "text_box",
    "ai_text",
    TYPE_KEY,
)

# What `style` is set to on a hand-made group. 'normal' is the overwhelming
# majority of the corpus; the alternatives ('emphasized', 'angled', 'split',
# 'vertical') describe how a specific piece of lettering is drawn and so cannot
# be inherited from a different one.
DEFAULT_GROUP_STYLE = "normal"

# What a hand-made group's speaker is until somebody answers for it. NOT absent:
# `speaker_queue` drops any group with no speaker before any filter runs, so an
# empty key would keep a new group out of the review queue exactly as the
# inherited `speaker_reviewed` used to. `unknown` is honest, it is in the roster
# already, and at `low` it is caught by a plain `--unreviewed` sweep and by
# `--confidence low,medium` alike.
UNPLACED_SPEAKER = UNKNOWN_SPEAKER

# The one speaker that needs no ``identified_by``: nobody said it, so there is
# no call to have rested on anything. Every other value -- ``unknown`` included
# -- requires evidence, which is what ``vision_apply._check_identified_by``
# enforces and what the corpus already does (30 of 32 ``unknown`` groups carry
# evidence; none of the 2,334 ``none`` groups do). `NO_SPEAKER` is imported above.
UNPLACED_CONFIDENCE = "low"

# Above this overlap with a group the page already has, an addition is a
# duplicate rather than a miss. Deliberately low: two boxes over the same
# lettering rarely agree closely, and the cost of refusing a real addition (a
# message, then a nudged box) is far below the cost of a second group silently
# covering text that is already covered.
ADDED_GROUP_MAX_OVERLAP = 0.20

# Keys of the per-page capture file, written beside the prelim JSON rather than
# into it: `final_groups.py` copies only the `groups` key and would silently
# drop a new top-level section.
CHARACTERS_KEY = "characters"
SETTING_KEY = "setting"
TIME_OF_DAY_KEY = "time_of_day"
VISIBLE_TEXT_KEY = "visible_text"
OBJECTS_KEY = "objects"
BEATS_KEY = "beats"
PANELS_OF_NOTE_KEY = "panels_of_note"

# `objects` has no closed vocabulary and cannot have one -- a fly swatter, a
# legless chair and a goldfish bowl are not enumerable in advance. It is free
# text, normalized for whitespace and surfaced by the census like any other
# free-form value.
#
# It exists because the retrieval queries specified it. Sixty-odd of them ask
# for background props, and `beats` is three sentences that must also carry the
# plot: "Roscoe the Robot" is four pages and its queries name ten distinct
# objects. Beats could never have held that, and raising its cap would not have
# helped -- a prop only reaches a beat sentence if it is plot-relevant, and the
# useful queries are deliberately about props that are not.
#
# The cap is here for a different reason than `MAX_BEATS`. That one guards
# against retelling; this one guards against an inventory. A page listing thirty
# objects matches every query and discriminates nothing.
MAX_OBJECTS = 12

# Provenance. The capture layer is a cache -- a better model should be able to
# rebuild it -- so every record says what built it and when.
#
# These three were declared here, rendered into `vision_prep`'s stub and written
# up in the docs from the beginning, and **never actually written**: they were
# absent from `vision_apply`'s allowed capture keys, so a result that set them
# was rejected, and nothing else filled them in.  All 56 capture records written
# before 2026-08-03 carry nulls.  Fixed that day, which is why the version below
# starts at 2 -- version 1 is the unstamped cohort, identifiable only by the
# nulls it left behind.
CAPTURE_MODEL_KEY = "capture_model"
CAPTURE_PROMPT_VERSION_KEY = "capture_prompt_version"
CAPTURED_KEY = "captured"
CAPTURE_RULES_KEY = "capture_rules"

# Bumped whenever a change alters what the pass is asked to produce or what the
# tooling will accept, so a page can be told apart from one read under older
# rules.  `CAPTURE_RULES` spells the same thing out in names, because a bare
# integer tells a future reader nothing about what changed.
# Bumped on every committed rule change, including ones no page was ever read
# under -- 3 and 4 are both empty cohorts. Amending a committed version instead
# would let a checkout at that commit read pages calling themselves v3 under a
# different rule set, which is the single ambiguity the number exists to prevent.
# A version costs nothing; a version that means two things costs the whole
# scheme. An empty cohort simply never appears in the status report.
CAPTURE_PROMPT_VERSION = 9

# The rules in force that change what the pass does, newest last.  Add an entry and bump the version
# above in the same commit.
CAPTURE_RULES: tuple[str, ...] = (
    # An individual nephew may not be named at low confidence; if the cap cannot
    # be read the answer is the collective.  Added after the pilot's 10-in-14.
    "collective-nephew",
    # Emphasis is inline `[b]`/`[i]` markup inside ai_text, not stored offsets.
    "inline-emphasis",
    # An individual nephew named on a cap colour with no sibling nephew in the
    # panel is queued for review whatever confidence the pass gave it.  Added
    # after the 50-call audit found that configuration 24% wrong.
    "lone-panel-queue",
    # Every speaker call records what evidence it rests on, so a call made from
    # a hat, a costume or the previous balloon is as reversible as a nephew call
    # made from a cap already was.
    "identified-by",
    # `panels_of_note` names the shot where the framing is the point. The five-
    # title trial's only *not recorded* misses were both queries asking for one.
    "framing-vocabulary",
    # Cap colour is judged per cap, not per panel. Until now this rule existed
    # only as prose in `docs/vision-pass.md` describing what one session had
    # done, so every later session had to re-derive it -- and the panel-wide
    # form it kept being re-derived in cost 9 identifications, 3 of them a clear
    # cap suppressed by an unreadable one beside it.
    "per-cap-colour",
    # Balloon order and left-to-right position are not evidence for who speaks;
    # an untraceable tail means the collective. Every one of the 11 nephew calls
    # corrected on the 1942 pilot had been assigned by order rather than by tail,
    # which stayed invisible until evidence had to be recorded per call.
    "no-reading-order",
    # `cap_colour` records the colour actually printed, never the colour the
    # red/blue/green convention implies once the nephew has been named some other
    # way. Deriving the evidence from the answer makes it a tautology and removes
    # the only check on the convention -- which is why 30 later-named collective
    # calls can no longer be told from cap readings written in after the fact.
    "observed-cap-colour",
    # The easyocr prelim file is the only copy of a page. `mirror-engines`, which
    # stood third in this list through version 6, is gone with the second copy:
    # nothing is copied to another engine, the stub carries no other engine's
    # type, and an added group is written once. The one page applied after the
    # mirror stopped and before this bump -- Vol. 20 035, 2026-12-14 -- is
    # stamped version 6 with `mirror-engines` and was not mirrored.
    "one-engine",
    # A balloon or sign in a script nobody can transcribe takes one of
    # `LETTERING_PLACEHOLDERS`, in brackets, and no other wording. Five wordings
    # had grown up over the volumes; eight groups were rewritten to the commonest
    # on 2026-12-14 and `volume_audit`'s placeholder row holds the rest to it.
    "script-placeholder",
    # `narration` and `narrator` go together in both directions, and apply refuses a
    # result that pairs one without the other. See `narration_mismatch`.
    "narration-is-the-narrator",
)

# What stands in for lettering that cannot be transcribed, stored in escaped square
# brackets (`&bl;foreign language symbols&br;`) and lowercase, so that it reads as a
# description beside the capitals of real lettering. The first is for any invented or
# foreign script -- speech in glyphs, a cuneiform tablet; the second for a board of
# scrawled equations. A closed list: `volume_audit` reports any other bracketed
# description, and a new kind of placeholder is added here first.
LETTERING_PLACEHOLDERS: tuple[str, ...] = ("foreign language symbols", "math formulas")


class PublicationClass(StrEnum):
    """What a field is, for the purpose of deciding whether it may be published.

    The Barks comics are in US copyright until roughly 2038-2062, so the corpus
    permanently splits in two.  Recording that split per field, in code, is
    deliberate: the sibling wiki states "never reproduce" in four separate
    places and still emits verbatim prose, because the rule lived in prose and
    the generator underneath it did not follow it.
    """

    #: Measurements, identifiers and closed-vocabulary labels. Not expression.
    FACT = "fact"
    #: Our own words *about* the work. Ours to license, but it is what starts to
    #: resemble an abridgment if it ever grows into a page-by-page retelling.
    DERIVED = "derived"
    #: Text copied out of the comic, or inseparable from it. Never published.
    VERBATIM = "verbatim"


# Every key any of these tools writes or reads, and what it is. Deliberately
# exhaustive: `classify` raises on anything absent rather than defaulting, so a
# new field cannot reach an exporter without someone having said what it is.
FIELD_CLASS: dict[str, PublicationClass] = {
    # -- existing prelim group fields ------------------------------------
    "panel_num": PublicationClass.FACT,
    "panel_id": PublicationClass.FACT,
    "text_box": PublicationClass.FACT,
    "type": PublicationClass.FACT,
    "style": PublicationClass.FACT,
    "use_as_final": PublicationClass.FACT,
    # Nothing writes this since florence_check was removed (2026-12-27), but Vols. 1-8
    # still carry it.
    "florence_passed": PublicationClass.FACT,
    "ai_text": PublicationClass.VERBATIM,
    "ocr_text": PublicationClass.VERBATIM,
    "cleaned_box_texts": PublicationClass.VERBATIM,
    "notes": PublicationClass.DERIVED,
    # -- written by the vision pass onto a group -------------------------
    SPEAKER_KEY: PublicationClass.FACT,
    SPEAKER_CONFIDENCE_KEY: PublicationClass.FACT,
    SPEAKER_REVIEWED_KEY: PublicationClass.FACT,
    CAP_COLOUR_KEY: PublicationClass.FACT,
    # Closed-vocabulary labels about the art, exactly as `cap_colour` is.
    IDENTIFIED_BY_KEY: PublicationClass.FACT,
    # The superseded call and when it was superseded. Same class as the fields
    # they shadow -- a wrong closed-set label is still a closed-set label.
    SPEAKER_WAS_KEY: PublicationClass.FACT,
    CAP_COLOUR_WAS_KEY: PublicationClass.FACT,
    SPEAKER_REVIEWED_DATE_KEY: PublicationClass.FACT,
    VISION_NOTE_KEY: PublicationClass.DERIVED,
    # Our own words about the work, exactly as `vision_note` is.
    SPEAKER_REVIEW_NOTE_KEY: PublicationClass.DERIVED,
    VISION_TEXT_OK_KEY: PublicationClass.FACT,
    VISION_CORRECTED_TEXT_KEY: PublicationClass.VERBATIM,
    # The marked-up `ai_text`: the comic's own words, so it is classed exactly
    # as `ai_text` is. (The retired `emphasis_spans` was classed VERBATIM too,
    # on the reasoning that offsets encode the shape of the text they index.
    # Inline markup makes that literal rather than an inference.)
    EMPHASIS_MARKUP_KEY: PublicationClass.VERBATIM,
    # -- the per-page capture file ---------------------------------------
    CHARACTERS_KEY: PublicationClass.FACT,
    SETTING_KEY: PublicationClass.FACT,
    TIME_OF_DAY_KEY: PublicationClass.FACT,
    OBJECTS_KEY: PublicationClass.FACT,
    VISIBLE_TEXT_KEY: PublicationClass.VERBATIM,
    BEATS_KEY: PublicationClass.DERIVED,
    PANELS_OF_NOTE_KEY: PublicationClass.DERIVED,
    CAPTURE_MODEL_KEY: PublicationClass.FACT,
    CAPTURE_PROMPT_VERSION_KEY: PublicationClass.FACT,
    CAPTURED_KEY: PublicationClass.FACT,
    CAPTURE_RULES_KEY: PublicationClass.FACT,
}


_WHITESPACE_RE = re.compile(r"\s+")
_ROSTER_BY_CASEFOLD: dict[str, str] = {name.casefold(): name for name in SPEAKER_OPTIONS}
_SETTINGS_BY_CASEFOLD: dict[str, str] = {name.casefold(): name for name in SETTING_OPTIONS}


def classify(key: str) -> PublicationClass:
    """Return what kind of thing *key* holds.

    Args:
        key: A field name written or read by these tools.

    Returns:
        Its :class:`PublicationClass`.

    Raises:
        KeyError: If the field has no declared class. This is the point of the
            table -- a field nobody has classified must stop an export rather
            than be guessed at, since guessing wrong in the permissive
            direction publishes someone else's copyright.

    """
    try:
        return FIELD_CLASS[key]
    except KeyError:
        msg = (
            f"Field {key!r} has no publication class."
            " Add it to FIELD_CLASS in utils/vision_schema.py before exporting it."
        )
        raise KeyError(msg) from None


def publishable(keys: Iterable[str]) -> list[str]:
    """Return only the keys that may leave this machine.

    Args:
        keys: Field names to filter.

    Returns:
        Those classed :attr:`PublicationClass.FACT`, in the order given.

    Raises:
        KeyError: If any key has no declared class.

    """
    return [key for key in keys if classify(key) is PublicationClass.FACT]


def verbatim_keys(keys: Iterable[str]) -> list[str]:
    """Return the keys that hold comic text and must never be published.

    Args:
        keys: Field names to check.

    Returns:
        Those classed :attr:`PublicationClass.VERBATIM`, in the order given.

    Raises:
        KeyError: If any key has no declared class.

    """
    return [key for key in keys if classify(key) is PublicationClass.VERBATIM]


def collapse_whitespace(value: str) -> str:
    """Return *value* with outer and repeated whitespace collapsed.

    The only drift that can be fixed mechanically in a free-text field with no
    vocabulary behind it. ``"fly  swatter"`` and ``"fly swatter "`` name one
    object; anything subtler is for the census and a human.

    Args:
        value: The value as written.

    Returns:
        The value to store.

    """
    return _WHITESPACE_RE.sub(" ", value.strip())


def _normalize_vocab_value(value: str, canonical: Mapping[str, str]) -> str:
    """Collapse whitespace and unwrap a prefixed value that is really canonical.

    Case is deliberately left alone: "McFiendy" has no safe automatic casing,
    and title-casing it would be a different kind of wrong. Case variants are
    surfaced by ``barks-ocr-speaker-census`` for a human to merge instead.
    """
    value = _WHITESPACE_RE.sub(" ", value.strip())
    if not value.startswith(OTHER_PREFIX):
        return value
    name = value[len(OTHER_PREFIX) :].strip()
    if not name:
        return value  # Names nothing; the `is_valid_*` check rejects it anyway.
    return canonical.get(name.casefold(), OTHER_PREFIX + name)


def normalize_speaker(speaker: str, story_characters: Iterable[str] = ()) -> str:
    """Return the canonical stored form of *speaker*.

    Free-form names are where drift gets in. ``"other: Argus  McFiendy"`` and
    ``"other:Argus McFiendy"`` name one character but are two distinct speakers,
    and nothing downstream would ever reconcile them, so outer and repeated
    whitespace is collapsed. A roster name written behind the prefix
    (``"other:Donald"``) is unwrapped to the roster entry it already is.

    ``story_characters`` extends that unwrapping to the story's own database
    cast, and without it the same drift gets in through the side door. The
    editor offers radio buttons for the GLOBAL roster only, so a story-tagged
    name has to be typed into the free-text box -- which prepends the prefix --
    and nothing then unwraps it. Measured on *Back to the Klondike* 2026-09-07:
    ``Goldie O'Gilt`` is a valid speaker for that story and 70 groups carried
    her, while a split group came back as ``other:Goldie O'Gilt`` and validated
    cleanly, because :func:`is_valid_speaker` already consults the cast but this
    did not. Two speakers, one character, and no closed-set check on the second.

    Args:
        speaker: The speaker value as written.
        story_characters: The story's extra cast names, from its database
            character tags -- the same list :func:`is_valid_speaker` accepts.
            Callers that know which story they are in should pass it; the
            default keeps the roster-only behaviour for those that do not.

    Returns:
        The value to store. Unchanged if it is already canonical.

    """
    canonical = _ROSTER_BY_CASEFOLD
    if story_cast := {name.casefold(): name for name in story_characters}:
        canonical = canonical | story_cast
    return _normalize_vocab_value(speaker, canonical)


def normalize_setting(setting: str) -> str:
    """Return the canonical stored form of *setting*.

    The same drift applies as to speakers, and for the same reason: a named
    place recorded as free text is only text until the census promotes it.

    Args:
        setting: The setting value as written.

    Returns:
        The value to store. Unchanged if it is already canonical.

    """
    return _normalize_vocab_value(setting, _SETTINGS_BY_CASEFOLD)


def speaker_key(speaker: str) -> str:
    """Return a key that collapses the spellings of one speaker onto one value.

    Case-insensitive, unlike :func:`normalize_speaker`, so the census can group
    ``other:crows`` with ``other:Crows`` and show them side by side.

    Args:
        speaker: The speaker value as stored.

    Returns:
        A grouping key. Not a storable speaker value.

    """
    return normalize_speaker(speaker).casefold()


def roster_text(story_characters: Iterable[str] = (), story_things: Iterable[str] = ()) -> str:
    """Render the vocabulary as the ``roster.txt`` handed to the vision pass.

    Generated rather than written by hand: the names the pass is told and the
    names ``vision_apply`` will accept are then the same names by construction.

    Args:
        story_characters: This story's database character tags, which extend the
            main-cast roster for the run in hand. Passing them makes the answer
            a closed-set choice rather than an open one, so a name outside the
            set is an error signal instead of silent drift.
        story_things: This story's database thing tags. Not a vocabulary --
            ``objects`` cannot have one -- but naming anchors, so a recurring
            prop is written the same way each time it appears.

    Returns:
        The full text of the roster file, newline-terminated.

    """
    extra = sorted(set(story_characters) - ROSTER)
    things = sorted(set(story_things))
    overlap_pct = int(ADDED_GROUP_MAX_OVERLAP * 100)
    added_extras = f"{SPEAKER_CONFIDENCE_KEY}, {RESULT_TEXT_OK_KEY}, {RESULT_NOTE_KEY}"
    lines = [
        "# Vision pass vocabulary — generated from barks_ocr/utils/vision_schema.py.",
        "# `vision_apply` validates every result.json against exactly these values,",
        "# and anything else aborts the run once the reading work is already done.",
        "",
        "Each page directory takes one result.json with exactly these top-level keys:",
        "",
        f"  {RESULT_TITLE_KEY}     the story title, spelled as queue.json spells it.",
        "            REQUIRED, and the one field that is not validated: it is read",
        "            before the checks start, so leaving it out aborts the run with a",
        "            bare KeyError instead of a message, after the reading is done.",
        f"  {RESULT_GROUPS_KEY}    {{ group_id: {{ ... }} }}, using the fields below. Ids are",
        "            strings, and must be ones the page's groups.json already has.",
        f"  {RESULT_CAPTURE_KEY}   the per-page record described at the end of this file.",
        "            Required unless the run is passed --no-capture.",
        f"  {RESULT_ADDED_GROUPS_KEY}  OPTIONAL. Lettering on the page that no group covers,",
        "                described below. Omit the key entirely when there is none.",
        "",
        "  Nothing else belongs at the top level, and the capture record takes only the",
        "  keys listed for it. In particular the page-capture.json stub in the page",
        "  directory is scratch space, NOT a template: it carries provenance keys that",
        "  `vision_apply` fills in itself and will reject coming from a result.",
        "",
        "TRACING A TAIL — the two images in a page directory are NOT the same scale.",
        "  panel-NN.png is source resolution, and the text_box corners in groups.json",
        "  are in those same coordinates. page.png is the downscaled overview, about",
        "  half, so those numbers land somewhere else on it entirely.",
        "  Crop from the PANEL files. The failure the other way is silent: what comes",
        "  back is a plausible piece of comic art with no balloon tail in it, which",
        "  reads as a badly drawn tail rather than as a bad crop.",
        "  Then upscale — 2-3x to see which hat a tail leans at, 4-6x to settle a",
        "  single letter. Reading lettering off the overview has already produced a",
        "  proposed word-level correction against text that was right all along.",
        "",
        "SEED PAGES — a page directory with boxes.txt has no groups yet: you write",
        "  seed.json, and its ai_text IS the stored text, so the house style is yours",
        "  to keep. What the reviewer's cleaned Vol. 25 did that the seed did not",
        "  (2026-09-29, two titles, 212 groups):",
        "  - ONE group for a speaker's joined balloons: a line carried on across two",
        "    linked balloons (`WELL, IT'S LATE, AND — WHY, GRANDMA, …`) is one group.",
        "  - ONE group for a run of noises from one source in one panel: a hen's",
        "    three cackles, a flock's two columns of clucks, a clock's ticking twice.",
        "  - Drawn marks inside a balloon are text: keep the `!!` and `!!!!!`.",
        "  - Case as printed: a script `The` in a title logo stays `The`.",
        "  - `No.` for the number abbreviation (`BURROW No. 10676`): the corpus 8 to 1.",
        "  - A sign the panel border cuts off is written whole where its visible ends",
        "    fix it (`JUNIOR WOODCHUCKS BURROW No. 10676`), so a search can find it.",
        "  What the Crown of the Mayas review (2026-09-30) deleted or added:",
        "  - NO GROUP FOR ART. A raw box whose OCR is fragments (`ruK 4 4`, `k 'bl`)",
        "    over rubble, a splash or a jar's painted band is not lettering unless you",
        "    can read the word in the art itself: leave the box unused. The review",
        "    deleted all three the pass had given a word (a rumble, a splash, the",
        "    band's pattern as five Ms) -- a sound the scene suggests is an invention,",
        "    and a note saying `read as lettering by OCR` is the pass saying so itself.",
        "  - NO GROUP FOR LETTERING YOU CANNOT READ. If your note has to say",
        "    `illegible` (a fence scribble, leaf marks read as digits, tiny",
        "    lettering on a truck), leave it out of the groups AND out of",
        "    `visible_text` -- an entry nobody can transcribe is never matched",
        "    and lands in the missed-text audit. The review deleted all four the",
        "    pass grouped: Mixed-Up Mixer 149 `4`, 150 `VW`, That Small Feeling",
        "    168 `MA`, You Can't Win 171 `4` (Vol. 26, 2026-11-21/22). A printer's",
        "    or story code (`D/D 2003-003`, `H 9201`) is not story lettering",
        "    either: no group.",
        "  - A BEAGLE BOY'S SWEATER IS ONE GROUP: number and words together,",
        "    `176-671\\nBEAGLE\\nBOYS\\nINC.`, `background` -- never the number and the",
        "    words as two. Where the number is legible and an arm hides the rest,",
        "    write the words whole; a number you cannot read is never invented.",
        "    List it in `visible_text` as ONE entry, `176-671 BEAGLE BOYS INC.`.",
        "  - The script `the End` logo is `narration`, speaker `narrator`, identified",
        "    by `caption` -- not `background`.",
        "  - AND IT IS NEVER IN boxes.txt: EasyOCR does not box the logo. On a title's",
        "    LAST page, look at the last panel's bottom corner; if the logo is there,",
        "    add a seed group with a `text_box` and no box ids, `the\\nEnd`, and put",
        "    `the End` in `visible_text`. Eleven Vol. 30 titles went out without it.",
        "  - NARRATION AND THE NARRATOR GO TOGETHER, both ways, with no exception: a",
        "    group typed `narration` has speaker `narrator`, and `narrator` speaks",
        "    nothing else. A box holding a character's own words is still the",
        "    narrator's caption; a balloon with a tail is `dialogue` and takes the",
        "    character. If the stored type is `narration` and you name a character,",
        "    send the corrected `type` with it -- apply refuses the pair otherwise.",
        "  And four house rules the corpus already keeps:",
        "  - An em dash is spaced on both sides, `WORD —` and `— WORD`; build refuses",
        "    one touching a letter.",
        "  - An ellipsis (`..`, `...`, `....`) is spaced on both sides unless it starts",
        "    or ends a line: `WORD ... WORD`, `HOME! ... UNCLE`. It hugs a closing",
        "    `?`, `!`, `)` or quote after it and an opening `(` or quote before it:",
        '    `DICKENS ...?`, `(YAWN! ...)`, `"... THE`. Build and apply refuse it.',
        "  - A word broken across lines takes U+00AD (soft hyphen) at the break, not",
        "    `-`: 413 groups do. A real hyphen stays (`EGG-` / `LAYER`, `DOODLE-` / `DO`).",
        "  - A balloon or sign drawn in an invented or foreign script -- glyphs that",
        "    stand for speech, a cuneiform tablet -- KEEPS its group, because it has a",
        f"    speaker, and its text is the placeholder `&bl;{LETTERING_PLACEHOLDERS[0]}&br;`:",
        "    lowercase, in escaped brackets, standing where the glyphs are. A board of",
        f"    scrawled equations is `&bl;{LETTERING_PLACEHOLDERS[1]}&br;`. No other wording, and",
        "    never a sentence in parentheses. What is legible beside the glyphs is",
        f"    transcribed as usual: `I AM! &bl;{LETTERING_PLACEHOLDERS[0]}&br;`, or the printed",
        "    translation on the next line. This is not the scribble too small to read",
        "    above, which gets no group at all.",
        "",
        "speaker — one of:",
    ]
    width = max(len(name) for name in SPEAKER_OPTIONS)
    lines += [
        f"  {name.ljust(width)}  {SPEAKER_NOTES.get(name, '')}".rstrip() for name in SPEAKER_OPTIONS
    ]
    if extra:
        lines += [
            "",
            "  and, tagged in the database as appearing in THIS story:",
            *[f"    {name}" for name in extra],
        ]
    for troop in TROOPS:
        if troop.name in extra:
            lines += [
                f"  `{troop.name}` ALSO NAMES ONE {troop.one} SPEAKING ALONE: never",
                f"    `{OTHER_PREFIX}a {troop.members[0]}`. Only {troop.kept}.",
            ]
    lines += [
        f'  anyone else goes behind the prefix: "{OTHER_PREFIX}the shopkeeper".',
        "  The name after the colon must not be empty.",
        "",
        f"speaker_confidence — one of: {', '.join(CONFIDENCE_OPTIONS)}",
        (
            f"  Naming one nephew at {NEPHEW_GUESS_CONFIDENCE} confidence is REFUSED."
            " If you cannot tell which"
        ),
        "  of the three it is, the answer is `nephews` — and you are not unsure of that,",
        "  so it is not a low-confidence call. Being unsure which nephew is exactly what",
        "  `nephews` is for; a guess at a name is unrecoverable, a collective is not.",
        "",
        "  READING ORDER IS NOT EVIDENCE. The order the balloons are read in, and",
        "  where a figure stands left to right, tell you NOTHING about who speaks.",
        "  Trace each tail to a figure. If you cannot, the answer is `nephews`.",
        "  Measured: on a 1942 story every one of 11 nephew calls a reviewer",
        "  corrected had been assigned this way — three consecutive balloons came",
        "  out as a clean rotation of the three names — and the notes said so:",
        '  "the cap-colour convention plus balloon-tail order", "the middle of the',
        '  three-balloon chain", "readable left to right".',
        "  It goes unnoticed in the later stories because their tails are drawn",
        "  precisely enough that reading order usually agrees with the art. In the",
        "  early ones it does not, and every disagreement is a wrong name.",
        "  AND IT IS NOT A FALLBACK WHEN THE TAILS CROWD. Measured 2026-08-13:",
        "  six of a batch's eleven corrections were one name swapped for another,",
        "  four of them in a single pile-up panel where three boys overlap and the",
        "  tail tips land within 40px of each other. The pass wrote `the tails",
        "  crowd` into its own note and then assigned by balloon order anyway; the",
        "  review re-mapped all three. Overlapping heads mean CROP AT 6-10x and",
        "  separate the tails at source resolution. If they still cannot be",
        "  separated, say `nephews` -- order is not the tie-breaker, it is the",
        "  thing that was already measured and found wrong.",
        "",
        "  CASH THE NOTE. If you write the alternative reading into the note and the",
        "  alternative is a NAME, TAKE THE NAME. Do not write `nephews` and then",
        "  explain in the same breath which boy it probably is: a wrong name costs",
        "  the reviewer one keystroke, and a collective whose note names the boy",
        "  costs them the same keystroke AND is wrong every time.",
        "  Measured over the sixty-first batch, five corrections were exactly this.",
        "  On 097 g1/g2 the note read `Reviewer: the two present are Huey and Dewey`",
        "  and declined to split a joined pair; the review split it Huey then Dewey,",
        "  the mapping the note had spelled out. On 091 g0 the note read `if the",
        "  review reads the beaks rather than the tip this is Louie`. It was Louie.",
        "",
        "  A CLUSTER OF JOINED BALLOONS IS NOT A CHORUS. When N stacked balloons",
        "  carry N tails between them, the tails belong to the cluster and map to",
        "  the balloons IN ORDER -- upper balloon to left tail, lower to right. And",
        "  ONE group carrying two tails takes the FIRST, leftmost one. Measured",
        "  2026-09-16: the pass read three such balloons as choruses and the review",
        "  named every one of them.",
        "  This does not repeal the rule below. A chorus is still what you record",
        "  when several tails fan to several boys on a SINGLE group -- three tails to",
        "  three boys on one sentence -- but two balloons with two tails is two",
        "  speakers, not one collective.",
        "",
        "  COUNT THE TAILS AGAINST THE BOYS, NOT AGAINST THE WORDS. Having traced",
        "  them, count how many DISTINCT figures received one. That count is the",
        "  number of speakers and the words get no vote:",
        "    one tail each, three boys   three speakers. Name each from its own",
        "                                tail even when the balloons are joined",
        "                                and the words are a single sentence",
        "                                running through all three of them.",
        "    several tails, one figure   NOT an identification. Joined balloons",
        "                                gather their tails on the lowest of them,",
        "                                so a bunch landing on one boy is the",
        "                                cascade's plumbing and not the art naming",
        "                                him. `nephews`.",
        "  Measured 2026-08-12 over three Vol. 3 titles: all four speaker calls a",
        "  review reversed were the second case read as the first -- the pass saw",
        "  three tails converge on one figure and named him. Three calls the pass",
        "  DECLINED were the same error inverted: it read `ARE YOU WILLING TO ADMIT",
        "  THAT WE WON THE RACE, UNCA' DONALD?` as a chorus because it is one",
        "  sentence, and the reviewer then named three boys off the very tail",
        "  positions the pass had already measured into its own notes.",
        "  So: a single sentence is not evidence of a chorus. A chorus is what you",
        "  record when the TAILS cannot be told apart, not when the sentence",
        "  cannot be divided.",
        "",
        "  A TIP IS MEASURED AGAINST A HEAD, NOT AGAINST A CAP. The cap is a",
        "  patch of ink a blob scan hands you with pixel bounds, so it is the",
        "  tempting thing to measure to -- and it is the wrong landmark. A duck",
        "  drawn in three-quarter or profile view has a BEAK reaching far past",
        "  his cap on the side he faces, and the tail lands on the face.",
        "  Before quoting any margin, fix each boy's head span from the drawing:",
        "  the whole white skull plus the beak, not the coloured segment on top",
        "  of it.",
        "  Measured 2026-08-23 over three Vol. 5 titles: four of the five names a",
        "  review swapped had a confident pixel margin written into the note, and",
        "  every one of those margins was measured to a cap edge. On 045 p4 the",
        "  green cap ends at x=793 and its wearer's beak reaches back to x=573;",
        "  a tip at x=589 was recorded as `10px past the red cap and 68px short of",
        "  the green` when it was sitting on the green boy's face.",
        "  A margin quoted against the wrong landmark is worse than no margin: it",
        "  reads as measurement and it promotes the call to high.",
        "",
        "  A GAP TIP IS AN ARROW: NAME THE BOY ITS POINT IS AIMED AT.",
        "  When a tail ends in the gap between two boys, or on the edge between",
        "  their heads, look at the last few pixels of the point -- which way the",
        "  arrowhead is aimed -- and name the head it aims at, at medium. Quote",
        "  that aim in the note (`the point aims down-left, at the red boy`), not",
        "  two distances: which head the tip stops NEARER does not decide it. If",
        "  the point is too short or blunt to show an aim, name the boy on the",
        "  LEFT at medium. Do not decline to `nephews` on a gap tip alone.",
        "  THE AIM IS NOT THE RAY. Do not extend the tail's line across the gap",
        "  to see whose head it would reach: `name a gap tip in the direction of",
        "  its ray` went 0 for 15 in the forty-eighth batch and 0 for 6 on Vol.",
        "  14, and was retired. Read the arrowhead where it ends.",
        "  Ruled by the reviewer 2026-09-28 over the eighty-seventh batch (Vol.",
        "  24): all four nephew corrections were gap tips. The nearness clause",
        "  this replaces lost every call it decided -- 103 g8 (6px from the",
        "  right boy, aimed left), 106 g2 (25px against 50px, aimed down-left),",
        "  118 g2 (17px from a boy; the speaker was Scrooge) -- and 103 g9, put on",
        "  the left boy by default, was aimed right and went right. Earlier, the",
        "  eighty-sixth batch: 8 of 10 left calls stood in Vol. 24, 6 of 6 in",
        "  Vol. 23.",
        "  A tip floating 90px or more ABOVE the heads is not in any gap: the tail",
        "  has not ended. Follow it down before applying this rule.",
        "",
        "  A DRAWN DEVICE OVER ONE FIGURE NAMES THAT FIGURE. A question mark, a",
        "  dizziness bubble or a row of them hanging over a single identifiable",
        "  nephew belongs to him exactly as a balloon would: record the cap and",
        "  name him. Nobody utters a question mark, but that is a fact about the",
        "  TYPE field, not about whose it is.",
        "  Measured 2026-08-13: three `?` marks, one over each of three boys with",
        "  clean red, blue and green caps, were recorded as `nephews` because they",
        "  are not speech; the review named all three off the cap beneath them.",
        "  A device hanging over a GROUP of figures is still `nephews`.",
        f"cap_colour — one of: {', '.join(CAP_COLOUR_OPTIONS)}, or null when no cap is visible",
        "  A CAP NAMES ITS OWNER WHEREVER IT IS IN THE PANEL -- worn, HELD IN HIS",
        "  HAND, lying on the sofa at his side, or knocked into the air above him.",
        "  The only question is whether you can tell whose it is. Do NOT check the",
        "  crowns, find them bare and stop: on a packing, dressing or knocked-about",
        "  page the cap is 200px below the crown or above it. Ask WHERE IS HIS CAP,",
        "  not whether he is bare-headed, and scan the whole panel for the inks.",
        "  Measured 2026-09-16, Back to Long Ago! 108 panel 1: three boys pack their",
        "  sea togs bare-headed with their caps in their hands, capwide puts green at",
        "  x170-306, red at x440-504 and blue at x646-720, and the three balloons",
        "  above them are Louie, Huey and Dewey in exactly that order. The pass wrote",
        "  `nephews` on all three and 22 of that title's 47 corrections came from it.",
        "  A `NO INK ON CROWN` from crowns.py answers `is it on his head`, which is",
        "  only half the question. A bare crown plus a roster ink elsewhere in the",
        "  panel is a HELD CAP until shown otherwise.",
        "",
        "  A CLEAN CAP NAMES ITS WEARER: red is Huey, blue is Dewey, green is",
        "  Louie. Where a tail lands on ONE nephew and his cap prints one of the",
        "  three, name him, record the colour, and list `cap-colour` alongside",
        "  `balloon-tail` as evidence. The convention is itself the anchor and",
        "  needs nothing else -- the story does NOT have to name a nephew in its",
        "  dialogue first, and the year does not matter.",
        "  Measured 2026-08-05: a 1943 story read under the opposite rule made",
        "  every one of its nephew calls a collective, and the review then named",
        "  40 of them off the cap. Read a second 1943 story the same cautious way",
        "  and 23 of its 114 collectives had to be named afterwards.",
        "",
        "  AND IT NAMES HIM WHEN HE IS THE ONLY NEPHEW IN FRAME. The convention",
        "  is not a tie-breaker that needs a rival to work against. One boy, one",
        "  tail, a cap printing one of the three: that is the name, at high, with",
        "  `cap-colour` in the evidence -- exactly as it would be in a row of",
        "  three.",
        "  Measured 2026-08-23: a group with a single boy in frame wearing 3319px",
        "  of clean `#03a4d5` was recorded `nephews`, the note reasoning that",
        "  `he is the only nephew in the panel, so the colour is recorded rather",
        "  than used to pick between boys`. The review named him Dewey. The note",
        "  contradicted its own call; a sole figure is the EASIEST cap to read,",
        "  not a reason to decline.",
        "",
        "  Judge each cap ON ITS OWN. A nephew whose cap is not drawn, is lost in",
        "  shadow, or prints a colour that is not one of the three cannot be named",
        "  from colour -- but a nephew standing beside him whose cap is plainly red",
        "  still can. Do NOT discard colour for the whole panel because one cap in",
        "  it is unreadable.",
        "  Measured: reviewing the collective found 9 identifications the pass",
        "  declined to make although the art named them, and 3 of those were a",
        "  clear cap suppressed by an unreadable one in the same panel.",
        "  The printed colours are genuinely unreliable, so this is not licence",
        "  to guess:",
        "  two nephews printed the same colour tells you nothing about either, and",
        "  an orange-gold cap is not a roster colour. Those caps are unreadable.",
        "  The rest of the panel is unaffected.",
        "",
        "  RECORD WHAT IS PRINTED, NOT WHAT THE CONVENTION IMPLIES. This field is",
        "  the evidence for the call, so deriving it FROM the call makes it a",
        "  tautology and destroys the only check on the convention itself. If the",
        "  tail says Huey and the cap reads blue, record blue -- the disagreement",
        "  is the useful part and is exactly what a later reader needs. Never fill",
        "  the colour in from the name, and never claim `cap-colour` as evidence",
        "  for a call the tail alone decided; if the colour played no part, leave",
        "  it null and do not list it.",
        "  Why it matters: 30 collective calls were later named, nearly all citing",
        "  the tail AND the cap. Whether the earlier reading of those caps was",
        "  wrong, or the colours were written in from the names afterwards, is now",
        "  undecidable -- which is the ambiguity this rule exists to prevent.",
        "",
        "  A COLOURIST ERROR IS RECORDED AS THAT DISAGREEMENT, NEVER BY CORRECTING",
        "  THE COLOUR. Huey is red, Dewey blue and Louie green across the corpus --",
        "  that is a fact about the characters, not about a title -- but the",
        "  colourist sometimes gets it wrong, occasionally for pages at a time. When",
        "  he does, the DIALOGUE names the boy and `cap_colour` still records the ink",
        "  he was actually given. Do not correct the colour to match the name, and do",
        "  not rename the boy to match the colour.",
        "  Worked example, Donald's Pet Service (Vol. 18): the dialogue names the",
        "  RED-capped boy Louie four times and the GREEN-capped one Huey, each",
        "  followed by pages of that boy alone. Red and green are swapped for the",
        "  whole title. Recorded as printed it comes out Louie/red 16, Dewey/blue 17,",
        "  Huey/green 7, and the error is then findable in one line -- a speaker whose",
        "  name does not match red=Huey, blue=Dewey, green=Louie -- which across the",
        "  corpus returns about 120 groups against 6,600 that agree. Had the colours",
        "  been written in from the names, those 120 would read as clean and no",
        "  colourist error could ever be found again.",
        "",
        "  AN ABSENCE CLAIM NEEDS THE SCAN'S OWN HEADER, NOT A VIEW OF IT. `no cap",
        "  ink`, `no chromatic blob`, `bare-headed` are the most expensive things",
        "  you can write, because they read as settled and nobody re-checks them.",
        "  Write one only when the census's own `N blob(s) total` line says 0, and",
        "  QUOTE THAT COUNT in the note. A piped, filtered or `head`-ed view of a",
        "  scan is not the scan's answer: a shell filter that dropped the red band",
        "  produced 19 wrong collectives across two titles on 2026-09-07, and an",
        "  `awk` guard that silently matched nothing produced 17 on one title",
        "  before that. Both times the ink was in the output the whole time.",
        "  Run the census wide -- roughly 25 to 40000px -- and read all of it. Both",
        "  edges of a size window remove exactly what you are looking for: a cap is",
        "  30px seen edge-on in one panel and 17000px drawn front-on in the next,",
        "  within the same story.",
        "  WHY a zero happens -- the band edges and the crack between them, the",
        "  25px default floor, the 0.40 saturation floor, which ink the S0.75",
        "  cool-band floor applies to -- is in `docs/cap-scanning.md`. Read it",
        "  before writing any absence claim.",
        "",
        "  A CAP FACT IS A PER-PANEL FACT. Write what you measured in the note for",
        "  the panel you measured it on, and nowhere else. A claim about the TITLE",
        "  -- `the boys are bare-headed throughout`, `this story prints no cap ink`",
        "  -- copies itself into every note in the domain and is wrong in every one",
        "  of them if the sample was unlucky.",
        "  Measured 2026-09-07: two panels of one title were read, BOTH interiors,",
        "  the boys were bare-headed in both, and `drawn BARE-HEADED throughout this",
        "  title` went into all 26 nephew notes. Outdoors all three wear the banded",
        "  cap in clean blue, red and green. The same sentence went into another",
        "  title's 49 notes and 12 of its 14 corrections were nephews the review",
        "  then named off a band the pass had declared absent.",
        "  If a title-wide claim is worth making at all it needs a sweep of the",
        "  whole title, not two panels -- and check an INDOOR panel and an OUTDOOR",
        "  one before you make any such claim, because the caps come off indoors.",
        "  Say in the note which panels you checked.",
        f"{IDENTIFIED_BY_KEY} — what the call actually rests on. A list, because a real",
        "  call usually rests on more than one thing. One or more of:",
        *[
            f"  {kind.ljust(max(len(k) for k in IDENTIFIED_BY_OPTIONS))}  "
            f"{IDENTIFIED_BY_NOTES.get(kind, '')}".rstrip()
            for kind in IDENTIFIED_BY_OPTIONS
        ],
        "  Record it even when the answer seems obvious: this is what makes a call",
        "  reversible later. cap_colour already does that for a nephew, and nothing",
        "  did it for an adult identified by a hat, for a call made from what a",
        "  character was wearing, or for a speaker named by the previous balloon",
        "  rather than by the art. Omit only for `none`.",
        f"{TYPE_KEY} — what kind of lettering the group is. One of:",
        *[
            f"  {kind.ljust(max(len(k) for k in GROUP_TYPE_OPTIONS))}  "
            f"{GROUP_TYPE_NOTES.get(kind, '')}".rstrip()
            for kind in GROUP_TYPE_OPTIONS
        ],
        "  OMIT THIS FIELD unless the stored type is wrong. It already carries",
        "  Gemini's answer, and supplying it only to agree writes noise. Supplying",
        "  it at all is a correction: the old value is kept as `type_was`, so a",
        "  group carrying that is one the pass overruled.",
        "  Worth checking whenever the art and the label disagree about the",
        "  drawing rather than the words -- a thought balloon has a cloud edge and",
        "  a trail of separate bubbles where a speech balloon has a pointed tail,",
        "  and THAT one is a drawing test: read the tail. The sound_effect line is",
        "  not a drawing test at all, which is the trap below.",
        "  UNBOXED WORDS ARE NOT SETTLED BY THE DRAWING. Barks letters plenty of",
        "  speech bare, with no balloon and no tail, and `in a balloon` then gives",
        "  the wrong answer. Neither the box nor whether the speaker is in frame",
        "  decides it. The one question is whether a CHARACTER'S VOICE makes the",
        "  sound:",
        "    dialogue      anything a character utters, however wordless and",
        "                  however it is lettered -- a yell, a cry of pain, a",
        "                  laugh, a sigh, a growl, a squawk. OW! OUCH!, TEE HEE!,",
        "                  SIGH!, GRR!, EEK!, WAK! are all dialogue, bare lettering",
        "                  and all, and so is a shout with its speaker in frame.",
        "    sound_effect  a noise no voice makes -- an impact, a machine, a door,",
        "                  a whistle, a rope parting, an alarm clock.",
        "  Measured over the corpus 2026-08-12: of the sound_effect/dialogue moves",
        "  a pass proposed and a human then reviewed, 100 went sound_effect ->",
        "  dialogue and exactly 1 went the other way -- and that one was a whistled",
        "  tune, which is the mouth rather than the voice.",
        "  Worked example, and this file documented it backwards until 2026-08-12:",
        "  the same words, `HELP! HELP!`, are lettered bare twice on Camera Crazy",
        "  155, once with Donald in frame yelling and once arriving off-panel with",
        "  the nephews answering. Review settled BOTH as dialogue. Being in frame",
        "  does not turn a shout into a noise. An animal counts as a voice too:",
        "  `other:Smith's rooster` is among the moves review confirmed.",
        "  THIS RULE POSTDATES MOST OF THE CORPUS. As of 2026-08-12, 118 groups",
        "  still carry sound_effect with a character named as making the noise,",
        "  which is now the wrong label. Correct the ones on pages you are actually",
        "  reading and leave the rest to a deliberate audit -- sweeping them from a",
        "  pass would fill the type queue with hundreds of entries nobody asked for.",
        "  The speaker field still names who makes it either way; the type says",
        "  whether it functions as speech or as noise.",
        (
            f"{EMPHASIS_MARKUP_KEY} — the group's ai_text with emphasis marked inline"
            " as [b]WORD[/b]."
        ),
        "  EMPHASIS IS ALWAYS [b], however the lettering slants. [i] is not an",
        "  emphasis tag: it marks a DIFFERENT FACE, and is allowed only when it covers",
        "  the WHOLE group -- a caption written entirely in script. Emphasis inside",
        "  such a face is still [b]: [i]Then came the lovely [b]rain[/b] ...[/i].",
        "  A balloon lettered wholly slanted as a voice effect, with a few words in",
        "  heavier weight, takes [b] on those words and no [i] at all.",
        "  SLANTED CAPITALS ARE NOT A DIFFERENT FACE. Balloons are lettered upright,",
        "  but captions such as SOON!, LATER! and AND SO, quoted flashbacks, letters",
        "  read aloud, broadcasts and shouts are normally drawn in slanted capitals,",
        "  and take no [i]. [i] is for a DIFFERENT face: the joined script of Daisy's",
        "  Diary captions, say. Ruled 2026-09-27, and again 2026-12-31, when the last",
        "  349 groups of capitals in [i] were stored plain.",
        "  Measured 2026-09-17: whole batches had written emphasis as [i] while their",
        "  neighbours wrote [b] -- 1,692 runs across 16 volumes, rewritten that day.",
        "  An [i] that does not cover the whole group is now refused at apply time.",
        "  Copy the ai_text exactly and add only the tags; it is checked against",
        "  the stored text and the run is refused if anything else changed.",
        "  A literal [ ] or & in the lettering must be written &bl; &br; &amp;.",
        "  Omit the field when nothing on the page is emphasized.",
        f"{RESULT_TEXT_OK_KEY} — REQUIRED ON EVERY GROUP. true once you have read the",
        "  lettering in the art and it matches the stored ai_text.",
        "  There is no default: a group without this key reads as false, and a false",
        f"  one without {RESULT_CORRECTED_TEXT_KEY} is refused -- so forgetting it on a",
        "  single group aborts the run after every page has been read. Write it on",
        "  every group, including sound effects, signs and the title logo.",
        f"  It is stored as `{VISION_TEXT_OK_KEY}`, and it is a three-state field:",
        "  true is checked-and-correct, false is checked-and-wrong, and absent from",
        "  the stored group means never checked. That is why it cannot default.",
        f"{RESULT_CORRECTED_TEXT_KEY} — the reading from the art, whole group, when",
        f"  {RESULT_TEXT_OK_KEY} is false. Required in that case and pointless otherwise.",
        "  Give the entire text of the group with the fix folded in, not the changed",
        "  word alone, and keep the stored line breaks.",
        "  ONLY FOR WORD-LEVEL MISREADINGS -- a different word, a dropped word, a",
        "  repeated word one time too few. Quote style, case, dashes, apostrophes,",
        "  drop capitals and drawn devices are NOT corrections; note them instead.",
        "  Crop the balloon and upscale it before proposing one: reading lettering",
        "  off page.png has already produced a correction against text that was",
        "  right all along.",
        f"{RESULT_NOTE_KEY} — the reasoning behind the call, stored as `{VISION_NOTE_KEY}`.",
        "  What the tail did, what the cap actually printed, why a type was overruled,",
        "  and why a boy was NOT named where he might have been. This is the field a",
        "  reviewer reads when disagreeing, so write the evidence rather than the",
        "  conclusion: 'tail ends 40px above the red cap' beats 'clearly Huey'.",
        "",
        f"{RESULT_ADDED_GROUPS_KEY} — a LIST, for lettering on the page that no group covers.",
        "  The OCR never found it, so it is not searchable, has no box, and reaches",
        "  no review queue. Adding it here is the only way it becomes a group.",
        "  Omit the key when there is none; an empty list is fine but says nothing.",
        "",
        "  Do NOT use this to correct a group that exists. If the lettering is already",
        "  grouped and the words are wrong, that is `corrected_text` on that group; if",
        "  the box is wrong, leave it and say so in `note`. An addition overlapping",
        f"  an existing box by more than {overlap_pct}% is refused as a duplicate.",
        "",
        "  Each entry takes:",
        f"    {ADDED_PANEL_KEY}          the panel number the lettering is drawn in.",
        f"    {ADDED_TEXT_BOX_KEY}  [x0, y0, x1, y1] in PANEL coordinates -- the frame of",
        "                   panel-NN.png, the same one you cropped to read it. NOT",
        "                   full-page: the tool converts, so you never do that sum.",
        "                   The box must lie inside the panel or the run is refused.",
        f"    {ADDED_AI_TEXT_KEY}        the lettering, exactly as drawn.",
        f"    {TYPE_KEY}           which kind, from the list above. Usually background",
        "                   for a sign or a label, sound_effect for a noise.",
        "    speaker        as above -- almost always `none` for this kind of",
        "                   lettering, which is why it was missed in the first place.",
        f"    {added_extras}   as for a normal group.",
        "",
        "  The group is appended to the page's groups, and the page renumbered",
        "  once so ids stay in reading order. It is never marked reviewed: it reaches",
        "  the reviewer through the ordinary unreviewed queue, like anything else.",
        "",
        "Per page, in the page capture file:",
        "",
        f"  {CHARACTERS_KEY} — who is DEPICTED on the page, from the speaker list above.",
        "    Not who speaks: a character in frame and silent still belongs here.",
        f"  {SETTING_KEY} — one of: {', '.join(SETTING_OPTIONS)}",
        f'    a specific named place goes behind the prefix: "{OTHER_PREFIX}the Money Bin".',
        f"  {TIME_OF_DAY_KEY} — one of: {', '.join(TIME_OF_DAY_OPTIONS)}",
        f"  {VISIBLE_TEXT_KEY} — lettering that is NOT speech: signs, posters, newspapers,",
        "    labels, sound effects painted into the art. Transcribe exactly; omit if none.",
        "    LIST A REPEATED SIGN ONCE PER INSTANCE. Three A-1 PEA-NUTS sacks standing",
        "    in one panel are three entries, not one. The missed-text audit counts them",
        "    against the groups, so one entry for three sacks reads as fully covered --",
        "    which is how two of them reached a reviewer by hand.",
        "    AND LIST DRAWN DEVICES: a lone `!`, a `?`, a row of `$` signs round a",
        "    head. They are lettering with no letters, they are routinely ungrouped,",
        "    and the audit cannot see one you never wrote down.",
        "    EACH ENTRY IS THE LETTERING ALONE -- `ZIP!`, `$`, `3`, `♪` -- never a",
        "    description. Where it is, which panel, what it is painted on: those go in",
        "    the notes, not here. The audit matches entries against the groups' text, so",
        "    `ZIP! (vertical, beside Gyro, panel 4)` can never match the grouped ZIP and",
        "    stays a missed-text finding forever. A drawn music note is `♪`, not",
        "    `musical notes from the hi-fi`. Ruled 2026-09-27, after one lane wrote 25.",
        f"  {OBJECTS_KEY} — notable things visible on the page, at most {MAX_OBJECTS}.",
        "    Short noun phrases: 'fly swatter', 'goldfish bowl', 'sheriff's badge'.",
        "    Include a prop even when it carries no plot -- that is exactly what this",
        "    field is for, and what the sentences below will not mention. But do not",
        "    inventory the scenery: a page listing everything matches everything.",
        *(
            [
                "    The database records these notable things in THIS story --",
                "    name them this way so they stay findable:",
                *[f"      {name}" for name in things],
            ]
            if things
            else []
        ),
        f"  {BEATS_KEY} — 1 to 3 plain sentences saying what happens on the page.",
        "    Describe only what is shown. No mood, no significance, no interpretation.",
        f"  {PANELS_OF_NOTE_KEY} — [[panel_num, phrase], ...] for panels worth addressing",
        "    on their own: the splash, the gag, the reveal. Most pages need none, and",
        "    listing every panel defeats the point.",
        "    Name the SHOT as well as its contents where the framing is the point --",
        "    'establishing shot', 'close-up', 'wide', 'silhouette', 'from above',",
        "    'no characters in frame'. This is the one gap five titles of capture",
        "    found: the pages were described in detail and the framing never was, so",
        "    a query asking for an establishing shot reached nothing. Do not label",
        "    every panel; only where the framing is what makes the panel notable.",
    ]
    return "\n".join(lines) + "\n"


_NAME_WORD = re.compile(r"[a-z0-9']+")
_ARTICLES = frozenset({"a", "an", "the", "one", "some", "another"})
# Words too common to tie a label to a cast name on their own: `other:a duck` is not
# Grandma Duck, and `other:the general` is not General Snozzie.
_WEAK_NAME_WORDS = _ARTICLES | frozenset(
    {
        "big",
        "black",
        "captain",
        "de",
        "doctor",
        "dr",
        "duck",
        "general",
        "king",
        "little",
        "madame",
        "miss",
        "mister",
        "mr",
        "mrs",
        "of",
        "old",
        "prof",
        "professor",
        "queen",
        "sir",
    }
)


def _name_words(name: str) -> list[str]:
    return _NAME_WORD.findall(name.casefold())


def _member_form(name: str) -> str:
    # `the Junior Woodchucks`, `a Junior Woodchuck` and `Junior Woodchuck` are one form.
    words = [word for word in _name_words(name) if word not in _ARTICLES]
    return " ".join(words).removesuffix("s")


_TROOP_BY_MEMBER: dict[str, str] = {
    _member_form(form): troop.name for troop in TROOPS for form in (troop.name, *troop.members)
}


def troop_of_member(speaker: str) -> str | None:
    """Return the troop an ``other:`` label for an unnamed member belongs to.

    ``other:a Junior Woodchuck``, ``other:the Junior Woodchucks`` and
    ``other:a Woodchuck trooper`` are all the troop; ``other:the Junior Woodchucks
    chief`` has a rank and is nobody's unnamed member.

    Args:
        speaker: The speaker value as stored.

    Returns:
        The troop's tag name, or ``None`` when *speaker* is not such a label.

    """
    if not speaker.startswith(OTHER_PREFIX):
        return None
    return _TROOP_BY_MEMBER.get(_member_form(speaker.removeprefix(OTHER_PREFIX)))


def hidden_cast_name(speaker: str, story_characters: Iterable[str]) -> str | None:
    """Return the story-cast name an ``other:`` label is hiding, if it hides one.

    :func:`normalize_speaker` unwraps a cast name written exactly behind the prefix.
    This finds the near forms it cannot: a person's name with a title or an article
    (``other:Professor McFiendy`` for Argus McFiendy, ``other:the Black Mask Burglar``),
    and an unnamed member of a troop the story is tagged with
    (``other:a Junior Woodchuck``). A label that says anything more than the name --
    ``other:Magica's raven``, ``other:Herbert the husband`` -- is somebody else.

    Args:
        speaker: The speaker value as stored.
        story_characters: The story's extra cast names, from its database tags.

    Returns:
        The cast name to write plain, or ``None``.

    """
    if not speaker.startswith(OTHER_PREFIX):
        return None
    cast = set(story_characters)
    if (troop := troop_of_member(speaker)) in cast:
        return troop
    words = set(_name_words(speaker.removeprefix(OTHER_PREFIX)))
    troops = {troop.name for troop in TROOPS}
    for name in sorted(cast - troops):
        name_words = set(_name_words(name))
        if words <= name_words | _WEAK_NAME_WORDS and (words & name_words) - _WEAK_NAME_WORDS:
            return name
    return None


def is_valid_speaker(speaker: str, story_characters: Iterable[str] = ()) -> bool:
    """Return whether *speaker* is an allowed name for this story.

    A bare ``"other:"`` with nothing after it is not valid — it names no one.

    Args:
        speaker: The speaker value to check.
        story_characters: Extra exact-matched names for the story in hand,
            supplied from its database character tags. These cover the long
            tail — Bolivar, Magica, Argus McFiendy — which the main-cast roster
            deliberately omits, and which would otherwise drift as free text.

    Returns:
        True if the value is acceptable for the ``speaker`` field.

    """
    if speaker in ROSTER or speaker in set(story_characters):
        return True
    return speaker.startswith(OTHER_PREFIX) and bool(speaker[len(OTHER_PREFIX) :].strip())


def is_valid_setting(setting: str) -> bool:
    """Return whether *setting* is a vocabulary entry or a prefixed free-form place.

    Args:
        setting: The setting value to check.

    Returns:
        True if the value is acceptable for the ``setting`` field.

    """
    if setting in SETTINGS:
        return True
    return setting.startswith(OTHER_PREFIX) and bool(setting[len(OTHER_PREFIX) :].strip())


def invalid_identified_by(kinds: Iterable[str]) -> list[str]:
    """Return the evidence kinds that are not in the vocabulary.

    Closed with no ``other:`` escape, unlike ``speaker`` and ``setting``. The
    point of the field is to make calls comparable across a corpus -- to ask
    whether two calls in one panel rest on the same evidence, or whether the
    costume-based calls are the ones that turn out wrong -- and free text cannot
    be counted. A kind genuinely missing from the list is a reason to add one
    here, deliberately, rather than to let it arrive unannounced.

    Args:
        kinds: The ``identified_by`` values from one group.

    Returns:
        The unrecognized values, in the order given. Empty when all are valid.

    """
    return [kind for kind in kinds if kind not in IDENTIFIED_BY_SET]
