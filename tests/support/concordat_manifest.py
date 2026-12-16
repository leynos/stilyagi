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

import tomllib
import typing as typ

if typ.TYPE_CHECKING:
    import collections.abc as cabc
    from pathlib import Path

from tests.support.concordat_documents import (
    mapping,
    parse_yaml,
    read_text,
    sequence,
    strings,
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


def _expand_glob(root: Path, pattern: str) -> set[str]:
    """Return the repository-relative `Cargo.toml` paths one glob governs.

    A Cargo `members` glob names package *directories*, so `crates/*` selects
    `crates/stilyagi-ir` and the manifest the rule reads sits beneath it. A
    pattern that names a manifest directly is accepted too. The glob is
    resolved against the checkout rather than restated in a second matcher, so
    the reading agrees with what Cargo would build; a candidate outside the
    checkout contributes nothing.

    Parameters
    ----------
    root:
        The checkout the glob is resolved against.
    pattern:
        One `members` or `exclude` glob, as the manifest writes it.

    Returns
    -------
    set[str]
        The governed manifests' repository-relative paths.
    """
    repository = root.resolve()
    found: set[str] = set()
    for candidate in repository.glob(pattern):
        manifest = (
            candidate if candidate.name == "Cargo.toml" else candidate / "Cargo.toml"
        )
        if manifest.is_file() and manifest.resolve().is_relative_to(repository):
            found.add(manifest.relative_to(repository).as_posix())
    return found


def workspace_member_manifests(root: Path) -> tuple[str, ...]:
    """Return every `Cargo.toml` the root workspace's globs name.

    Cargo resolves a workspace's members as `members` less `exclude`, and the
    estate's dependency-family rule reads exactly that set for a governed root.
    The member crates are therefore already governed by the root surface and
    need no entry of their own; this reading lets a contract hold the
    declaration to the workspace rather than to a hand-kept copy of it.

    Parameters
    ----------
    root:
        The checkout whose root `Cargo.toml` is read.

    Returns
    -------
    tuple[str, ...]
        The member manifests' repository-relative paths, sorted.
    """
    reader = "workspace_member_manifests"
    manifest_path = root / "Cargo.toml"
    manifest = _parse_manifest(manifest_path, reader=reader)
    workspace = mapping(
        manifest.get("workspace") or {},
        label="workspace",
        reader=reader,
        path=str(manifest_path),
    )
    members = strings(
        workspace.get("members"),
        label="workspace.members",
        reader=reader,
        path=str(manifest_path),
    )
    exclude = strings(
        workspace.get("exclude"),
        label="workspace.exclude",
        reader=reader,
        path=str(manifest_path),
    )
    included = {path for pattern in members for path in _expand_glob(root, pattern)}
    excluded = {path for pattern in exclude for path in _expand_glob(root, pattern)}
    return tuple(sorted(_close_over_path_dependencies(root, included - excluded)))


def _close_over_path_dependencies(root: Path, governed: set[str]) -> set[str]:
    """Add every crate reached by a chain of in-workspace path dependencies.

    Parameters
    ----------
    root:
        The checkout the workspace lives in.
    governed:
        The members the globs resolved to.

    Returns
    -------
    set[str]
        The members plus everything they reach by path.
    """
    reached = _path_members(root, governed)
    if reached <= governed:
        return governed
    return _close_over_path_dependencies(root, governed | reached)


def _parse_manifest(manifest_path: Path, *, reader: str) -> dict[str, object]:
    """Return one manifest parsed as TOML, naming the file on failure."""
    try:
        parsed = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        message = f"{manifest_path} could not be read as TOML: {error}"
        raise ReadingError(message, reader=reader, path=str(manifest_path)) from error
    return parsed


def _path_members(root: Path, manifests: cabc.Iterable[str]) -> set[str]:
    """Return manifests reached by an in-workspace path dependency.

    Cargo also treats a path dependency inside the workspace as a member even
    when no `members` glob names it, so a crate reached only that way is still
    built. It is not a surface the declaration can omit, and a contract holding
    the declaration to `members` alone would miss it.

    Parameters
    ----------
    root:
        The checkout the workspace lives in.
    manifests:
        The member manifests already resolved from the `members` globs.

    Returns
    -------
    set[str]
        Additional member manifests, repository-relative.
    """
    repository = root.resolve()
    found: set[str] = set()
    for manifest in manifests:
        found.update(_manifest_path_members(repository, root, manifest))
    return found


def _manifest_path_members(repository: Path, root: Path, manifest: str) -> set[str]:
    """Return the in-workspace manifests one member's path dependencies name."""
    try:
        parsed = tomllib.loads((root / manifest).read_text(encoding="utf-8"))
    except OSError, tomllib.TOMLDecodeError, UnicodeDecodeError:
        return set()
    return {
        target
        for section in DEPENDENCY_SECTIONS
        for value in (parsed.get(section) or {}).values()
        if (target := _path_dependency_manifest(repository, manifest, value))
        is not None
    }


def _path_dependency_manifest(
    repository: Path, manifest: str, value: object
) -> str | None:
    """Return the in-workspace manifest one path dependency names, if any."""
    if not isinstance(value, dict):
        return None
    declared = value.get("path")
    if not isinstance(declared, str):
        return None
    candidate = (repository / manifest).parent / declared / "Cargo.toml"
    if not candidate.is_file() or not candidate.resolve().is_relative_to(repository):
        return None
    return candidate.resolve().relative_to(repository).as_posix()


def declares(root: Path, manifest: str, package: str) -> bool:
    """Return whether one manifest declares *package* in any dependency table.

    A member of a recorded relationship is what makes the audit read a
    manifest at all, so a contract asking "does this crate use sha2" has to see
    `dependencies`, `dev-dependencies`, and `build-dependencies` alike: a
    member used only in tests still forms the relationship.

    Parameters
    ----------
    root:
        The checkout the manifest path is relative to.
    manifest:
        The manifest's repository-relative path.
    package:
        The published package name to look for.

    Returns
    -------
    bool
        Whether the manifest declares the package directly.

    Raises
    ------
    ReadingError
        If the manifest cannot be read or parsed as TOML.
    """
    path = root / manifest
    try:
        parsed = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        message = f"{path} could not be read as TOML: {error}"
        raise ReadingError(message, reader="declares", path=str(path)) from error
    return any(
        package in (parsed.get(section) or {}) for section in DEPENDENCY_SECTIONS
    )


__all__ = [
    "DECLARATION_NAME",
    "SURFACE_ROLES",
    "Declaration",
    "SurfaceDeclared",
    "declared_surfaces",
    "declares",
    "read_declared_surfaces",
    "workspace_member_manifests",
]
