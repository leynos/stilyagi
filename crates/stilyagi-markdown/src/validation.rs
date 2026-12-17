//! Build-time validation for Markdown IR consistency.
//!
//! The syntax-neutral envelope invariants live in
//! [`stilyagi_ir::validation`]. This module supplies Markdown's diagnostic
//! vocabulary: it runs the shared validator and renders each finding into the
//! `stilyagi-markdown` message, rule id, and reason fragments the Markdown
//! suite pins. Keeping the mapping here is what lets every producer share one
//! validation pass without forcing Markdown's rule ids into the IR domain.

use markdown::message::Message;
use stilyagi_ir::{
    IrDocument,
    validation::{EnvelopeFinding, validate_envelope},
};

use crate::{MarkdownDiagnosticContext, stilyagi_markdown_message};

/// Validates a built IR document against its source and diagnostic context.
///
/// Runs the shared envelope validator, then renders the first finding into a
/// Markdown diagnostic whose rule id and reason fragments are the frozen ones
/// the Markdown suite asserts.
pub(crate) fn validate_ir_consistency(
    document: &IrDocument,
    source: &str,
    context: &MarkdownDiagnosticContext<'_>,
) -> Result<(), Message> {
    validate_envelope(document, source).map_err(|finding| markdown_message(context, finding))
}

/// Render one shared finding as a Markdown diagnostic.
fn markdown_message(context: &MarkdownDiagnosticContext<'_>, finding: EnvelopeFinding) -> Message {
    let (rule_id, detail) = describe(finding);
    stilyagi_markdown_message(context, rule_id, detail)
}

/// Map a shared finding onto its frozen Markdown rule id and reason detail.
fn describe(finding: EnvelopeFinding) -> (&'static str, String) {
    match finding {
        EnvelopeFinding::ContentHashMismatch { .. }
        | EnvelopeFinding::LineIndexMismatch { .. }
        | EnvelopeFinding::DocumentSyntaxUnknown { .. }
        | EnvelopeFinding::DuplicateNodeId { .. }
        | EnvelopeFinding::DuplicateRegionId { .. }
        | EnvelopeFinding::DuplicateTreeId { .. } => describe_identity(finding),
        EnvelopeFinding::NodeTreeUnresolved { .. }
        | EnvelopeFinding::TreeRootUnresolved { .. }
        | EnvelopeFinding::RootNodeHasParent { .. }
        | EnvelopeFinding::ParentChildAsymmetry { .. }
        | EnvelopeFinding::ChildParentAsymmetry { .. }
        | EnvelopeFinding::NodeTreeMismatch { .. }
        | EnvelopeFinding::NodeUnreachable { .. }
        | EnvelopeFinding::NodeSpanInvalid { .. } => describe_graph(finding),
        EnvelopeFinding::SegmentOriginInvalid { .. }
        | EnvelopeFinding::SegmentSourceMismatch { .. }
        | EnvelopeFinding::SegmentNodeUnresolved { .. }
        | EnvelopeFinding::OriginNodeInvalid { .. } => describe_segments(finding),
        EnvelopeFinding::RegionTextMismatch { .. }
        | EnvelopeFinding::ParentRegionUnresolved { .. }
        | EnvelopeFinding::RegionSyntaxMismatch { .. }
        | EnvelopeFinding::TreeSyntaxMismatch { .. }
        | EnvelopeFinding::SuppressionOriginUnresolved { .. }
        | EnvelopeFinding::SuppressionSpanInvalid { .. } => describe_region(finding),
    }
}

/// Map a document-identity finding onto its frozen Markdown rule id.
fn describe_identity(finding: EnvelopeFinding) -> (&'static str, String) {
    match finding {
        EnvelopeFinding::ContentHashMismatch { actual, expected } => (
            "ir-content-hash-mismatch",
            format!("content_hash mismatch expected={expected} actual={actual}"),
        ),
        EnvelopeFinding::LineIndexMismatch { actual, expected } => (
            "ir-line-index-mismatch",
            format!("line_index mismatch expected={expected:?} actual={actual:?}"),
        ),
        EnvelopeFinding::DocumentSyntaxUnknown { syntax } => (
            "ir-document-syntax-unknown",
            format!("document syntax unknown {syntax}"),
        ),
        EnvelopeFinding::DuplicateNodeId { id } => {
            ("ir-duplicate-node-id", format!("duplicate node id {id}"))
        }
        EnvelopeFinding::DuplicateRegionId { id } => (
            "ir-duplicate-region-id",
            format!("duplicate region id {id}"),
        ),
        EnvelopeFinding::DuplicateTreeId { id } => {
            ("ir-duplicate-tree-id", format!("duplicate tree id {id}"))
        }
        other => unreachable_finding(&other),
    }
}

/// Map a tree/node graph finding onto its frozen Markdown rule id.
fn describe_graph(finding: EnvelopeFinding) -> (&'static str, String) {
    match finding {
        EnvelopeFinding::NodeTreeUnresolved { node, tree } => (
            "ir-node-tree-unresolved",
            format!("node id={node} tree={tree} does not resolve"),
        ),
        EnvelopeFinding::TreeRootUnresolved { tree, root } => (
            "ir-tree-root-unresolved",
            format!("tree id={tree} root={root} does not resolve"),
        ),
        EnvelopeFinding::RootNodeHasParent { node, parent } => (
            "ir-root-node-has-parent",
            format!("root node id={node} has parent {parent}"),
        ),
        EnvelopeFinding::ParentChildAsymmetry { node, parent } => (
            "ir-node-link-asymmetry",
            format!("node id={node} parent={parent} does not list it as a child"),
        ),
        EnvelopeFinding::ChildParentAsymmetry { parent, child } => (
            "ir-node-link-asymmetry",
            format!("node id={parent} child={child} does not name it as a parent"),
        ),
        EnvelopeFinding::NodeTreeMismatch {
            node,
            expected,
            actual,
        } => (
            "ir-node-tree-mismatch",
            format!("node id={node} tree mismatch expected={expected} actual={actual}"),
        ),
        EnvelopeFinding::NodeUnreachable { tree, node } => (
            "ir-node-unreachable",
            format!("node id={node} cannot be reached from tree {tree} root"),
        ),
        EnvelopeFinding::NodeSpanInvalid { node, span } => (
            "ir-node-span-invalid",
            format!("node id={node} span={span:?} does not address the source"),
        ),
        other => unreachable_finding(&other),
    }
}

/// Map a segment finding onto its frozen Markdown rule id.
fn describe_segments(finding: EnvelopeFinding) -> (&'static str, String) {
    match finding {
        EnvelopeFinding::SegmentOriginInvalid {
            region,
            source_present,
            synthetic_present,
        } => (
            "ir-segment-origin-invalid",
            format!(
                concat!(
                    "segment origin invalid region id={} source_present={} ",
                    "synthetic_present={}",
                ),
                region, source_present, synthetic_present
            ),
        ),
        // Keep the segment's source prose out of the diagnostic, matching the
        // IR renderer: name the region, span, and text length instead.
        EnvelopeFinding::SegmentSourceMismatch { region, text, span } => (
            "ir-segment-source-mismatch",
            format!(
                "source segment mismatch region id={region} segment_text_bytes={} span={span:?}",
                text.len()
            ),
        ),
        EnvelopeFinding::SegmentNodeUnresolved { region, node } => (
            "ir-segment-node-unresolved",
            format!("region id={region} segment names unknown node {node}"),
        ),
        EnvelopeFinding::OriginNodeInvalid { region, origin } => (
            "ir-origin-nodes-invalid",
            origin.map_or_else(
                || format!("region id={region} origin_nodes is empty"),
                |node| format!("region id={region} origin_nodes contains unknown node {node}"),
            ),
        ),
        other => unreachable_finding(&other),
    }
}

/// Map a region, tree, or suppression finding onto its frozen rule id.
fn describe_region(finding: EnvelopeFinding) -> (&'static str, String) {
    match finding {
        EnvelopeFinding::RegionTextMismatch { region } => (
            "ir-region-text-mismatch",
            format!("region text mismatch id={region}"),
        ),
        EnvelopeFinding::ParentRegionUnresolved { region, parent } => (
            "ir-parent-region-unresolved",
            format!("region id={region} parent_region={parent} does not resolve"),
        ),
        EnvelopeFinding::RegionSyntaxMismatch {
            region,
            expected,
            actual,
        } => (
            "ir-region-syntax-mismatch",
            format!("region id={region} syntax mismatch expected={expected} actual={actual}"),
        ),
        EnvelopeFinding::TreeSyntaxMismatch {
            tree,
            expected,
            actual,
        } => (
            "ir-tree-syntax-mismatch",
            format!("tree id={tree} syntax mismatch expected={expected} actual={actual}"),
        ),
        EnvelopeFinding::SuppressionOriginUnresolved {
            suppression,
            origin,
        } => (
            "ir-suppression-origin-unresolved",
            format!("suppression id={suppression} origin={origin} does not resolve"),
        ),
        EnvelopeFinding::SuppressionSpanInvalid {
            suppression,
            origin,
            span,
        } => (
            "ir-suppression-source-mismatch",
            format!("suppression span mismatch id={suppression} origin={origin} span={span:?}"),
        ),
        other => unreachable_finding(&other),
    }
}

/// Diagnose a finding routed to the wrong Markdown renderer.
fn unreachable_finding(finding: &EnvelopeFinding) -> (&'static str, String) {
    debug_assert!(
        false,
        "finding routed to the wrong Markdown renderer: {finding:?}"
    );
    ("ir-envelope-invalid", finding.to_string())
}
