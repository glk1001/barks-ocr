"""Where a page's OCR groups have gone since the page was read.

A group's id is its place in the page, so adding, deleting or moving one gives later
groups new ids on save. Anything that still names a group by its old id, such as the rest
of the editor's queue, then names a different one.
"""

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class MovedGroup:
    """The id to use now for a group, and whether it is only standing in for it."""

    group_id: str
    is_stand_in: bool


class PageGroupIds:
    """Follows a page's groups, by the ids they have on disk, through editing and saving.

    Groups are followed as objects, not by id. An id deleted from the end of a page is
    given out again to the next group added, so an id alone does not say which is meant.
    """

    def __init__(self, groups: Mapping[str, dict]) -> None:
        """Start from the page as it is on disk.

        Args:
            groups: The page JSON's ``groups``, whose dicts are edited in place.

        """
        self._now: dict[str, dict | None] = dict(groups)
        self._deleted: set[str] = set()

    def delete(self, group: dict, stand_in: dict | None) -> None:
        """Note that *group* is being deleted.

        Args:
            group: The group.
            stand_in: The group to go to in its place, or None if there is no other.

        """
        for group_id, now in self._now.items():
            if now is group:
                self._now[group_id] = stand_in
                self._deleted.add(group_id)

    def get_moved(self, groups: Mapping[str, dict]) -> dict[str, MovedGroup]:
        """Return the current id for each id the page had on disk.

        Args:
            groups: The page JSON's ``groups`` as just saved.

        Returns:
            The groups by their old id. One with nothing to stand in for it is left out.

        """
        new_ids = {id(group): group_id for group_id, group in groups.items()}
        return {
            old_id: MovedGroup(new_ids[id(group)], old_id in self._deleted)
            for old_id, group in self._now.items()
            if group is not None and id(group) in new_ids
        }
