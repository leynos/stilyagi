"""End-to-end contracts for the `concordat-audit` Make target.

`make concordat-audit` is the only route a maintainer has to the estate's
`dependency-family-contracts` verdict, and its two behaviours are the point of
it: with Concordat installed it runs the rule, and without it, it fails rather
than silently passing. Both are exercised here by driving the real `make`
through a command shim, so the recipe, the guard, and the exit status are all
observed rather than parsed from the Makefile's text.

The guard matters because a gate that skipped when its tool was absent would
report compliance it had never established. Asserting the exit status is the
only way to tell "ran and found nothing" from "did not run".

Run via `make test`.
"""

import os
import shutil
import typing as typ

from cmd_mox import Invocation
from cmd_mox.command_runner import CommandRunner

from tests.conftest import REPOSITORY_ROOT

pytest_plugins = ("cmd_mox.pytest_plugin",)

if typ.TYPE_CHECKING:
    import pathlib

    from cmd_mox import CmdMox

TARGET: typ.Final[str] = "concordat-audit"

#: The invocation the recipe must make when the tool is present.
RULE: typ.Final[str] = "dependency-family-contracts"


def _run_target(
    cmd_mox: CmdMox, tmp_path: pathlib.Path, *, concordat: pathlib.Path
) -> tuple[int, str]:
    """Run the target hermetically and return its exit code and stderr.

    Parameters
    ----------
    cmd_mox:
        The command-shim environment, already holding the ``concordat`` stub.
    tmp_path:
        The per-test directory used as ``HOME``.
    concordat:
        The shim path the recipe should invoke in place of ``concordat``.

    Returns
    -------
    tuple[int, str]
        The process exit code and its standard error.
    """
    make = shutil.which("make")
    assert make is not None, "expected a make executable on PATH"
    response = CommandRunner(cmd_mox.environment).run(
        Invocation(
            command=make,
            args=[
                "--directory",
                str(REPOSITORY_ROOT),
                "--no-print-directory",
                f"CONCORDAT={concordat}",
                TARGET,
            ],
            stdin="",
            env={},
        ),
        dict(os.environ, HOME=str(tmp_path / "home")),
    )
    return response.exit_code, response.stderr


def test_the_target_runs_the_dependency_family_rule(
    cmd_mox: CmdMox, tmp_path: pathlib.Path
) -> None:
    """The installed path invokes the rule and succeeds.

    Asserting the command and its arguments, not merely the exit status,
    distinguishes a target that runs the audit from one that happens to exit
    zero without doing anything.
    """
    cmd_mox.spy("concordat").returns(exit_code=0)
    shim = cmd_mox.environment.shim_dir
    assert shim is not None, "expected cmd-mox command shims"

    exit_code, stderr = _run_target(cmd_mox, tmp_path, concordat=shim / "concordat")

    assert exit_code == 0, f"the target failed with the tool present: {stderr}"
    invocations = tuple(cmd_mox.journal)
    assert invocations, "the target invoked nothing, so the rule never ran"
    recorded = invocations[0]
    assert recorded.command.endswith("concordat"), recorded
    assert recorded.args[:3] == ["artefact", "rule", "run"], recorded.args
    assert RULE in recorded.args, (
        f"the rule {RULE!r} was not requested: {recorded.args}"
    )
    assert "--repo" in recorded.args, f"expected a --repo argument: {recorded.args}"
    assert "--format" in recorded.args, f"expected a --format argument: {recorded.args}"


def test_the_target_fails_when_concordat_is_absent(
    cmd_mox: CmdMox, tmp_path: pathlib.Path
) -> None:
    """A missing tool is a failure, not a silent pass.

    The target exists so the estate's verdict is available locally. A gate
    that exited zero when `concordat` was missing would report compliance for a
    repository it never audited, which is the failure mode the guard prevents.
    The message has to name the tool, so a reader knows what to install.
    """
    missing = tmp_path / "no-such-concordat"
    assert not missing.exists(), "the fixture must point at a path that does not exist"

    exit_code, stderr = _run_target(cmd_mox, tmp_path, concordat=missing)

    assert exit_code != 0, (
        "the target passed with no concordat available, so a missing audit "
        "would read as compliance"
    )
    assert "concordat-not-installed" in stderr, (
        f"the failure must name the missing tool in a recognizable way: {stderr}"
    )
    assert not tuple(cmd_mox.journal), (
        "nothing should have run when the tool was absent"
    )


def test_the_target_propagates_a_noncompliant_verdict(
    cmd_mox: CmdMox, tmp_path: pathlib.Path
) -> None:
    """A rule that reports noncompliance makes the target fail.

    The target is a gate: it may not swallow the rule's own failure status,
    which is what `concordat` returns when the repository is noncompliant.
    """
    cmd_mox.spy("concordat").returns(exit_code=1)
    shim = cmd_mox.environment.shim_dir
    assert shim is not None, "expected cmd-mox command shims"

    exit_code, stderr = _run_target(cmd_mox, tmp_path, concordat=shim / "concordat")

    assert exit_code != 0, (
        f"a noncompliant verdict was swallowed, so the gate would pass on a "
        f"repository the rule rejected: {stderr}"
    )
