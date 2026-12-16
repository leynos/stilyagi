"""Hermetic execution coverage for the ``nixie`` Makefile target.

The target must validate diagrams through Merman only. A missing Merman has to
fail the target, and the browser renderer ``mmdc`` must never run, so neither
a stale browser install nor an automatic fallback can hide the failure.
"""

import os
import shlex
import shutil
import typing as typ

import pytest

from tests.support.assertions import assert_with_context as check
from tests.support.make_under_shims import MakeRun, resolve_shim_dir, run_make

pytest_plugins = ("cmd_mox.pytest_plugin",)

if typ.TYPE_CHECKING:
    import pathlib
    import subprocess

    from cmd_mox import CmdMox


def _run_nixie_target(
    cmd_mox: CmdMox,
    home: pathlib.Path,
    *,
    nixie: pathlib.Path | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[tuple[str, list[str]]]]:
    """Run ``make nixie`` under shims and return the run and the shim journal.

    ``nixie`` names the Nixie executable; the shim is used when it is omitted.

    Returns
    -------
    tuple[subprocess.CompletedProcess[str], list[tuple[str, list[str]]]]
        The completed run and the calls the shims recorded.
    """
    shim_dir = resolve_shim_dir(cmd_mox, reader="nixie execution contract")
    run = run_make(
        cmd_mox,
        MakeRun(
            "nixie",
            home,
            variables={
                "UV": shlex.quote(str(shim_dir / "uv")),
                "NIXIE": shlex.quote(str(nixie or shim_dir / "nixie")),
            },
        ),
    )
    journal = [(entry.command, list(entry.args)) for entry in cmd_mox.journal]
    return run, journal


def _assert_never_ran_mmdc(journal: list[tuple[str, list[str]]], message: str) -> None:
    """Fail with ``message`` when the journal records an ``mmdc`` call."""
    check(all(command != "mmdc" for command, _args in journal), message)


def _assert_merman_and_markdown_arguments(nixie_calls: list[list[str]]) -> None:
    """Check every Nixie call selects Merman and is given Markdown files only."""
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


def test_nixie_target_requires_merman_and_never_runs_mmdc(
    cmd_mox: CmdMox, tmp_path: pathlib.Path
) -> None:
    """A passing run selects Merman explicitly and leaves the browser alone."""
    cmd_mox.spy("uv").returns()
    cmd_mox.spy("nixie").returns()
    cmd_mox.spy("mmdc").returns()

    run, journal = _run_nixie_target(cmd_mox, tmp_path / "home")

    check(run.returncode == 0, f"expected make nixie to pass: {run.stderr[-300:]}")
    _assert_merman_and_markdown_arguments([
        args for command, args in journal if command == "nixie"
    ])
    _assert_never_ran_mmdc(journal, "expected make nixie never to run mmdc")


def test_nixie_target_fails_when_merman_is_missing(
    cmd_mox: CmdMox, tmp_path: pathlib.Path
) -> None:
    """A renderer failure fails the target instead of falling back to mmdc."""
    cmd_mox.spy("uv").returns()
    cmd_mox.stub("nixie").returns(exit_code=1)
    cmd_mox.spy("mmdc").returns()

    run, journal = _run_nixie_target(cmd_mox, tmp_path / "home")

    check(run.returncode != 0, "expected make nixie to fail when nixie fails")
    _assert_never_ran_mmdc(journal, "expected a failing nixie never to call mmdc")


@pytest.mark.skipif(
    shutil.which("nixie") is None,
    reason="the real Nixie is installed in CI and on developer machines",
)
def test_real_nixie_without_merman_fails_and_never_falls_back_to_mmdc(
    cmd_mox: CmdMox, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real Nixie, no ``merman-cli`` and an ``mmdc`` on PATH: the target fails.

    ``PATH`` is rebuilt from the mmdc shim, a directory holding only a link to
    the real Nixie, and the system directories, and ``HOME`` and ``CARGO_HOME``
    point at an empty directory, so ``merman-cli`` cannot be found anywhere.
    """
    real_nixie = shutil.which("nixie")
    assert real_nixie is not None, "expected nixie executable"
    shim_dir = resolve_shim_dir(cmd_mox, reader="nixie execution contract")
    cmd_mox.spy("uv").returns()
    cmd_mox.spy("mmdc").returns()
    only_nixie = tmp_path / "only-nixie"
    only_nixie.mkdir()
    link = only_nixie / "nixie"
    link.symlink_to(real_nixie)
    monkeypatch.setenv(
        "PATH", os.pathsep.join([str(shim_dir), str(only_nixie), "/usr/bin", "/bin"])
    )
    monkeypatch.setenv("CARGO_HOME", str(tmp_path / "home" / "cargo"))

    run, journal = _run_nixie_target(cmd_mox, tmp_path / "home", nixie=link)

    check(run.returncode != 0, "expected make nixie to fail without merman-cli")
    check(
        "No Mermaid renderer available" in run.stderr,
        f"expected Nixie's missing-renderer error, got: {run.stderr[-300:]}",
    )
    _assert_never_ran_mmdc(journal, "expected Nixie never to fall back to mmdc")
