"""What `make test` actually runs, watched rather than read.

`test_makefile_recipes` asserts the recipe's text, and text is not
execution: a phase can be present in the file and unreachable in the
run, behind a prerequisite that fails or a conditional that never takes
its branch. These two run the target with every tool pointed at a
cmd-mox shim and take the journal as the evidence.

The doctest phase is what this exists for. It was added to this recipe
rather than given a lane of its own, so the only thing making it run is
its position after `&&` in a recipe whose earlier half is a full test
suite, and the only thing propagating a failure is that same `&&`.
"""

import shlex
import typing as typ

from tests.support.assertions import assert_with_context
from tests.support.make_under_shims import MakeRun, resolve_shim_dir, run_make

pytest_plugins = ("cmd_mox.pytest_plugin",)

if typ.TYPE_CHECKING:
    import pathlib
    import subprocess

    from cmd_mox import CmdMox, Invocation


def _pytest_phase_indices(
    invocations: tuple[Invocation, ...],
) -> tuple[int | None, int | None]:
    """Return the journal indices of the unit and doctest pytest phases."""
    phases = [
        (index, "--doctest-modules" in invocation.args)
        for index, invocation in enumerate(invocations)
        if invocation.command == "python" and invocation.args[:2] == ["-m", "pytest"]
    ]
    unit = next((index for index, doctest in phases if not doctest), None)
    doctest = next((index for index, doctest in phases if doctest), None)
    return unit, doctest


def run_make_test(
    cmd_mox: CmdMox,
    home: pathlib.Path,
    *,
    extra: tuple[str, ...] = (),
    target: str = "test",
) -> subprocess.CompletedProcess[str]:
    """Run *target* with every tool pointed at a shim.

    Parameters
    ----------
    cmd_mox
        The `cmd_mox` fixture value, read for its shim directory.
    home
        A directory to use as `HOME`.
    extra
        Additional ``NAME=value`` assignments, after the standard ones.
    target
        The Makefile target to run. `test-doc` shares this helper because the
        two targets differ only in the name passed here.

    Returns
    -------
    subprocess.CompletedProcess[str]
        The completed `make` run.
    """
    shim_dir = resolve_shim_dir(cmd_mox, reader="run_make_test")
    # The Makefile expands each of these into a shell command line, so the
    # value must be quoted rather than the outer argument alone: a shim
    # directory beneath a temporary directory whose name contains a space
    # would otherwise reach the shell as two words.
    return run_make(
        cmd_mox,
        MakeRun(
            target,
            home,
            variables={
                "UV": shlex.quote(str(shim_dir / "uv")),
                "CARGO": shlex.quote(str(shim_dir / "cargo")),
                "WHITAKER": shlex.quote(str(shim_dir / "whitaker")),
                # The recipe resolves its interpreter in shell rather than
                # through a Make variable, so the resolution itself is what
                # has to be overridden to reach a shim.
                "RESOLVE_VENV_PYTHON": (
                    f"VENV_PYTHON={shlex.quote(str(shim_dir / 'python'))}"
                ),
                **dict(argument.split("=", 1) for argument in extra),
            },
        ),
    )


class TestMakeTestExecution:
    """What `make test` actually invokes, as opposed to what it says.

    Grouped because the two are one subject: that both pytest phases
    run, and that a failure in the first ends the target. Neither is
    readable from the Makefile's text, and neither means much without
    the other, since a recipe that runs both phases and swallows the
    first's failure passes the one and fails the repository.
    """

    def test_the_test_recipe_runs_both_pytest_phases(
        self,
        cmd_mox: CmdMox,
        tmp_path: pathlib.Path,
    ) -> None:
        """Run `make test` hermetically and watch both phases execute.

        The recipe's text is asserted above, and text is not execution: a
        phase can be present in the file and unreachable in the run, behind
        a prerequisite that fails or a conditional that never takes its
        branch. Nothing here reads the Makefile; the journal is the
        evidence, and it records what the shell actually invoked.

        The doctest phase is the one this matters for. It was added to this
        recipe rather than to a lane of its own, so the only thing making it
        run is its position after `&&` in a recipe whose earlier half is a
        full test suite.
        """
        for command in ("uv", "cargo", "rustfmt", "whitaker", "python"):
            cmd_mox.spy(command).returns()

        response = run_make_test(cmd_mox, tmp_path / "home")
        assert_with_context(response.returncode == 0, response.stderr)

        unit, doctest = _pytest_phase_indices(tuple(cmd_mox.journal))
        assert_with_context(unit is not None, "expected the unit pytest phase to run")
        assert_with_context(
            doctest is not None, "expected the doctest pytest phase to run"
        )
        assert_with_context(
            typ.cast("int", unit) < typ.cast("int", doctest),
            "expected the unit phase before the doctest phase",
        )
        doctest_invocation = tuple(cmd_mox.journal)[typ.cast("int", doctest)]
        assert_with_context(
            doctest_invocation.args[-2:] == ["python/stilyagi", "tests/support"],
            "expected the doctest phase to name both paths, got "
            f"{doctest_invocation.args}",
        )

    def test_a_failing_unit_phase_stops_the_recipe(
        self,
        cmd_mox: CmdMox,
        tmp_path: pathlib.Path,
    ) -> None:
        """A failing first phase must end the run, not be run past.

        The two phases are joined by `&&`, and that is the whole of the
        propagation: written as two recipe lines, or joined by `;`, a failed
        unit suite would be followed by a doctest run and the target's
        verdict would come from whichever finished last. Asserting that the
        recipe contains `&&` would not show it, because the `&&` could be
        there and the failure still swallowed by a preceding `-` or by a
        subshell.

        Only the unit phase is failed, by argument, because the same
        interpreter runs the smoke check that `build` performs first. A spy
        that failed every call would fail that instead and this test would
        pass for the wrong reason.
        """

        def fails_the_unit_phase(invocation: Invocation) -> tuple[str, str, int]:
            """Fail only the unit phase, leaving every other call alone."""
            is_unit_phase = (
                invocation.args[:2] == ["-m", "pytest"]
                and "--doctest-modules" not in invocation.args
            )
            return ("", "the unit suite failed", 1) if is_unit_phase else ("", "", 0)

        for command in ("uv", "cargo", "rustfmt", "whitaker"):
            cmd_mox.spy(command).returns()
        cmd_mox.spy("python").runs(fails_the_unit_phase)

        response = run_make_test(cmd_mox, tmp_path / "home")
        assert_with_context(
            response.returncode != 0,
            "expected `make test` to fail when the unit suite fails",
        )

        unit, doctest = _pytest_phase_indices(tuple(cmd_mox.journal))
        assert_with_context(unit is not None, "expected the unit phase to have run")
        assert_with_context(
            doctest is None,
            "expected no doctest phase after a failing unit suite; the failure was "
            "run past rather than propagated",
        )


def _is_preflight(invocation: Invocation) -> bool:
    """Report whether a call is the build-tools preflight."""
    return invocation.command == "uv" and invocation.args == [
        "run",
        "--script",
        "scripts/build_tools.py",
        "check",
    ]


def _is_compilation(invocation: Invocation) -> bool:
    """Report whether a call can reach rustc, Cargo or maturin."""
    return (
        invocation.command == "cargo"
        and bool(
            {"check", "clippy", "doc", "nextest", "test"} & set(invocation.args[:1])
        )
    ) or (invocation.command == "uv" and "maturin" in invocation.args)


class TestMakeTestPreflight:
    """The build-tools preflight leads `make test`, and a failure stops it.

    The preflight exists so a missing mold or nightly is reported as an
    installation hint before any compiler runs. A preflight that ran after
    the first compile, or whose failure was run past, would leave the opaque
    linker error it is there to replace.
    """

    def test_the_preflight_runs_before_any_compilation(
        self, cmd_mox: CmdMox, tmp_path: pathlib.Path
    ) -> None:
        """The preflight is the first call, ahead of every compiling call."""
        for command in ("uv", "cargo", "rustfmt", "whitaker", "python"):
            cmd_mox.spy(command).returns()

        response = run_make_test(cmd_mox, tmp_path / "home")
        assert_with_context(response.returncode == 0, response.stderr)

        journal = tuple(cmd_mox.journal)
        preflight = next((i for i, c in enumerate(journal) if _is_preflight(c)), None)
        first_compile = next(
            (i for i, c in enumerate(journal) if _is_compilation(c)), None
        )
        assert_with_context(preflight is not None, "expected the preflight to run")
        assert_with_context(first_compile is not None, "expected a compiling call")
        assert_with_context(
            typ.cast("int", preflight) < typ.cast("int", first_compile),
            "expected the preflight ahead of the first compiling call",
        )

    def test_a_failing_preflight_stops_the_target_before_compiling(
        self, cmd_mox: CmdMox, tmp_path: pathlib.Path
    ) -> None:
        """A preflight exiting 1 ends the run: nothing compiles after it."""

        def fails_the_preflight(invocation: Invocation) -> tuple[str, str, int]:
            """Fail only the preflight, leaving every other `uv` call alone."""
            if _is_preflight(invocation):
                return ("", "build-tools: mold is missing", 1)
            return ("", "", 0)

        for command in ("cargo", "rustfmt", "whitaker", "python"):
            cmd_mox.spy(command).returns()
        cmd_mox.spy("uv").runs(fails_the_preflight)

        response = run_make_test(cmd_mox, tmp_path / "home")

        assert_with_context(response.returncode != 0, "expected `make test` to fail")
        compiled = [c for c in cmd_mox.journal if _is_compilation(c)]
        assert_with_context(
            not compiled, f"compiled after a failed preflight: {compiled}"
        )
