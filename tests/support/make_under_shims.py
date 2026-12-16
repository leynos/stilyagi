"""Run the repository's Makefile with every tool pointed at a CmdMox shim.

The Makefile targets in this repository shell out to `uv`, `cargo`, `rustfmt`,
`whitaker` and an interpreter. Asserting that a recipe *says* it runs them is
not execution: a phase can be present in the file and unreachable in the run,
behind a failing prerequisite or a conditional that never takes its branch. So
the Makefile tests run the real target with CmdMox's shim directory ahead of
`PATH` and read the journal as the evidence of what ran.

Why a plain subprocess rather than a CmdMox double
--------------------------------------------------

The tools `make` invokes are the doubles. `make` itself is not: it has to run
for real, because the recipe's ordering, prerequisite graph and exit-status
propagation are exactly what the tests are about. Registering `make` as a
double would replace the subject of the test with a stand-in.

CmdMox's pytest fixture puts its shim directory at the front of `PATH` when
replay starts, so a child process inherited from the fixture already resolves
`make`'s tool calls to shims. This helper therefore only has to spawn the
process, close its standard input, and hand back the completed run.

Closing standard input is not incidental. A CmdMox shim reads standard input
through to EOF before it reports the call, so a shim whose input pipe stays
open blocks until `CMOX_IPC_TIMEOUT` and then fails with a diagnostic. Passing
`stdin=subprocess.DEVNULL` is what makes the recipe's own handling of standard
input irrelevant to the test.

Every invocation here is a real `make` process with a fixed argument vector, so
no shell is involved and no caller-supplied text reaches a command line.
"""

import dataclasses as dc
import os
import pathlib
import shutil
import subprocess  # ruff: ignore[suspicious-subprocess-import] - runs the repository's own Makefile under a shim-only PATH.
import sys
import typing as typ

from tests.support.assertions import assert_with_context

if typ.TYPE_CHECKING:
    import collections.abc as cabc

    from cmd_mox import CmdMox

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[2]

#: Seconds a Makefile target may run before the test treats it as hung. The
#: slowest target here drives a full `make lint` or `make test` through shims,
#: which takes a few seconds; sixty is a generous ceiling that still fails a
#: deadlock rather than letting `pytest-timeout` end the test opaquely.
MAKE_TIMEOUT = 60.0


def shim_interpreter(home: pathlib.Path) -> pathlib.Path:
    """Return a directory holding a `python3` that can run a shim.

    A CmdMox shim is `#!/usr/bin/env python3`, so the interpreter it gets
    depends on the `PATH` its caller passes. Under CmdMox 0.3.0 a shim also
    imports `uuid` at module scope, and `uuid` imports the standard library's
    `platform`. When the shim is a symbolic link, the interpreter puts the
    link's resolved directory on `sys.path`, which is `cmd_mox/` itself, and
    `cmd_mox/platform.py` then answers `import platform` with a module that
    has no `system()`; the shim dies before it reports anything. Upstream
    tracks the collision as
    <https://github.com/leynos/cmd-mox/issues/425>.

    The project interpreter does not exhibit the collision, and pinning the
    shim to it is worth doing regardless: a `python3` from the host might be
    any version, while the shims and the test share one.

    Parameters
    ----------
    home
        A per-test directory to create the link in.

    Returns
    -------
    pathlib.Path
        A directory holding `python3`, to place on `PATH` ahead of the host's.
    """
    support = home.parent / "shim-interpreter"
    support.mkdir(parents=True, exist_ok=True)
    link = support / "python3"
    if not link.exists():
        link.symlink_to(sys.executable)
    return support


def resolve_shim_dir(cmd_mox: CmdMox, *, reader: str) -> pathlib.Path:
    """Return the fixture's shim directory, refusing to run without one.

    Parameters
    ----------
    cmd_mox
        The `cmd_mox` pytest fixture value.
    reader
        Name of the calling helper, used in the failure message.

    Returns
    -------
    pathlib.Path
        The directory holding the shims, which exists once replay has started
        and fails the test when it does not.
    """
    shim_dir = cmd_mox.environment.shim_dir
    assert_with_context(
        isinstance(shim_dir, pathlib.Path),
        f"{reader}: expected cmd-mox command shims; is the fixture replaying?",
    )
    return typ.cast("pathlib.Path", shim_dir)


@dc.dataclass(frozen=True, slots=True)
class MakeRun:
    """One `make` invocation under shim control.

    The settings travel together because a caller that overrides one almost
    always means to keep the others: a test naming the shims still needs the
    same `HOME`, and a test adding a `make` flag still runs the same target.
    """

    target: str
    home: pathlib.Path
    variables: cabc.Mapping[str, object] = dc.field(default_factory=dict)
    make_flags: cabc.Sequence[str] = ()


def run_make(cmd_mox: CmdMox, run: MakeRun) -> subprocess.CompletedProcess[str]:
    """Run a Makefile target with every tool resolved through a shim.

    Parameters
    ----------
    cmd_mox
        The `cmd_mox` pytest fixture value, read for its shim directory.
    run
        The target, the `HOME` directory, and the variable assignments naming
        the shims.

    Returns
    -------
    subprocess.CompletedProcess[str]
        The completed run, with captured text output and the real exit status.

    Examples
    --------
    Run the lint target with Ruff resolved through the shim directory::

        run_make(cmd_mox, MakeRun("lint", tmp_path, {"UV": shim / "uv"}))
    """
    shim_dir = resolve_shim_dir(cmd_mox, reader="run_make")
    make = shutil.which("make")
    assert_with_context(make is not None, "run_make: expected a make executable")
    environment = dict(os.environ, HOME=str(run.home))
    # The fixture already prepends the shim directory, but restating it keeps
    # the helper honest if a future CmdMox release stops doing so: a target
    # that quietly fell through to real tools would pass for the wrong reason.
    path_entries = [
        entry
        for entry in environment.get("PATH", "").split(os.pathsep)
        if entry and entry != str(shim_dir)
    ]
    environment["PATH"] = os.pathsep.join([
        str(shim_dir),
        str(shim_interpreter(run.home)),
        *path_entries,
    ])

    assignments = [f"{name}={value}" for name, value in run.variables.items()]
    return subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true] - fixed argv: the real make and this repository's Makefile.
        [
            typ.cast("str", make),
            "--directory",
            str(REPOSITORY_ROOT),
            "--no-print-directory",
            *run.make_flags,
            *assignments,
            run.target,
        ],
        capture_output=True,
        text=True,
        check=False,
        env=environment,
        stdin=subprocess.DEVNULL,
        timeout=MAKE_TIMEOUT,
    )
