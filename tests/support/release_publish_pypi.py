"""The harness that runs ``draft-release`` and then ``publish-pypi``.

A tag's PyPI publication is two jobs in sequence: ``draft-release`` creates or
reuses the Release, retains the build, and verifies what both destinations
hold; ``publish-pypi`` fetches the index and stages the upload set. Two test
modules drive that sequence, so the mechanism lives here and what a test
asserts about the result stays with the test.
"""

import typing as typ

from tests.support.release_steps import run_bash, run_job_steps
from tests.support.release_workflow import workflow_job
from tests.support.release_workspace import (
    DRAFT_STEPS,
    PUBLISH_STEPS,
    Workspace,
    release_document,
    release_script,
)

if typ.TYPE_CHECKING:
    import subprocess


def run_publish(
    workspace: Workspace, *, creates: bool = False
) -> subprocess.CompletedProcess[str]:
    """Run ``draft-release`` and then ``publish-pypi``, as a release does.

    The tag's release is created or reused first, its build retained and its
    assets snapshotted, and only then is the index fetched and the upload set
    decided. Later steps consume what the earlier ones wrote, so they cannot
    be reordered or run in isolation.

    Parameters
    ----------
    workspace
        The working directory and scripted destinations.
    creates
        Whether this is the tag's first run. The fake ``gh`` answers ``release
        view`` successfully whatever its state, so the absence the create step
        acts on is scripted for that step alone.

    Returns
    -------
    subprocess.CompletedProcess[str]
        The first step that failed, or the last step to run when all passed.
    """
    work, fake, _publish = workspace
    document = release_document()
    steps = DRAFT_STEPS
    if creates:
        completed = run_bash(
            release_script("draft-release", DRAFT_STEPS[0]),
            work,
            environ=fake.environ(FAKE_RELEASE_VIEW_STATUS="1", IS_PRERELEASE="false"),
        )
        if completed.returncode != 0:
            return completed
        steps = DRAFT_STEPS[1:]
    completed = run_job_steps(
        workflow_job(document, "draft-release"),
        steps,
        work,
        environ=fake.environ(),
    )
    if completed.returncode != 0:
        return completed
    return run_job_steps(
        workflow_job(document, "publish-pypi"),
        PUBLISH_STEPS,
        work,
        environ=fake.environ(),
    )


__all__ = ["run_publish"]
