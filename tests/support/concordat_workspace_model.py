"""A drawn workspace and an independent model of Cargo's member rules.

`tests/test_concordat_workspace_properties.py` checks the workspace reading
against an independent model of what Cargo includes. The model and the
generated workspaces lived in the test module until it crossed the 400-line
ceiling, so they are split out here: this module draws a workspace, writes it
as a real Cargo tree, and computes the model's member set without consulting
the production reading.

Run via `make test`.
"""

import dataclasses
import os
import shutil
import typing as typ

from hypothesis import strategies as st

if typ.TYPE_CHECKING:
    import collections.abc as cabc
    from pathlib import Path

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


def directory_parts(entry: str) -> tuple[str, ...]:
    """Return the path components of an exclude or manifest directory."""
    return tuple(part for part in entry.split("/") if part not in {"", "."})


def is_under(directory: str, prefix: str) -> bool:
    """Return whether *directory* equals or lies beneath *prefix* by component."""
    prefix_parts = directory_parts(prefix)
    if not prefix_parts:
        return False
    directory_parts_value = directory_parts(directory)
    return directory_parts_value[: len(prefix_parts)] == prefix_parts


def literal_members(spec: WorkspaceSpec) -> set[str]:
    """Return the present crate directories `members` names literally."""
    return {
        entry for entry in spec.members if "*" not in entry and entry in spec.present
    }


def glob_dirs(spec: WorkspaceSpec) -> set[str]:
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


def model_boundary(spec: WorkspaceSpec) -> cabc.Callable[[str], bool]:
    """Return the model's `exclude` boundary, which spares literal members."""
    literal = literal_members(spec)

    def is_boundary(directory: str) -> bool:
        """Return whether directory is excluded and not a literal member."""
        if directory in literal:
            return False
        return any(is_under(directory, entry) for entry in spec.exclude)

    return is_boundary


def model_seeds(
    spec: WorkspaceSpec, is_boundary: cabc.Callable[[str], bool]
) -> set[str]:
    """Return the directories a model's `members` list seeds."""
    return literal_members(spec) | {
        directory for directory in glob_dirs(spec) if not is_boundary(directory)
    }


def model_targets(spec: WorkspaceSpec, node: str) -> tuple[str, ...]:
    """Return the path dependencies one frontier node declares."""
    if node == ROOT_NODE:
        return spec.root_dependencies
    return spec.edges.get(node, ())


def admits(
    spec: WorkspaceSpec,
    is_boundary: cabc.Callable[[str], bool],
    target: str,
    seen: set[str],
) -> bool:
    """Return whether the model may traverse from *target*."""
    if target not in spec.present or target in seen:
        return False
    return not is_boundary(target)


def model_closure(
    spec: WorkspaceSpec, seeds: set[str], is_boundary: cabc.Callable[[str], bool]
) -> set[str]:
    """Return the crate directories the model reaches by path from *seeds*."""
    seen = set(seeds)
    frontier = set(seeds) | ({ROOT_NODE} if spec.has_root_package else set())
    while frontier:
        for target in model_targets(spec, frontier.pop()):
            if admits(spec, is_boundary, target, seen):
                seen.add(target)
                frontier.add(target)
    return seen


def expected_directories(spec: WorkspaceSpec) -> set[str]:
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
    is_boundary = model_boundary(spec)
    return model_closure(spec, model_seeds(spec, is_boundary), is_boundary)


def write_crate(root: Path, directory: str, targets: tuple[str, ...]) -> None:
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


def _toml_list(entries: tuple[str, ...]) -> str:
    """Return a tuple of strings as a TOML array literal."""
    return "[" + ", ".join(f'"{entry}"' for entry in entries) + "]"


def materialize(root: Path, spec: WorkspaceSpec) -> None:
    """Write the drawn workspace under *root*, replacing any previous tree."""
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True)
    for directory in spec.present:
        write_crate(root, directory, spec.edges.get(directory, ()))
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
def workspace_specs(draw: st.DrawFn) -> WorkspaceSpec:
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


def manifests(directories: set[str]) -> tuple[str, ...]:
    """Return sorted repository-relative manifests for crate directories."""
    return tuple(sorted(f"{directory}/Cargo.toml" for directory in directories))
