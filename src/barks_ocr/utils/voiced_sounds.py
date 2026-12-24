"""Whether a group typed ``sound_effect`` is a voice, and so ought to be ``dialogue``.

The rule is ``vision_schema``'s: a sound effect is a noise no character's voice makes, and
what a voice does make is dialogue however it is lettered. A stored type can break it in two
ways that show. The noise is in a speech balloon, which only a voice has (HMM! HMM!, Vol. 10
051), or it is lettered bare and is a cry, a laugh or an animal's call (OOPS!, Vol. 2 149).

Neither settles it. A burst or a white wall round a noise measures as a balloon does, and
SNORT is a steam engine's word too, so every hit is for a person to look at.

An instrument's notes are left alone in a balloon or out of one: they are sound effects,
ruled 2026-12-23.
"""

# cspell:words WOUCH WOOCH WHAWK YIPPE WHOO GLUB CHOO SQUEE WORF ROWF WHINNIE RAWK YAWK
# cspell:words CHEE GRROWR ARRH GLUG FWEE

import re

import cv2
import numpy as np
from barks_fantagraphics.speech_markup import strip_markup

from barks_ocr.utils.bubble_trails import PAPER_MIN, PAPER_MIN_PIXELS, PAPER_TOLERANCE, Rect, filled

NO_SPEAKER = "none"

# A letter that is drawn out is written with a `+`. All matched against whole words.
CRIES = (
    r"O+W+|O+U+C+H+|O+F+|O+OPS|OMP|W?O+W+CH|WOUCH|WOOCH|YI+PE|YIKES|YI+P",
    r"Y+E+O*W+(CH|K|P)?|Y+O+W+(CH|K|P)?|E{2,}O+W+|YE-E-OW|WHAWK|YO+W-WOW",
    r"W+A+K+|W?A{2,}H*|BAW|Y?E{2,}K+|HE+LP",
    r"HA+|HAW|HE{2,}|HEH|HO+|TEE-HEE|YI-YI|KI-YI|YIPPE+|WHOO+PE+|HOORAY|HURRAY|WHEE+",
    r"SOB|SNIFF|SNIFFLE|SIGH|GROAN|MOAN|HIC|BOO-HOO|PANT|GASP|GULP|GLUB|YUM|HMM+",
    r"(AH?|KA|WA)-?CHOO+F?|AH-FOO+F",
    r"MOO+|BA{2,}|BLEAT|QUACK|OINK|SQUEE|ARF|WOOF|WORF|ROWF|YAP|MEO+W|WHINNIE+",
    r"KAW|CAW|SQUAWK|S[CK]RAWK|YAWK|CHEE|CHEEP|COCK-?A-?DOODLE",
    r"GRO+WF|GRR+|GRROWR|ARRH|SNARL|MEE+O+E+|REE+ARR|GAZ+(AZ+)?",
)
# Words for a voice and a machine both: a voice only if the group says who makes it.
SHARED_CRIES = (r"ROAR+H?|R{3,}|R+A+R+H?|SNORT|SCREE+CH|SQUEE+CH|SNORE|GLUG",)
INSTRUMENT_NOTES = (r"(TF|TH|TW|FW|FL|T|F)*W?EE+T?LE|[TF]WEE+|[TF]?FWEE+T|TOOTLE|TARA|TA-RA",)

_WORD = re.compile(r"[A-Z]+(?:['\-][A-Z]+)*")
_CRY = re.compile("|".join(CRIES))
_SHARED_CRY = re.compile("|".join(SHARED_CRIES))
_INSTRUMENT_NOTE = re.compile("|".join(INSTRUMENT_NOTES))

BALLOON_REACH = 260  # how far round the text box the balloon's edge is looked for
CREAM_MIN = 215  # the darkest channel of the balloons' paper; a sky or a wall is darker

# Measured 2026-12-24: of 4,653 dialogue balloons, one page in twelve of all 31 volumes, 83
# percent pass, most of the rest having a gap in the outline or running into another balloon.
MIN_TEXT_COVERED = 0.7  # of the text box, by the balloon
MAX_TEXT_BOXES = 5.0  # the balloon's area, in text boxes: more is a panel's background
MAX_STRAY_INK = 0.05  # of the balloon, drawn outside the text box: more is a picture


def _words(text: str) -> list[str]:
    return _WORD.findall(strip_markup(text).replace("\u00ad", "").upper())


def is_instrument(text: str) -> bool:
    """Return whether the lettering is the notes of a flute or a horn."""
    return any(_INSTRUMENT_NOTE.fullmatch(word) for word in _words(text))


def find_cry(text: str, speaker: str) -> str | None:
    """Return the first word of a noise that a voice makes, or None.

    Args:
        text: The group's text, markup and all.
        speaker: Who the group says makes the noise, ``none`` or empty for nobody.

    Returns:
        The word, in capitals. ``ROAR`` and its like are an engine's unless somebody makes it.

    """
    has_maker = speaker not in ("", NO_SPEAKER)
    if is_instrument(text):
        return None
    for word in _words(text):
        if _CRY.fullmatch(word) or (has_maker and _SHARED_CRY.fullmatch(word)):
            return word
    return None


def is_in_balloon(page: np.ndarray, rect: Rect) -> bool:
    """Return whether lettering is in what looks like a speech balloon.

    That is a patch of plain cream paper, closed all round, not much bigger than the
    lettering and with next to nothing else drawn on it.

    Args:
        page: The page image, height by width by three channels, in any channel order.
        rect: The lettering's text box: x0, y0, x1, y1.

    Returns:
        Whether it is. The tail is not looked for.

    """
    height, width = page.shape[:2]
    x0, y0, x1, y1 = max(0, rect[0]), max(0, rect[1]), min(width, rect[2]), min(height, rect[3])
    left, top = max(0, x0 - BALLOON_REACH), max(0, y0 - BALLOON_REACH)
    crop = page[top : y1 + BALLOON_REACH, left : x1 + BALLOON_REACH]
    in_box = np.s_[y0 - top : y1 - top, x0 - left : x1 - left]
    text = crop[in_box].reshape(-1, 3)
    text = text[text.min(axis=1) > PAPER_MIN] if len(text) else text
    if len(text) < PAPER_MIN_PIXELS:
        return False
    paper = np.median(text, axis=0)
    if paper.min() < CREAM_MIN:
        return False

    is_paper = cv2.inRange(
        crop,
        np.clip(paper - PAPER_TOLERANCE + 1, 0, 255).astype(np.uint8),
        np.clip(paper + PAPER_TOLERANCE - 1, 0, 255).astype(np.uint8),
    )
    count, labels, stats, _ = cv2.connectedComponentsWithStats(is_paper, connectivity=4)
    in_text = np.bincount(labels[in_box].ravel(), minlength=count)
    in_text[0] = 0
    balloon = int(in_text.argmax())
    x, y, w, h, _area = (int(n) for n in stats[balloon])
    if x == 0 or y == 0 or x + w == crop.shape[1] or y + h == crop.shape[0]:
        return False

    solid = filled(labels == balloon)
    stray = solid & (is_paper == 0)
    stray[in_box] = False
    area = int(solid.sum())
    return bool(
        solid[in_box].mean() > MIN_TEXT_COVERED
        and area < MAX_TEXT_BOXES * (x1 - x0) * (y1 - y0)
        and stray.sum() < MAX_STRAY_INK * area
    )
