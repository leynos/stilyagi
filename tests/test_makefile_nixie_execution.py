"""Hermetic execution coverage for the ``nixie`` Makefile target.

The target must validate diagrams through Merman only. A missing Merman has to
fail the target, and the browser renderer ``mmdc`` must never run, so neither
a stale browser install nor an automatic fallback can hide the failure.
"""

import os
import pathlib
import shutil
import typing as typ

import pytest
from cmd_mox import Invocation
from cmd_mox.command_runner import CommandRunner

from tests.support.assertions import assert_with_context as check

pytest_plugins = ("cmd_mox.pytest_plugin",)

if typ.TYPE_CHECKING:
    from cmd_mox import CmdMox

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[1]


def _run_nixie_target(
    cmd_mox: CmdMox,
    home: pathlib.Path,
    *,
    nixie: pathlib.Path | None = None,
    search_path: str | None = None,
) -> tuple[int, str, list[tuple[str, list[str]]]]:
    """Run ``make nixie`` and return status, stderr and the shim journal.

    ``nixie`` names the Nixie executable (the shim by default). ``search_path``
    replaces ``PATH`` entirely, which lets a test make ``merman-cli`` genuinely
    undiscoverable while the ``mmdc`` shim stays reachable.

    Returns
    -------
    tuple[int, str, list[tuple[str, list[str]]]]
        The exit status, the standard error text and the recorded shim calls.
    """
    shim_dir = cmd_mox.environment.shim_dir
    assert shim_dir is not None, "expected cmd-mox command shims"
    make = shutil.which("make")
    assert make is not None, "expected make executable"
    environment = dict(os.environ, HOME=str(home), CARGO_HOME=str(home / "cargo"))
    if search_path is not None:
        environment["PATH"] = search_path

    response = CommandRunner(cmd_mox.environment).run(
        Invocation(
            command=make,
            args=[
                "--directory",
                str(REPOSITORY_ROOT),
                "--no-print-directory",
                f"UV={shim_dir / 'uv'}",
                f"NIXIE={nixie or shim_dir / 'nixie'}",
                "nixie",
            ],
            stdin="",
            env={},
        ),
        environment,
    )
    journal = [(entry.command, list(entry.args)) for entry in cmd_mox.journal]
    return response.exit_code, response.stderr, journal


def test_nixie_target_requires_merman_and_never_runs_mmdc(
    cmd_mox: CmdMox, tmp_path: pathlib.Path
) -> None:
    """A passing run selects Merman explicitly and leaves the browser alone."""
    cmd_mox.spy("uv").returns()
    cmd_mox.spy("nixie").returns()
    cmd_mox.spy("mmdc").returns()

    status, _stderr, journal = _run_nixie_target(cmd_mox, tmp_path / "home")

    check(status == 0, f"expected make nixie to pass, got {status}")
    nixie_calls = [args for command, args in journal if command == "nixie"]
    check(bool(nixie_calls), "expected make nixie to run nixie")
    check(
        all(args[:2] == ["--renderer", "merman"] for args in nixie_calls),
        f"expected every nixie run to select the Merman renderer: {nixie_calls}",
    )
    markdown_files = [path for args in nixie_calls for path in args[2:]]
    check(
        bool(markdown_files) and all(path.endswith(".md") for path in markdown_files),
        f"expected nixie to be given Markdown files only: {markdown_files[:5]}",
    )
    check(
        any(path.endswith("docs/developers-guide.md") for path in markdown_files),
        "expected nixie to be given the developers' guide",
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

    status, _stderr, journal = _run_nixie_target(cmd_mox, tmp_path / "home")

    check(status != 0, "expected make nixie to fail when nixie fails")
    check(
        all(command != "mmdc" for command, _args in journal),
        "expected a failing nixie never to fall back to mmdc",
    )


@pytest.mark.skipif(
    shutil.which("nixie") is None,
    reason="the real Nixie is installed in CI and on developer machines",
)
def test_real_nixie_without_merman_fails_and_never_falls_back_to_mmdc(
    cmd_mox: CmdMox, tmp_path: pathlib.Path
) -> None:
    """Real Nixie, no ``merman-cli`` and an ``mmdc`` on PATH: the target fails.

    ``PATH`` is rebuilt from the mmdc shim, a directory holding only a link to
    the real Nixie, and the system directories, and ``HOME`` and ``CARGO_HOME``
    point at an empty directory, so ``merman-cli`` cannot be found anywhere.
    """
    real_nixie = shutil.which("nixie")
    assert real_nixie is not None, "expected nixie executable"
    shim_dir = cmd_mox.environment.shim_dir
    assert shim_dir is not None, "expected cmd-mox command shims"
    cmd_mox.spy("uv").returns()
    cmd_mox.spy("mmdc").returns()
    only_nixie = tmp_path / "only-nixie"
    only_nixie.mkdir()
    link = only_nixie / "nixie"
    link.symlink_to(real_nixie)
    search_path = os.pathsep.join([str(shim_dir), str(only_nixie), "/usr/bin", "/bin"])

    status, stderr, journal = _run_nixie_target(
        cmd_mox, tmp_path / "home", nixie=link, search_path=search_path
    )

    check(status != 0, "expected make nixie to fail without merman-cli")
    check(
        "No Mermaid renderer available" in stderr,
        f"expected Nixie's missing-renderer error, got: {stderr[-300:]}",
    )
    check(
        all(command != "mmdc" for command, _args in journal),
        "expected Nixie never to fall back to mmdc",
    )
