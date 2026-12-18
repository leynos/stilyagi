"""Immutable document facts needed by rule projection and suppressions.

These records carry semantic facts decoded at extraction. They retain no
bridge JSON mappings; region attributes are stored as immutable entry tuples.
Source spans remain candidates for source-byte and UTF-8 checks at the rule
boundary before they can locate a finding.
"""

import dataclasses as dc
import typing as typ

if typ.TYPE_CHECKING:
    from stilyagi.model.region import RegionOwner, RegionSegment
    from stilyagi.model.source import SourceSpan


@dc.dataclass(frozen=True, slots=True)
class IrNode:
    """One located syntax node available to rule projection.

    Parameters
    ----------
    span:
        Candidate UTF-8 byte interval in the original source.
    node_id:
        Node identity used by region origins and segment ownership.
    kind:
        Syntax-node kind, when provided.

    Examples
    --------
    >>> from stilyagi.model.source import SourceSpan
    >>> IrNode(SourceSpan(0, 3), "n1", "heading").node_id
    'n1'
    """

    span: SourceSpan
    node_id: str | None = None
    kind: str | None = None


@dc.dataclass(frozen=True, slots=True)
class IrRuleRegion:
    """Structural facts a region contributes to builtin rules.

    Parameters
    ----------
    region_id:
        Identity of the region in its document.
    kind:
        Region kind used by rule targeting.
    syntax:
        Source syntax used by rule targeting.
    scope:
        Ordered semantic scope path.
    heading_depth:
        Heading level when an integer level was provided.
    attrs:
        Decoded region attribute entries in extraction order.
    segments:
        Ordered source-backed and synthetic text segments.
    origin_nodes:
        Node identities used to locate the region's structural span.
    owner:
        Code entity documented by this region, when known.

    Examples
    --------
    >>> IrRuleRegion("r1", "paragraph").segments
    ()
    """

    region_id: str
    kind: str
    syntax: str = "markdown"
    scope: tuple[str, ...] = ()
    heading_depth: int | None = None
    attrs: tuple[tuple[str, object], ...] = ()
    segments: tuple[RegionSegment, ...] = ()
    origin_nodes: tuple[str, ...] = ()
    owner: RegionOwner | None = None


@dc.dataclass(frozen=True, slots=True)
class IrSuppression:
    """One suppression directive before code-prefix expansion.

    Parameters
    ----------
    kind:
        Directive kind, such as ``file``, ``range``, or ``inline``.
    codes:
        Ordered code prefixes named by the directive.
    span:
        UTF-8 byte interval occupied by the directive, when known.
    range_role:
        Whether a range directive opens or closes its interval.

    Examples
    --------
    >>> IrSuppression("file", ("STY",)).codes
    ('STY',)
    """

    kind: str
    codes: tuple[str, ...] = ()
    span: SourceSpan | None = None
    range_role: str | None = None


@dc.dataclass(frozen=True, slots=True)
class IrProjection:
    """Decoded facts and recoveries retained for rule evaluation.

    Parameters
    ----------
    regions:
        Structural regions in document order.
    nodes:
        Located syntax nodes in document order.
    suppressions:
        Suppression directives in document order.
    anomaly_counts:
        Fixed-label recovery counts collected during decoding. The rule
        runner reports these together with recoveries that require source
        bytes, once per document.

    Examples
    --------
    >>> IrProjection().anomaly_counts
    ()
    """

    regions: tuple[IrRuleRegion, ...] = ()
    nodes: tuple[IrNode, ...] = ()
    suppressions: tuple[IrSuppression, ...] = ()
    anomaly_counts: tuple[tuple[str, int], ...] = ()
