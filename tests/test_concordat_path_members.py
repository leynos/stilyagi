"""How the workspace reading follows an in-workspace path dependency.

A crate reached by a path dependency is a member Cargo builds even when no
`members` glob names it, so the declaration owes it an entry. Following that
reaches further than it looks: the dependency may be inherited through
`[workspace.dependencies]` and resolved against the workspace root, it may be
declared under `[target.<cfg>]`, and it may be chained. These contracts drive
each shape over a constructed workspace, because this repository has none of
them and could not tell a working reading from a broken one.

Run via `make test`.
"""

import typing as typ

import pytest

from tests.support.concordat_workspace import workspace_member_manifests
from tests.support.errors import ReadingError

if typ.TYPE_CHECKING:
    from pathlib import Path


def test_a_path_dependency_member_is_included(tmp_path: Path) -> None:
    """A crate reached only by an in-workspace path dependency is still a member.

    Cargo builds a path dependency inside the workspace even when no `members`
    glob names it, so the reading has to include it; a contract holding the
    declaration to `members` alone would let it go undeclared. Driven on a
    constructed workspace because this repository has no such crate today.
    """
    alpha = tmp_path / "crates" / "alpha"
    alpha.mkdir(parents=True)
    (alpha / "Cargo.toml").write_text(
        '[package]\nname = "alpha"\nversion = "0.0.0"\n\n'
        '[dependencies]\nextra = { path = "../../extra" }\n',
        encoding="utf-8",
    )
    extra = tmp_path / "extra"
    extra.mkdir()
    (extra / "Cargo.toml").write_text(
        '[package]\nname = "extra"\nversion = "0.0.0"\n', encoding="utf-8"
    )
    (tmp_path / "Cargo.toml").write_text(
        '[workspace]\nmembers = ["crates/*"]\n', encoding="utf-8"
    )

    assert workspace_member_manifests(tmp_path) == (
        "crates/alpha/Cargo.toml",
        "extra/Cargo.toml",
    ), "a crate reached by a path dependency is a member Cargo builds"


def test_a_chained_path_dependency_is_included(tmp_path: Path) -> None:
    """A path dependency of a path dependency is included too.

    The closure is transitive: `extra` is reached through `alpha`, and `extra`
    in turn pulls in `deep`. A single-hop reading would stop at `extra` and let
    `deep` escape the declaration.
    """
    for name, body in (
        ("crates/alpha", '[dependencies]\nextra = { path = "../../extra" }\n'),
        ("extra", '[dependencies]\ndeep = { path = "../deep" }\n'),
        ("deep", ""),
    ):
        directory = tmp_path / name
        directory.mkdir(parents=True)
        package = directory.name
        (directory / "Cargo.toml").write_text(
            f'[package]\nname = "{package}"\nversion = "0.0.0"\n\n{body}',
            encoding="utf-8",
        )
    (tmp_path / "Cargo.toml").write_text(
        '[workspace]\nmembers = ["crates/*"]\n', encoding="utf-8"
    )

    assert workspace_member_manifests(tmp_path) == (
        "crates/alpha/Cargo.toml",
        "deep/Cargo.toml",
        "extra/Cargo.toml",
    ), "the closure must follow path dependencies of path dependencies"


def test_an_unreadable_member_names_its_file(tmp_path: Path) -> None:
    """A member that cannot be parsed is refused, not read as dependency-free.

    Silently returning an empty set would drop a crate Cargo still builds, which
    is the gap the path-dependency reading exists to close.
    """
    alpha = tmp_path / "crates" / "alpha"
    alpha.mkdir(parents=True)
    (alpha / "Cargo.toml").write_text("[package\n", encoding="utf-8")
    (tmp_path / "Cargo.toml").write_text(
        '[workspace]\nmembers = ["crates/*"]\n', encoding="utf-8"
    )

    with pytest.raises(ReadingError) as raised:
        workspace_member_manifests(tmp_path)
    assert raised.value.path == str(alpha / "Cargo.toml"), raised.value


def test_an_inherited_path_dependency_is_included(tmp_path: Path) -> None:
    """A path declared through `[workspace.dependencies]` is followed.

    A member may borrow the root's dependency definition with
    `extra.workspace = true`. Cargo still builds the crate that entry names, so
    the reading has to resolve the inherited definition before reading its
    path; a member-only reading would discard it.
    """
    alpha = tmp_path / "crates" / "alpha"
    alpha.mkdir(parents=True)
    (alpha / "Cargo.toml").write_text(
        '[package]\nname = "alpha"\nversion = "0.0.0"\n\n'
        "[dependencies]\nextra = { workspace = true }\n",
        encoding="utf-8",
    )
    extra = tmp_path / "extra"
    extra.mkdir()
    (extra / "Cargo.toml").write_text(
        '[package]\nname = "extra"\nversion = "0.0.0"\n', encoding="utf-8"
    )
    (tmp_path / "Cargo.toml").write_text(
        '[workspace]\nmembers = ["crates/*"]\n\n'
        '[workspace.dependencies]\nextra = { path = "extra" }\n',
        encoding="utf-8",
    )

    assert workspace_member_manifests(tmp_path) == (
        "crates/alpha/Cargo.toml",
        "extra/Cargo.toml",
    ), "an inherited path dependency names a crate Cargo builds"


def test_a_target_specific_path_dependency_is_included(tmp_path: Path) -> None:
    """A path declared under `[target.<cfg>]` is followed.

    Cargo reads dependency tables beneath `target` as well as at the manifest
    root, so a crate reached only through a target-specific table is still
    built and still needs declaring.
    """
    alpha = tmp_path / "crates" / "alpha"
    alpha.mkdir(parents=True)
    (alpha / "Cargo.toml").write_text(
        '[package]\nname = "alpha"\nversion = "0.0.0"\n\n'
        "[target.'cfg(unix)'.dependencies]\nextra = { path = \"../../extra\" }\n",
        encoding="utf-8",
    )
    extra = tmp_path / "extra"
    extra.mkdir()
    (extra / "Cargo.toml").write_text(
        '[package]\nname = "extra"\nversion = "0.0.0"\n', encoding="utf-8"
    )
    (tmp_path / "Cargo.toml").write_text(
        '[workspace]\nmembers = ["crates/*"]\n', encoding="utf-8"
    )

    assert workspace_member_manifests(tmp_path) == (
        "crates/alpha/Cargo.toml",
        "extra/Cargo.toml",
    ), "a target-specific path dependency is still a member"
