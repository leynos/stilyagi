"""Tests that Markdown IR metadata matches the source bytes.

The Rust producer validates ``content_hash`` and ``line_index`` before
returning IR. These tests recompute both values from the Python input and
compare them with the decoded ``ir_json`` payload, so the Python boundary
cannot silently accept stale metadata.
"""

import hashlib
import typing as typ

import pytest
from stilyagi import engine, model

if typ.TYPE_CHECKING:
    import collections.abc as cabc


def _canonical_metadata(document: model.Document) -> cabc.Mapping[str, object]:
    """Return the canonical IR mapping from one extracted document.

    Parameters
    ----------
    document:
        Extracted document that carries an IR payload.

    Returns
    -------
    collections.abc.Mapping[str, object]
        Decoded canonical IR envelope.

    Raises
    ------
    AssertionError
        If the document carries no IR payload.
    """
    ir = document.ir
    assert ir is not None, "expected Markdown IR payload"
    return ir


def _expected_line_index(source: str) -> list[int]:
    """Return byte offsets for each line start plus the document end.

    Parameters
    ----------
    source:
        Source text whose UTF-8 bytes are indexed.

    Returns
    -------
    list[int]
        Byte offsets for every line start and the end-of-document offset.
    """
    encoded = source.encode("utf-8")
    offsets = [0]
    for offset, byte in enumerate(encoded):
        if byte == 0x0A:
            offsets.append(offset + 1)
    if offsets[-1] != len(encoded):
        offsets.append(len(encoded))
    return offsets


@pytest.mark.parametrize(
    "source",
    [
        pytest.param("", id="empty"),
        pytest.param("Zażółć gęślą jaźń 🫖", id="unicode"),
        pytest.param("first\r\nsecond\r\n", id="crlf"),
        pytest.param("first\nsecond\n", id="trailing-newline"),
    ],
)
def test_markdown_ir_metadata_matches_source_bytes(source: str) -> None:
    """Recomputed metadata from the input matches the decoded bridge payload."""
    document = engine.extract_document(source, model.Syntax.MARKDOWN)
    metadata = _canonical_metadata(document)

    expected_hash = "sha256:" + hashlib.sha256(source.encode("utf-8")).hexdigest()
    document_metadata = metadata.get("document")
    assert isinstance(document_metadata, dict), "expected document metadata object"
    assert document_metadata.get("content_hash") == expected_hash, (
        "content hash mismatch"
    )
    assert metadata.get("line_index") == _expected_line_index(source), (
        "line index mismatch"
    )
