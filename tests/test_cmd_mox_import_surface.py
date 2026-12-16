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

import ast
import importlib.util
import pathlib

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


def _imported_modules(source: str) -> set[str]:
    """Return every ``cmd_mox`` module a source file imports.

    Both ``Import`` and ``ImportFrom`` nodes are walked, so a dotted network of
    modules is covered whether it is written ``import cmd_mox.record``,
    ``from cmd_mox import record`` or ``import os, cmd_mox.command_runner``.
    Nodes nested inside ``if TYPE_CHECKING:`` are reached too: a guarded import
    is still a dependency on the name.

    Parsing, rather than matching lines, is what keeps the check honest in both
    directions. A regular expression anchored at a line start misses the third
    form above, where `cmd_mox` is the second name in a comma-separated
    ``import``, and it reports import-shaped text inside a docstring or a
    string literal, which imports nothing.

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
    >>> sorted(_imported_modules("import os, cmd_mox.record"))
    ['cmd_mox.record']
    >>> sorted(_imported_modules("x = 'import cmd_mox.command_runner'"))
    []
    """
    imported: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        match node:
            case ast.Import(names=aliases):
                imported.update(
                    alias.name for alias in aliases if _is_cmd_mox(alias.name)
                )
            case ast.ImportFrom(module=module, names=aliases) if module:
                if not _is_cmd_mox(module):
                    continue
                imported.add(module)
                # `from cmd_mox import record` names a submodule and is a
                # dependency on it; `from cmd_mox import CmdMox` names a class
                # and is not. Only the names that resolve to a module count.
                imported.update(
                    dotted
                    for alias in aliases
                    if alias.name != "*"
                    for dotted in (f"{module}.{alias.name}",)
                    if _is_module(dotted)
                )
    return imported


def _is_cmd_mox(dotted: str) -> bool:
    """Report whether *dotted* is the CmdMox package or a module beneath it.

    Parameters
    ----------
    dotted
        A dotted module name.

    Returns
    -------
    bool
        ``True`` when *dotted* is ``cmd_mox`` or starts with ``cmd_mox.``.

    Examples
    --------
    >>> _is_cmd_mox("cmd_mox"), _is_cmd_mox("cmd_moxx")
    (True, False)
    """
    return dotted == "cmd_mox" or dotted.startswith("cmd_mox.")


def _is_module(dotted: str) -> bool:
    """Report whether *dotted* names an importable module rather than a member.

    Parameters
    ----------
    dotted
        A dotted name such as ``cmd_mox.record`` or ``cmd_mox.CmdMox``.

    Returns
    -------
    bool
        ``True`` when the name resolves to a module.

    Examples
    --------
    >>> _is_module("cmd_mox.record"), _is_module("cmd_mox.CmdMox")
    (True, False)
    """
    try:
        return importlib.util.find_spec(dotted) is not None
    except ModuleNotFoundError:
        return False


def _test_sources() -> list[tuple[pathlib.Path, str]]:
    """Return every Python test file with its text, sorted for stable output."""
    return [
        (path, path.read_text(encoding="utf-8")) for path in sorted(TESTS.rglob("*.py"))
    ]


#: Read once, so the parametrization and its ids describe the same files even
#: if a file changes between two calls.
TEST_SOURCES = _test_sources()


@pytest.mark.parametrize(
    ("path", "source"),
    TEST_SOURCES,
    ids=[path.name for path, _ in TEST_SOURCES],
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


def test_the_guard_catches_a_comma_separated_import() -> None:
    """`import os, cmd_mox.command_runner` is a dependency the scan must see."""
    source = "import os, cmd_mox.command_runner\n"
    assert _imported_modules(source) - DOCUMENTED_MODULES == {
        "cmd_mox.command_runner"
    }, "a comma-separated import must not slip past the guard"


def test_the_guard_ignores_import_shaped_text() -> None:
    """Text that looks like an import inside a string is not a dependency."""
    source = 'docstring = "import cmd_mox.command_runner"\n'
    assert _imported_modules(source) == set(), (
        "import-shaped text in a string must not be reported"
    )


def test_the_guard_recognizes_an_undocumented_import() -> None:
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
