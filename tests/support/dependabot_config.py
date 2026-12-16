"""Reading the Dependabot configuration the family contracts judge.

The estate's `dependency-family-contracts` rule decides whether a dependency
family is protected by asking which group takes each member first, whether a
multi-ecosystem group holds an independently versioned tuple together, and
whether the plain entry ignores what the group entry already handles. Those
answers come from `.github/dependabot.yml`, where document order carries
meaning: Dependabot assigns a dependency to the first group that matches it, and
an entry that joins a group runs only that group.

The readings here are pure over supplied text, so a contract can drive them over
a constructed configuration rather than only over the repository's own. A file
that does not parse, or an entry of the wrong shape, is refused with the file
named, because an empty entry list satisfies every rule built on top of it.

Run via `make test`.
"""

import re
import typing as typ

from tests.support.concordat_documents import (
    mapping,
    parse_yaml,
    read_text,
    sequence,
    strings,
)
from tests.support.errors import ReadingError

if typ.TYPE_CHECKING:
    import collections.abc as cabc
    from pathlib import Path

#: The Dependabot configuration, whose group order carries meaning.
DEPENDABOT_NAME: typ.Final[str] = ".github/dependabot.yml"

#: How Dependabot's one pattern wildcard translates to a regular expression.
#: GitHub's options reference says of `patterns` and `exclude-patterns`: "Both
#: options support using `*` as a wild card". Only `*` is a wildcard; every
#: other character is literal, so `?`, `+`, and `.` in a pattern are the
#: characters themselves. A reading that promoted `?` to a wildcard would
#: credit a member to a group Dependabot would not match it with.
_WILDCARD: typ.Final[str] = "*"


def glob_match(pattern: str, name: str) -> bool:
    """Return whether a Dependabot wildcard pattern selects *name*.

    Both operands are compared case-insensitively: a registry name is
    canonically lowercase, and a configuration that spells it otherwise should
    still match rather than silently drop the member from its group.

    Parameters
    ----------
    pattern:
        One entry of a group's `patterns` list.
    name:
        The published package name to test.

    Returns
    -------
    bool
        Whether the whole name matches the whole pattern.
    """
    expression = "".join(
        ".*" if character == _WILDCARD else re.escape(character)
        for character in pattern.casefold()
    )
    return re.fullmatch(expression, name.casefold()) is not None


def update_entries(
    text: str, *, path: str = DEPENDABOT_NAME
) -> list[dict[str, object]]:
    """Return every `updates` entry of a Dependabot configuration.

    Parameters
    ----------
    text:
        The configuration file's text.
    path:
        The file's name, for refusals.

    Returns
    -------
    list[dict[str, object]]
        One mapping per `updates` entry, in document order.
    """
    reader = "update_entries"
    document = parse_yaml(text, reader=reader, path=path)
    root = mapping(document, label="the document", reader=reader, path=path)
    entries = sequence(root.get("updates"), label="updates", reader=reader, path=path)
    return [
        mapping(entry, label=f"updates[{index}]", reader=reader, path=path)
        for index, entry in enumerate(entries)
    ]


def read_update_entries(path: Path) -> list[dict[str, object]]:
    """Return every `updates` entry of the Dependabot configuration at *path*.

    Parameters
    ----------
    path:
        The configuration file to read.

    Returns
    -------
    list[dict[str, object]]
        One mapping per `updates` entry, in document order.
    """
    return update_entries(
        read_text(path, reader="read_update_entries"),
        path=str(path),
    )


def multi_group_names(text: str, *, path: str = DEPENDABOT_NAME) -> frozenset[str]:
    """Return the multi-ecosystem groups the configuration defines.

    Dependabot takes a member into a group only when the file defines the group
    under `multi-ecosystem-groups`; an entry naming an undefined group is left
    outside it. The group carries the schedule and pull-request limit, while
    each entry carries the `patterns` that select its members, so the set of
    defined names is what the entries are held against.

    Parameters
    ----------
    text:
        The configuration file's text.
    path:
        The file's name, for refusals.

    Returns
    -------
    frozenset[str]
        The defined group names; empty when the file defines none.
    """
    reader = "multi_group_names"
    document = parse_yaml(text, reader=reader, path=path)
    root = mapping(document, label="the document", reader=reader, path=path)
    defined = root.get("multi-ecosystem-groups")
    if defined is None:
        return frozenset()
    return frozenset(
        mapping(defined, label="multi-ecosystem-groups", reader=reader, path=path)
    )


def ecosystem_entries(
    entries: cabc.Sequence[dict[str, object]], ecosystem: str
) -> list[dict[str, object]]:
    """Return the entries for one package ecosystem, in document order.

    Parameters
    ----------
    entries:
        Every `updates` entry, as `update_entries` returns them.
    ecosystem:
        The `package-ecosystem` to select.

    Returns
    -------
    list[dict[str, object]]
        The matching entries, in their original order.
    """
    return [entry for entry in entries if entry.get("package-ecosystem") == ecosystem]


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


def _ignored_name(rule: object, *, reader: str, path: str) -> str:
    """Return the `dependency-name` one `ignore` rule names."""
    table = mapping(rule, label="an ignore rule", reader=reader, path=path)
    name = table.get("dependency-name")
    if not isinstance(name, str):
        message = f"{path}: an ignore rule needs a string dependency-name"
        raise ReadingError(message, reader=reader, path=path)
    return name


__all__ = [
    "DEPENDABOT_NAME",
    "ecosystem_entries",
    "entry_patterns",
    "entry_takes_member",
    "glob_match",
    "group_names",
    "group_patterns",
    "ignored_names",
    "joined_multi_group",
    "multi_group_names",
    "read_update_entries",
    "update_entries",
]
