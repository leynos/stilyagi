"""Whether a Dependabot group admits the updates a family needs.

A group is consulted only for the update types it admits, and only for the
kinds of update it applies to. `tests/support/dependabot_groups.py` answers
which group takes a package; this answers whether that group takes the update,
which is a separate question: a family group restricted to minor and patch
leaves every major outside it, and the catch-all leaves majors outside too, so
the family splits on exactly the release that most needs to move together.

Run via `make test`.
"""

import typing as typ

from tests.support.concordat_documents import strings
from tests.support.dependabot_config import DEPENDABOT_NAME
from tests.support.errors import ReadingError

#: The update types Dependabot admits when a group omits `update-types`.
EVERY_UPDATE_TYPE: typ.Final[frozenset[str]] = frozenset({"major", "minor", "patch"})

#: The `applies-to` targets Dependabot accepts for a group.
APPLIES_TO_VALUES: typ.Final[frozenset[str]] = frozenset({
    "version-updates",
    "security-updates",
})

#: The `applies-to` target Dependabot assumes when the key is omitted.
DEFAULT_APPLIES_TO: typ.Final[str] = "version-updates"


def group_update_types(
    entry: dict[str, object], name: str, *, path: str = DEPENDABOT_NAME
) -> frozenset[str]:
    """Return the update types one group admits.

    A group with no `update-types` admits every type, which is how Dependabot
    reads an omitted key; a group that names some admits only those, so a major
    upgrade of a family member falls outside it. The distinction decides
    whether a family actually moves together.

    Parameters
    ----------
    entry:
        One `updates` entry.
    name:
        The group's name.
    path:
        The file's name, for refusals.

    Returns
    -------
    frozenset[str]
        The admitted types; every type when the group declares none.
    """
    declared = _group_field(entry, name, "update-types", path=path)
    if not declared:
        return EVERY_UPDATE_TYPE
    return frozenset(declared)


def group_applies_to(
    entry: dict[str, object], name: str, *, path: str = DEPENDABOT_NAME
) -> str:
    """Return what a group applies to, defaulting to version updates.

    Dependabot reads `applies-to` as a scalar naming `version-updates` or
    `security-updates`, and treats an omitted key as `version-updates`, so a
    group that names nothing still covers ordinary upgrades. A group
    restricted to `security-updates` would leave the family's version bumps
    ungrouped. The default uses the same spelling as an explicit value, so a
    caller compares both against one setting.

    Parameters
    ----------
    entry:
        One `updates` entry.
    name:
        The group's name.
    path:
        The file's name, for refusals.

    Returns
    -------
    str
        The declared target; `version-updates` when the group declares none.

    Raises
    ------
    ReadingError
        If `applies-to` is not a string or names a value Dependabot does not
        support.
    """
    group = _group_table(entry, name)
    if group is None:
        return DEFAULT_APPLIES_TO
    declared = group.get("applies-to")
    if declared is None:
        return DEFAULT_APPLIES_TO
    if not isinstance(declared, str):
        message = (
            f"{path}: group {name!r}.applies-to must be a string, not "
            f"{type(declared).__name__}"
        )
        raise ReadingError(message, reader="group_applies_to", path=path)
    if declared not in APPLIES_TO_VALUES:
        message = (
            f"{path}: group {name!r}.applies-to is {declared!r}; expected one "
            f"of {sorted(APPLIES_TO_VALUES)}"
        )
        raise ReadingError(message, reader="group_applies_to", path=path)
    return declared


def _group_table(entry: dict[str, object], name: str) -> dict[str, object] | None:
    """Return one named group's table, or `None` when it is absent."""
    groups = entry.get("groups")
    if not isinstance(groups, dict):
        return None
    group = groups.get(name)
    if not isinstance(group, dict):
        return None
    return typ.cast("dict[str, object]", group)


def _group_field(
    entry: dict[str, object], name: str, field: str, *, path: str
) -> tuple[str, ...]:
    """Return one list-valued field of a named group; empty when absent."""
    group = _group_table(entry, name)
    if group is None:
        return ()
    return strings(
        group.get(field),
        label=f"group {name!r}.{field}",
        reader="_group_field",
        path=path,
    )
