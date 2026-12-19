"""Decode optional bridge fields into immutable document facts."""

import logging
import typing as typ

from stilyagi import model
from stilyagi.engine.ir_mapping import (
    ir_mapping,
    is_sequence,
    segment_with_text,
    source_span,
    string_tuple,
)
from stilyagi.engine.projection_anomalies import (
    AnomalyTally,
    anomaly_snapshot,
)
from stilyagi.model.ir_projection import (
    IrNode,
    IrProjection,
    IrRuleRegion,
    IrSuppression,
)
from stilyagi.model.region import RegionOwner, RegionSegment

if typ.TYPE_CHECKING:
    import collections.abc as cabc

_LOGGER = logging.getLogger(__name__)


class _ErrorSpanPayload(typ.TypedDict):
    """Only a start offset is needed to locate an anomaly."""

    byte_start: typ.NotRequired[object]


class IrErrorPayload(typ.TypedDict):
    """Untrusted optional fields of an extraction anomaly."""

    code: typ.NotRequired[object]
    message: typ.NotRequired[object]
    span: typ.NotRequired[object]


class _SourceSpanPayload(_ErrorSpanPayload):
    """Source-backed text also needs an exclusive end offset."""

    byte_end: typ.NotRequired[object]


class _SegmentPayload(typ.TypedDict):
    """Untrusted fragment fields."""

    text: typ.NotRequired[object]
    source: typ.NotRequired[object]
    synthetic: typ.NotRequired[object]
    node: typ.NotRequired[object]


class _RegionPayload(typ.TypedDict):
    """Untrusted region fields used by fix planning."""

    kind: typ.NotRequired[object]
    segments: typ.NotRequired[object]
    attrs: typ.NotRequired[object]
    id: typ.NotRequired[object]
    syntax: typ.NotRequired[object]
    scope: typ.NotRequired[object]
    origin_nodes: typ.NotRequired[object]
    owner: typ.NotRequired[object]


class _DocumentMetadataPayload(typ.TypedDict):
    """Untrusted source identity and content metadata fields."""

    path: typ.NotRequired[object]
    uri: typ.NotRequired[object]
    syntax: typ.NotRequired[object]
    natural_language: typ.NotRequired[object]
    encoding: typ.NotRequired[object]
    content_hash: typ.NotRequired[object]


class _EnvelopePayload(typ.TypedDict):
    """Document fields used by diagnostics and fix planning."""

    regions: typ.NotRequired[object]
    errors: typ.NotRequired[object]
    line_index: typ.NotRequired[object]
    document: typ.NotRequired[object]
    nodes: typ.NotRequired[object]
    suppressions: typ.NotRequired[object]


def _items(value: object) -> cabc.Sequence[object]:
    """Treat absent and text-valued collections as empty."""
    return value if is_sequence(value) else ()


def _string(value: object) -> str | None:
    """Preserve strings without coercing identifiers."""
    return value if isinstance(value, str) else None


def _metadata(envelope: _EnvelopePayload) -> model.DocumentMetadata:
    """Decode caller-supplied identity and content metadata tolerantly."""
    raw = typ.cast(
        "_DocumentMetadataPayload | None",
        ir_mapping(envelope.get("document")),
    )
    if raw is None:
        return model.DocumentMetadata()
    return model.DocumentMetadata(
        path=_string(raw.get("path")),
        uri=_string(raw.get("uri")),
        syntax=_string(raw.get("syntax")),
        natural_language=_string(raw.get("natural_language")),
        encoding=_string(raw.get("encoding")),
        content_hash=_string(raw.get("content_hash")),
    )


def _byte_start_from_span(value: object) -> int | None:
    """Read an error offset without requiring an end offset."""
    span = typ.cast("_ErrorSpanPayload | None", ir_mapping(value))
    start = span.get("byte_start") if span is not None else None
    return start if isinstance(start, int) else None


def _errors(envelope: _EnvelopePayload) -> cabc.Iterator[model.IrError]:
    """Preserve error order and report skipped entries at the decoding boundary."""
    identity = ir_mapping(envelope.get("document"))
    for entry in _items(envelope.get("errors")):
        error = typ.cast("IrErrorPayload | None", ir_mapping(entry))
        if error is None:
            path = identity.get("path") if identity else None
            _LOGGER.warning(
                "skipping malformed IR error entry for %s: %r",
                path or "<unknown>",
                entry,
            )
            continue
        yield model.IrError(
            code=_string(error.get("code")),
            message=str(error.get("message", "")),
            byte_start=_byte_start_from_span(error.get("span")),
        )


def _line_index(value: object) -> tuple[int, ...] | None:
    """Require a complete sequence so line numbers cannot shift."""
    if not is_sequence(value) or not all(isinstance(item, int) for item in value):
        return None
    return tuple(typ.cast("cabc.Sequence[int]", value))


def _mappings(
    value: object, anomalies: AnomalyTally, category: str
) -> cabc.Iterator[cabc.Mapping[str, object]]:
    """Count each rejected structural entry under its enclosing collection."""
    for item in _items(value):
        mapping = ir_mapping(item)
        if mapping is None:
            anomalies[category] += 1
        else:
            yield mapping


def _nodes(value: object, anomalies: AnomalyTally) -> cabc.Iterator[IrNode]:
    """Yield located nodes, recording malformed entries and spans."""
    for node in _mappings(value, anomalies, "malformed_node"):
        span = source_span(node.get("span"))
        if span is None:
            anomalies["invalid_node_span"] += 1
            continue
        yield IrNode(span, _string(node.get("id")), _string(node.get("kind")))


def _owner(value: object, anomalies: AnomalyTally) -> RegionOwner | None:
    """Return valid owner metadata and count an unusable advertised owner."""
    match value:
        case None:
            return None
        case {"kind": str() as kind}:
            name, qualname = value.get("name"), value.get("qualname")
            if isinstance(name, str | None) and isinstance(qualname, str | None):
                return RegionOwner(kind, name, qualname)
    anomalies["malformed_region"] += 1
    return None


def _suppressions(value: object) -> cabc.Iterator[IrSuppression]:
    """Yield recognizable directives with tolerant codes and span decoding."""
    for raw in _items(value):
        suppression = ir_mapping(raw)
        if suppression is None:
            continue
        kind = suppression.get("kind")
        if isinstance(kind, str):
            yield IrSuppression(
                kind=kind,
                codes=string_tuple(suppression.get("codes")),
                span=source_span(suppression.get("span")),
                range_role=_string(suppression.get("range_role")),
            )


def _segments(
    value: object, anomalies: AnomalyTally
) -> tuple[tuple[RegionSegment, ...], bool]:
    """Decode fragments once and remember a rejected first source claim."""
    if not is_sequence(value):
        anomalies["malformed_region"] += 1
        return (), False
    segments: list[RegionSegment] = []
    first_valid = None
    for item in _mappings(value, anomalies, "malformed_segment"):
        raw = typ.cast("_SegmentPayload", item)
        raw_source = raw.get("source")
        source = typ.cast("_SourceSpanPayload | None", ir_mapping(raw_source))
        segment = _segment(raw, source, anomalies)
        if raw_source is not None and first_valid is None:
            first_valid = segment is not None
        if segment is not None:
            segments.append(segment)
    return tuple(segments), first_valid is False


def _segment(
    raw: _SegmentPayload, source: _SourceSpanPayload | None, anomalies: AnomalyTally
) -> RegionSegment | None:
    """Distinguish synthetic text from invalid source-backed fragments."""
    fragment = segment_with_text(raw)
    if fragment is None:
        anomalies["malformed_segment"] += 1
        return None
    _, text = fragment
    span = source_span(source)
    if raw.get("source") is not None and span is None:
        anomalies["invalid_segment_span"] += 1
        return None
    return RegionSegment(
        span=span,
        text=text,
        node=_string(raw.get("node")),
        synthetic_reason=_string(raw.get("synthetic")) if span is None else None,
    )


def _regions(
    value: object, anomalies: AnomalyTally
) -> tuple[tuple[model.IrRegion, ...], tuple[IrRuleRegion, ...]]:
    """Retain anonymous regions for fixes while projecting only identifiable ones."""
    regions: list[model.IrRegion] = []
    rules: list[IrRuleRegion] = []
    for item in _mappings(value, anomalies, "malformed_region"):
        raw = typ.cast("_RegionPayload", item)
        region, rule = _region(raw, anomalies)
        regions.append(region)
        if rule is not None:
            rules.append(rule)
    return tuple(regions), tuple(rules)


def _region(
    raw: _RegionPayload, anomalies: AnomalyTally
) -> tuple[model.IrRegion, IrRuleRegion | None]:
    """Count segment anomalies only for regions eligible for rule projection."""
    kind = _string(raw.get("kind"))
    region_id = _string(raw.get("id"))
    attrs = ir_mapping(raw.get("attrs")) or {}
    eligible = kind is not None and region_id is not None
    segments, invalid_first = _segments(
        raw.get("segments"), anomalies if eligible else AnomalyTally()
    )
    region = model.IrRegion(
        kind,
        tuple(model.IrSegment(s.span, s.text, s.synthetic_reason) for s in segments),
        is_yaml_frontmatter=kind == "frontmatter" and attrs.get("format") == "yaml",
        has_invalid_first_source=invalid_first,
    )
    if kind is None or region_id is None:
        anomalies["malformed_region"] += 1
        return region, None
    depth = attrs.get("depth")
    syntax = raw.get("syntax")
    attribute_items = tuple(
        (key, value) for key, value in attrs.items() if isinstance(key, str)
    )
    return region, IrRuleRegion(
        region_id=region_id,
        kind=kind,
        syntax=syntax if isinstance(syntax, str) else "markdown",
        scope=string_tuple(raw.get("scope")),
        heading_depth=depth if isinstance(depth, int) else None,
        attrs=attribute_items,
        segments=segments,
        origin_nodes=string_tuple(raw.get("origin_nodes")),
        owner=_owner(raw.get("owner"), anomalies),
    )


def decode_document_ir(payload: cabc.Mapping[str, object]) -> model.DocumentIr:
    """Decode a parsed IR envelope, retaining usable facts in extraction order.

    Parameters
    ----------
    payload:
        Object returned by the bridge JSON parser.

    Returns
    -------
    model.DocumentIr
        Typed facts for diagnostics, rule evaluation and edit verification.

    Examples
    --------
    >>> decode_document_ir({"errors": [{"message": 42}]}).errors
    (IrError(code=None, message='42', byte_start=None),)
    """
    envelope = typ.cast("_EnvelopePayload", payload)
    anomalies = AnomalyTally()
    nodes = tuple(_nodes(envelope.get("nodes"), anomalies))
    regions, rules = _regions(envelope.get("regions"), anomalies)
    return model.DocumentIr(
        regions=regions,
        errors=tuple(_errors(envelope)),
        line_index=_line_index(envelope.get("line_index")),
        projection=IrProjection(
            regions=rules,
            nodes=nodes,
            suppressions=tuple(_suppressions(envelope.get("suppressions"))),
            anomaly_counts=anomaly_snapshot(anomalies),
        ),
        metadata=_metadata(envelope),
    )
