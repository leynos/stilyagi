"""Reading one Cargo manifest's dependency tables, for the member closure.

`tests/support/concordat_workspace.py` resolves which manifests a workspace
governs; to do that it has to follow path dependencies, which means reading
each manifest's dependency tables — including the target-specific ones, the
`workspace = true` inheritance, and `package =` renames. Those readings are
per-manifest and belong together, apart from the workspace-level resolution.

Run via `make test`.
"""

import tomllib
import typing as typ

from tests.support.concordat_manifest import DEPENDENCY_SECTIONS
from tests.support.errors import ReadingError

if typ.TYPE_CHECKING:
    from pathlib import Path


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
    parsed = parse_manifest(root / "Cargo.toml", reader="workspace_member_manifests")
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
    parsed = parse_manifest(root / manifest, reader="workspace_member_manifests")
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


def parse_manifest(manifest_path: Path, *, reader: str) -> dict[str, object]:
    """Return one manifest parsed as TOML, naming the file on failure."""
    try:
        parsed = tomllib.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        message = f"{manifest_path} could not be read as TOML: {error}"
        raise ReadingError(message, reader=reader, path=str(manifest_path)) from error
    return parsed
