"""Guard the CmdMox surface this suite is allowed to depend on.

CmdMox documents a public API in its user's guide and exports it from
``cmd_mox``. Everything else in the package is importable but unsupported:
the 0.3.0 migration guide's section 12 tells integrators to stop importing it,
and the names it lists have moved or disappeared across releases.
``cmd_mox.command_runner.CommandRunner`` was one of them, and four Makefile
test modules depended on it until this suite replaced it.

Removing those imports fixes today's breakage. This module stops the same
mistake recurring: it reads every Python file under ``tests/`` and fails on an
import of a ``cmd_mox`` submodule that the guide does not name.

The allowed modules are listed rather than derived from ``cmd_mox.__all__``,
because the guide documents more than ``__all__`` exports: ``cmd_mox.record``,
``cmd_mox.ipc`` and ``cmd_mox.ipc.wire`` are public modules whose names do not
appear in the root ``__all__``. Reading the guide is also the honest test: the
question is what an adopter is told they may use, not what happens to be
exported.

The check is deliberately a text scan rather than an AST walk. An import inside
``if TYPE_CHECKING:`` is still a dependency on a name, and a scan catches it
where an AST walk would have to special-case the guard.
"""

import pathlib
import re

import pytest

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[1]
TESTS = REPOSITORY_ROOT / "tests"

#: Modules the CmdMox user's guide documents, and the only ones a test may
#: import. The root package is listed as the empty string so ``import cmd_mox``
#: and ``from cmd_mox import X`` both pass.
DOCUMENTED_MODULES: frozenset[str] = frozenset({
    "cmd_mox",
    "cmd_mox.record",
    "cmd_mox.ipc",
    "cmd_mox.ipc.wire",
    # The pytest plugin is named by the guide's "Enable the pytest plugin"
    # recipe, which is how every module here registers the fixture.
    "cmd_mox.pytest_plugin",
})

#: One ``from cmd_mox... import`` or ``import cmd_mox...`` statement.
_IMPORT_PATTERN = re.compile(
    r"^\s*(?:from\s+(cmd_mox(?:\.\w+)*)\s+import|import\s+(cmd_mox(?:\.\w+)*))",
    re.MULTILINE,
)


def _imported_modules(source: str) -> set[str]:
    """Return every ``cmd_mox`` module a source file imports.

    Parameters
    ----------
    source
        The file's text.

    Returns
    -------
    set of str
        Dotted module names, each matched against :data:`DOCUMENTED_MODULES`.

    Examples
    --------
    >>> sorted(_imported_modules("from cmd_mox import CmdMox"))
    ['cmd_mox']
    >>> sorted(_imported_modules("import os"))
    []
    """
    return {
        from_module or plain_module
        for from_module, plain_module in _IMPORT_PATTERN.findall(source)
        if from_module or plain_module
    }


def _test_sources() -> list[tuple[pathlib.Path, str]]:
    """Return every Python test file with its text, sorted for stable output."""
    return [
        (path, path.read_text(encoding="utf-8")) for path in sorted(TESTS.rglob("*.py"))
    ]


@pytest.mark.parametrize(
    ("path", "source"),
    _test_sources(),
    ids=[path.name for path, _ in _test_sources()],
)
def test_every_cmd_mox_import_uses_a_documented_module(
    path: pathlib.Path, source: str
) -> None:
    """No test may import a CmdMox module the user's guide does not document."""
    undocumented = _imported_modules(source) - DOCUMENTED_MODULES
    assert not undocumented, (
        f"{path.relative_to(REPOSITORY_ROOT)} imports undocumented CmdMox "
        f"module(s) {sorted(undocumented)}. Import from one of "
        f"{sorted(DOCUMENTED_MODULES)} instead; see "
        "docs/cmd-mox-v0-3-0-migration-guide.md, section 12."
    )


def test_the_guard_recognises_an_undocumented_import() -> None:
    """The scan is not vacuous: it reports an internal module as undocumented."""
    source = "from cmd_mox.command_runner import CommandRunner\n"
    assert _imported_modules(source) == {"cmd_mox.command_runner"}, (
        "the scan must find the module in a `from` import"
    )
    assert _imported_modules(source) - DOCUMENTED_MODULES == {
        "cmd_mox.command_runner"
    }, "the guard must reject the import this suite removed"


def test_the_guard_accepts_each_documented_form() -> None:
    """Every documented form the suite uses passes the guard."""
    source = (
        "import cmd_mox\n"
        "from cmd_mox import CmdMox, Invocation\n"
        "from cmd_mox.record import FixtureFile\n"
        "from cmd_mox.ipc.wire import dumps\n"
    )
    undocumented = _imported_modules(source) - DOCUMENTED_MODULES
    assert not undocumented, f"documented forms must pass, got {sorted(undocumented)}"
