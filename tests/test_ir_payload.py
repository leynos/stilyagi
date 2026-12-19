"""Exercise tolerant decoding of the native extraction payload."""

import logging

import hypothesis as hyp
import hypothesis.strategies as st
import pytest
from stilyagi import model
from stilyagi.engine import ir_payload


def test_segments_keep_only_usable_text_and_provenance() -> None:
    """Drop invalid source ranges without turning them into synthetic text."""
    segments = [
        {"source": {"byte_start": "bad"}},
        {"text": 4},
        {"text": "bad start", "source": {"byte_start": "bad", "byte_end": 3}},
        {"text": "bad end", "source": {"byte_start": 3, "byte_end": None}},
        {"text": "inverted", "source": {"byte_start": 2, "byte_end": 1}},
        {"text": "é", "source": {"byte_start": 0, "byte_end": 2}},
        {"text": " ", "synthetic": "softbreak_space"},
        {"text": "decoded", "source": None, "synthetic": 7},
    ]
    ir = ir_payload.decode_document_ir({"regions": [{"segments": segments}]})

    source, generated, decoded = ir.regions[0].segments
    assert source == model.IrSegment(model.SourceSpan(0, 2), "é"), (
        "the source segment should retain both UTF-8 bytes"
    )
    assert generated == model.IrSegment(None, " ", "softbreak_space"), (
        "a synthetic segment should retain its reason"
    )
    assert decoded == model.IrSegment(None, "decoded"), (
        "non-string synthetic reasons should be omitted"
    )


def test_non_mapping_first_source_marks_the_region_unverifiable() -> None:
    """Record a malformed opening source claim before a later valid segment."""
    ir = ir_payload.decode_document_ir({
        "regions": [
            {
                "kind": "frontmatter",
                "segments": [
                    {"text": "broken", "source": "not-a-span"},
                    {"text": "ok", "source": {"byte_start": 0, "byte_end": 2}},
                ],
            }
        ]
    })

    assert ir.regions[0].has_invalid_first_source, (
        "the first non-null source claim should be recorded as invalid"
    )


def test_document_metadata_decodes_identity_and_content_fields() -> None:
    """Expose documented metadata fields and ignore malformed envelopes."""
    metadata = model.DocumentMetadata(
        path="notes.md",
        uri="urn:stilyagi:notes",
        syntax="markdown",
        natural_language="en",
        encoding="utf-8",
        content_hash="sha256:abc",
    )
    ir = ir_payload.decode_document_ir({
        "document": {
            "path": metadata.path,
            "uri": metadata.uri,
            "syntax": metadata.syntax,
            "natural_language": metadata.natural_language,
            "encoding": metadata.encoding,
            "content_hash": metadata.content_hash,
        }
    })

    assert ir.metadata == metadata, "expected every metadata field to decode"
    assert (
        ir_payload.decode_document_ir({"document": "not-a-mapping"}).metadata
        == model.DocumentMetadata()
    ), "a non-mapping document envelope should yield empty metadata"
    assert ir_payload.decode_document_ir({}).metadata == model.DocumentMetadata(), (
        "an absent document envelope should yield empty metadata"
    )


def test_region_kinds_survive_missing_segments() -> None:
    """Retain every mapping region so unknown kinds remain observable."""
    ir = ir_payload.decode_document_ir({
        "regions": [{}, 7, {"kind": "future_kind"}, {"kind": False}]
    })

    assert tuple(region.kind for region in ir.regions) == (None, "future_kind", None), (
        "missing and non-string kinds should leave placeholders"
    )
    assert all(region.segments == () for region in ir.regions), (
        "absent segment collections should decode as empty tuples"
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ([0, 2, 4], (0, 2, 4)),
        ([], ()),
        ([-1, True], (-1, True)),
        ([0, "2"], None),
        ("012", None),
        (b"012", None),
    ],
)
def test_line_index_requires_an_integer_sequence(
    raw: object, expected: tuple[int, ...] | None
) -> None:
    """Preserve integer offsets and leave location validation to the checker."""
    ir = ir_payload.decode_document_ir({"line_index": raw})
    assert ir.line_index == expected, f"unexpected line index for {raw!r}"


def test_error_fields_are_coerced_independently() -> None:
    """Keep useful error fields even when adjacent fields are malformed."""
    ir = ir_payload.decode_document_ir({
        "errors": [
            {"message": 42, "span": {"byte_start": 48}},
            {"code": 7, "span": {"byte_start": "bad"}},
            {"code": "future", "message": "kept", "span": {"byte_start": -1}},
        ]
    })

    missing, malformed, future = ir.errors
    assert missing == model.IrError(None, "42", 48), (
        "stringify the message and preserve a start-only span"
    )
    assert malformed == model.IrError(None, "", None), (
        "discard an invalid code and offset and default the message"
    )
    assert future == model.IrError("future", "kept", -1), (
        "retain unknown codes and integer offsets"
    )


def test_non_mapping_error_warns_and_preserves_neighbours(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Report a skipped entry once while retaining both valid errors."""
    with caplog.at_level(logging.WARNING, logger=ir_payload.__name__):
        ir = ir_payload.decode_document_ir({
            "document": {"path": "notes.md"},
            "errors": [{"code": "first"}, "malformed", {"code": "last"}],
        })

    assert tuple(error.code for error in ir.errors) == ("first", "last"), (
        "the malformed error should be skipped in place"
    )
    records = [
        record for record in caplog.records if record.name == ir_payload.__name__
    ]
    assert len(records) == 1, "expected one decoder warning"
    assert records[0].levelno == logging.WARNING, "unexpected log severity"
    assert records[0].getMessage() == (
        "skipping malformed IR error entry for notes.md: 'malformed'"
    ), "the warning should identify the document and rejected entry"


@pytest.mark.parametrize("errors", [None, "text", b"bytes", {"code": "single"}])
def test_non_sequence_errors_are_empty(errors: object) -> None:
    """Ignore text and other non-collection error fields."""
    ir = ir_payload.decode_document_ir({"errors": errors})
    assert not ir.errors, "a malformed collection should produce no errors"


_JSON_KEYS = (
    st.sampled_from((
        "regions",
        "kind",
        "segments",
        "source",
        "text",
        "errors",
        "span",
        "line_index",
    ))
    | st.text()
)
_JSON_VALUES = st.recursive(
    st.none()
    | st.booleans()
    | st.integers()
    | st.floats(allow_nan=False, allow_infinity=False)
    | st.text(),
    lambda children: st.lists(children) | st.dictionaries(_JSON_KEYS, children),
    max_leaves=24,
)


@hyp.given(payload=st.dictionaries(_JSON_KEYS, _JSON_VALUES, max_size=8))
def test_nested_json_always_decodes_into_tuples(payload: dict[str, object]) -> None:
    """Accept arbitrary nested objects without leaking mutable collections."""
    ir = ir_payload.decode_document_ir(payload)

    assert isinstance(ir.regions, tuple), "expected a region tuple"
    assert isinstance(ir.errors, tuple), "expected an error tuple"
    assert ir.line_index is None or isinstance(ir.line_index, tuple), (
        "line starts must be absent or a tuple"
    )
    assert all(isinstance(region.segments, tuple) for region in ir.regions), (
        "all retained regions must hold segment tuples"
    )
