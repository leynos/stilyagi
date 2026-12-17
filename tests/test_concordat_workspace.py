"""How the workspace reading follows Cargo's member resolution.

`workspace_member_manifests` decides which manifests the declaration must
cover, so it has to agree with Cargo: `members` globs less `exclude`, plus
every crate reached by an in-workspace path dependency — including one
inherited through `[workspace.dependencies]`, renamed with `package =`, or
declared under `[target.<cfg>]`. Cargo does *not* follow a path out of an
excluded package, and a manifest that is both `[package]` and `[workspace]` is
itself a crate whose paths count.

Each test builds a constructed workspace, because the repository exercises
only one shape of each. The manifest text and expected member set are the
behaviour under test, so they stay in the test rather than a shared fixture.

Run via `make test`.
"""

import typing as typ

import pytest

from tests.support.concordat_declarations import declares
from tests.support.concordat_workspace import workspace_member_manifests
from tests.support.errors import ReadingError

if typ.TYPE_CHECKING:
    from pathlib import Path


def test_the_workspace_glob_reading_follows_exclude(tmp_path: Path) -> None:
    """A crate the workspace excludes is not a member the declaration owes.

    Cargo resolves members as the `members` globs less `exclude`, and a reading
    that ignored `exclude` would demand declarations for crates the build never
    sees. Driven on a constructed workspace because this repository has no
    `exclude` of its own, so the repository alone would exercise one branch.
    """
    for crate in ("alpha", "beta"):
        directory = tmp_path / "crates" / crate
        directory.mkdir(parents=True)
        (directory / "Cargo.toml").write_text(
            f'[package]\nname = "{crate}"\nversion = "0.0.0"\n', encoding="utf-8"
        )
    (tmp_path / "Cargo.toml").write_text(
        '[workspace]\nmembers = ["crates/*"]\nexclude = ["crates/beta"]\n',
        encoding="utf-8",
    )
    assert workspace_member_manifests(tmp_path) == ("crates/alpha/Cargo.toml",), (
        "the workspace excludes crates/beta, so only crates/alpha is a member"
    )


def test_a_workspace_without_globs_names_no_members(tmp_path: Path) -> None:
    """A repository whose root manifest is not a workspace owes no members."""
    (tmp_path / "Cargo.toml").write_text(
        '[package]\nname = "single"\nversion = "0.0.0"\n', encoding="utf-8"
    )
    assert not workspace_member_manifests(tmp_path), (
        "a root manifest with no [workspace] table has no members"
    )


def test_an_unreadable_root_manifest_names_its_file(tmp_path: Path) -> None:
    """A root manifest that is not TOML is the reader failing, with its file."""
    (tmp_path / "Cargo.toml").write_text("[workspace\n", encoding="utf-8")
    with pytest.raises(ReadingError) as raised:
        workspace_member_manifests(tmp_path)
    assert raised.value.reader == "workspace_member_manifests", raised.value
    assert raised.value.path == str(tmp_path / "Cargo.toml"), raised.value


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


def test_declares_resolves_a_renamed_package(tmp_path: Path) -> None:
    """A `package =` rename is reported by its published name.

    The relationship data names published packages, so a dependency keyed
    `bindings` but published as `pyo3` has to answer to `pyo3`; otherwise a
    contract would report the crate as not declaring a member it does declare.
    """
    crates = tmp_path / "crates" / "alpha"
    crates.mkdir(parents=True)
    (crates / "Cargo.toml").write_text(
        '[package]\nname = "alpha"\nversion = "0.0.0"\n\n'
        '[dependencies]\nbindings = { package = "pyo3", version = "0.30" }\n',
        encoding="utf-8",
    )
    (tmp_path / "Cargo.toml").write_text(
        "[workspace]\nmembers = []\n", encoding="utf-8"
    )

    assert declares(tmp_path, "crates/alpha/Cargo.toml", "pyo3") is True, (
        "a renamed dependency is still a declaration of its published package"
    )
    assert declares(tmp_path, "crates/alpha/Cargo.toml", "bindings") is False, (
        "the dependency key is not the published package name"
    )


def test_an_excluded_crate_is_not_rejoined_by_a_path_dependency(
    tmp_path: Path,
) -> None:
    """`exclude` wins over a path dependency that reaches the crate.

    Cargo resolves members as the globs less `exclude`, and applies that
    subtraction after path-dependency reach is considered. Applying it only
    before the closure would let an excluded crate return to the member set
    through a `path =` dependency, so the declaration would demand an entry for
    a crate the build does not include.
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
        '[workspace]\nmembers = ["crates/*"]\nexclude = ["extra"]\n',
        encoding="utf-8",
    )

    assert workspace_member_manifests(tmp_path) == ("crates/alpha/Cargo.toml",), (
        "the workspace excludes extra, so a path dependency must not rejoin it"
    )


def test_a_root_package_path_dependency_is_a_member(tmp_path: Path) -> None:
    """A manifest that is both package and workspace has its own paths read.

    Cargo accepts a root `Cargo.toml` carrying `[package]` and `[workspace]`,
    and includes its in-workspace path dependencies. Seeding the traversal from
    the listed members alone would miss them when `members` is empty, so a
    crate the root reaches by path would go undeclared.
    """
    (tmp_path / "Cargo.toml").write_text(
        '[package]\nname = "root"\nversion = "0.0.0"\n\n'
        "[workspace]\nmembers = []\n\n"
        '[dependencies]\nextra = { path = "extra" }\n',
        encoding="utf-8",
    )
    extra = tmp_path / "extra"
    extra.mkdir()
    (extra / "Cargo.toml").write_text(
        '[package]\nname = "extra"\nversion = "0.0.0"\n', encoding="utf-8"
    )

    assert workspace_member_manifests(tmp_path) == ("extra/Cargo.toml",), (
        "the root package's path dependency is a member; the root itself is a "
        "surface, not a member"
    )


def test_traversal_stops_at_an_excluded_package(tmp_path: Path) -> None:
    """A crate reached only *through* an excluded package is not a member.

    Cargo does not follow path dependencies out of an excluded package, so the
    exclusion is a boundary. Removing excluded manifests only after the closure
    would still admit a crate beyond one: with `alpha -> extra -> deep` and
    `extra` excluded, `deep` must not appear.
    """
    for name, body in (
        ("crates/alpha", '[dependencies]\nextra = { path = "../../extra" }\n'),
        ("extra", '[dependencies]\ndeep = { path = "../deep" }\n'),
        ("deep", ""),
    ):
        directory = tmp_path / name
        directory.mkdir(parents=True)
        (directory / "Cargo.toml").write_text(
            f'[package]\nname = "{directory.name}"\nversion = "0.0.0"\n\n{body}',
            encoding="utf-8",
        )
    (tmp_path / "Cargo.toml").write_text(
        '[workspace]\nmembers = ["crates/*"]\nexclude = ["extra"]\n',
        encoding="utf-8",
    )

    assert workspace_member_manifests(tmp_path) == ("crates/alpha/Cargo.toml",), (
        "the traversal must stop at the excluded `extra`, so `deep` is not a member"
    )


def test_a_directory_exclude_covers_manifests_beneath_it(tmp_path: Path) -> None:
    """`exclude = ["vendor"]` removes crates under `vendor/`, not just a manifest.

    Cargo's `exclude` names directories. A `vendor/` with no `Cargo.toml` of its
    own contributes no exact manifest, so an exclusion held as exact paths
    would leave `vendor/extra` governed — and a member reaching it by path
    would keep it in the member set.
    """
    alpha = tmp_path / "crates" / "alpha"
    alpha.mkdir(parents=True)
    (alpha / "Cargo.toml").write_text(
        '[package]\nname = "alpha"\nversion = "0.0.0"\n\n'
        '[dependencies]\nex = { path = "../../vendor/extra" }\n',
        encoding="utf-8",
    )
    vendored = tmp_path / "vendor" / "extra"
    vendored.mkdir(parents=True)
    (vendored / "Cargo.toml").write_text(
        '[package]\nname = "ex"\nversion = "0.0.0"\n', encoding="utf-8"
    )
    (tmp_path / "Cargo.toml").write_text(
        '[workspace]\nmembers = ["crates/*"]\nexclude = ["vendor"]\n',
        encoding="utf-8",
    )

    assert workspace_member_manifests(tmp_path) == ("crates/alpha/Cargo.toml",), (
        "the `vendor` directory is excluded, so a crate beneath it is not a "
        "member even when a member reaches it by path"
    )
