"""The cast the database already knows a story contains.

The speaker roster in :mod:`barks_ocr.utils.vision_schema` is the main cast and
nothing else -- Donald, the nephews, Scrooge and a handful more.  That is
deliberate, but it leaves the long tail (Bolivar, Magica, Soapy Slick, Argus
McFiendy) with nowhere to go except free text behind ``other:``, where spellings
drift and nothing downstream reconciles them.

The database has already answered this.  Its character tags say which named
supporting and one-off characters appear in which story, so the vision pass need
never identify one from scratch: it is handed a short list and asked which of
them are on the page.  That is a closed-set question rather than an open one,
and a name outside the set becomes an error signal instead of silent drift.

Note what the tags do *not* include: Donald, the nephews and Scrooge are in
nearly every story, so tagging them would be noise.  The tags are the tail, and
the roster is the head; the closed set is the union.
"""

from dataclasses import dataclass

from barks_fantagraphics.barks_tags import (
    BARKS_TAG_CATEGORIES,
    BARKS_TAGGED_TITLES,
    TagCategories,
    TagGroups,
    Tags,
    get_all_tags_in_tag_group,
)
from barks_fantagraphics.barks_titles import Titles

from barks_ocr.utils.vision_schema import DB_CHARACTER_ALIASES, ROSTER, TROOPS

# The tag groups that name people. `PIG_VILLAINS` belongs here as much as the
# other three -- Soapy Slick and Porkman de Lardo are characters, and leaving
# the group out would silently drop six named villains from every closed set.
CHARACTER_TAG_GROUPS: tuple[TagGroups, ...] = (
    TagGroups.PRIMARY_CHARACTERS,
    TagGroups.SECONDARY_CHARACTERS,
    TagGroups.ONE_OFF_CHARACTERS,
    TagGroups.PIG_VILLAINS,
)


@dataclass(frozen=True)
class ReprintedPage:
    """A scan page that prints another story's page a second time.

    Attributes:
        volume: The Fantagraphics volume holding the second printing.
        page: The scan page's name ("235").
        filed_under: The story whose page map owns that scan page.
        reprints: The story the page really is.

    """

    volume: int
    page: str
    filed_under: Titles
    reprints: Titles


# Fantagraphics prints a few pages twice, and the second printing is filed under
# whichever story's page map takes the scan in -- so its characters are judged
# against the wrong story's tags. Vol. 16 235 is the gag *Luncheon Lament* (home:
# Vol. 14 145) printed again after *The Lost Crown of Genghis Khan!*, and Grandma
# Duck, tagged on the gag, stayed behind ``other:`` there for want of a tag the
# long story has no business carrying.
#
# The reprinted story's cast is granted to the whole owning story, not to the one
# page: every consumer -- the roster a pass is handed, the editor's radios, the
# audit, the index -- asks by title. ``volume_audit.py`` checks that each entry's
# page is still filed where this says.
REPRINTED_PAGES: tuple[ReprintedPage, ...] = (
    ReprintedPage(16, "235", Titles.LOST_CROWN_OF_GENGHIS_KHAN_THE, Titles.LUNCHEON_LAMENT),
)


def _character_tags() -> set[Tags]:
    """Return every tag in the character groups.

    ``get_all_tags_in_tag_group`` rather than the raw dict: a group's entries
    may be nested groups rather than tags, and flattening that is the database's
    job, not ours.
    """
    return {tag for group in CHARACTER_TAG_GROUPS for tag in get_all_tags_in_tag_group(group)}


def _canonical(tag: Tags) -> str:
    """Return the name to use for a character tag, aliases resolved."""
    return DB_CHARACTER_ALIASES.get(tag.value, tag.value)


def all_character_tags() -> list[str]:
    """Return every character name the database tags, canonicalized.

    Returns:
        The tag names, aliases resolved, sorted and de-duplicated.

    """
    return sorted({_canonical(tag) for tag in _character_tags()})


def story_characters(title: Titles) -> list[str]:
    """Return the named characters the database tags as appearing in *title*.

    Roster names are excluded: they are always available, so repeating them
    would only pad the list the vision pass has to read. A story that owns a
    scan page reprinting another story (``REPRINTED_PAGES``) has that story's
    characters too. A troop whose members are tagged one by one is there as
    well, for a member who cannot be told from the others (``Troop.named``).

    Args:
        title: The story to look up.

    Returns:
        The extra names for this story, sorted. Empty when the story has no
        character tags, which is common and not an error.

    """
    titles = {title} | {r.reprints for r in REPRINTED_PAGES if r.filed_under == title}
    tagged = {
        _canonical(tag)
        for tag in _character_tags()
        if titles.intersection(BARKS_TAGGED_TITLES.get(tag, []))
    }
    troops = {troop.name for troop in TROOPS if tagged.intersection(troop.named)}
    return sorted((tagged | troops) - ROSTER)


def story_things(title: Titles) -> list[str]:
    """Return the notable things the database tags as appearing in *title*.

    Not a vocabulary for the ``objects`` field -- there cannot be one, since a
    fly swatter and a legless chair are not enumerable in advance. These are
    *naming anchors* for the handful of props the database considers notable
    (``313``, ``square eggs``, ``HDL driving car``), so that a recurring object
    is written the same way every time instead of arriving as "a car", "the red
    car" and "313" in three different stories.

    The category is narrow and idiosyncratic -- most of it is the chemical names
    from the Gyro stories -- so an empty result is the common case.

    Args:
        title: The story to look up.

    Returns:
        The tagged thing names for this story, sorted.

    """
    tags: set[Tags] = set()
    for entry in BARKS_TAG_CATEGORIES.get(TagCategories.THINGS, []):
        # A category holds groups, but the same nesting the character groups use
        # means an entry can already be a tag. Mirrors the database's own guard.
        if isinstance(entry, TagGroups):
            tags |= get_all_tags_in_tag_group(entry)
        else:
            tags.add(entry)
    return sorted(tag.value for tag in tags if title in BARKS_TAGGED_TITLES.get(tag, []))
