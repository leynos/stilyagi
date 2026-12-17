"""The declaration readers refuse the shapes the audit would refuse.

`tests/test_concordat_surfaces.py` holds this repository's own declaration to
its workspace. These contracts drive the same readers over constructed text,
because the repository exercises one path through each and cannot tell it from a
broken one: it declares its surfaces, so the absent-block branch never runs
there, and it has no workspace `exclude`, so that branch never runs either.

The reading agreement matters because the audit's verdict rests on it. A reader
that treated an absent block as a declaration would hide the very state issue
237 is about; one that accepted a role Concordat refuses would call a
declaration valid that the audit rejects outright.

Run via `make test`.
"""

import typing as typ

import pytest

from tests.conftest import REPOSITORY_ROOT
from tests.support.concordat_manifest import (
    DECLARATION_NAME,
    declared_surfaces,
    read_declared_surfaces,
)
from tests.support.errors import ReadingError

if typ.TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    ("text", "expected", "why"),
    [
        pytest.param("", False, "an empty file declares nothing", id="empty"),
        pytest.param("language:\n", False, "no rust block", id="no-rust"),
        pytest.param("language:\n  rust:\n", False, "no surfaces key", id="no-key"),
        pytest.param(
            "language:\n  rust: {}\n", False, "empty rust block", id="empty-rust"
        ),
        pytest.param(
            "language:\n  rust:\n    surfaces: []\n",
            True,
            "an explicit empty list is a declaration",
            id="declared-empty",
        ),
        pytest.param(
            "language:\n  rust:\n    surfaces:\n      - path: Cargo.toml\n",
            True,
            "one surface",
            id="one",
        ),
    ],
)
def test_an_absent_block_is_not_a_declaration(
    *, text: str, expected: bool, why: str
) -> None:
    """Absence and an explicit empty list are different answers.

    An absent block falls back to a root `Cargo.toml`; an explicit empty list
    states there is no governed Rust. The estate schema treats the two as
    different answers, and a reader that collapsed them would report the first
    as a declaration. Driven over constructed text because this repository
    declares its surfaces, so the absent branch never runs against it.
    """
    assert declared_surfaces(text).declared is expected, why


@pytest.mark.parametrize(
    ("text", "why"),
    [
        pytest.param("language: [\n", "not valid YAML", id="bad-yaml"),
        pytest.param("language: 3\n", "language is not a mapping", id="scalar"),
        pytest.param(
            "language:\n  rust:\n    surfaces: Cargo.toml\n",
            "surfaces is not a list",
            id="not-a-list",
        ),
        pytest.param(
            "language:\n  rust:\n    surfaces:\n      - role: crate\n",
            "an entry has no path",
            id="no-path",
        ),
        pytest.param(
            "language:\n  rust:\n    surfaces:\n      - path: Cargo.toml\n"
            "        role: binary\n",
            "a role the schema refuses",
            id="bad-role",
        ),
    ],
)
def test_a_malformed_declaration_is_refused_with_its_file(text: str, why: str) -> None:
    """A declaration the audit would reject must not read as valid here.

    The reader refuses with `.concordat` named, so a configuration error fails
    as the declaration being wrong rather than as a parser error from a helper
    that promised a list.
    """
    with pytest.raises(ReadingError) as raised:
        declared_surfaces(text)
    assert raised.value.reader == "declared_surfaces", f"{why}: {raised.value}"
    assert raised.value.path == DECLARATION_NAME, f"{why}: {raised.value}"


def test_a_missing_declaration_names_its_file(tmp_path: Path) -> None:
    """The file access is the boundary, and it reports the file too."""
    missing = tmp_path / DECLARATION_NAME
    with pytest.raises(ReadingError) as raised:
        read_declared_surfaces(missing)
    assert raised.value.reader == "read_declared_surfaces", raised.value
    assert raised.value.path == str(missing), raised.value


def test_the_repository_declaration_reads_as_declared() -> None:
    """The repository's own file is a valid declaration of at least one surface.

    The constructed cases above say what the reader accepts; this one says the
    repository is among the inputs it accepts, so a malformed edit fails here
    with the file named rather than only in the audit.
    """
    declaration = read_declared_surfaces(REPOSITORY_ROOT / DECLARATION_NAME)
    assert declaration.declared, f"{DECLARATION_NAME} declares no surfaces"
    assert declaration.surfaces, f"{DECLARATION_NAME} declares an empty list"
