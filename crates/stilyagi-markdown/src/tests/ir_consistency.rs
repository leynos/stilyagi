//! Tests for Markdown IR envelope construction and consistency validation.

use std::{collections::BTreeSet, path::Path};

use markdown::mdast::Node;
use rstest::rstest;
use stilyagi_ir::SourceSpan;

use super::{
    source_identity,
    validation_support::{
        assert_validation_reports,
        diagnostic_context,
        validation_failure_for,
        validation_failure_for_first_region,
        validation_failure_for_first_segment,
    },
};
use crate::{markdown_ir_document, source_span, source_text::decoded_text_maps_to_source};

/// Markdown IR extraction must fill the canonical envelope, nodes, and
/// regions for a document with a heading, a paragraph, and a table.
#[rstest]
fn markdown_ir_document_emits_envelope_nodes_and_regions() {
    let source = concat!(
        "# Fixture Heading\n\nThis paragraph links to the\n[Stilyagi ",
        "design](../../../../../docs/stilyagi-design.md).\n\n",
        "| Term | Meaning |\n| ---- ",
        "| ------- |\n| IR   | Intermediate representation |\n",
    );
    let document = markdown_ir_document(
        source,
        source_identity(Path::new("tests/fixtures/corpus/markdown/valid/example.md")),
    );

    assert!(matches!(&document, Ok(value) if value.document.syntax == "markdown"));
    if let Ok(value) = document {
        assert_eq!(
            value.schema_version, "1.2.0",
            "Markdown IR must carry the current schema version"
        );
        assert!(
            value
                .producers
                .iter()
                .any(|producer| { producer.kind == "markdown" && producer.name == "markdown-rs" })
        );
        assert!(value.document.content_hash.starts_with("sha256:"));
        assert_eq!(value.line_index.first().copied(), Some(0));
        assert_ne!(value.nodes, []);
        assert!(
            value
                .regions
                .iter()
                .all(stilyagi_ir::IrRegion::segments_reconstruct_text)
        );
        assert!(region_kinds(&value.regions).contains("heading"));
        assert!(region_kinds(&value.regions).contains("paragraph"));
        assert!(region_kinds(&value.regions).contains("table_cell"));
    }
}

#[rstest]
fn markdown_ir_document_preserves_canonical_source_identity_helpers() {
    let source = "# Heading\n\nBody";
    let document = markdown_ir_document(source, source_identity(Path::new("docs/example.md")))
        .expect("expected Markdown IR document");

    assert_eq!(
        document.document.content_hash,
        stilyagi_ir::content_hash_for(source)
    );
    assert_eq!(document.line_index, stilyagi_ir::line_index_for(source));
}

#[rstest]
fn validate_ir_consistency_reports_content_hash_mismatches() {
    let failure = validation_failure_for(|document| {
        document.document.content_hash = "sha256:bad".to_owned();
    })
    .expect("expected a content hash validation failure");

    assert_validation_reports!(
        failure,
        "ir-content-hash-mismatch",
        &["path=", "uri=", "content_hash mismatch"]
    );
}

#[rstest]
fn validate_ir_consistency_reports_line_index_mismatches() {
    let failure = validation_failure_for(|document| document.line_index.push(usize::MAX))
        .expect("expected a line index validation failure");

    assert_validation_reports!(failure, "ir-line-index-mismatch", &["line_index mismatch"]);
}

#[rstest]
fn validate_ir_consistency_reports_duplicate_node_ids() {
    let failure = validation_failure_for(|document| {
        if let Some(node) = document.nodes.first().cloned() {
            document.nodes.push(node);
        }
    })
    .expect("expected a duplicate node id validation failure");

    assert_validation_reports!(failure, "ir-duplicate-node-id", &["duplicate node id"]);
}

#[rstest]
fn validate_ir_consistency_reports_duplicate_region_ids() {
    let failure = validation_failure_for(|document| {
        if let Some(region) = document.regions.first().cloned() {
            document.regions.push(region);
        }
    })
    .expect("expected a duplicate region id validation failure");

    assert_validation_reports!(failure, "ir-duplicate-region-id", &["duplicate region id"]);
}

#[rstest]
fn validate_ir_consistency_reports_region_text_mismatches() {
    let failure = validation_failure_for_first_region(|region| region.text.push_str(" drift"))
        .expect("expected a region text validation failure");

    assert_validation_reports!(
        failure,
        "ir-region-text-mismatch",
        &["region text mismatch"]
    );
}

#[rstest]
fn validate_ir_consistency_reports_source_span_mismatches() {
    let mut segment_text = String::new();
    let failure = validation_failure_for_first_segment(|segment| {
        segment_text.clone_from(&segment.text);
        segment.source = SourceSpan::new(0, segment.text.len());
    })
    .expect("expected a source span validation failure");

    // The segment's source text stays out of the reason; only its byte length
    // is reported. The privacy check below is only meaningful when the
    // corrupted segment actually carries text to leak.
    assert_validation_reports!(
        failure,
        "ir-segment-source-mismatch",
        &[
            "source segment mismatch",
            "region id=",
            "segment_text_bytes="
        ]
    );
    assert!(
        !segment_text.is_empty(),
        "the fixture segment must carry text for the privacy check to mean anything"
    );
    assert!(
        !failure.reason.contains(&segment_text),
        "reason {:?} must not echo the segment text {segment_text:?}",
        failure.reason
    );
}

#[rstest]
fn validate_ir_consistency_reports_unresolved_parent_regions() {
    let failure = validation_failure_for_first_region(|region| {
        region.parent_region = Some("missing-region".to_owned());
    })
    .expect("expected an unresolved parent region validation failure");

    assert_validation_reports!(
        failure,
        "ir-parent-region-unresolved",
        &["parent_region", "missing-region"]
    );
}

#[rstest]
fn validate_ir_consistency_reports_invalid_origin_nodes() {
    let failure = validation_failure_for_first_region(|region| region.origin_nodes.clear())
        .expect("expected an origin nodes validation failure");

    assert_validation_reports!(
        failure,
        "ir-origin-nodes-invalid",
        &["origin_nodes", "empty"]
    );
}

#[rstest]
fn markdown_ir_document_records_soft_breaks_as_synthetic_segments() {
    let source = "First line\nsecond line\n";
    let document = markdown_ir_document(source, source_identity(Path::new("docs/example.md")));

    assert!(matches!(&document, Ok(value) if value.regions.len() == 1));
    if let Ok(value) = document {
        let paragraph = value.regions.first();
        assert_eq!(
            paragraph.map(|region| region.text.as_str()),
            Some("First line second line")
        );
        assert!(matches!(
            paragraph,
            Some(region) if region.segments.iter().any(|segment| segment.synthetic.as_deref() == Some("softbreak_space"))
        ));
    }
}

#[rstest]
fn markdown_ir_document_keeps_empty_heading_regions() {
    let document = markdown_ir_document("#\n", source_identity(Path::new("docs/example.md")))
        .expect("expected Markdown IR document");

    assert!(document.regions.iter().any(|region| {
        region.kind == "heading"
            && region.text.is_empty()
            && region.segments.is_empty()
            && region.natural_language.is_none()
    }));
}

#[rstest]
fn markdown_ir_document_uses_synthetic_segment_for_decoded_text() {
    let document = markdown_ir_document("AT&amp;T", source_identity(Path::new("docs/example.md")))
        .expect("expected Markdown IR document");
    let paragraph = document
        .regions
        .iter()
        .find(|region| region.kind == "paragraph")
        .expect("expected paragraph region");

    assert_eq!(paragraph.text, "AT&T");
    assert!(paragraph.segments.iter().all(|segment| {
        segment.source.is_none() && segment.synthetic.as_deref() == Some("decoded_text")
    }));
}

#[rstest]
fn markdown_ir_document_uses_synthetic_segment_for_normalized_multiline_code_span() {
    use markdown::{mdast::InlineCode, unist::Position};

    use crate::flatten::{SourceNodeId, flatten_region};

    let node = Node::InlineCode(InlineCode {
        value: "first second".to_owned(),
        position: Some(Position::new(1, 1, 0, 2, 8, 14)),
    });

    let region = flatten_region(&node, SourceNodeId::new("n0"), "`first\nsecond`");

    assert_eq!(region.text, "first second");
    assert_eq!(region.segments.len(), 1);
    let segment = region
        .segments
        .first()
        .expect("expected normalized inline code fallback segment");
    assert_eq!(segment.source, None);
    assert_eq!(segment.synthetic.as_deref(), Some("decoded_text"));
}

#[rstest]
fn decoded_text_mapping_rejects_source_chunks_past_span_end() {
    let source = "abcd";
    let span =
        SourceSpan::new(0, 3).expect("expected source span for rejected source chunk to be valid");

    assert!(!decoded_text_maps_to_source(source, span, "abcd"));
}

#[rstest]
fn decoded_text_mapping_rejects_split_crlf_spans() {
    let source = "a\r\nb";
    let span = SourceSpan::new(0, 2).expect("expected source span for split CRLF test to be valid");

    assert!(!decoded_text_maps_to_source(source, span, "a\r\n"));
}

#[rstest]
fn flatten_inline_code_with_inverted_span_falls_back_to_decoded_text() {
    use markdown::{mdast::InlineCode, unist::Position};

    use crate::flatten::{SourceNodeId, flatten_region};

    // markdown-rs never emits an inverted span, but the inline-code fallback
    // must still surface the code text instead of dropping it when
    // `SourceSpan::new` rejects a start offset greater than the end offset.
    let node = Node::InlineCode(InlineCode {
        value: "code".to_owned(),
        position: Some(Position::new(1, 5, 4, 1, 1, 0)),
    });

    let region = flatten_region(&node, SourceNodeId::new("n0"), "`code`");

    assert_eq!(region.text, "code");
    assert_eq!(region.segments.len(), 1);
    let segment = region
        .segments
        .first()
        .expect("expected a single synthetic fallback segment");
    assert_eq!(segment.text, "code");
    assert_eq!((segment.text_start, segment.text_end), (0, 4));
    assert_eq!(segment.synthetic.as_deref(), Some("decoded_text"));
    assert_eq!(segment.source, None);
    assert_eq!(segment.node, None);
}

#[rstest]
fn source_span_rejects_nodes_without_a_position() {
    use markdown::mdast::InlineCode;

    // markdown-rs anchors every parsed node, but a node that arrives without a
    // position must be reported rather than fabricated as a `0..0` span that
    // would misanchor it to the document start.
    let node = Node::InlineCode(InlineCode {
        value: "code".to_owned(),
        position: None,
    });
    let context = diagnostic_context();

    let result = source_span(&node, &context);

    assert!(matches!(
        result,
        Err(ref error) if is_missing_node_span_error(error)
    ));
}

fn is_missing_node_span_error(error: &markdown::message::Message) -> bool {
    error.source.as_ref() == "stilyagi-markdown"
        && error.rule_id.as_ref() == "missing-node-span"
        && error.reason.contains("no source position")
}

fn region_kinds(regions: &[stilyagi_ir::IrRegion]) -> BTreeSet<&str> {
    regions.iter().map(|region| region.kind.as_str()).collect()
}
