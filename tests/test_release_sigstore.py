"""Specify how a Sigstore bundle's DSSE payload is read.

A bundle is evidence only while its envelope says it carries an in-toto
statement. The reader rejects a foreign payload type, a payload that is not a
JSON object, and a file with no bundle at all; that branch decides which signed
documents may satisfy provenance coverage, so removing it must fail here.
"""

import base64
import json
import typing as typ

import pytest
from release_provenance import ProvenanceRecordError
from release_sigstore import read_bundle_statements

from tests.support.release_assets_fixtures import bundle_document

if typ.TYPE_CHECKING:
    import pathlib

_IN_TOTO = "application/vnd.in-toto+json"

#: A valid in-toto statement naming one asset.
_STATEMENT: typ.Final = {"subject": [{"name": "a.whl", "digest": {"sha256": "ab"}}]}


def _payload(statement: object) -> str:
    """Return ``statement`` base64-encoded as a DSSE payload."""
    return base64.b64encode(json.dumps(statement).encode("utf-8")).decode("ascii")


def _bundle(statement: object, *, payload_type: str = _IN_TOTO) -> str:
    """Return one bundle JSON document carrying ``statement``."""
    document = bundle_document(_payload(statement))
    envelope = typ.cast("dict[str, object]", document["dsseEnvelope"])
    envelope["payloadType"] = payload_type
    return json.dumps(document)


def test_a_bundle_with_a_foreign_payload_type_is_refused(
    tmp_path: pathlib.Path,
) -> None:
    """A signed document that is not an in-toto statement attests nothing."""
    path = tmp_path / "foreign.sigstore.json"
    path.write_text(
        _bundle(_STATEMENT, payload_type="application/octet-stream"),
        encoding="utf-8",
    )
    with pytest.raises(ProvenanceRecordError, match="payload type"):
        read_bundle_statements(path)


def test_a_bundle_whose_payload_is_not_an_object_is_refused(
    tmp_path: pathlib.Path,
) -> None:
    """A JSON payload that is not an object holds no statement."""
    path = tmp_path / "list.sigstore.json"
    path.write_text(_bundle([1, 2]), encoding="utf-8")
    with pytest.raises(ProvenanceRecordError, match="holds no statement"):
        read_bundle_statements(path)


def test_an_empty_bundle_file_is_refused(tmp_path: pathlib.Path) -> None:
    """A file with no non-blank line holds no bundle."""
    path = tmp_path / "empty.sigstore.json"
    path.write_text("", encoding="utf-8")
    with pytest.raises(ProvenanceRecordError, match="holds no bundle"):
        read_bundle_statements(path)


def test_a_valid_bundle_returns_one_statement_per_line(
    tmp_path: pathlib.Path,
) -> None:
    """JSON lines are separate statements, and each is returned as its own."""
    path = tmp_path / "lines.sigstore.json"
    path.write_text(
        "\n".join([_bundle(_STATEMENT), _bundle(_STATEMENT)]), encoding="utf-8"
    )
    records = read_bundle_statements(path)
    assert len(records) == 2, records
    for raw_record in records:
        record = typ.cast("dict[str, object]", raw_record)
        result = typ.cast("dict[str, object]", record["verificationResult"])
        assert result["statement"] == _STATEMENT, record
