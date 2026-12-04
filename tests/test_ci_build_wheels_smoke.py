"""Hold the build's runtime proofs to the architectures it publishes.

The Linux aarch64 wheel is cross-built, so a successful compile does not show
that the published bytes load on the architecture their name claims. The verify
job therefore registers QEMU and imports that wheel in an arm64 container.
These contracts read the checked-in workflow, so removing either half of that
proof fails here rather than silently publishing a wheel no run has imported.
"""

import re
import typing as typ

from tests.support.release_workflow import (
    BUILD_WHEELS_WORKFLOW,
    step,
    step_script,
    workflow_job,
)
from tests.support.workflow_documents import WORKFLOWS_DIRECTORY
from tests.support.workflows import load_workflow

if typ.TYPE_CHECKING:
    from tests.support.workflows import WorkflowDocument

DOCUMENT: typ.Final[WorkflowDocument] = load_workflow(
    (WORKFLOWS_DIRECTORY / BUILD_WHEELS_WORKFLOW).read_text(encoding="utf-8")
)

_FULL_SHA = re.compile(r"@[0-9a-f]{40}$")


def test_the_aarch64_wheel_is_smoked_under_emulation() -> None:
    """A cross-built wheel is imported on the architecture it names."""
    job = workflow_job(DOCUMENT, "verify-wheel-install")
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
        "aarch64*.whl",
        '--volume "${staging}:/wheels:ro"',
        "pip install --no-index /wheels/*.whl",
        "python -m stilyagi.smoke",
    )
    missing = [token for token in required if token not in script]
    assert not missing, (missing, script)
