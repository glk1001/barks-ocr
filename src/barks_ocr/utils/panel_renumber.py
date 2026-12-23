"""Bring what names a page's panels by number into step with panels that were renumbered.

A page segmented again can gain a panel, or have two pieces made one, and every panel
after it takes a new number. Two things in the OCR tree name a panel by its number and
nothing else, and so go on naming the old one:

- each **group** of a page's prelim groups file, in ``panel_num``;
- each entry of a page capture's ``panels_of_note``, a ``[panel, phrase]`` pair.

The words of a vision note can name one too, and are seen to by
``barks_ocr.utils.panel_note_refs``.

This module works out the new numbers. It reads and writes no files, so it can be tested
on groups made up by hand; ``barks-ocr-panel-tags rebox`` applies it, because the panel
tags are what still hold the old boxes and so are what the old and new panels are paired
by.

Two rules, in this order:

1. A panel that is still on the page takes its number with it: what named old panel 6
   names whatever panel old panel 6 now is. A piece that was merged into a whole panel
   takes the whole panel's number. This keeps a number somebody set by hand - lettering
   that overhangs a gutter is given to its panel by a person or a vision pass, and
   nothing here second-guesses that.
2. A panel the page did not have before has no old number to follow. Lettering that lies
   wholly inside it is its own: on volume 21 page 024 an inset was read as part of the
   L-shaped panel round it until it became a panel itself, and its one balloon had to
   move to it. So is lettering that lies mostly inside it and hardly at all inside the
   panel it would otherwise follow: on volume 1 page 099 the new panel is round, and the
   corners of a balloon's box stick out of a circle that holds the balloon. Nothing else
   moves to a new panel; lettering that lies partly in one and partly in its own stays
   with its own, as somebody gave it to that one.

A capture's notes cannot follow rule 2, as a note has no place on the page: the note
about that inset said panel 5 and had to say 6, and only its words showed it. Such notes
are not changed. They are listed for a person to read.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from barks_fantagraphics.speech_groupers import move_group_to_panel
from comic_utils.panel_segmentation import (
    PanelMatch,
    RawOutline,
    RawPanel,
    get_enclosing_panel,
    get_rect_area_in_outline,
)

NO_PANEL = -1
# Lettering goes to a new panel that holds more of it than the first of these, if its own
# panel holds less of it than the second: a corner of a box that grazes the panel next to
# it is not in that panel.
MIN_SHARE_IN_NEW_PANEL = 0.5
MAX_SHARE_LEFT_IN_OWN_PANEL = 0.05
PANELS_OF_NOTE_KEY = "panels_of_note"
_NOTE_LENGTH = 2  # [panel, phrase]
# How much of a new panel must lie in an old panel's box for the old panel's notes to be
# worth a second reading.
MIN_PART_OF_OLD_PANEL = 0.5


@dataclass(frozen=True, slots=True)
class PanelNumbers:
    """How a page's panel numbers changed.

    Attributes:
        new_for_old: The number each old panel has now. A panel that is gone is not in it.
        gained: The numbers of the panels the page did not have before.
        gone: The old numbers of the panels that are gone.

    """

    new_for_old: dict[int, int]
    gained: tuple[int, ...]
    gone: tuple[int, ...] = ()

    @property
    def is_unchanged(self) -> bool:
        """Return whether every panel kept its number and none was gained or is gone."""
        return not (self.gained or self.gone) and all(
            old == new for old, new in self.new_for_old.items()
        )


@dataclass(slots=True)
class Renumbering:
    """What renumbering did to one file's worth of panel numbers.

    Attributes:
        changes: One line per number that changed, for a person to check.
        to_review: One line per number that could not be settled and was left as it was.

    """

    changes: list[str] = field(default_factory=list)
    to_review: list[str] = field(default_factory=list)


def get_panel_numbers(match: PanelMatch, merged_into: dict[int, int]) -> PanelNumbers:
    """Return each old panel's new number, from how the old and new panels paired off.

    Args:
        match: How the panels paired off, from ``match_panels``.
        merged_into: The new panel each merged piece went into, by position, from
            ``find_absorbing_panels``.

    Returns:
        The numbers, counted from 1 as panels are.

    """
    new_for_old = {
        old_at + 1: new_at + 1
        for new_at, old_at in enumerate(match.old_for_new)
        if old_at is not None
    }
    new_for_old |= {old_at + 1: new_at + 1 for old_at, new_at in merged_into.items()}
    gained = tuple(new_at + 1 for new_at, old_at in enumerate(match.old_for_new) if old_at is None)
    gone = tuple(old_at + 1 for old_at in match.unmatched_old if old_at not in merged_into)
    return PanelNumbers(dict(sorted(new_for_old.items())), gained, gone)


def _upright(text_box: Sequence[Sequence[float]]) -> tuple[float, float, float, float] | None:
    """Return the upright rectangle round a group's text box, or None if it has none."""
    try:
        xs = [float(point[0]) for point in text_box]
        ys = [float(point[1]) for point in text_box]
    except (TypeError, ValueError, IndexError):
        return None
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def _share_inside(
    rect: tuple[float, float, float, float], panel: RawPanel, outline: RawOutline | None
) -> float:
    """Return how much of a rectangle lies inside a panel, by the panel's real shape."""
    x0, y0, x1, y1 = rect
    area = (x1 - x0) * (y1 - y0)
    if area <= 0:
        return 0.0
    if outline is not None:
        return get_rect_area_in_outline(rect, outline) / area
    x, y, width, height = panel
    shared_width = max(0.0, min(x1, x + width) - max(x0, x))
    shared_height = max(0.0, min(y1, y + height) - max(y0, y))
    return shared_width * shared_height / area


def _gained_panel_holding(
    group: dict[str, Any],
    own: int,
    numbers: PanelNumbers,
    panels: Sequence[RawPanel],
    outlines: Sequence[RawOutline | None],
) -> tuple[int, str] | None:
    """Return the new panel a group's lettering belongs to, and why, if there is one.

    Args:
        group: The group.
        own: The number its own panel has now.
        numbers: How the page's panel numbers changed.
        panels: The page's boxes as they are now.
        outlines: Each of those panels' outline, or None.

    Returns:
        The new panel's number and the reason to give, or None for lettering that stays
        with its own panel.

    """
    rect = _upright(group.get("text_box") or ())
    if rect is None:
        return None
    for number in numbers.gained:
        if get_enclosing_panel([panels[number - 1]], [outlines[number - 1]], rect) == 0:
            return number, "a new panel its lettering lies inside"

    if not 1 <= own <= len(panels):
        return None
    if _share_inside(rect, panels[own - 1], outlines[own - 1]) > MAX_SHARE_LEFT_IN_OWN_PANEL:
        return None
    for number in numbers.gained:
        share = _share_inside(rect, panels[number - 1], outlines[number - 1])
        if share > MIN_SHARE_IN_NEW_PANEL:
            return number, (
                f"a new panel that holds most of its lettering, which panel {own} does not"
            )
    return None


def renumber_groups(
    groups: dict[str, dict[str, Any]],
    numbers: PanelNumbers,
    panels: Sequence[RawPanel],
    outlines: Sequence[RawOutline | None],
) -> Renumbering:
    """Give each of a page's groups the number its panel has now.

    Only ``panel_num`` is changed, but that a group which goes to a gained panel loses any
    place it was given by hand in the old one's reading order. The groups keep their ids
    and their order; putting them back in reading order is for whoever saves them.

    Args:
        groups: The page's groups by id, changed in place.
        numbers: How the page's panel numbers changed.
        panels: The page's boxes as they are now, each ``[x, y, w, h]``.
        outlines: Each of those panels' outline, or None for a panel that is its box.

    Returns:
        What changed, and the groups whose panel is gone, which are left as they were.

    """
    result = Renumbering()
    for group_id, group in groups.items():
        old = int(group.get("panel_num", NO_PANEL))
        if old == NO_PANEL:
            continue

        text = " ".join(str(group.get("ai_text", "")).split())[:30]
        if old not in numbers.new_for_old:
            result.to_review.append(
                f"group {group_id} ({text!r}) is in panel {old}, which is gone: left as it was"
            )
            continue

        new = numbers.new_for_old[old]
        gained = _gained_panel_holding(group, new, numbers, panels, outlines)
        why = ""
        if gained is not None:
            new, why = gained[0], f", {gained[1]}"
        if new != old:
            if gained is None:
                group["panel_num"] = new
            else:
                move_group_to_panel(group, new)
            result.changes.append(f"group {group_id} ({text!r}): panel {old} -> {new}{why}")

    return result


def renumber_capture(
    capture: dict[str, Any],
    numbers: PanelNumbers,
    old_panels: Sequence[RawPanel],
    panels: Sequence[RawPanel],
) -> Renumbering:
    """Give each of a page capture's notes the number its panel has now.

    Args:
        capture: The page's capture record, changed in place.
        numbers: How the page's panel numbers changed.
        old_panels: The page's boxes as they were, each ``[x, y, w, h]``.
        panels: The page's boxes as they are now.

    Returns:
        What changed, and what a person has to read: a note on a panel that is gone, and
        a note on a panel that a new panel was cut out of, which may be about the new one.

    """
    result = Renumbering()
    notes = capture.get(PANELS_OF_NOTE_KEY)
    if not isinstance(notes, list):
        return result

    for note in notes:
        if not (isinstance(note, list) and len(note) == _NOTE_LENGTH):
            continue
        old, phrase = note
        if not isinstance(old, int):
            continue
        if old not in numbers.new_for_old:
            result.to_review.append(f"note on panel {old}, which is gone: {phrase!r}")
            continue

        new = numbers.new_for_old[old]
        if new != old:
            note[0] = new
            result.changes.append(f"note {phrase!r}: panel {old} -> {new}")
        result.to_review += [
            f"note on panel {new} may be about new panel {gained}, which was part of it: {phrase!r}"
            for gained in numbers.gained
            if was_part_of(panels[gained - 1], old_panels[old - 1])
        ]

    return result


def was_part_of(gained: RawPanel, old: RawPanel) -> bool:
    """Return whether most of a new panel lies inside an old panel's box.

    Most, and not any: the boxes of panels side by side can share a few pixels.
    """
    gx, gy, gw, gh = gained
    ox, oy, ow, oh = old
    width = min(gx + gw, ox + ow) - max(gx, ox)
    height = min(gy + gh, oy + oh) - max(gy, oy)
    return max(0, width) * max(0, height) > MIN_PART_OF_OLD_PANEL * gw * gh
