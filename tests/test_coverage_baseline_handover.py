"""Hold the coverage baseline's hand-over between coverage-main.yml's jobs.

The measuring job cannot write the cache store the Ubicloud pull-request lane
reads, so it hands its figures to ``coverage-baseline``, which saves them.
"""

import typing as typ

if typ.TYPE_CHECKING:  # pragma: no cover - typing only
    from tests.support.workflows import WorkflowDocument


def _input_of(job: object, action: str, name: str) -> object:
    """Return input `name` of the step in `job` that uses `action`.

    Parameters
    ----------
    job
        A parsed job mapping.
    action
        The action path (without its ref) the step uses.
    name
        The input to read.

    Returns
    -------
    object
        The input's value, or None when no such step or input exists.
    """
    steps = job.get("steps", []) if isinstance(job, dict) else []
    for step in steps:
        if str(step.get("uses", "")).partition("@")[0].endswith(action):
            return (step.get("with") or {}).get(name)
    return None


def test_the_baseline_handover_is_wired(
    documents: dict[str, WorkflowDocument],
) -> None:
    """Break if the baseline job stops waiting for, or reading, the handover.

    Parameters
    ----------
    documents
        This repository's workflows, parsed once for the session.
    """
    jobs = documents["coverage-main.yml"]["jobs"]
    assert isinstance(jobs, dict), "coverage-main.yml has no jobs"
    assert jobs["coverage-baseline"].get("needs") == "coverage-upload", (
        "coverage-baseline must need coverage-upload"
    )
    uploaded = _input_of(
        jobs["coverage-upload"], "generate-coverage", "baseline-artefact-name"
    )
    downloaded = _input_of(
        jobs["coverage-baseline"], "publish-coverage-baseline", "artefact-name"
    )
    assert uploaded, "coverage-upload hands no baseline artefact over"
    assert uploaded == downloaded, f"handed over {uploaded!r}, read {downloaded!r}"
