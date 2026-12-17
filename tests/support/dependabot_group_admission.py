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

#: The update types Dependabot admits when a group omits `update-types`.
EVERY_UPDATE_TYPE: typ.Final[frozenset[str]] = frozenset({"major", "minor", "patch"})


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
) -> frozenset[str]:
    """Return what a group applies to, defaulting to version updates.

    Dependabot treats an omitted `applies-to` as `version`, so a group that
    names nothing still covers ordinary upgrades. A group restricted to
    `security-updates` would leave the family's version bumps ungrouped.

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
        The declared targets; `version` when the group declares none.
    """
    declared = _group_field(entry, name, "applies-to", path=path)
    return frozenset(declared) if declared else frozenset({"version"})


def _group_field(
    entry: dict[str, object], name: str, field: str, *, path: str
) -> tuple[str, ...]:
    """Return one list-valued field of a named group; empty when absent."""
    groups = entry.get("groups")
    if not isinstance(groups, dict):
        return ()
    group = groups.get(name)
    if not isinstance(group, dict):
        return ()
    return strings(
        group.get(field),
        label=f"group {name!r}.{field}",
        reader="_group_field",
        path=path,
    )
