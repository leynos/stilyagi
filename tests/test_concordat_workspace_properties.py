"""Properties the workspace-member reading must hold over generated trees.

`workspace_member_manifests` resolves a Cargo workspace's governed manifests
from `members`, `exclude`, and the in-workspace path dependencies they reach.
The named tests in `tests/test_concordat_workspace.py` and
`tests/test_concordat_path_members.py` pin each shape found so far; this module
holds the same contract over drawn workspaces, where literal members, globs,
spellings of `exclude`, and path-dependency chains combine rather than being
listed. Repeated defects in this closure came from exactly such combinations,
so the invariants are asserted directly and against an independent model of
Cargo's rules.

Run via `make test`.
"""

import typing as typ
from pathlib import Path

from hypothesis import HealthCheck, given, settings

from tests.support.concordat_workspace import workspace_member_manifests
from tests.support.concordat_workspace_model import (
    WorkspaceSpec,
    expected_directories,
    is_under,
    literal_members,
    manifests,
    materialize,
    model_boundary,
    workspace_specs,
)

#: `deadline=None` because every example writes a real directory tree. The
#: shared runner's filesystem makes elapsed time track machine load rather than
#: the reading.
PROPERTY_SETTINGS: typ.Final[settings] = settings(
    suppress_health_check=[HealthCheck.function_scoped_fixture],
    max_examples=40,
    deadline=None,
)


def _assert_closed_under_members(result: set[str], spec: WorkspaceSpec) -> None:
    """Assert every path dependency of a returned crate is returned too."""
    is_boundary = model_boundary(spec)
    for manifest in result:
        directory = manifest[: -len("/Cargo.toml")]
        for target in spec.edges.get(directory, ()):
            if target in spec.present and not is_boundary(target):
                assert f"{target}/Cargo.toml" in result, (
                    f"{directory!r} depends on {target!r}, which was not followed"
                )


@PROPERTY_SETTINGS
@given(spec=workspace_specs())
def test_the_reading_matches_the_cargo_model(
    tmp_path: Path, spec: WorkspaceSpec
) -> None:
    """The returned manifests equal the independent closure model."""
    root = tmp_path / "workspace"
    materialize(root, spec)
    expected = manifests(expected_directories(spec))
    actual = workspace_member_manifests(root)
    assert actual == expected, (
        f"workspace {spec} resolved to {actual}, but Cargo's rules give {expected}"
    )


@PROPERTY_SETTINGS
@given(spec=workspace_specs())
def test_returned_manifests_are_sorted_and_repository_relative(
    tmp_path: Path, spec: WorkspaceSpec
) -> None:
    """Every result is a sorted tuple of relative crate manifests."""
    root = tmp_path / "workspace"
    materialize(root, spec)
    result = workspace_member_manifests(root)
    assert list(result) == sorted(set(result)), (
        f"the result {result} must be sorted and free of duplicates"
    )
    for manifest in result:
        assert manifest.endswith("/Cargo.toml"), (
            f"the result {manifest!r} is not a crate manifest"
        )
        assert not manifest.startswith("/"), (
            f"the result {manifest!r} is not repository-relative"
        )
        assert ".." not in manifest.split("/"), (
            f"the result {manifest!r} escapes the repository"
        )
        directory = manifest[: -len("/Cargo.toml")]
        assert directory in spec.present, (
            f"the result names {directory!r}, which was not built"
        )


@PROPERTY_SETTINGS
@given(spec=workspace_specs())
def test_a_literal_member_survives_exclude_and_its_deps_are_followed(
    tmp_path: Path, spec: WorkspaceSpec
) -> None:
    """A literal member is returned even when excluded, and closed over paths."""
    root = tmp_path / "workspace"
    materialize(root, spec)
    result = set(workspace_member_manifests(root))
    for directory in literal_members(spec):
        assert f"{directory}/Cargo.toml" in result, (
            f"literal member {directory!r} was dropped by {spec.exclude}"
        )
    _assert_closed_under_members(result, spec)
    _assert_root_dependencies_followed(result, spec)


def _assert_root_dependencies_followed(result: set[str], spec: WorkspaceSpec) -> None:
    """Assert the root package's eligible path dependencies are returned."""
    is_boundary = model_boundary(spec)
    if not spec.has_root_package:
        return
    for target in spec.root_dependencies:
        if target in spec.present and not is_boundary(target):
            assert f"{target}/Cargo.toml" in result, (
                f"the root package depends on {target!r}, which was not followed"
            )


@PROPERTY_SETTINGS
@given(spec=workspace_specs())
def test_no_excluded_non_literal_crate_is_returned(
    tmp_path: Path, spec: WorkspaceSpec
) -> None:
    """`exclude` is a boundary unless a literal member names the crate."""
    root = tmp_path / "workspace"
    materialize(root, spec)
    result = set(workspace_member_manifests(root))
    literal = literal_members(spec)
    for directory in spec.present:
        if directory in literal:
            continue
        if any(is_under(directory, entry) for entry in spec.exclude):
            assert f"{directory}/Cargo.toml" not in result, (
                f"excluded crate {directory!r} was returned from {result}"
            )
