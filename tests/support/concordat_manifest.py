"""Reading the Concordat declaration and the workspace it governs.

`.concordat` names the Rust surfaces the estate's rules may govern, and the
`dependency-family-contracts` rule needs that declaration before it can read a
nested manifest rather than report DF-006 indeterminate. The root `Cargo.toml`
names the workspace's members, which Cargo resolves from `members` less
`exclude` and which that rule therefore already reads. Both readings are here
because they answer one question together: is every manifest the build produces
one the audit has been told about?

The declaration reading is pure over supplied text, and
`read_declared_surfaces` takes the path to read rather than finding one, so a
contract can point it at a fixture tree. A document that cannot be read, does
not parse, or parses to a shape the schema refuses is reported with its name.
That matters more here than usual: an empty surface list satisfies every rule
built on top of it, so a broken reading must not be mistaken for compliance.

Run via `make test`.
"""

import typing as typ

if typ.TYPE_CHECKING:
    from pathlib import Path

from tests.support.concordat_documents import (
    mapping,
    parse_yaml,
    read_text,
    sequence,
)
from tests.support.errors import ReadingError

#: The declaration file Concordat reads, at the repository root. Only this
#: spelling is read; a `.concordat.yaml` beside it would be ignored, and the
#: declaration contract fails on the difference rather than hiding it.
DECLARATION_NAME: typ.Final[str] = ".concordat"

#: The tables a Cargo manifest may declare a dependency in.
DEPENDENCY_SECTIONS: typ.Final[tuple[str, ...]] = (
    "dependencies",
    "dev-dependencies",
    "build-dependencies",
)

#: The roles the estate schema accepts for a Rust surface.
SURFACE_ROLES: typ.Final[frozenset[str]] = frozenset({"workspace", "crate"})


class SurfaceDeclared(typ.NamedTuple):
    """One entry of `language.rust.surfaces`, as declared.

    Attributes
    ----------
    path:
        The repository-relative POSIX spelling of the Cargo manifest.
    role:
        The declared `role`, or `None` when the entry leaves it to be inferred.
    """

    path: str
    role: str | None


class Declaration(typ.NamedTuple):
    """The Rust surfaces a repository declares, and whether it declares any.

    The estate schema distinguishes an absent block, where a root `Cargo.toml`
    implies one surface, from a present and empty one, which states there is no
    governed Rust. The two are different answers, so `declared` keeps them
    apart rather than letting an empty tuple mean both.

    Attributes
    ----------
    declared:
        Whether `language.rust.surfaces` is present at all.
    surfaces:
        The declared entries, in declaration order.
    """

    declared: bool
    surfaces: tuple[SurfaceDeclared, ...]


def _role_is_acceptable(role: object) -> bool:
    """Return whether a declared role is absent or one the schema accepts.

    The type is tested before membership: `role in SURFACE_ROLES` on an
    unhashable value such as a YAML list raises `TypeError` rather than
    answering the question.

    Parameters
    ----------
    role:
        The `role` value read from a surface entry, or ``None``.

    Returns
    -------
    bool
        Whether the role may be accepted.
    """
    return role is None or (isinstance(role, str) and role in SURFACE_ROLES)


def _surface(entry: object, *, reader: str, path: str) -> SurfaceDeclared:
    """Return one validated surface entry.

    Concordat accepts only a repository-relative `Cargo.toml` and, when a role
    is given, only `workspace` or `crate`. Enforcing that shape here keeps a
    declaration this suite calls valid from being one the audit refuses.

    Parameters
    ----------
    entry:
        One element of the declared `surfaces` list.
    reader:
        The reading that failed, for the refusal.
    path:
        The declaration file's name, for the refusal.

    Returns
    -------
    SurfaceDeclared
        The entry's path and optional role.

    Raises
    ------
    ReadingError
        If the entry is not a mapping, has no string path, or names a role the
        schema refuses.
    """
    table = mapping(
        entry, label="a language.rust.surfaces entry", reader=reader, path=path
    )
    declared = table.get("path")
    if not isinstance(declared, str):
        message = f"{path}: a language.rust.surfaces entry needs a string path"
        raise ReadingError(message, reader=reader, path=path)
    role = table.get("role")
    if not _role_is_acceptable(role):
        message = (
            f"{path}: a language.rust.surfaces role must be one of "
            f"{sorted(SURFACE_ROLES)}, not {role!r}"
        )
        raise ReadingError(message, reader=reader, path=path)
    return SurfaceDeclared(path=declared, role=typ.cast("str | None", role))


def declared_surfaces(text: str, *, path: str = DECLARATION_NAME) -> Declaration:
    """Return the Rust surfaces a `.concordat` document declares.

    The nesting Concordat resolves is mirrored here: `language`, then `rust`,
    then `surfaces`. An absent key at any level leaves the block undeclared,
    while a present `surfaces` key must be a list.

    Parameters
    ----------
    text:
        The declaration file's text.
    path:
        The file's name, for the refusal.

    Returns
    -------
    Declaration
        Whether the block is declared, and the validated entries.
    """
    reader = "declared_surfaces"
    document = parse_yaml(text, reader=reader, path=path)
    if document is None:
        return Declaration(declared=False, surfaces=())
    root = mapping(document, label="the document", reader=reader, path=path)
    language = root.get("language")
    if language is None:
        return Declaration(declared=False, surfaces=())
    rust = mapping(language, label="language", reader=reader, path=path).get("rust")
    if rust is None:
        return Declaration(declared=False, surfaces=())
    rust_table = mapping(rust, label="language.rust", reader=reader, path=path)
    if "surfaces" not in rust_table:
        return Declaration(declared=False, surfaces=())
    entries = sequence(
        rust_table["surfaces"],
        label="language.rust.surfaces",
        reader=reader,
        path=path,
    )
    return Declaration(
        declared=True,
        surfaces=tuple(_surface(entry, reader=reader, path=path) for entry in entries),
    )


def read_declared_surfaces(path: Path) -> Declaration:
    """Return the Rust surfaces the `.concordat` at *path* declares.

    Parameters
    ----------
    path:
        The declaration file to read.

    Returns
    -------
    Declaration
        Whether the block is declared, and the validated entries.
    """
    return declared_surfaces(
        read_text(path, reader="read_declared_surfaces"),
        path=str(path),
    )


__all__ = [
    "DECLARATION_NAME",
    "SURFACE_ROLES",
    "Declaration",
    "SurfaceDeclared",
    "declared_surfaces",
    "read_declared_surfaces",
]
