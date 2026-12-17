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

import typing as typ
from pathlib import PurePosixPath

from tests.support.concordat_dependencies import _manifest_path_members, parse_manifest
from tests.support.concordat_documents import mapping, strings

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
    manifest = parse_manifest(manifest_path, reader=reader)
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
    # A path dependency may reach a crate whose own directory `exclude` names,
    # so the boundary is applied once more here. A literal `members` entry is
    # kept: Cargo applies `exclude` only to what the globs produce.
    return tuple(
        sorted(
            path
            for path in governed
            if path != "Cargo.toml"
            and (
                path in _literal_member_manifests(root, members)
                or not any(_is_excluded(path, prefix) for prefix in excluded_prefixes)
            )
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
    # Cargo applies `exclude` to the paths its globs produce, not to a path
    # the `members` list names literally: `members = ["crates/alpha"]` with
    # `exclude = ["crates/alpha"]` still builds alpha. The two are therefore
    # expanded separately, and only the globbed paths are filtered.
    literal = _literal_member_manifests(root, members)
    globbed = {
        path
        for pattern in members
        if not _is_literal_pattern(pattern)
        for path in _expand_glob(root, pattern)
    }
    # Cargo's `exclude` names directories as well as manifests: `vendor` removes
    # every crate beneath it, and a directory with no `Cargo.toml` of its own
    # would otherwise contribute no exact manifest to subtract.
    prefixes = frozenset(_excluded_prefix(pattern) for pattern in exclude)
    seed = set(literal) | {
        path
        for path in globbed
        if not any(_is_excluded(path, prefix) for prefix in prefixes)
    }
    # A manifest that is both `[package]` and `[workspace]` is itself a crate
    # whose own path dependencies Cargo includes, so the seed carries it.
    if is_package:
        seed.add("Cargo.toml")
    return seed, prefixes


def _is_literal_pattern(pattern: str) -> bool:
    """Return whether a `members` pattern names one directory, not a glob.

    Cargo treats a `members` entry containing a glob character as a pattern and
    every other entry as a literal path, and applies `exclude` only to what the
    patterns produce. The distinction decides whether an exclusion may remove
    the entry, so it is made on the same rule Cargo uses.

    Returns
    -------
    bool
        Whether the entry is a literal path rather than a glob.
    """
    return not any(character in pattern for character in "*?[")


def _literal_member_manifests(
    root: Path, members: cabc.Iterable[str]
) -> frozenset[str]:
    """Return the manifests the `members` list names literally.

    Returns
    -------
    frozenset[str]
        The named manifests that exist in the checkout, repository-relative.
    """
    repository = root.resolve()
    found = set()
    for pattern in members:
        if not _is_literal_pattern(pattern):
            continue
        candidate = root / pattern
        manifest = (
            candidate if candidate.name == "Cargo.toml" else candidate / "Cargo.toml"
        )
        if manifest.is_file() and manifest.resolve().is_relative_to(repository):
            found.add(manifest.relative_to(repository).as_posix())
    return frozenset(found)


def _excluded_prefix(pattern: str) -> str:
    """Return the directory prefix one exclude names, as a comparable path.

    Cargo accepts `./vendor`, `vendor/` and `vendor` as the same directory. The
    spelling is preserved rather than rewritten, because `_is_excluded` compares
    the two as paths and `PurePosixPath` normalizes `./` on its own; rewriting it
    here would be a second implementation of the same rule. An empty result
    means the pattern names the root, which excludes nothing.

    Returns
    -------
    str
        The prefix; empty when the pattern names the root.
    """
    trimmed = pattern.strip("/")
    return trimmed if trimmed and trimmed != "." else ""


def _is_excluded(path: str, prefix: str) -> bool:
    """Return whether a manifest path lies at or beneath an excluded prefix."""
    if not prefix:
        return False
    return PurePosixPath(path).is_relative_to(prefix)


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


__all__ = [
    "workspace_member_manifests",
]
