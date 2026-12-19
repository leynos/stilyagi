"""Validate decoded region spans against source bytes for builtin rules.

Bridge serialization is decoded before these helpers run. This module owns
source-dependent checks and computes structural spans from typed origins.
"""

import typing as typ

from stilyagi.model.region import RegionSegment, RegionView
from stilyagi.model.source import SourceSpan, source_text_matches

if typ.TYPE_CHECKING:
    import collections.abc as cabc

    from stilyagi.engine.projection_anomalies import AnomalyTally
    from stilyagi.model.ir_projection import IrRuleRegion

__all__ = ["region_view"]


def region_view(
    region: IrRuleRegion,
    nodes: cabc.Mapping[str, SourceSpan],
    source_bytes: bytes | None,
    anomalies: AnomalyTally,
) -> RegionView:
    """Project one decoded region after validating its source-backed text.

    Parameters
    ----------
    region:
        Decoded structural region facts.
    nodes:
        Located node spans by identity, used for the region's origin span.
    source_bytes:
        Original file bytes, or ``None`` when the caller has none.
    anomalies:
        Projection recovery tally updated for source mismatches.

    Returns
    -------
    RegionView
        Region whose source-backed segments address their advertised text.

    Examples
    --------
    >>> from stilyagi.engine.projection_anomalies import AnomalyTally
    >>> from stilyagi.model.ir_projection import IrRuleRegion
    >>> region_view(IrRuleRegion("r1", "paragraph"), {}, None, AnomalyTally()).kind
    'paragraph'
    """
    segments = tuple(_region_segments(region, source_bytes, anomalies))
    node_span = _bounding_span(
        nodes[node_id] for node_id in region.origin_nodes if node_id in nodes
    )
    attrs = dict(region.attrs)
    if region.heading_depth is not None:
        attrs.setdefault("depth", region.heading_depth)
    return RegionView(
        region_id=region.region_id,
        kind=region.kind,
        syntax=region.syntax,
        scope=region.scope,
        attrs=attrs,
        segments=segments,
        span=node_span
        if node_span is not None
        else _bounding_span(
            segment.span for segment in segments if segment.span is not None
        ),
        node_span=node_span,
        owner=region.owner,
    )


def _bounding_span(spans: cabc.Iterable[SourceSpan]) -> SourceSpan | None:
    """Return the span covering every supplied span, or ``None`` when empty."""
    materialized = list(spans)
    if not materialized:
        return None
    return SourceSpan(
        min(span.byte_start for span in materialized),
        max(span.byte_end for span in materialized),
    )


def _region_segments(
    region: IrRuleRegion,
    source_bytes: bytes | None,
    anomalies: AnomalyTally,
) -> cabc.Iterator[RegionSegment]:
    """Yield source-checked segments and demote mismatches to synthetic text."""
    if source_bytes is None:
        yield from region.segments
        return
    for segment in region.segments:
        if segment.span is not None and not source_text_matches(
            source_bytes, segment.span, segment.text
        ):
            anomalies["source_mismatch"] += 1
            yield RegionSegment(
                span=None,
                text=segment.text,
                node=segment.node,
                synthetic_reason="source_mismatch",
            )
        else:
            yield segment
