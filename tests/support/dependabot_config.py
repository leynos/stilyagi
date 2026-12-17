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

from tests.support.concordat_documents import mapping, parse_yaml, read_text, sequence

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


__all__ = [
    "DEPENDABOT_NAME",
    "ecosystem_entries",
    "multi_group_names",
    "read_update_entries",
    "update_entries",
]
