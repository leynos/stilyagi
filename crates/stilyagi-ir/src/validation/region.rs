//! Region, segment, and suppression checks for the IR envelope.
//!
//! These are RFC 0001 §7's region invariants made executable for every
//! producer: segments reconstruct region text, a segment has exactly one
//! origin, a source-backed span slices to its own text, origins and parents
//! resolve, and a region never claims a syntax the document does not have.

use std::{collections::BTreeSet, fmt};

use crate::{
    IrDocument,
    IrRegion,
    validation::{EnvelopeFinding, reject_duplicate},
};

/// Render a region, segment, tree-syntax, or suppression finding.
pub(super) fn render(finding: &EnvelopeFinding, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
    match finding {
        EnvelopeFinding::RegionTextMismatch { .. }
        | EnvelopeFinding::ParentRegionUnresolved { .. }
        | EnvelopeFinding::RegionSyntaxMismatch { .. } => render_link(finding, formatter),
        EnvelopeFinding::SegmentOriginInvalid { .. }
        | EnvelopeFinding::SegmentSourceMismatch { .. }
        | EnvelopeFinding::SegmentNodeUnresolved { .. }
        | EnvelopeFinding::OriginNodeInvalid { .. } => render_segment(finding, formatter),
        EnvelopeFinding::TreeSyntaxMismatch { .. } => render_tree(finding, formatter),
        EnvelopeFinding::SuppressionOriginUnresolved { .. }
        | EnvelopeFinding::SuppressionSpanInvalid { .. } => render_suppression(finding, formatter),
        _ => super::envelope::render_unexpected(finding, formatter),
    }
}

/// Render a region identity, text, or parent-link finding.
fn render_link(finding: &EnvelopeFinding, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
    match finding {
        EnvelopeFinding::RegionTextMismatch { region } => {
            write!(formatter, "region text mismatch id={region}")
        }
        EnvelopeFinding::ParentRegionUnresolved { region, parent } => write!(
            formatter,
            "region id={region} parent_region={parent} does not resolve"
        ),
        EnvelopeFinding::RegionSyntaxMismatch {
            region,
            expected,
            actual,
        } => write!(
            formatter,
            "region id={region} syntax mismatch expected={expected} actual={actual}"
        ),
        _ => super::envelope::render_unexpected(finding, formatter),
    }
}

/// Render a segment origin or source-mapping finding.
fn render_segment(finding: &EnvelopeFinding, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
    match finding {
        EnvelopeFinding::SegmentOriginInvalid {
            region,
            source_present,
            synthetic_present,
        } => write!(
            formatter,
            concat!(
                "segment origin invalid region id={} source_present={} ",
                "synthetic_present={}",
            ),
            region, source_present, synthetic_present
        ),
        // The segment text is source prose, so the rendered diagnostic names
        // only the region, span, and text length. Producers persist this
        // string in `IrError.message`, which must not leak document content.
        EnvelopeFinding::SegmentSourceMismatch { region, text, span } => write!(
            formatter,
            "source segment mismatch region id={region} segment_text_bytes={} span={span:?}",
            text.len()
        ),
        EnvelopeFinding::SegmentNodeUnresolved { region, node } => write!(
            formatter,
            "region id={region} segment names unknown node {node}"
        ),
        EnvelopeFinding::OriginNodeInvalid { region, origin } => match origin {
            Some(node) => write!(
                formatter,
                "region id={region} origin_nodes contains unknown node {node}"
            ),
            None => write!(formatter, "region id={region} origin_nodes is empty"),
        },
        _ => super::envelope::render_unexpected(finding, formatter),
    }
}

/// Render a tree-syntax finding.
fn render_tree(finding: &EnvelopeFinding, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
    match finding {
        EnvelopeFinding::TreeSyntaxMismatch {
            tree,
            expected,
            actual,
        } => write!(
            formatter,
            "tree id={tree} syntax mismatch expected={expected} actual={actual}"
        ),
        _ => super::envelope::render_unexpected(finding, formatter),
    }
}

/// Render a suppression origin or span finding.
fn render_suppression(
    finding: &EnvelopeFinding,
    formatter: &mut fmt::Formatter<'_>,
) -> fmt::Result {
    match finding {
        EnvelopeFinding::SuppressionOriginUnresolved {
            suppression,
            origin,
        } => write!(
            formatter,
            "suppression id={suppression} origin={origin} does not resolve"
        ),
        EnvelopeFinding::SuppressionSpanInvalid {
            suppression,
            origin,
            span,
        } => write!(
            formatter,
            "suppression span mismatch id={suppression} origin={origin} span={span:?}"
        ),
        _ => super::envelope::render_unexpected(finding, formatter),
    }
}

/// Identifier lookups shared by the region checks.
struct RegionRefs<'document> {
    /// Region identifiers declared by the document.
    region_ids: BTreeSet<&'document str>,
    /// Node identifiers declared by the document.
    node_ids: BTreeSet<&'document str>,
}

/// Check every region and suppression in `document`.
pub(super) fn validate_regions(document: &IrDocument, source: &str) -> Result<(), EnvelopeFinding> {
    reject_duplicate(
        document.regions.iter().map(|region| region.id.as_str()),
        |id| EnvelopeFinding::DuplicateRegionId { id },
    )?;

    let refs = RegionRefs {
        region_ids: document
            .regions
            .iter()
            .map(|region| region.id.as_str())
            .collect(),
        node_ids: document.nodes.iter().map(|node| node.id.as_str()).collect(),
    };

    for region in &document.regions {
        validate_region(region, document, &refs, source)?;
    }
    validate_suppression_refs(document, source, &refs)
}

/// Check one region's syntax, text, segments, origins, and parent link.
fn validate_region(
    region: &IrRegion,
    document: &IrDocument,
    refs: &RegionRefs<'_>,
    source: &str,
) -> Result<(), EnvelopeFinding> {
    if region.syntax != document.document.syntax {
        return Err(EnvelopeFinding::RegionSyntaxMismatch {
            region: region.id.clone(),
            expected: document.document.syntax.clone(),
            actual: region.syntax.clone(),
        });
    }
    if !region.segments_reconstruct_text() {
        return Err(EnvelopeFinding::RegionTextMismatch {
            region: region.id.clone(),
        });
    }
    validate_segments(region, source, refs)?;
    validate_origin_nodes(region, refs)?;
    validate_parent_region(region, refs)
}

/// Check that each segment has one origin, a truthful span, and a known node.
///
/// A source-backed segment carries both a span and the node that produced it.
/// The node is a separate reference from the region-level `origin_nodes`, so a
/// document can name a node here that no longer exists — for example after a
/// hand-edited or partially migrated canonical JSON — and the region check would
/// not catch it.
fn validate_segments(
    region: &IrRegion,
    source: &str,
    refs: &RegionRefs<'_>,
) -> Result<(), EnvelopeFinding> {
    for segment in &region.segments {
        if segment.source.is_some() == segment.synthetic.is_some() {
            return Err(EnvelopeFinding::SegmentOriginInvalid {
                region: region.id.clone(),
                source_present: segment.source.is_some(),
                synthetic_present: segment.synthetic.is_some(),
            });
        }
        let Some(span) = segment.source else {
            continue;
        };
        let actual = source.get(span.byte_start..span.byte_end);
        if actual != Some(segment.text.as_str()) {
            return Err(EnvelopeFinding::SegmentSourceMismatch {
                region: region.id.clone(),
                text: segment.text.clone(),
                span,
            });
        }
        if let Some(node) = &segment.node
            && !refs.node_ids.contains(node.as_str())
        {
            return Err(EnvelopeFinding::SegmentNodeUnresolved {
                region: region.id.clone(),
                node: node.clone(),
            });
        }
    }
    Ok(())
}

/// Check that a region names at least one origin node, and that all resolve.
fn validate_origin_nodes(region: &IrRegion, refs: &RegionRefs<'_>) -> Result<(), EnvelopeFinding> {
    if region.origin_nodes.is_empty() {
        return Err(EnvelopeFinding::OriginNodeInvalid {
            region: region.id.clone(),
            origin: None,
        });
    }
    for origin in &region.origin_nodes {
        if !refs.node_ids.contains(origin.as_str()) {
            return Err(EnvelopeFinding::OriginNodeInvalid {
                region: region.id.clone(),
                origin: Some(origin.clone()),
            });
        }
    }
    Ok(())
}

/// Check that a declared parent region resolves.
fn validate_parent_region(region: &IrRegion, refs: &RegionRefs<'_>) -> Result<(), EnvelopeFinding> {
    let Some(parent) = &region.parent_region else {
        return Ok(());
    };
    if refs.region_ids.contains(parent.as_str()) {
        return Ok(());
    }
    Err(EnvelopeFinding::ParentRegionUnresolved {
        region: region.id.clone(),
        parent: parent.clone(),
    })
}

/// Validate suppression origins and spans using the shared directive checks.
fn validate_suppression_refs(
    document: &IrDocument,
    source: &str,
    refs: &RegionRefs<'_>,
) -> Result<(), EnvelopeFinding> {
    // Reuse the directive module's source-backed checks, then map their two
    // failure kinds onto dedicated findings so every adapter renders them with
    // the suppression's own identity rather than a region's.
    crate::suppression::validate_suppressions(&document.suppressions, source, &refs.node_ids)
        .map_err(suppression_finding)
}

/// Map a directive-validation error onto an envelope finding.
fn suppression_finding(error: crate::suppression::SuppressionValidationError) -> EnvelopeFinding {
    use crate::suppression::SuppressionValidationError;

    let (suppression_id, origin, span) = match error {
        SuppressionValidationError::OriginUnresolved {
            suppression_id,
            origin,
        } => (suppression_id, origin, None),
        SuppressionValidationError::SpanInvalid {
            suppression_id,
            origin,
            span,
        } => (suppression_id, origin, Some(span)),
    };
    match span {
        Some(bad_span) => EnvelopeFinding::SuppressionSpanInvalid {
            suppression: suppression_id,
            origin,
            span: bad_span,
        },
        None => EnvelopeFinding::SuppressionOriginUnresolved {
            suppression: suppression_id,
            origin,
        },
    }
}
