"""Contracts that each event runs the test suites once, under coverage.

`make test` runs the format check, Clippy, nextest over the workspace with
``--all-features``, the Rust doctests, pytest, and the Python doctests. The
smoke workflow used to run it on every pull request and push, beside a
coverage run of the same suites: the smoke workflow's coverage step on a pull
request, and ``coverage-main.yml`` on a push. The format check and Clippy
already run as `make check-fmt` and `make lint` in the same job. Only the two
doctest runs were unique, so CI now runs `make test-doc` instead.

These tests hold the premises of that split:

- the smoke workflow runs `make test-doc`, unconditionally, in `lint-test`,
  and no command that repeats a suite coverage already runs;
- `test-doc` runs the two doctest commands and nothing else, and depends on
  `build` alone, since any other prerequisite would run first;
- both coverage steps run nextest with the doctests left off, so `test-doc`
  is not itself a repeat;
- no crate declares a feature, explicitly or through an optional
  dependency, which is what makes `make test`'s ``--all-features`` the same
  selection as the coverage run's default. A crate that gains features
  reopens that question, so this fails first.
"""

import pathlib
import re
import tomllib
import typing as typ

import pytest

from tests.support.assertions import assert_with_context
from tests.support.workflows import load_workflow, workflow_jobs, workflow_steps

if typ.TYPE_CHECKING:
    from collections import abc as cabc

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = REPOSITORY_ROOT / ".github" / "workflows"
COVERAGE_ACTION = "leynos/shared-actions/.github/actions/generate-coverage@"
DOCTEST_COMMAND = "make test-doc"
#: A command that runs a suite the coverage step already runs.
#: Variable assignments and options may precede the target (`make -j2 test`).
REPEATED_SUITE = re.compile(
    r"\bmake\s+((?:\S+=\S+|-\S+)\s+)*test(-ci|-quick)?(?![-\w])"
    r"|\bnextest\s+run\b|\bcargo\s+test\b|\bpytest\b"
)
TEST_DOC_RECIPE = [
    (
        'RUSTDOCFLAGS="$(RUSTDOC_FLAGS)" RUSTFLAGS="$(RUST_FLAGS)" '
        "$(CARGO_BUILD_ENV) $(CARGO) test $(TEST_FLAGS) --doc $(BUILD_JOBS)"
    ),
    "$(RESOLVE_VENV_PYTHON); \\",
    '"$$VENV_PYTHON" -m pytest -v --doctest-modules $(PY_DOCTEST_PATHS)',
]
COVERAGE_LANES = ("smoke.yml", "coverage-main.yml")
#: The Python scope both lanes measure. SlipCover otherwise takes every
#: importable file, `tests/` included, and the df12 lint's multi-line assertion
#: messages then read as uncovered until an assertion fails: a test-heavy pull
#: request moved the ratchet with no change to product code (#157).
EXPECTED_PYTHON_SOURCE = "python/stilyagi"
#: The inputs allowed to differ between the lanes. Each decides where a report
#: or the baseline goes rather than what is measured, so none of them can make
#: the ratchet compare two builds: the publisher owns the artefact and the
#: baseline, and the pull-request lane deliberately publishes neither.
LANE_SPECIFIC_INPUTS = frozenset({
    "publish-artefact",
    "publish-baseline",
    "baseline-artefact-name",
})


def _steps(workflow: str) -> list[dict[str, object]]:
    """Return every step of one repository workflow."""
    text = (WORKFLOWS / workflow).read_text(encoding="utf-8")
    return workflow_steps(load_workflow(text))


def _recipe(target: str) -> list[str]:
    """Return one Makefile target's recipe lines, without their tab."""
    lines = (REPOSITORY_ROOT / "Makefile").read_text(encoding="utf-8").splitlines()
    starts = [i for i, line in enumerate(lines) if line.startswith(f"{target}:")]
    assert_with_context(len(starts) == 1, f"expected one {target} target")
    recipe = []
    for line in lines[starts[0] + 1 :]:
        if not line.startswith("\t"):
            break
        recipe.append(line[1:])
    return recipe


def _job_steps(workflow: str, job: str) -> list[dict[str, object]]:
    """Return the steps of one job in one repository workflow."""
    text = (WORKFLOWS / workflow).read_text(encoding="utf-8")
    jobs = workflow_jobs(load_workflow(text))
    steps = jobs[job].get("steps")
    assert_with_context(isinstance(steps, list), f"expected steps in {job}")
    return [step for step in typ.cast("list[object]", steps) if isinstance(step, dict)]


def _prerequisites(target: str) -> list[str]:
    """Return one Makefile target's prerequisites, in order."""
    lines = (REPOSITORY_ROOT / "Makefile").read_text(encoding="utf-8").splitlines()
    headers = [line for line in lines if line.startswith(f"{target}:")]
    assert_with_context(len(headers) == 1, f"expected one {target} target")
    return headers[0].removeprefix(f"{target}:").split("##")[0].split()


def test_smoke_runs_the_doctests_and_no_repeated_suite() -> None:
    """Require `make test-doc`, unguarded, and refuse every repeated suite."""
    steps = _steps("smoke.yml")
    repeated = [
        command
        for command in (str(step.get("run", "")).strip() for step in steps)
        if command != DOCTEST_COMMAND and REPEATED_SUITE.search(command)
    ]
    assert_with_context(not repeated, f"smoke.yml repeats a suite: {repeated!r}")

    doctest_steps = [
        step
        for step in _job_steps("smoke.yml", "lint-test")
        if step.get("run") == DOCTEST_COMMAND
    ]
    assert_with_context(
        len(doctest_steps) == 1, "expected one `make test-doc` step in lint-test"
    )
    assert_with_context(
        "if" not in doctest_steps[0], "the doctest step must run on every event"
    )


def test_test_doc_runs_only_the_doctests() -> None:
    """Hold the recipe to the two doctest commands and its two prerequisites.

    A prerequisite runs before the recipe, so `test` or `test-ci` there would
    bring the whole suite back without changing a recipe line. The preflight
    and `build` are the only ones allowed.
    """
    assert_with_context(
        _recipe("test-doc") == TEST_DOC_RECIPE,
        "test-doc must run the Rust and Python doctests and nothing else",
    )
    assert_with_context(
        _prerequisites("test-doc") == ["check-build-tools", "build"],
        "test-doc may depend only on the build-tools preflight and build, "
        f"got {_prerequisites('test-doc')}",
    )


def _coverage_inputs() -> dict[str, dict[str, object]]:
    """Return each lane's measuring coverage step, keyed by workflow file.

    A build-only step compiles for the compiler cache and measures nothing, so
    it is not the step whose selection the ratchet compares and is skipped.
    A lane declaring a number of measuring coverage steps other than one fails
    the reading, since the ratchet would then compare a selection this function
    cannot know.

    Returns
    -------
    dict[str, dict[str, object]]
        One entry per lane, mapping the workflow file to the step's ``with:``
        block.
    """
    lanes: dict[str, dict[str, object]] = {}
    for workflow in COVERAGE_LANES:
        found = [
            step
            for step in _steps(workflow)
            if str(step.get("uses", "")).startswith(COVERAGE_ACTION)
            and typ.cast("dict[str, object]", step.get("with") or {}).get("build-only")
            != "true"
        ]
        assert_with_context(
            len(found) == 1,
            f"{workflow}: expected one measuring coverage step, found {found!r}",
        )
        inputs = found[0].get("with")
        assert_with_context(
            isinstance(inputs, dict), f"{workflow}: expected the step to carry inputs"
        )
        lanes[workflow] = typ.cast("dict[str, object]", inputs)
    return lanes


def test_coverage_runs_nextest_without_the_doctests() -> None:
    """Keep both coverage steps on nextest, with the doctests left to CI."""
    for workflow, inputs in _coverage_inputs().items():
        assert_with_context(
            inputs.get("use-cargo-nextest") == "true",
            f"{workflow}: coverage must run nextest",
        )
        assert_with_context(
            inputs.get("doctests", "false") == "false",
            f"{workflow}: coverage running doctests would repeat make test-doc",
        )


def test_every_coverage_lane_is_named() -> None:
    """Refuse a coverage-invoking workflow the parity reading does not cover.

    The reading is driven by a list of file names, so a third lane added
    without an entry here would measure whatever it liked while both parity
    assertions passed over the two they know.
    """
    invoking = {
        path.name
        for path in WORKFLOWS.iterdir()
        if path.suffix in {".yml", ".yaml"}
        and any(
            str(step.get("uses", "")).startswith(COVERAGE_ACTION)
            for step in _steps(path.name)
        )
    }
    assert_with_context(
        invoking == set(COVERAGE_LANES),
        f"coverage-invoking workflows {sorted(invoking)} differ from the "
        f"lanes the parity reading covers, {sorted(COVERAGE_LANES)}",
    )


def _assert_scope_entry_is_usable(workflow: str, entry: str) -> None:
    """Assert one scope entry satisfies the coverage action's own preconditions.

    The action passes `--source` through unchanged and refuses an entry that is
    empty, padded with whitespace, or outside the repository. Reading each entry
    exactly as SlipCover will avoids accepting a value the action rejects.
    """
    assert_with_context(
        entry and entry == entry.strip(),
        f"{workflow}: python-source entry {entry!r} is empty or padded, "
        "which the coverage action refuses",
    )
    assert_with_context(
        (REPOSITORY_ROOT / entry).is_dir(),
        f"{workflow}: python-source entry {entry!r} names no directory "
        "under the repository root",
    )


def _assert_lane_scope(workflow: str, inputs: dict[str, object]) -> None:
    """Assert one lane declares the expected, resolvable Python scope."""
    scope = inputs.get("python-source")
    assert_with_context(
        isinstance(scope, str) and scope.strip(),
        f"{workflow}: coverage must declare a python-source scope",
    )
    for entry in typ.cast("str", scope).split(","):
        _assert_scope_entry_is_usable(workflow, entry)
    assert_with_context(
        scope == EXPECTED_PYTHON_SOURCE,
        f"{workflow}: python-source must be {EXPECTED_PYTHON_SOURCE!r}, got {scope!r}",
    )


def _measured_inputs(inputs: dict[str, object]) -> dict[str, object]:
    """Return the inputs that decide what is measured, without the lane-specific."""
    return {
        key: value for key, value in inputs.items() if key not in LANE_SPECIFIC_INPUTS
    }


def _measured_differences(
    measured: dict[str, dict[str, object]],
) -> list[str]:
    """Return the measured-input names on which the two lanes disagree."""
    first, second = COVERAGE_LANES
    return sorted(
        key
        for key in measured[first].keys() | measured[second].keys()
        if measured[first].get(key) != measured[second].get(key)
    )


def test_coverage_lanes_measure_the_same_scope() -> None:
    """Hold both lanes to one Python scope, and to the same measured inputs.

    The ratchet compares this commit's report against the baseline the
    publisher wrote, so an input that decides *what* is measured has to agree
    across the lanes. A differing one makes the comparison report the
    difference between two runs instead of between two commits, and it does so
    without failing anything.
    """
    coverage_inputs = _coverage_inputs()
    for workflow, inputs in coverage_inputs.items():
        _assert_lane_scope(workflow, inputs)

    measured = {
        workflow: _measured_inputs(inputs)
        for workflow, inputs in coverage_inputs.items()
    }
    differences = _measured_differences(measured)
    first, second = COVERAGE_LANES
    assert_with_context(
        not differences,
        f"{first} and {second} measure different inputs: "
        + ", ".join(
            f"{key}: {measured[first].get(key)!r} vs {measured[second].get(key)!r}"
            for key in differences
        ),
    )


DEPENDENCY_TABLES = ("dependencies", "dev-dependencies", "build-dependencies")


def _optional_dependencies(manifest: cabc.Mapping[str, object]) -> list[str]:
    """Return the optional dependencies a manifest declares, target tables included.

    Cargo turns each optional dependency into an implicit feature, so a
    crate with one has features even without a `[features]` table.

    Returns
    -------
    list[str]
        The names of the optional dependencies, in table order.
    """
    tables = [manifest.get(name) for name in DEPENDENCY_TABLES]
    targets = manifest.get("target")
    if isinstance(targets, dict):
        tables.extend(
            platform.get(name)
            for platform in targets.values()
            if isinstance(platform, dict)
            for name in DEPENDENCY_TABLES
        )
    return [
        name
        for table in tables
        if isinstance(table, dict)
        for name, spec in table.items()
        if isinstance(spec, dict) and spec.get("optional") is True
    ]


def _declares_features(manifest: cabc.Mapping[str, object]) -> bool:
    """Report whether a manifest has explicit or implicit features."""
    return bool(manifest.get("features")) or bool(_optional_dependencies(manifest))


def test_no_crate_declares_features() -> None:
    """Refuse any feature, which would split all-features from default."""
    root = REPOSITORY_ROOT / "Cargo.toml"
    members = tomllib.loads(root.read_text(encoding="utf-8"))["workspace"]["members"]
    manifests = [root] + [
        manifest
        for pattern in members
        for manifest in REPOSITORY_ROOT.glob(f"{pattern}/Cargo.toml")
    ]
    assert_with_context(len(manifests) > 1, "expected workspace member manifests")
    with_features = [
        str(path.relative_to(REPOSITORY_ROOT))
        for path in manifests
        if _declares_features(tomllib.loads(path.read_text(encoding="utf-8")))
    ]
    assert_with_context(
        not with_features,
        f"{with_features} declare features; recheck make test against coverage",
    )


def test_an_optional_dependency_counts_as_a_feature() -> None:
    """Treat optional dependencies, in any dependency table, as features."""
    optional = {"optional": True, "version": "1"}
    manifests = [
        {"dependencies": {"serde": optional}},
        {"dev-dependencies": {"serde": optional}},
        {"target": {"cfg(unix)": {"dependencies": {"libc": optional}}}},
        {"features": {"extra": []}},
    ]
    assert_with_context(
        all(_declares_features(manifest) for manifest in manifests),
        "expected every optional dependency and feature table to count",
    )
    assert_with_context(
        not _declares_features({"dependencies": {"serde": {"version": "1"}}}),
        "a required dependency is not a feature",
    )


@pytest.mark.parametrize(
    ("command", "repeats"),
    [
        ("make test", True),
        ("make -j2 test", True),
        ("make test-ci", True),
        ("make TEST_FLAGS=--lib test-quick", True),
        ("uv run pytest -q", True),
        ("make test-doc", False),
        ("make test-workflow-contracts", False),
    ],
)
def test_the_repeated_suite_pattern(command: str, *, repeats: bool) -> None:
    """Recognize every spelling of a repeated suite, and nothing longer."""
    assert_with_context(
        bool(REPEATED_SUITE.search(command)) is repeats, f"misread {command!r}"
    )
