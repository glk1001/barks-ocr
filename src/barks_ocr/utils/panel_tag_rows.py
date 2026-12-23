"""Move a page's panel-tag rows onto the boxes its segments have now.

A row is one panel's entry in a page's tags file::

    {"index": 3, "box": [x, y, w, h], "tags": {"silhouette": {...}, "things": {...}}}

It keeps the box its panel had when it was tagged, and a page stops loading when its
boxes no longer match its segments. This module works out where each row belongs after
the page was segmented again. It reads and writes no files, so it can be tested on rows
made up by hand; ``barks-ocr-panel-tags rebox`` is what applies it to the tags repo.

Three things can have happened to a row's panel:

- It is still there, perhaps with a slightly different box or a new number. The row
  moves with it, untouched but for ``index`` and ``box``.
- It was a piece of a panel that is now whole. The segmenter split a panel in two and a bounds
  override has since put it right. The row is merged into the whole panel's row: its
  labels carry over, a ``yes`` before anything else, since a thing found in part of a
  panel is in the panel. The merged panel's scores are cleared, because they were
  measured on a piece, and the next ``score`` and ``jev`` runs measure the whole.
- It is gone, and no new panel holds it. The page is not moved at all: a row is a
  person's work and is not dropped on a guess. The exception is a row somebody named to
  be dropped, for what was never a panel of the story: a drawing Fantagraphics put in the
  empty space below a short gag.
"""

import copy
from collections.abc import Collection
from typing import Any

from comic_utils.panel_segmentation import PanelMatch, find_absorbing_panels, match_panels

SILHOUETTE = "silhouette"
THINGS = "things"

_SILHOUETTE_JEV_KEYS = ("jev_score", "jev_parts", "jev_model", "jev_question")


def row_labels(row: dict[str, Any]) -> list[str]:
    """Return what somebody has decided about a panel: the part of a row not to lose.

    Scores can be measured again. A label is a person's answer.
    """
    tags = row.get("tags", {})
    labels = [f"{name}={tag['label']}" for name, tag in tags.items() if tag.get("label")]
    labels += [
        f"{thing}={label}" for thing, label in tags.get(THINGS, {}).get("labels", {}).items()
    ]
    return labels


def clear_scores(tags: dict[str, Any]) -> None:
    """Forget what was measured on a panel, keeping what somebody decided about it.

    For a panel whose crop is no longer what its scores were measured on. Each tag is
    left as its own command leaves a panel it has not measured yet, so the next
    ``score`` and ``jev`` runs measure this one and pay only for it.

    Args:
        tags: A row's tags, changed in place.

    """
    silhouette = tags.get(SILHOUETTE)
    if silhouette is not None:
        silhouette["pixel_score"] = None
        for key in _SILHOUETTE_JEV_KEYS:
            if key in silhouette:
                silhouette[key] = None

    things = tags.get(THINGS)
    if things is not None:
        things["jev_model"] = None
        for key in ("jev", "question", "box"):
            if key in things:
                things[key] = {}


def carry_labels(tags: dict[str, Any], piece_tags: dict[str, Any]) -> None:
    """Give a panel the labels of a piece that was merged into it.

    A ``yes`` on the piece always carries: what is in part of a panel is in the panel.
    Any other answer carries only where the panel has none of its own, as it says what
    somebody saw in the piece and nothing about the rest.

    Args:
        tags: The whole panel's tags, changed in place.
        piece_tags: The tags of the piece. They are not changed.

    """
    piece = piece_tags.get(SILHOUETTE, {})
    if piece.get("label"):
        silhouette = tags.setdefault(
            SILHOUETTE, {"label": None, "source": None, "pixel_score": None, "note": ""}
        )
        if not silhouette.get("label") or piece["label"] == "yes":
            silhouette["label"] = piece["label"]
            silhouette["source"] = piece.get("source")

    piece_labels = piece_tags.get(THINGS, {}).get("labels", {})
    if piece_labels:
        labels = tags.setdefault(THINGS, {"jev_model": None}).setdefault("labels", {})
        for thing, label in piece_labels.items():
            if thing not in labels or label == "yes":
                labels[thing] = label


def rows_on_new_boxes(
    rows: list[dict[str, Any]], boxes: list[list[int]], drop: Collection[int] = ()
) -> tuple[list[dict[str, Any]] | None, PanelMatch, dict[int, int]]:
    """Move a page's tag rows onto the boxes its segments have now.

    Args:
        rows: The page's rows, each on the box its panel had. They are not changed.
        boxes: The page's boxes as its segments file has them now.
        drop: The numbers, by the rows' order, of panels that may go. A row named here is
            left out if its panel is none of the new ones, and is not merged into another
            (see `find_drop_problems` for what may be named).

    Returns:
        Three things. The rows in the new order, each with its panel's new box and
        number, a panel the page did not have before given an empty row, and a row that
        was a piece of a panel merged into that panel's row - or None if some old row's
        panel is neither one of the new panels nor a piece of one. How the panels paired
        off. And the new panel each merged piece went into, both by position.

    """
    old_boxes = [row["box"] for row in rows]
    match = match_panels(old_boxes, boxes)
    merged_into = {
        old_at: new_at
        for old_at, new_at in find_absorbing_panels(old_boxes, boxes, match).items()
        if old_at + 1 not in drop
    }
    if {old_at for old_at in match.unmatched_old if old_at + 1 not in drop} - set(merged_into):
        return None, match, merged_into

    new_rows: list[dict[str, Any]] = [
        {"index": index, "box": box, "tags": {}}
        if old_at is None
        else {**copy.deepcopy(rows[old_at]), "index": index, "box": box}
        for index, (old_at, box) in enumerate(zip(match.old_for_new, boxes, strict=True), start=1)
    ]
    for old_at, new_at in sorted(merged_into.items()):
        carry_labels(new_rows[new_at]["tags"], rows[old_at]["tags"])
    for new_at in set(merged_into.values()):
        clear_scores(new_rows[new_at]["tags"])

    return new_rows, match, merged_into


def find_drop_problems(
    rows: list[dict[str, Any]], boxes: list[list[int]], drop: Collection[int]
) -> list[str]:
    """Return why panels named to be dropped may not be, one line each.

    A panel is dropped only when it is no longer on the page and nobody has said anything
    about it. A wrong number is far more likely than a filler drawing somebody labelled.

    Args:
        rows: The page's rows, each on the box its panel had.
        boxes: The page's boxes as its segments file has them now.
        drop: The numbers of the panels to drop, by the rows' order.

    Returns:
        The reasons; empty if every one of them may be dropped.

    """
    match = match_panels([row["box"] for row in rows], boxes)
    gone = {old_at + 1 for old_at in match.unmatched_old}
    problems = []
    for number in sorted(drop):
        if not 1 <= number <= len(rows):
            problems.append(f"panel {number} is not one of the {len(rows)} tagged")
        elif number not in gone:
            problems.append(f"panel {number} is still on the page")
        elif labels := row_labels(rows[number - 1]):
            problems.append(f"panel {number} has labels: {', '.join(labels)}")
    return problems


def describe_match(
    rows: list[dict[str, Any]],
    match: PanelMatch,
    merged_into: dict[int, int] | None = None,
    drop: Collection[int] = (),
) -> str:
    """Return how a page's panels were renumbered, old>new, for a person to check.

    Args:
        rows: The page's rows as they were.
        match: How the panels paired off.
        merged_into: The new panel each merged piece went into, by position.
        drop: The numbers of the panels that were named to be dropped.

    Returns:
        One move per panel, such as ``1>1 new>2 2>3 4>part of 3 (labels: vase=yes)``.
        An old panel that is nowhere on the page now moves to ``nothing``, or is
        ``dropped`` if it was named to be.

    """
    merged_into = merged_into or {}
    moves = [
        f"new>{new}" if old_at is None else f"{rows[old_at]['index']}>{new}"
        for new, old_at in enumerate(match.old_for_new, start=1)
    ]
    leftover = [
        f"{rows[old_at]['index']}>"
        + (
            f"part of {merged_into[old_at] + 1}"
            if old_at in merged_into
            else "dropped"
            if old_at + 1 in drop
            else "nothing"
        )
        + (f" (labels: {', '.join(labels)})" if (labels := row_labels(rows[old_at])) else "")
        for old_at in match.unmatched_old
    ]
    return " ".join(moves + leftover)


def describe_out_of_step(rows: list[dict[str, Any]], boxes: list[list[int]]) -> str | None:
    """Return what is wrong between a page's tag rows and its panels, or None if nothing is.

    Args:
        rows: The page's rows, each on the box its panel had.
        boxes: The page's boxes as its segments file has them now.

    Returns:
        One line for a person to read, or None for a page in step: every row on its
        panel's box, and numbered by its place. The number is looked at as well because
        one changed by hand leaves the boxes matching.

    """
    if [row["box"] for row in rows] == boxes:
        indexes = [row["index"] for row in rows]
        if indexes == list(range(1, len(rows) + 1)):
            return None
        return f"the boxes match but the rows are numbered {indexes}"

    new_rows, match, merged_into = rows_on_new_boxes(rows, boxes)
    if new_rows is not None and match.is_unchanged and not merged_into:
        return "the panels' boxes moved"
    counts = f"{len(rows)} tagged, {len(boxes)} on the page"
    return f"{counts}: {describe_match(rows, match, merged_into)}"


def describe_unlabelled_outlines(label: str | None, outlines: list[Any]) -> str | None:
    """Return what is wrong with a page that has panel outlines but no ``yes`` for them.

    A panel is given an outline only when its shape is not its box, so such a page has
    irregular panels whatever its pixel measure said. A gentle slant scores nothing on
    that measure, and the page then never reaches the review that labels it.

    Args:
        label: The page's irregular-panels label: ``yes``, ``no`` or None.
        outlines: Each panel's outline, None for a panel that is its box.

    Returns:
        One line for a person to read, or None if the page has no outlines or says yes.

    """
    if label == "yes" or all(outline is None for outline in outlines):
        return None
    return f"the page has panel outlines but its irregular-panels label is {label or 'unset'}"
