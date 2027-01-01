"""Hold every Ubicloud lane to a stated ceiling.

An Ubicloud runner is a self-hosted just-in-time runner that GitHub's six-hour
cap does not bound, so a job that can land on one states its own
`timeout-minutes`. Concordat's `ubicloud-runner-toggle` rule reads the runner
expressions themselves.
"""

import typing as typ

import pytest

from tests.support.workflows import WorkflowDocument, load_workflow

#: Every job that can land on Ubicloud: workflow, job and the ceiling it states
#: in minutes. The inventory is exact, so a new Ubicloud lane without a ceiling,
#: or a ceiling changed, fails until reviewed.
PLACEMENTS: typ.Final = (
    ("build-wheels.yml", "build-linux", "60"),
    ("coverage-main.yml", "coverage-baseline", "15"),
    ("coverage-main.yml", "coverage-warmup", "100"),
    ("smoke.yml", "lint-test", "100"),
)


def _job_mappings(document: WorkflowDocument) -> list[tuple[str, dict[object, object]]]:
    """Return a workflow's jobs that are mappings, with their identifiers.

    Parameters
    ----------
    document
        A parsed workflow.

    Returns
    -------
    list[tuple[str, dict[object, object]]]
        Job identifier and job mapping, in file order; empty when the
        workflow has no `jobs` mapping.
    """
    jobs = document.get("jobs")
    if not isinstance(jobs, dict):
        return []
    return [(str(job_id), job) for job_id, job in jobs.items() if isinstance(job, dict)]


def names_ubicloud(job: dict[object, object]) -> bool:
    """Return whether a job can run on an Ubicloud runner, however it says so.

    Parameters
    ----------
    job
        A parsed job mapping.

    Returns
    -------
    bool
        True when its `runs-on` names Ubicloud, or reads a matrix value
        (`${{ matrix.runner }}`) while its `strategy` names Ubicloud, so an
        indirect placement is inventoried and then rejected by the judgement
        rather than skipped.
    """
    runs_on = str(job.get("runs-on", ""))
    return "ubicloud" in runs_on or (
        "matrix." in runs_on and "ubicloud" in str(job.get("strategy", ""))
    )


def placed_jobs(
    documents: dict[str, WorkflowDocument],
) -> list[tuple[str, str, object, object]]:
    """Return every job whose `runs-on` names Ubicloud.

    Parameters
    ----------
    documents
        Parsed workflows keyed by file name.

    Returns
    -------
    list[tuple[str, str, object, object]]
        Workflow, job, `runs-on` value and the `timeout-minutes` it states
        (None when it states none), in file and job order.
    """
    return [
        (name, job_id, job.get("runs-on"), job.get("timeout-minutes"))
        for name, document in sorted(documents.items())
        for job_id, job in _job_mappings(document)
        if names_ubicloud(job)
    ]


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("    timeout-minutes: 30\n", "30"),
        ("", None),
        ("    timeout-minutes: thirty\n", "thirty"),
    ],
    ids=["stated", "missing", "a-string"],
)
def test_a_ceiling_is_read_as_the_file_states_it(key: str, expected: object) -> None:
    """Read the ceiling verbatim, so a wrong one cannot pass the inventory.

    Parameters
    ----------
    key
        The `timeout-minutes` line a constructed job carries, or nothing.
    expected
        What the inventory must report for it.
    """
    text = f"jobs:\n  lane:\n    runs-on: ubicloud-standard-2\n{key}"
    placed = placed_jobs({"x.yml": load_workflow(text)})
    assert placed == [("x.yml", "lane", "ubicloud-standard-2", expected)], (
        f"read {placed}"
    )


def test_a_hosted_job_is_not_inventoried() -> None:
    """Leave a hosted lane outside the inventory, since it needs no ceiling."""
    document = load_workflow("jobs:\n  lane:\n    runs-on: ubuntu-latest\n")
    placed = placed_jobs({"x.yml": document})
    assert not placed, f"a hosted job was inventoried: {placed}"


def test_every_ubicloud_lane_states_a_ceiling(
    documents: dict[str, WorkflowDocument],
) -> None:
    """Find exactly the inventoried jobs, each with its ceiling.

    The reader loads every scalar as a string, so a ceiling is compared as the
    text the file states.

    Parameters
    ----------
    documents
        This repository's workflows, parsed once for the session.
    """
    found = [(name, job, ceiling) for name, job, _, ceiling in placed_jobs(documents)]
    assert found == list(PLACEMENTS), f"found {found}, expected {PLACEMENTS}"


def test_an_indirect_ubicloud_runner_is_inventoried() -> None:
    """Inventory a runner named through the matrix, so it needs a ceiling."""
    text = (
        "jobs:\n  lane:\n    runs-on: ${{ matrix.runner }}\n"
        "    strategy:\n      matrix:\n        runner: [ubicloud-standard-2]\n"
    )
    placed = placed_jobs({"x.yml": load_workflow(text)})
    assert len(placed) == 1, f"the matrix runner was not inventoried: {placed}"
