"""Property coverage for caller-supplied identity through the engine API.

The named tests pin representative identity spellings. These properties drive
`engine.extract_document_result` over arbitrary `path` and `uri` values —
including `None`, the empty string, separators, non-ASCII text, `file:` and
`urn:` prefixes, and the `<stdin>` placeholder — and state that both
components appear verbatim in the typed IR and in the canonical JSON while the
content hash remains the anonymous one.
"""

import json
import typing as typ

from hypothesis import given, settings
from hypothesis import strategies as st
from stilyagi import engine, model

type JSONType = dict[str, JSONType] | list[JSONType] | str | int | float | bool | None

_IDENTITY: typ.Final[st.SearchStrategy[str | None]] = st.one_of(
    st.none(),
    st.text(max_size=24),
    st.sampled_from((
        "",
        "..",
        "docs\\guide.md",
        "café/文档.md",
        "file:///repo/docs/guide.md",
        "urn:stilyagi:guide",
        "<stdin>",
    )),
)

_SYNTAXES = (
    (model.Syntax.MARKDOWN, "# Heading\n"),
    (model.Syntax.PYTHON_DOCSTRING, '"""Module docs."""\n'),
    (model.Syntax.RUST_DOC_COMMENT, "/// Doc comment\npub fn example() {}\n"),
)


@settings(max_examples=40, deadline=None)
@given(path=_IDENTITY, uri=_IDENTITY)
def test_generated_identity_is_recorded_verbatim_and_hash_independent(
    path: str | None,
    uri: str | None,
) -> None:
    """Record generated identity verbatim in typed IR and canonical JSON."""
    for syntax, source in _SYNTAXES:
        result = engine.extract_document_result(source, syntax, path=path, uri=uri)
        anonymous = engine.extract_document_result(source, syntax)
        ir = result.document.ir
        assert ir is not None, "expected canonical IR from the typed model"
        document = typ.cast("dict[str, JSONType]", ir["document"])
        anonymous_ir = anonymous.document.ir
        assert anonymous_ir is not None, "expected anonymous canonical IR"
        anonymous_document = typ.cast("dict[str, JSONType]", anonymous_ir["document"])
        assert document["path"] == path, (
            f"expected {syntax.value} IR to record the generated path verbatim"
        )
        assert document["uri"] == uri, (
            f"expected {syntax.value} IR to record the generated URI verbatim"
        )
        assert document["content_hash"] == anonymous_document["content_hash"], (
            f"expected {syntax.value} content hash to ignore identity"
        )
        canonical_json = result.canonical_json
        assert canonical_json is not None, "expected canonical JSON from the bridge"
        canonical = typ.cast("dict[str, JSONType]", json.loads(canonical_json))
        canonical_document = typ.cast("dict[str, JSONType]", canonical["document"])
        assert canonical_document["path"] == path, (
            f"expected {syntax.value} canonical JSON to record the path verbatim"
        )
        assert canonical_document["uri"] == uri, (
            f"expected {syntax.value} canonical JSON to record the URI verbatim"
        )
