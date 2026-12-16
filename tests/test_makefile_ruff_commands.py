"""Hermetic contracts for Ruff command construction in Makefile targets."""

import shlex
import typing as typ

import pytest

from tests.support.make_under_shims import MakeRun, resolve_shim_dir, run_make

pytest_plugins = ("cmd_mox.pytest_plugin",)

if typ.TYPE_CHECKING:
    import pathlib

    from cmd_mox import CmdMox

SENTINEL_RUFF_VERSION = "sentinel"


@pytest.mark.parametrize(
    ("target", "expected_ruff_invocations"),
    [
        pytest.param("fmt", 2, id="fmt"),
        pytest.param("check-fmt", 1, id="check-fmt"),
        pytest.param("lint", 1, id="lint"),
    ],
)
def test_makefile_targets_build_ruff_commands_from_the_version_pin(
    cmd_mox: CmdMox,
    tmp_path: pathlib.Path,
    target: str,
    expected_ruff_invocations: int,
) -> None:
    """Override the Ruff pin and verify every Ruff-using target honours it."""
    for command in (
        "uv",
        "cargo",
        "rustfmt",
        "whitaker",
        "mdtablefix",
        "markdownlint-cli2",
    ):
        cmd_mox.spy(command).returns()

    shim_dir = resolve_shim_dir(cmd_mox, reader="ruff command contract")
    response = run_make(
        cmd_mox,
        MakeRun(
            target,
            tmp_path / "home",
            variables={
                "UV": shlex.quote(str(shim_dir / "uv")),
                "CARGO": shlex.quote(str(shim_dir / "cargo")),
                "WHITAKER": shlex.quote(str(shim_dir / "whitaker")),
                "MDTABLEFIX": shlex.quote(str(shim_dir / "mdtablefix")),
                "MDLINT": shlex.quote(str(shim_dir / "markdownlint-cli2")),
                "RUFF_VERSION": SENTINEL_RUFF_VERSION,
            },
            make_flags=("--old-file=yamllint", "--old-file=actionlint"),
        ),
    )
    assert response.returncode == 0, response.stderr

    ruff_invocations = tuple(
        invocation
        for invocation in cmd_mox.journal
        if invocation.command == "uv"
        and invocation.args[:2] == ["tool", "run"]
        and invocation.args[2].startswith("ruff@")
    )
    assert len(ruff_invocations) == expected_ruff_invocations, (
        f"expected {expected_ruff_invocations} Ruff invocations for {target}"
    )
    assert all(
        invocation.args[2] == f"ruff@{SENTINEL_RUFF_VERSION}"
        for invocation in ruff_invocations
    ), "expected every recorded Ruff invocation to use the sentinel version"
