"""Reading one Dependabot entry's groups, patterns, and ignores.

`tests/support/dependabot_config.py` parses the file into `updates` entries.
This module answers the questions the family contracts ask of one entry: which
patterns select a member, which group in document order takes it first, what
that group excludes, and what the entry ignores. Those readings live apart
because they depend on document order within an entry, where the file-level
readings do not.

Run via `make test`.
"""

import typing as typ

from tests.support.concordat_documents import mapping, sequence, strings
from tests.support.dependabot_config import DEPENDABOT_NAME, glob_match
from tests.support.errors import ReadingError

if typ.TYPE_CHECKING:
    import collections.abc as cabc

#: The update types Dependabot admits when a group omits `update-types`.
_EVERY_UPDATE_TYPE: typ.Final[frozenset[str]] = frozenset({"major", "minor", "patch"})


def joined_multi_group(entry: dict[str, object]) -> str | None:
    """Return the multi-ecosystem group an `updates` entry joins.

    Parameters
    ----------
    entry:
        One `updates` entry.

    Returns
    -------
    str | None
        The group's name, or `None` when the entry joins none.
    """
    joined = entry.get("multi-ecosystem-group")
    return joined if isinstance(joined, str) else None


def entry_patterns(
    entry: dict[str, object], *, path: str = DEPENDABOT_NAME
) -> tuple[str, ...]:
    """Return one `updates` entry's own `patterns`.

    An entry that joins a multi-ecosystem group declares its `patterns` at the
    entry rather than inside a `groups` block, which is what makes the group
    take exactly those packages.

    Parameters
    ----------
    entry:
        One `updates` entry.
    path:
        The file's name, for refusals.

    Returns
    -------
    tuple[str, ...]
        The entry's patterns; empty when it declares none.
    """
    return strings(
        entry.get("patterns"), label="patterns", reader="entry_patterns", path=path
    )


def entry_takes_member(
    entry: dict[str, object], member: str, *, path: str = DEPENDABOT_NAME
) -> bool:
    """Return whether one entry's patterns select *member*.

    The patterns are Dependabot globs, not literals, so membership has to be
    decided by `glob_match`: a group entry written `pyo3*` takes `pyo3` and a
    plain `in` test would miss it, while one written `*` takes everything.

    Parameters
    ----------
    entry:
        One `updates` entry.
    member:
        The published package name to test.
    path:
        The file's name, for refusals.

    Returns
    -------
    bool
        Whether any pattern in the entry selects the member.
    """
    return any(
        glob_match(pattern, member) for pattern in entry_patterns(entry, path=path)
    )


def group_names(
    entry: dict[str, object], *, path: str = DEPENDABOT_NAME
) -> tuple[str, ...]:
    """Return one entry's group names, in document order.

    Dependabot consults an entry's groups in document order and assigns a
    dependency to the first that matches, so a group's position relative to the
    catch-all is part of the configuration's meaning.

    Parameters
    ----------
    entry:
        One `updates` entry.
    path:
        The file's name, for refusals.

    Returns
    -------
    tuple[str, ...]
        The group names; empty when the entry declares none.
    """
    declared = entry.get("groups")
    if declared is None:
        return ()
    groups = mapping(declared, label="groups", reader="group_names", path=path)
    return tuple(groups)


def group_patterns(
    entry: dict[str, object], name: str, *, path: str = DEPENDABOT_NAME
) -> tuple[str, ...]:
    """Return the `patterns` of one group an entry declares.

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
    tuple[str, ...]
        The group's patterns; empty when it declares none.

    Raises
    ------
    ReadingError
        If the entry declares no groups, names no such group, or the group's
        `patterns` is not a list of strings.
    """
    declared = entry.get("groups")
    if declared is None:
        message = f"{path}: the entry declares no groups, so it has no group {name!r}"
        raise ReadingError(message, reader="group_patterns", path=path)
    groups = mapping(declared, label="groups", reader="group_patterns", path=path)
    if name not in groups:
        message = f"{path}: the entry declares no group {name!r}"
        raise ReadingError(message, reader="group_patterns", path=path)
    group = mapping(
        groups[name], label=f"group {name!r}", reader="group_patterns", path=path
    )
    return strings(
        group.get("patterns"),
        label=f"group {name!r}.patterns",
        reader="group_patterns",
        path=path,
    )


def group_exclude_patterns(
    entry: dict[str, object], name: str, *, path: str = DEPENDABOT_NAME
) -> tuple[str, ...]:
    """Return the `exclude-patterns` of one group an entry declares.

    Dependabot excludes a dependency from a group when it matches both the
    group's `patterns` and its `exclude-patterns`, so a group that lists a
    member in both takes neither.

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
    tuple[str, ...]
        The group's exclude-patterns; empty when it declares none.
    """
    declared = entry.get("groups")
    if declared is None:
        return ()
    groups = mapping(
        declared, label="groups", reader="group_exclude_patterns", path=path
    )
    group = groups.get(name)
    if not isinstance(group, dict):
        return ()
    return strings(
        typ.cast("dict[str, object]", group).get("exclude-patterns"),
        label=f"group {name!r}.exclude-patterns",
        reader="group_exclude_patterns",
        path=path,
    )


def ignored_names(
    entry: dict[str, object], *, path: str = DEPENDABOT_NAME
) -> frozenset[str]:
    """Return the dependency names one `updates` entry ignores.

    An `ignore` rule names the published package rather than an alias, so the
    reading keeps the `dependency-name` value as written. An entry that ignores
    nothing, or declares no `ignore` list, yields the empty set.

    Parameters
    ----------
    entry:
        One `updates` entry.
    path:
        The file's name, for refusals.

    Returns
    -------
    frozenset[str]
        The ignored package names.
    """
    declared = entry.get("ignore")
    if declared is None:
        return frozenset()
    rules = sequence(declared, label="ignore", reader="ignored_names", path=path)
    return frozenset(
        _ignored_name(rule, reader="ignored_names", path=path) for rule in rules
    )


def ignores_member(
    entry: dict[str, object], member: str, *, path: str = DEPENDABOT_NAME
) -> bool:
    """Return whether an entry's `ignore` rules drop *member*.

    Dependabot's `dependency-name` accepts the same `*` wildcard the group
    patterns do, so a literal comparison would miss a rule written `pyo3*` and
    credit an entry that never updates the member. The reading is shared with
    the group patterns so both treat a name the same way.

    Parameters
    ----------
    entry:
        One `updates` entry.
    member:
        The published package name to test.
    path:
        The file's name, for refusals.

    Returns
    -------
    bool
        Whether any `ignore` rule matches the member.
    """
    return any(glob_match(rule, member) for rule in ignored_names(entry, path=path))


def _ignored_name(rule: object, *, reader: str, path: str) -> str:
    """Return the `dependency-name` one `ignore` rule names."""
    table = mapping(rule, label="an ignore rule", reader=reader, path=path)
    name = table.get("dependency-name")
    if not isinstance(name, str):
        message = f"{path}: an ignore rule needs a string dependency-name"
        raise ReadingError(message, reader=reader, path=path)
    return name


def grouped_member_entries(
    entries: cabc.Sequence[dict[str, object]],
    member: str,
    *,
    path: str = DEPENDABOT_NAME,
) -> list[dict[str, object]]:
    """Return the entries that take *member* into a multi-ecosystem group.

    Dependabot applies `ignore` before grouping, so an entry that both selects
    the member and ignores it drops the update: the group never runs over it.
    Such an entry protected nothing, and counting it would call a family
    protected on a configuration that never updates it.

    Parameters
    ----------
    entries:
        Every `updates` entry, in document order.
    member:
        The published package name to select.
    path:
        The file's name, for refusals.

    Returns
    -------
    list[dict[str, object]]
        The entries that group the member without ignoring it.
    """
    return [
        entry
        for entry in entries
        if joined_multi_group(entry) is not None
        and entry_takes_member(entry, member, path=path)
        and not ignores_member(entry, member, path=path)
    ]


def first_matching_group(entry: dict[str, object], member: str) -> str | None:
    """Return the first group whose patterns take *member*, in document order.

    Dependabot assigns a dependency to the first group that matches it, so this
    is the group that actually handles the dependency. A group's
    `exclude-patterns` are applied before it is credited: a member excluded from
    a group whose patterns select it is handed to the next group rather than
    reported as handled by one that will not run over it.

    Parameters
    ----------
    entry:
        One `updates` entry.
    member:
        The published package name to place.

    Returns
    -------
    str | None
        The first group's name, or `None` when no group takes the member.
    """
    for name in group_names(entry):
        patterns = group_patterns(entry, name)
        if not any(glob_match(pattern, member) for pattern in patterns):
            continue
        excluded = group_exclude_patterns(entry, name)
        if any(glob_match(pattern, member) for pattern in excluded):
            continue
        return name
    return None


__all__ = [
    "entry_patterns",
    "entry_takes_member",
    "first_matching_group",
    "glob_match",
    "group_exclude_patterns",
    "group_names",
    "group_patterns",
    "grouped_member_entries",
    "ignored_names",
    "ignores_member",
    "joined_multi_group",
]
