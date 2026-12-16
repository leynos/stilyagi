"""Reading the workspace's Cargo members and their path dependencies.

A workspace's governed manifests are its `members` globs less `exclude`, plus
every crate reached by an in-workspace path dependency: Cargo builds those too,
even when no glob names them. The estate's dependency-family rule reads that set
for a governed root, so a contract holding the `.concordat` declaration to the
workspace has to agree with Cargo rather than with the globs alone.

The reading is pure over the checkout and takes its root as an argument, so a
contract can point it at a fixture tree. A root manifest that cannot be read or
parsed is refused with its name: an empty member set satisfies every rule built
on top of it, so a broken reading must not look like compliance.

Run via `make test`.
"""

import tomllib
import typing as typ

from tests.support.concordat_documents import mapping, strings
from tests.support.concordat_manifest import DEPENDENCY_SECTIONS
from tests.support.errors import ReadingError

if typ.TYPE_CHECKING:
    import collections.abc as cabc
    from pathlib import Path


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


def _section_table(parsed: dict[str, object], section: str) -> dict[str, object]:
    """Return one dependency table, or an empty mapping when it is absent.

    Parameters
    ----------
    parsed:
        A decoded Cargo manifest.
    section:
        The dependency section to read.

    Returns
    -------
    dict[str, object]
        The table; empty when the manifest declares no such section.
    """
    table = parsed.get(section)
    return table if isinstance(table, dict) else {}


def _manifest_path_members(repository: Path, root: Path, manifest: str) -> set[str]:
    """Return the in-workspace manifests one member's path dependencies name.

    A member that cannot be read or parsed is refused with its name rather than
    treated as declaring nothing: silently returning an empty set would drop a
    crate Cargo still builds, which is the very gap this reading closes.

    Parameters
    ----------
    repository:
        The resolved checkout the paths are relative to.
    root:
        The checkout whose member manifests are read.
    manifest:
        One member manifest, repository-relative.

    Returns
    -------
    set[str]
        The manifests its path dependencies name.
    """
    parsed = _parse_manifest(root / manifest, reader="workspace_member_manifests")
    return {
        target
        for section in DEPENDENCY_SECTIONS
        for value in _section_table(parsed, section).values()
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
    "declares",
    "workspace_member_manifests",
]
