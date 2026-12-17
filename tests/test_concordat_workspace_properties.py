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

import dataclasses
import os
import shutil
import typing as typ
from pathlib import Path

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from tests.support.concordat_workspace import workspace_member_manifests

if typ.TYPE_CHECKING:
    import collections.abc as cabc

#: The candidate crate directories a drawn workspace may contain. `a` and `ab`
#: share a string prefix, so a prefix test that is not component-wise is caught.
CANDIDATE_DIRS: typ.Final[tuple[str, ...]] = (
    "crates/a",
    "crates/ab",
    "extra",
    "vendor/gamma",
)

#: The glob patterns a drawn `members` list may carry.
CANDIDATE_GLOBS: typ.Final[tuple[str, ...]] = ("crates/*", "vendor/*")

#: The spellings Cargo accepts for one excluded directory.
EXCLUDE_SPELLINGS: typ.Final[tuple[str, ...]] = (
    "{entry}",
    "./{entry}",
    "{entry}/",
    "./{entry}/",
)

#: The root package's member marker in the closure model.
ROOT_NODE: typ.Final[str] = "<workspace-root>"


@dataclasses.dataclass(frozen=True, slots=True)
class WorkspaceSpec:
    """One drawn workspace, in terms of Cargo's inputs rather than files.

    Attributes
    ----------
    present:
        The crate directories the workspace contains.
    members:
        The literal entries and globs the `members` list names.
    exclude:
        The `exclude` entries, with their drawn spellings.
    edges:
        Each crate directory's in-workspace path dependencies.
    root_dependencies:
        The root package's path dependencies; empty when the root is not a
        package.
    has_root_package:
        Whether the root manifest also carries `[package]`.
    """

    present: tuple[str, ...]
    members: tuple[str, ...]
    exclude: tuple[str, ...]
    edges: dict[str, tuple[str, ...]]
    root_dependencies: tuple[str, ...]
    has_root_package: bool


def _directory_parts(entry: str) -> tuple[str, ...]:
    """Return the path components of an exclude or manifest directory."""
    return tuple(part for part in entry.split("/") if part not in {"", "."})


def _is_under(directory: str, prefix: str) -> bool:
    """Return whether *directory* equals or lies beneath *prefix* by component."""
    prefix_parts = _directory_parts(prefix)
    if not prefix_parts:
        return False
    directory_parts = _directory_parts(directory)
    return directory_parts[: len(prefix_parts)] == prefix_parts


def _literal_members(spec: WorkspaceSpec) -> set[str]:
    """Return the present crate directories `members` names literally."""
    return {
        entry for entry in spec.members if "*" not in entry and entry in spec.present
    }


def _glob_dirs(spec: WorkspaceSpec) -> set[str]:
    """Return the present crate directories the drawn globs match."""
    matched: set[str] = set()
    for pattern in spec.members:
        if not pattern.endswith("/*"):
            continue
        parent = pattern[: -len("/*")]
        matched.update(
            directory
            for directory in spec.present
            if directory.rsplit("/", 1)[0] == parent
        )
    return matched


def _model_boundary(spec: WorkspaceSpec) -> cabc.Callable[[str], bool]:
    """Return the model's `exclude` boundary, which spares literal members."""
    literal = _literal_members(spec)

    def is_boundary(directory: str) -> bool:
        if directory in literal:
            return False
        return any(_is_under(directory, entry) for entry in spec.exclude)

    return is_boundary


def _expected_directories(spec: WorkspaceSpec) -> set[str]:
    """Return the crate directories an independent model of Cargo would include.

    Literal members are kept even when `exclude` names them; glob matches
    beneath an excluded prefix are dropped unless literal; the closure follows
    path dependencies from the root package and every retained crate, stopping
    at an excluded non-literal crate.

    Returns
    -------
    set[str]
        The crate directories the model admits.
    """
    is_boundary = _model_boundary(spec)
    seeds = _literal_members(spec) | {
        directory for directory in _glob_dirs(spec) if not is_boundary(directory)
    }
    frontier = set(seeds)
    if spec.has_root_package:
        frontier.add(ROOT_NODE)
    reached: set[str] = set()
    while frontier:
        node = frontier.pop()
        targets = (
            spec.root_dependencies if node == ROOT_NODE else spec.edges.get(node, ())
        )
        for target in targets:
            if target not in spec.present or is_boundary(target):
                continue
            if target in seeds or target in reached:
                continue
            reached.add(target)
            frontier.add(target)
    return seeds | reached


def _write_crate(root: Path, directory: str, targets: tuple[str, ...]) -> None:
    """Write one crate manifest whose path dependencies name *targets*."""
    crate = root / directory
    crate.mkdir(parents=True, exist_ok=True)
    lines = [
        "[package]",
        f'name = "{directory.rsplit("/", 1)[-1]}"',
        'version = "0.0.0"',
    ]
    if targets:
        lines.extend(("", "[dependencies]"))
        for index, target in enumerate(targets):
            relative = os.path.relpath(root / target, crate).replace(os.sep, "/")
            lines.append(f'dep{index} = {{ path = "{relative}" }}')
    (crate / "Cargo.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _materialize(root: Path, spec: WorkspaceSpec) -> None:
    """Write the drawn workspace under *root*, replacing any previous tree."""
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    for directory in spec.present:
        _write_crate(root, directory, spec.edges.get(directory, ()))
    lines: list[str] = []
    if spec.has_root_package:
        lines += ["[package]", 'name = "root"', 'version = "0.0.0"', ""]
    lines.append("[workspace]")
    lines.append(f"members = {_toml_list(spec.members)}")
    if spec.exclude:
        lines.append(f"exclude = {_toml_list(spec.exclude)}")
    if spec.has_root_package and spec.root_dependencies:
        lines += ["", "[dependencies]"]
        for index, target in enumerate(spec.root_dependencies):
            lines.append(f'dep{index} = {{ path = "{target}" }}')
    (root / "Cargo.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")


def _toml_list(entries: tuple[str, ...]) -> str:
    """Return a tuple of strings as a TOML array literal."""
    return "[" + ", ".join(f'"{entry}"' for entry in entries) + "]"


def _drawn_members(present: tuple[str, ...], draw: st.DrawFn) -> tuple[str, ...]:
    """Draw the `members` list: literal entries drawn from *present*, and globs."""
    literal = tuple(
        sorted(
            draw(
                st.sets(
                    st.sampled_from(present),
                    max_size=len(present),
                )
            )
        )
    )
    globs = tuple(sorted(draw(st.sets(st.sampled_from(CANDIDATE_GLOBS), max_size=2))))
    return (*globs, *literal)


def _drawn_excludes(present: tuple[str, ...], draw: st.DrawFn) -> tuple[str, ...]:
    """Draw `exclude` entries over the crates and their directories."""
    parents = {directory.rsplit("/", 1)[0] for directory in present if "/" in directory}
    exclude_pool = tuple(sorted(set(present) | parents))
    chosen = draw(st.sets(st.sampled_from(exclude_pool), max_size=len(exclude_pool)))
    return tuple(
        draw(st.sampled_from(EXCLUDE_SPELLINGS)).format(entry=entry)
        for entry in sorted(chosen)
    )


def _drawn_edges(
    present: tuple[str, ...], draw: st.DrawFn
) -> dict[str, tuple[str, ...]]:
    """Draw a bounded directed graph of path dependencies among *present*."""
    possible_edges = tuple(
        (source, target) for source in present for target in present if source != target
    )
    chosen: set[tuple[str, str]] = (
        draw(st.sets(st.sampled_from(possible_edges), max_size=4))
        if possible_edges
        else set()
    )
    edges: dict[str, tuple[str, ...]] = dict.fromkeys(present, ())
    for source, target in sorted(chosen):
        edges[source] = (*edges[source], target)
    return edges


@st.composite
def _workspace_specs(draw: st.DrawFn) -> WorkspaceSpec:
    """Draw one small workspace with literal members, globs and excludes."""
    present = tuple(sorted(draw(st.sets(st.sampled_from(CANDIDATE_DIRS), min_size=1))))
    members = _drawn_members(present, draw)
    excludes = _drawn_excludes(present, draw)
    edges = _drawn_edges(present, draw)
    has_root_package = draw(st.booleans())
    root_dependencies = (
        tuple(sorted(draw(st.sets(st.sampled_from(present), max_size=2))))
        if has_root_package
        else ()
    )
    return WorkspaceSpec(
        present=present,
        members=members,
        exclude=excludes,
        edges=edges,
        root_dependencies=root_dependencies,
        has_root_package=has_root_package,
    )


def _manifests(directories: set[str]) -> tuple[str, ...]:
    """Return sorted repository-relative manifests for crate directories."""
    return tuple(sorted(f"{directory}/Cargo.toml" for directory in directories))


def _assert_closed_under_members(result: set[str], spec: WorkspaceSpec) -> None:
    """Assert every path dependency of a returned crate is returned too."""
    is_boundary = _model_boundary(spec)
    for manifest in result:
        directory = manifest[: -len("/Cargo.toml")]
        for target in spec.edges.get(directory, ()):
            if target in spec.present and not is_boundary(target):
                assert f"{target}/Cargo.toml" in result, (
                    f"{directory!r} depends on {target!r}, which was not followed"
                )


# `deadline=None` because every example writes a real directory tree. The
# shared runner's filesystem makes elapsed time track machine load rather than
# the reading.
@settings(
    suppress_health_check=[HealthCheck.function_scoped_fixture],
    max_examples=40,
    deadline=None,
)
@given(spec=_workspace_specs())
def test_the_reading_matches_the_cargo_model(
    tmp_path: Path, spec: WorkspaceSpec
) -> None:
    """The returned manifests equal the independent closure model."""
    root = tmp_path / "workspace"
    _materialize(root, spec)
    expected = _manifests(_expected_directories(spec))
    actual = workspace_member_manifests(root)
    assert actual == expected, (
        f"workspace {spec} resolved to {actual}, but Cargo's rules give {expected}"
    )


@settings(
    suppress_health_check=[HealthCheck.function_scoped_fixture],
    max_examples=40,
    deadline=None,
)
@given(spec=_workspace_specs())
def test_returned_manifests_are_sorted_and_repository_relative(
    tmp_path: Path, spec: WorkspaceSpec
) -> None:
    """Every result is a sorted tuple of relative crate manifests."""
    root = tmp_path / "workspace"
    _materialize(root, spec)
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


@settings(
    suppress_health_check=[HealthCheck.function_scoped_fixture],
    max_examples=40,
    deadline=None,
)
@given(spec=_workspace_specs())
def test_a_literal_member_survives_exclude_and_its_deps_are_followed(
    tmp_path: Path, spec: WorkspaceSpec
) -> None:
    """A literal member is returned even when excluded, and closed over paths."""
    root = tmp_path / "workspace"
    _materialize(root, spec)
    result = set(workspace_member_manifests(root))
    for directory in _literal_members(spec):
        assert f"{directory}/Cargo.toml" in result, (
            f"literal member {directory!r} was dropped by {spec.exclude}"
        )
    _assert_closed_under_members(result, spec)
    is_boundary = _model_boundary(spec)
    if spec.has_root_package:
        for target in spec.root_dependencies:
            if target in spec.present and not is_boundary(target):
                assert f"{target}/Cargo.toml" in result, (
                    f"the root package depends on {target!r}, which was not followed"
                )


@settings(
    suppress_health_check=[HealthCheck.function_scoped_fixture],
    max_examples=40,
    deadline=None,
)
@given(spec=_workspace_specs())
def test_no_excluded_non_literal_crate_is_returned(
    tmp_path: Path, spec: WorkspaceSpec
) -> None:
    """`exclude` is a boundary unless a literal member names the crate."""
    root = tmp_path / "workspace"
    _materialize(root, spec)
    result = set(workspace_member_manifests(root))
    literal = _literal_members(spec)
    for directory in spec.present:
        if directory in literal:
            continue
        if any(_is_under(directory, entry) for entry in spec.exclude):
            assert f"{directory}/Cargo.toml" not in result, (
                f"excluded crate {directory!r} was returned from {result}"
            )
