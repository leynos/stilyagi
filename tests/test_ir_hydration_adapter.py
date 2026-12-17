"""Public engine hydration keeps Rust's canonical IR contract intact."""

import json

import pytest
from stilyagi import engine, model

from tests.support.assertions import assert_with_context


def test_hydrate_ir_json_roundtrips_typed_document_and_canonical_bytes() -> None:
    """Restore the typed document and retain Rust's canonical JSON bytes."""
    extracted = engine.extract_document_result(
        "# Café\r\n",
        model.Syntax.MARKDOWN,
        path="docs/guide.md",
    )
    assert extracted.canonical_json is not None, (
        "Rust extraction must provide canonical IR"
    )

    hydrated = engine.hydrate_ir_json(extracted.canonical_json)

    assert hydrated.document == extracted.document, (
        "hydration must restore the same typed IR"
    )
    assert hydrated.canonical_json == extracted.canonical_json, (
        "hydration must retain Rust's exact canonical bytes"
    )


@pytest.mark.parametrize(
    "canonical_json",
    [
        pytest.param("{", id="truncated-json"),
        pytest.param("[]", id="wrong-json-root"),
    ],
)
def test_hydrate_ir_json_rejects_malformed_payloads(
    canonical_json: str,
) -> None:
    """Reject malformed JSON and roots that cannot describe an IR document."""
    with pytest.raises(engine.BridgeExtractionError):
        engine.hydrate_ir_json(canonical_json)


def test_hydrate_ir_json_rejects_malformed_known_region_fields() -> None:
    """Reject malformed values for fields in the currently supported IR."""
    original = engine.extract_document_result("# Title", model.Syntax.MARKDOWN)
    assert original.canonical_json is not None, (
        "the source payload must be canonical IR"
    )
    payload = json.loads(original.canonical_json)
    payload["regions"][0]["kind"] = 42

    with pytest.raises(engine.BridgeExtractionError):
        engine.hydrate_ir_json(json.dumps(payload))


_PRODUCER_SOURCES = {
    model.Syntax.MARKDOWN: "# Heading\n",
    model.Syntax.PYTHON_DOCSTRING: 'def f():\n    """Doc."""\n',
    model.Syntax.RUST_DOC_COMMENT: "/// Doc.\npub fn f() {}\n",
}


@pytest.mark.parametrize("syntax", list(_PRODUCER_SOURCES), ids=lambda s: s.value)
def test_hydrate_ir_json_roundtrips_canonical_ir_from_every_producer(
    syntax: model.Syntax,
) -> None:
    """Restore canonical IR emitted by any v1 producer, not just Markdown.

    The IR envelope is meant to be extension-agnostic. Reading the document's
    source *format* back as an extractor identity made hydration fail for the
    Python and Rust producers, so this pins the portable behaviour.
    """
    extracted = engine.extract_document_result(_PRODUCER_SOURCES[syntax], syntax)
    assert extracted.canonical_json is not None, (
        f"the {syntax.value} producer must provide canonical IR"
    )

    hydrated = engine.hydrate_ir_json(extracted.canonical_json)

    assert_with_context(
        hydrated.document == extracted.document,
        f"hydration must restore the same typed IR for {syntax.value}",
    )
    assert_with_context(
        hydrated.document.syntax is syntax,
        f"hydration must recover the {syntax.value} extractor identity",
    )


@pytest.mark.parametrize(
    "version",
    ["1.0.0", "1.2.0", "1.9.0", "1.2.0+build.1", "1.3.0-rc.1"],
    ids=["oldest-minor", "mid-minor", "newest-minor", "build", "prerelease"],
)
def test_hydrate_ir_json_accepts_same_major_schema_versions(version: str) -> None:
    """Accept a same-major schema version, as RFC 0001 §9 requires."""
    original = engine.extract_document_result("# Title", model.Syntax.MARKDOWN)
    assert original.canonical_json is not None, "the payload must be canonical IR"
    payload = json.loads(original.canonical_json)
    payload["schema_version"] = version

    hydrated = engine.hydrate_ir_json(json.dumps(payload))

    # The schema version is carried in ``document.ir``, so a whole-document
    # comparison would flag the deliberately changed version. The contract
    # that must hold is that the regions and extractor identity are preserved.
    assert_with_context(
        hydrated.document.regions == original.document.regions,
        f"a same-major schema version ({version}) must restore the same regions",
    )
    assert_with_context(
        hydrated.document.syntax is original.document.syntax,
        f"a same-major schema version ({version}) must keep the extractor identity",
    )
    assert_with_context(
        hydrated.document.ir is not None,
        "a same-major version must yield IR",
    )


@pytest.mark.parametrize(
    "version",
    ["0.9.0", "2.0.0"],
    ids=["older-major", "newer-major"],
)
def test_hydrate_ir_json_rejects_other_major_schema_versions(version: str) -> None:
    """Reject an incompatible schema major, as RFC 0001 §9 requires."""
    original = engine.extract_document_result("# Title", model.Syntax.MARKDOWN)
    assert original.canonical_json is not None, "the payload must be canonical IR"
    payload = json.loads(original.canonical_json)
    payload["schema_version"] = version

    with pytest.raises(engine.BridgeExtractionError):
        engine.hydrate_ir_json(json.dumps(payload))
