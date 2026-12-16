"""The Concordat declaration governs every Cargo manifest in the workspace.

The estate's `dependency-family-contracts` rule cannot judge a nested manifest
it has not been told about. Until this repository declares
`language.rust.surfaces`, that rule reads the root `Cargo.toml` only and reports
DF-006 indeterminate for any nested manifest declaring a package some recorded
relationship names — which is exactly what a Rust refresh audit saw against
commit `fb2e19f`, where `crates/stilyagi-ir` declares `sha2` and
`crates/stilyagi-pyext` declares `pyo3`.

The declaration fixes that. These contracts hold it to the workspace Cargo
actually builds, so a crate added without a matching entry fails here rather
than escaping the audit silently, and they refuse the stub declarations that
would satisfy the rule while governing nothing.

Run via `make test`.
"""

from __future__ import annotations

import pathlib
import typing as typ

import pytest

from tests.conftest import REPOSITORY_ROOT
from tests.support.concordat_manifest import (
    DECLARATION_NAME,
    declared_surfaces,
    read_declared_surfaces,
    workspace_member_manifests,
)
from tests.support.errors import ReadingError

if typ.TYPE_CHECKING:
    import collections.abc as cabc

#: The root manifest, which is the workspace surface rather than a member.
ROOT_MANIFEST: typ.Final[str] = "Cargo.toml"


def _declared_paths() -> set[str]:
    """Return the manifest paths this repository declares, as a set."""
    declaration = read_declared_surfaces(REPOSITORY_ROOT / DECLARATION_NAME)
    return {surface.path for surface in declaration.surfaces}


def test_the_repository_declares_its_rust_surfaces() -> None:
    """An absent declaration is the state that produced the DF-006 finding.

    The block has to be present, not merely non-empty-by-accident: the estate
    schema distinguishes an absent block, which falls back to the root manifest,
    from a declared one. Absence is the regression this whole contract exists to
    catch, so it is asserted first and on its own.
    """
    declaration = read_declared_surfaces(REPOSITORY_ROOT / DECLARATION_NAME)
    assert declaration.declared, (
        f"{DECLARATION_NAME} declares no language.rust.surfaces block, so the "
        f"dependency-family rule reads the root Cargo.toml only and reports "
        f"DF-006 indeterminate for every nested manifest that declares a "
        f"recorded relationship member"
    )


def test_the_declaration_names_the_root_workspace_manifest() -> None:
    """Without the root surface the workspace's own dependencies go unread.

    The root carries `[workspace.dependencies]`, where `pyo3` and `sha2` are
    versioned, so omitting it would leave the audit reading member manifests
    that inherit declarations it never saw.
    """
    assert ROOT_MANIFEST in _declared_paths(), (
        f"{DECLARATION_NAME} declares no {ROOT_MANIFEST} surface; the root "
        f"manifest holds [workspace.dependencies] and must be governed"
    )


def test_the_declaration_covers_every_workspace_member() -> None:
    """The declared set is held to what the workspace's globs resolve to.

    A member crate that is built but not declared is a manifest the audit may
    report DF-006 against, or never read at all. Comparing against the resolved
    globs rather than against a second hand-maintained list is what makes adding
    a crate a one-place change.
    """
    members = set(workspace_member_manifests(REPOSITORY_ROOT))
    declared = _declared_paths()
    missing = sorted(members - declared)
    assert not missing, (
        f"the workspace builds {missing} but {DECLARATION_NAME} does not "
        f"declare them; add each to language.rust.surfaces"
    )


def test_the_declaration_names_no_absent_manifest() -> None:
    """A declared path that is not a manifest makes the whole audit fail.

    Concordat parses each declared manifest and raises an operational error if
    one is missing, so a stale entry does not merely go unused — it takes the
    audit down with it.
    """
    absent = sorted(
        path for path in _declared_paths() if not (REPOSITORY_ROOT / path).is_file()
    )
    assert not absent, (
        f"{DECLARATION_NAME} declares manifests that do not exist: {absent}; "
        f"the audit raises on the first one it cannot parse"
    )


def test_the_declaration_names_nothing_the_workspace_does_not_build() -> None:
    """Every declared surface is the root or a crate the workspace includes.

    This is the other direction from the coverage test: a declaration may not
    claim a manifest the workspace excludes, because the audit would then judge
    a crate that is not part of the build.
    """
    known = set(workspace_member_manifests(REPOSITORY_ROOT)) | {ROOT_MANIFEST}
    unknown = sorted(_declared_paths() - known)
    assert not unknown, (
        f"{DECLARATION_NAME} declares surfaces the workspace does not build: "
        f"{unknown}; the declaration and the `members` globs have diverged"
    )


def test_no_manifest_needs_a_role_but_a_declared_one_is_valid() -> None:
    """A role is optional and, when given, must be one the schema accepts.

    The reader already refuses any other spelling, so what this adds is that the
    workspace root — the one surface whose role a reader could reasonably expect
    to be stated — is either unstated or stated correctly. Asserting it here
    keeps the root's `role: workspace` from being edited into a value the audit
    rejects.
    """
    declaration = read_declared_surfaces(REPOSITORY_ROOT / DECLARATION_NAME)
    roles = {surface.path: surface.role for surface in declaration.surfaces}
    role = roles.get(ROOT_MANIFEST)
    assert role in {None, "workspace"}, (
        f"{ROOT_MANIFEST} declares role {role!r}; the root manifest is a "
        f"workspace and the schema allows only `workspace` or `crate`, or no "
        f"role at all"
    )


@pytest.mark.parametrize(
    ("text", "expected", "why"),
    [
        pytest.param("", False, "an empty file declares nothing", id="empty"),
        pytest.param("language:\n", False, "no rust block", id="no-rust"),
        pytest.param("language:\n  rust:\n", False, "no surfaces key", id="no-key"),
        pytest.param(
            "language:\n  rust: {}\n", False, "empty rust block", id="empty-rust"
        ),
        pytest.param(
            "language:\n  rust:\n    surfaces: []\n",
            True,
            "an explicit empty list is a declaration",
            id="declared-empty",
        ),
        pytest.param(
            "language:\n  rust:\n    surfaces:\n      - path: Cargo.toml\n",
            True,
            "one surface",
            id="one",
        ),
    ],
)
def test_an_absent_block_is_not_a_declaration(
    text: str, expected: bool, why: str
) -> None:
    """Absence and an explicit empty list are different answers.

    An absent block falls back to a root `Cargo.toml`; an explicit empty list
    states there is no governed Rust. A reader that collapsed the two would
    report the first as a declaration and hide the very state this issue is
    about, which is why the distinction is driven over constructed text rather
    than only observed once in the repository.
    """
    assert declared_surfaces(text).declared is expected, why


@pytest.mark.parametrize(
    ("text", "why"),
    [
        pytest.param("language: [\n", "not valid YAML", id="bad-yaml"),
        pytest.param("language: 3\n", "language is not a mapping", id="scalar"),
        pytest.param(
            "language:\n  rust:\n    surfaces: Cargo.toml\n",
            "surfaces is not a list",
            id="not-a-list",
        ),
        pytest.param(
            "language:\n  rust:\n    surfaces:\n      - role: crate\n",
            "an entry has no path",
            id="no-path",
        ),
        pytest.param(
            "language:\n  rust:\n    surfaces:\n      - path: Cargo.toml\n"
            "        role: binary\n",
            "a role the schema refuses",
            id="bad-role",
        ),
    ],
)
def test_a_malformed_declaration_is_refused_with_its_file(text: str, why: str) -> None:
    """A declaration the audit would reject must not read as valid here.

    The reader refuses with `.concordat` named, so a configuration error fails
    as the declaration being wrong rather than as a parser error from a helper
    that promised a list.
    """
    with pytest.raises(ReadingError) as raised:
        declared_surfaces(text)
    assert raised.value.reader == "declared_surfaces", f"{why}: {raised.value}"
    assert raised.value.path == DECLARATION_NAME, f"{why}: {raised.value}"


def test_a_missing_declaration_names_its_file(tmp_path: pathlib.Path) -> None:
    """The file access is the boundary, and it reports the file too."""
    missing = tmp_path / DECLARATION_NAME
    with pytest.raises(ReadingError) as raised:
        read_declared_surfaces(missing)
    assert raised.value.reader == "read_declared_surfaces", raised.value
    assert raised.value.path == str(missing), raised.value


def test_the_workspace_glob_reading_follows_exclude(tmp_path: pathlib.Path) -> None:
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


def test_a_workspace_without_globs_names_no_members(tmp_path: pathlib.Path) -> None:
    """A repository whose root manifest is not a workspace owes no members."""
    (tmp_path / "Cargo.toml").write_text(
        '[package]\nname = "single"\nversion = "0.0.0"\n', encoding="utf-8"
    )
    assert workspace_member_manifests(tmp_path) == (), (
        "a root manifest with no [workspace] table has no members"
    )


def test_an_unreadable_root_manifest_names_its_file(tmp_path: pathlib.Path) -> None:
    """A root manifest that is not TOML is the reader failing, with its file."""
    (tmp_path / "Cargo.toml").write_text("[workspace\n", encoding="utf-8")
    with pytest.raises(ReadingError) as raised:
        workspace_member_manifests(tmp_path)
    assert raised.value.reader == "workspace_member_manifests", raised.value
    assert raised.value.path == str(tmp_path / "Cargo.toml"), raised.value


def test_every_declared_surface_is_a_cargo_manifest() -> None:
    """The schema accepts only a `Cargo.toml`, so the declaration must hold one.

    A path to anything else would be refused by Concordat's resolver, which
    checks the file name before opening it, and the audit would fail rather
    than read the wrong file.
    """
    not_manifests = sorted(
        path
        for path in _declared_paths()
        if pathlib.PurePosixPath(path).name != "Cargo.toml"
    )
    assert not not_manifests, (
        f"{DECLARATION_NAME} declares paths that are not Cargo manifests: "
        f"{not_manifests}; the schema accepts only a Cargo.toml"
    )


def test_the_declaration_is_repository_relative() -> None:
    """An absolute or escaping path is outside the schema and outside the audit.

    Concordat rejects both before constructing a path, so a declaration holding
    one is a configuration error rather than a surface.
    """
    offenders = sorted(
        path
        for path in _declared_paths()
        if pathlib.PurePosixPath(path).is_absolute()
        or ".." in pathlib.PurePosixPath(path).parts
    )
    assert not offenders, (
        f"{DECLARATION_NAME} declares paths that are absolute or leave the "
        f"checkout: {offenders}"
    )


def test_every_declared_surface_is_declared_once() -> None:
    """A repeated path is refused by the resolver rather than deduplicated.

    The declaration is an identity for every reader downstream, so two
    spellings of one manifest would be two surfaces to a rule that compares
    paths and one manifest to Cargo.
    """
    declaration = read_declared_surfaces(REPOSITORY_ROOT / DECLARATION_NAME)
    paths = [surface.path for surface in declaration.surfaces]
    duplicates = sorted({path for path in paths if paths.count(path) > 1})
    assert not duplicates, (
        f"{DECLARATION_NAME} declares these surfaces more than once: {duplicates}"
    )


def test_the_declared_surfaces_are_in_a_stable_order() -> None:
    """Declaration order is the order every resolved list reports.

    Nothing depends on the order semantically, but an unordered declaration
    makes the diff of a one-crate addition read as a reshuffle of the whole
    list, and the audit's output is compared between runs.
    """
    declaration = read_declared_surfaces(REPOSITORY_ROOT / DECLARATION_NAME)
    paths = [surface.path for surface in declaration.surfaces]
    assert paths == sorted(paths), (
        f"{DECLARATION_NAME} lists its surfaces out of order: {paths}"
    )


def test_no_alternative_declaration_filename_is_tracked() -> None:
    """Concordat reads `.concordat` and no other spelling.

    A `.concordat.yaml` beside it holds no authority, and its presence would
    suggest a declaration that the audit never reads.
    """
    tracked = sorted(
        name
        for name in (".concordat.yaml", ".concordat.yml")
        if (REPOSITORY_ROOT / name).exists()
    )
    assert not tracked, (
        f"{tracked} would be ignored by Concordat, which reads only "
        f"{DECLARATION_NAME}; remove them or rename to {DECLARATION_NAME}"
    )


def test_the_declared_set_is_not_empty() -> None:
    """An empty declaration opts the checkout out of Rust governance entirely.

    That is a valid state for a repository with no Rust, and this one has a
    workspace, so an empty list is the wrong answer arrived at by accident.
    """
    declared: cabc.Set[str] = _declared_paths()
    assert declared, (
        f"{DECLARATION_NAME} declares an empty surface list, which states this "
        f"repository has no governed Rust; it builds a whole workspace"
    )
