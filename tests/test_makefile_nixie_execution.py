"""Hermetic execution coverage for the ``nixie`` Makefile target.

The target must validate diagrams through Merman only. A missing Merman has to
fail the target, and the browser renderer ``mmdc`` must never run, so neither
a stale browser install nor an automatic fallback can hide the failure.
"""

import os
import pathlib
import shutil
import typing as typ

from cmd_mox import Invocation
from cmd_mox.command_runner import CommandRunner

from tests.support.assertions import assert_with_context as check

pytest_plugins = ("cmd_mox.pytest_plugin",)

if typ.TYPE_CHECKING:
    from cmd_mox import CmdMox

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[1]


def _run_nixie_target(
    cmd_mox: CmdMox, home: pathlib.Path
) -> tuple[int, list[tuple[str, list[str]]]]:
    """Run ``make nixie`` against shimmed tools and return status and journal."""
    shim_dir = cmd_mox.environment.shim_dir
    assert shim_dir is not None, "expected cmd-mox command shims"
    make = shutil.which("make")
    assert make is not None, "expected make executable"

    response = CommandRunner(cmd_mox.environment).run(
        Invocation(
            command=make,
            args=[
                "--directory",
                str(REPOSITORY_ROOT),
                "--no-print-directory",
                f"UV={shim_dir / 'uv'}",
                f"NIXIE={shim_dir / 'nixie'}",
                "nixie",
            ],
            stdin="",
            env={},
        ),
        dict(os.environ, HOME=str(home)),
    )
    journal = [(entry.command, list(entry.args)) for entry in cmd_mox.journal]
    return response.exit_code, journal


def test_nixie_target_requires_merman_and_never_runs_mmdc(
    cmd_mox: CmdMox, tmp_path: pathlib.Path
) -> None:
    """A passing run selects Merman explicitly and leaves the browser alone."""
    cmd_mox.spy("uv").returns()
    cmd_mox.spy("nixie").returns()
    cmd_mox.spy("mmdc").returns()

    status, journal = _run_nixie_target(cmd_mox, tmp_path / "home")

    check(status == 0, f"expected make nixie to pass, got {status}")
    nixie_calls = [args for command, args in journal if command == "nixie"]
    check(bool(nixie_calls), "expected make nixie to run nixie")
    check(
        all(args[:2] == ["--renderer", "merman"] for args in nixie_calls),
        f"expected every nixie run to select the Merman renderer: {nixie_calls}",
    )
    check(
        all(command != "mmdc" for command, _args in journal),
        "expected make nixie never to run mmdc",
    )


def test_nixie_target_fails_when_merman_is_missing(
    cmd_mox: CmdMox, tmp_path: pathlib.Path
) -> None:
    """A renderer failure fails the target instead of falling back to mmdc."""
    cmd_mox.spy("uv").returns()
    cmd_mox.stub("nixie").returns(exit_code=1)
    cmd_mox.spy("mmdc").returns()

    status, journal = _run_nixie_target(cmd_mox, tmp_path / "home")

    check(status != 0, "expected make nixie to fail when nixie fails")
    check(
        all(command != "mmdc" for command, _args in journal),
        "expected a failing nixie never to fall back to mmdc",
    )
