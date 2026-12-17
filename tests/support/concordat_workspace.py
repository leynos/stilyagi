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
    seed, excluded_prefixes = _seed_members(
        root, members, exclude, is_package="package" in manifest
    )
    governed = _close_over_path_dependencies(root, seed, excluded_prefixes)
    # The root manifest is a declared surface in its own right, not a member,
    # so it is dropped from the member list after seeding the traversal.
    # `exclude` is enforced again here because a path dependency may reach a
    # crate the workspace excludes.
    return tuple(
        sorted(
            path
            for path in governed
            if path != "Cargo.toml"
            and not any(_is_excluded(path, prefix) for prefix in excluded_prefixes)
        )
    )


def _seed_members(
    root: Path,
    members: cabc.Iterable[str],
    exclude: cabc.Iterable[str],
    *,
    is_package: bool,
) -> tuple[set[str], frozenset[str]]:
    """Return the members to close over, and the exclusion prefixes.

    Cargo resolves members as ``members`` less ``exclude``, then includes every
    crate reached by an in-workspace path dependency. The seed is the first half
    of that, so the subtraction happens here; the prefixes come back with it
    because the closure has to apply the same rule.

    Parameters
    ----------
    root:
        The checkout the ``members`` globs are resolved against.
    members:
        The workspace's ``members`` globs.
    exclude:
        The workspace's ``exclude`` patterns.
    is_package:
        Whether the root manifest is itself a package as well as a workspace.

    Returns
    -------
    tuple[set[str], frozenset[str]]
        The member manifests to traverse from, and the excluded prefixes.
    """
    included = {path for pattern in members for path in _expand_glob(root, pattern)}
    # Cargo's `exclude` names directories as well as manifests: `vendor` removes
    # every crate beneath it, and a directory with no `Cargo.toml` of its own
    # would otherwise contribute no exact manifest to subtract.
    prefixes = frozenset(_excluded_prefix(pattern) for pattern in exclude)
    seed = {
        path
        for path in included
        if not any(_is_excluded(path, prefix) for prefix in prefixes)
    }
    # A manifest that is both `[package]` and `[workspace]` is itself a crate
    # whose own path dependencies Cargo includes, so the seed carries it.
    if is_package:
        seed.add("Cargo.toml")
    return seed, prefixes


def _excluded_prefix(pattern: str) -> str:
    """Return the repository-relative directory prefix one exclude names."""
    trimmed = pattern.strip("/")
    return trimmed if trimmed and trimmed != "." else ""


def _is_excluded(path: str, prefix: str) -> bool:
    """Return whether a manifest path lies at or beneath an excluded prefix."""
    if not prefix:
        return False
    return path == prefix or path.startswith(prefix + "/")


def _close_over_path_dependencies(
    root: Path, governed: set[str], excluded: frozenset[str]
) -> set[str]:
    """Add every crate reached by a chain of in-workspace path dependencies.

    Cargo does not follow a path out of an excluded package, so an excluded
    manifest is a boundary: its own members are not reached, and neither is
    anything beyond it. Removing the excluded manifests only afterwards would
    still admit crates reached *through* one.

    Parameters
    ----------
    root:
        The checkout the workspace lives in.
    governed:
        The members the globs resolved to.
    excluded:
        The directory prefixes the workspace excludes.

    Returns
    -------
    set[str]
        The members plus everything they reach by path, never through an
        excluded manifest.
    """
    frontier = {
        path
        for path in governed
        if not any(_is_excluded(path, prefix) for prefix in excluded)
    }
    reached = {
        path
        for path in _path_members(root, frontier)
        if not any(_is_excluded(path, prefix) for prefix in excluded)
    }
    if reached <= governed:
        return governed
    return _close_over_path_dependencies(root, governed | reached, excluded)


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


def _dependency_tables(parsed: dict[str, object]) -> list[dict[str, object]]:
    """Return every dependency table, including target-specific ones.

    Cargo reads `[dependencies]`, `[dev-dependencies]` and `[build-dependencies]`
    both at the manifest root and beneath `[target.<cfg>.…]`. A path dependency
    declared only under a target still makes the crate a member, so a reading
    that saw only the root tables would let it escape the declaration.

    Parameters
    ----------
    parsed:
        A decoded Cargo manifest.

    Returns
    -------
    list[dict[str, object]]
        Every dependency table that present in the manifest.
    """
    tables = [_section_table(parsed, section) for section in DEPENDENCY_SECTIONS]
    for target in _section_table(parsed, "target").values():
        tables.extend(
            _section_table(target, section)
            for section in DEPENDENCY_SECTIONS
            if isinstance(target, dict)
        )
    return [table for table in tables if table]


def _workspace_dependencies(root: Path) -> dict[str, object]:
    """Return the root's `[workspace.dependencies]` table, or an empty mapping."""
    parsed = _parse_manifest(root / "Cargo.toml", reader="workspace_member_manifests")
    return _section_table(_section_table(parsed, "workspace"), "dependencies")


def _resolved_dependency(
    value: object, key: str, inherited: dict[str, object]
) -> tuple[dict[str, object], bool]:
    """Return a dependency's definition and whether it came from the workspace.

    A member may write `extra.workspace = true`, which borrows the root's
    `[workspace.dependencies]` entry. Following that entry is what lets the
    reading see an inherited dependency's path, and the flag tells the caller
    that Cargo resolves that path against the workspace root rather than the
    member's directory.

    Returns
    -------
    tuple[dict[str, object], bool]
        The dependency's definition, and whether it was inherited.
    """
    table = value if isinstance(value, dict) else {}
    if table.get("workspace") is True:
        inherited_table = inherited.get(key)
        return (
            inherited_table if isinstance(inherited_table, dict) else {},
            True,
        )
    return table, False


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
    inherited = _workspace_dependencies(root)
    member_directory = (repository / manifest).parent
    repository_root = repository
    found: set[str] = set()
    for table in _dependency_tables(parsed):
        for key, value in table.items():
            definition, was_inherited = _resolved_dependency(value, key, inherited)
            containing = repository_root if was_inherited else member_directory
            target = _path_dependency_manifest(repository, containing, definition)
            if target is not None:
                found.add(target)
    return found


def _path_dependency_manifest(
    repository: Path, containing: Path, value: dict[str, object]
) -> str | None:
    """Return the in-workspace manifest one path dependency names, if any.

    `containing` is the directory the path resolves against: the member's own
    for a direct dependency, the workspace root for an inherited one.

    Returns
    -------
    str | None
        The manifest's repository-relative path, or `None` when the dependency
        declares no in-workspace path.
    """
    declared = value.get("path")
    if not isinstance(declared, str):
        return None
    candidate = containing / declared / "Cargo.toml"
    if not candidate.is_file() or not candidate.resolve().is_relative_to(repository):
        return None
    return candidate.resolve().relative_to(repository).as_posix()


__all__ = [
    "workspace_member_manifests",
]
