"""Hold the build's runtime proofs to the architectures it publishes.

The Linux aarch64 wheel is cross-built, so a successful compile does not show
that the published bytes load on the architecture their name claims. The verify
job therefore stages the one aarch64 wheel and imports it in an arm64 container
under QEMU. These contracts read the checked-in workflow, and the staging step
is executed over a mixed wheel set: the container must never see another
platform's wheel, which pip would refuse before the import.
"""

import re
import typing as typ

import pytest

from tests.support.release_steps import requires_bash, run_bash
from tests.support.release_workflow import (
    BUILD_WHEELS_WORKFLOW,
    step,
    step_script,
    workflow_job,
)
from tests.support.workflow_documents import WORKFLOWS_DIRECTORY
from tests.support.workflows import load_workflow

if typ.TYPE_CHECKING:
    import pathlib

    from tests.support.workflows import WorkflowDocument

DOCUMENT: typ.Final[WorkflowDocument] = load_workflow(
    (WORKFLOWS_DIRECTORY / BUILD_WHEELS_WORKFLOW).read_text(encoding="utf-8")
)

_FULL_SHA = re.compile(r"@[0-9a-f]{40}$")

#: Every wheel the verify job downloads into one directory.
_WHEELS: typ.Final = (
    "stilyagi-0.2.0-cp314-cp314-manylinux_2_28_x86_64.whl",
    "stilyagi-0.2.0-cp314-cp314-manylinux_2_28_aarch64.whl",
    "stilyagi-0.2.0-cp314-cp314-macosx_11_0_arm64.whl",
    "stilyagi-0.2.0-cp314-cp314-macosx_10_12_x86_64.whl",
    "stilyagi-0.2.0-cp314-cp314-win_amd64.whl",
)


def _job() -> dict[str, object]:
    """Return the verify job the aarch64 proof belongs to."""
    return workflow_job(DOCUMENT, "verify-wheel-install")


def test_the_aarch64_wheel_is_smoked_under_emulation() -> None:
    """A cross-built wheel is imported on the architecture it names.

    This is a shape contract only: the emulated run itself is exercised by
    the hosted workflow, not here.
    """
    job = _job()
    setup = step(job, "Set up QEMU for the aarch64 wheel")
    uses = str(setup.get("uses", ""))
    assert uses.startswith("docker/setup-qemu-action@"), uses
    assert _FULL_SHA.search(uses), uses
    assert setup.get("with") == {"platforms": "arm64"}, setup

    script = step_script(
        job, "Install and smoke-test the Linux aarch64 wheel under emulation"
    )
    required = (
        "--platform linux/arm64",
        '--volume "${staging}:/wheels:ro"',
        "pip install --no-index /wheels/*.whl",
        "python -m stilyagi.smoke",
    )
    missing = [token for token in required if token not in script]
    assert not missing, (missing, script)


@requires_bash
def test_the_container_sees_only_the_aarch64_wheel(tmp_path: pathlib.Path) -> None:
    """A mixed download directory leaves the staging directory with one wheel.

    ``verify-wheel-install`` downloads every platform's wheel into ``dist``.
    The staging step must select the aarch64 wheel before the container mounts
    anything: a mount of the whole directory would hand pip the macOS and
    Windows wheels, and pip refuses the first unsupported one.
    """
    dist = tmp_path / "dist"
    dist.mkdir()
    for name in _WHEELS:
        (dist / name).write_bytes(b"wheel")
    staging = tmp_path / "aarch64-wheel"

    completed = run_bash(
        step_script(_job(), "Stage the aarch64 wheel"),
        tmp_path,
        environ={
            "PATH": "/usr/bin:/bin",
            "DIST_DIR": str(dist),
            "STAGING_DIR": str(staging),
        },
    )
    assert completed.returncode == 0, completed.stderr
    assert [path.name for path in staging.iterdir()] == [
        "stilyagi-0.2.0-cp314-cp314-manylinux_2_28_aarch64.whl"
    ], sorted(path.name for path in staging.iterdir())


@pytest.mark.parametrize(("aarch64_wheels", "expected"), [(0, 1), (1, 0), (2, 1)])
@requires_bash
def test_the_staging_step_executes_the_wheel_count_guard(
    tmp_path: pathlib.Path, aarch64_wheels: int, expected: int
) -> None:
    """Zero or two aarch64 wheels refuse; exactly one is staged."""
    dist = tmp_path / "dist"
    dist.mkdir()
    for name in (candidate for candidate in _WHEELS if "aarch64" not in candidate):
        (dist / name).write_bytes(b"wheel")
    staged_names = [
        f"stilyagi-0.2.{index}-cp314-cp314-manylinux_2_28_aarch64.whl"
        for index in range(aarch64_wheels)
    ]
    for name in staged_names:
        (dist / name).write_bytes(b"wheel")
    staging = tmp_path / "aarch64-wheel"

    completed = run_bash(
        step_script(_job(), "Stage the aarch64 wheel"),
        tmp_path,
        environ={
            "PATH": "/usr/bin:/bin",
            "DIST_DIR": str(dist),
            "STAGING_DIR": str(staging),
        },
    )
    assert completed.returncode == expected, completed.stderr
    if expected == 0:
        assert [path.name for path in staging.iterdir()] == staged_names, sorted(
            path.name for path in staging.iterdir()
        )
