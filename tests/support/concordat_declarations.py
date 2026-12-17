"""Asking whether one Cargo manifest declares a package.

`tests/support/concordat_workspace.py` resolves a workspace's members; this asks
the other question, which the family contracts put to a single manifest: does
this crate use PyO3, and under which published name? The dependency-table
readings are shared with the member resolution, so they stay there and this
module composes them.

Run via `make test`.
"""

import typing as typ

from tests.support.concordat_dependencies import (
    _dependency_tables,
    _resolved_dependency,
    _workspace_dependencies,
    parse_manifest,
)

if typ.TYPE_CHECKING:
    from pathlib import Path


def _published_name(key: str, value: object, inherited: dict[str, object]) -> str:
    """Return the published package name behind a Cargo dependency key.

    A dependency may be renamed with `package = "..."`, so the key is not
    necessarily the name a relationship records. Cargo allows the rename on the
    member and on an inherited `[workspace.dependencies]` entry, so both are
    consulted before falling back to the key itself.

    Returns
    -------
    str
        The published package name.
    """
    table, _inherited = _resolved_dependency(value, key, inherited)
    declared = table.get("package")
    return declared if isinstance(declared, str) else key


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
    """
    parsed = parse_manifest(root / manifest, reader="declares")
    inherited = _workspace_dependencies(root)
    return any(
        _published_name(key, value, inherited) == package
        for table in _dependency_tables(parsed)
        for key, value in table.items()
    )


__all__ = [
    "declares",
]
