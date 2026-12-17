"""Refusing a malformed reading of a Concordat or Dependabot file.

Both readings below share one failure contract: a document that is not valid
YAML, is not a mapping, or holds an entry of the wrong shape is refused with the
file named and the reading that failed. Keeping that in one place is what makes
the refusals comparable — "the declaration is wrong" and "the file could not be
read" are different answers, and a caller must be able to tell them apart
without parsing a message.

Run via `make test`.
"""

import typing as typ

if typ.TYPE_CHECKING:
    from pathlib import Path

import yaml

from tests.support.errors import ReadingError


def read_text(path: Path, *, reader: str) -> str:
    """Return one file's text, naming the file when it cannot be read.

    Parameters
    ----------
    path:
        The file to read.
    reader:
        The reading on whose behalf it is read, for the failure.

    Returns
    -------
    str
        The file's text.

    Raises
    ------
    ReadingError
        If the file cannot be read, or is not valid UTF-8.
    """
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        # `UnicodeDecodeError` is a `ValueError`, not an `OSError`, so an
        # invalid byte would otherwise escape as a parser detail rather than a
        # reading failure naming the file.
        message = f"{path} could not be read: {error}"
        raise ReadingError(message, reader=reader, path=str(path)) from error


def parse_yaml(text: str, *, reader: str, path: str) -> object:
    """Return a decoded YAML document, naming the file on a parser failure.

    Parameters
    ----------
    text:
        The document's text.
    reader:
        The reading that failed.
    path:
        The file's name, for the refusal.

    Returns
    -------
    object
        Whatever the document decoded to; ``None`` for an empty document.

    Raises
    ------
    ReadingError
        If the text is not valid YAML.
    """
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as error:
        message = f"{path} is not valid YAML: {error}"
        raise ReadingError(message, reader=reader, path=path) from error


def mapping(value: object, *, label: str, reader: str, path: str) -> dict[str, object]:
    """Return one mapping, refusing anything else with the file named.

    Parameters
    ----------
    value:
        The decoded value to check.
    label:
        What the value is, for the refusal.
    reader:
        The reading that failed.
    path:
        The file's name, for the refusal.

    Returns
    -------
    dict[str, object]
        The value, narrowed to a mapping.

    Raises
    ------
    ReadingError
        If the value is not a mapping.
    """
    if not isinstance(value, dict):
        message = f"{path}: {label} must be a mapping, not {type(value).__name__}"
        raise ReadingError(message, reader=reader, path=path)
    return typ.cast("dict[str, object]", value)


def sequence(value: object, *, label: str, reader: str, path: str) -> list[object]:
    """Return one list, refusing anything else with the file named.

    Parameters
    ----------
    value:
        The decoded value to check.
    label:
        What the value is, for the refusal.
    reader:
        The reading that failed.
    path:
        The file's name, for the refusal.

    Returns
    -------
    list[object]
        The value, narrowed to a list.

    Raises
    ------
    ReadingError
        If the value is not a list.
    """
    if not isinstance(value, list):
        message = f"{path}: {label} must be a list, not {type(value).__name__}"
        raise ReadingError(message, reader=reader, path=path)
    return typ.cast("list[object]", value)


def strings(value: object, *, label: str, reader: str, path: str) -> tuple[str, ...]:
    """Return one list of strings, defaulting an absent key to empty.

    Parameters
    ----------
    value:
        The decoded value, or ``None`` for an absent key.
    label:
        What the value is, for the refusal.
    reader:
        The reading that failed.
    path:
        The file's name, for the refusal.

    Returns
    -------
    tuple[str, ...]
        The entries; empty when the key is absent.

    Raises
    ------
    ReadingError
        If the value is not a list, or holds a non-string entry.
    """
    if value is None:
        return ()
    entries = sequence(value, label=label, reader=reader, path=path)
    if not all(isinstance(entry, str) for entry in entries):
        message = f"{path}: {label} entries must be strings"
        raise ReadingError(message, reader=reader, path=path)
    return tuple(typ.cast("list[str]", entries))
