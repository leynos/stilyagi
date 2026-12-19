//! Tests for the diagnostic events emitted when optional emission is skipped.
//!
//! `MarkdownIrBuilder::push_node` rejects a node with no position or an
//! inverted span before optional region emission runs, so those frontmatter
//! cases exercise the optional-emission helper directly. Out-of-source spans
//! pass the required span check and are tested through the injected-parser
//! document boundary, proving extraction still returns `Ok` with no IR error.

use markdown::{
    mdast::{Html, Node, Root, Toml, Yaml},
    message::Message,
    unist::Position,
};
use rstest::rstest;
use stilyagi_ir::{IrDocument, SourceIdentity};

use super::harness::{Observation, observe};
use crate::{builder::MarkdownIrBuilder, markdown_ir_document_with_parser};

/// Build a positioned root node for an out-of-source child span.
fn positioned_root(source_len: usize, children: Vec<Node>) -> Node {
    Node::Root(Root {
        children,
        position: Some(Position::new(1, 1, 0, 1, 1, source_len)),
    })
}

#[rstest]
fn frontmatter_without_position_emits_skip_event() {
    let node = Node::Yaml(Yaml {
        value: "title: Example".to_owned(),
        position: None,
    });
    let observation = observe(|| {
        let mut builder = MarkdownIrBuilder::new("---\ntitle: Example\n---");
        builder.push_postorder_region_for_node(&node, "n0");
        builder.regions.len()
    });

    assert_eq!(
        observation.value, 0,
        "a frontmatter node without a position must not emit a region"
    );
    let events = observation.events();
    assert!(
        events.contains("frontmatter node has no source position; skipping region"),
        "expected the no-position skip event, got {events:?}"
    );
    assert!(
        events.contains("node_kind=\"yaml\""),
        "expected the node_kind field in {events:?}"
    );
}

#[rstest]
fn frontmatter_with_invalid_span_emits_offsets() {
    let node = Node::Toml(Toml {
        value: "title = \"Example\"".to_owned(),
        position: Some(Position::new(1, 1, 12, 1, 1, 4)),
    });
    let observation = observe(|| {
        let mut builder = MarkdownIrBuilder::new("+++\ntitle = \"Example\"\n+++");
        builder.push_postorder_region_for_node(&node, "n0");
        builder.regions.len()
    });

    assert_eq!(
        observation.value, 0,
        "a frontmatter node with an inverted span must not emit a region"
    );
    let events = observation.events();
    assert!(
        events.contains("frontmatter node has an invalid source span; skipping region"),
        "expected the invalid-span skip event, got {events:?}"
    );
    assert!(
        events.contains("node_kind=\"toml\""),
        "expected the node_kind field in {events:?}"
    );
    assert!(
        events.contains("start_offset=12"),
        "expected the start offset in {events:?}"
    );
    assert!(
        events.contains("end_offset=4"),
        "expected the end offset in {events:?}"
    );
}

#[rstest]
fn frontmatter_span_outside_source_skips_without_failing_extraction() {
    let source = "---\ntitle: Example\n---";
    let node = positioned_root(
        source.len(),
        vec![Node::Yaml(Yaml {
            value: "title: Example".to_owned(),
            position: Some(Position::new(1, 1, 0, 1, 1, 999)),
        })],
    );
    let observation = observe(|| {
        markdown_ir_document_with_parser(source, SourceIdentity::anonymous(), move |_| Ok(node))
    });
    let document = observation
        .value
        .as_ref()
        .expect("an out-of-source frontmatter span must not fail extraction");

    assert!(
        document.errors.is_empty(),
        "the skipped frontmatter must not add an IR error, got {:?}",
        document.errors
    );
    assert!(
        !document
            .regions
            .iter()
            .any(|region| region.kind == "frontmatter"),
        "an out-of-source frontmatter span must not emit a region, got {:?}",
        document.regions
    );
    let events = observation.events();
    assert!(
        events.contains("frontmatter span falls outside the source; skipping region"),
        "expected the out-of-source skip event, got {events:?}"
    );
    assert!(
        events.contains("node_kind=\"yaml\""),
        "expected the node_kind field in {events:?}"
    );
    assert!(
        events.contains("byte_start=0"),
        "expected the start offset in {events:?}"
    );
    assert!(
        events.contains("byte_end=999"),
        "expected the end offset in {events:?}"
    );
}

/// Directive source used to prove an unwanted full-source scan would be
/// visible: an implementation that ignored the out-of-source check would find
/// this comment and produce a suppression.
const DIRECTIVE_SOURCE: &str = "<!-- stilyagi: ignore-next PUN201 -->\n\n<p>content</p>";
/// The valid suppression directive embedded in [`DIRECTIVE_SOURCE`].
const DIRECTIVE: &str = "<!-- stilyagi: ignore-next PUN201 -->";

/// Build a root whose only child is an HTML span over `byte_start..byte_end`.
fn html_root(source_len: usize, value: &str, byte_start: usize, byte_end: usize) -> Node {
    positioned_root(
        source_len,
        vec![Node::Html(Html {
            value: value.to_owned(),
            position: Some(Position::new(1, 1, byte_start, 1, 1, byte_end)),
        })],
    )
}

/// Extract a document through an injected HTML AST spanning `0..byte_end`.
fn observe_html_document(
    source: &'static str,
    value: &'static str,
    byte_end: usize,
) -> Observation<Result<IrDocument, Message>> {
    let root = html_root(source.len(), value, 0, byte_end);
    observe(|| {
        markdown_ir_document_with_parser(source, SourceIdentity::anonymous(), move |_| Ok(root))
    })
}

#[rstest]
fn html_span_outside_source_skips_without_failing_extraction() {
    // Precondition: the directive source produces a suppression when an
    // in-source HTML span covers the comment. Without this control, a helper
    // that never scanned anything would still satisfy the negative case.
    let control = observe_html_document(DIRECTIVE_SOURCE, DIRECTIVE, DIRECTIVE.len());
    let control_document = control
        .value
        .as_ref()
        .expect("an in-source HTML span must not fail extraction");
    assert!(
        control_document.errors.is_empty(),
        "the in-source directive must not add an IR error, got {:?}",
        control_document.errors
    );
    assert_eq!(
        control_document.suppressions.len(),
        1,
        "an in-source HTML span covering a valid directive must produce one suppression, got {:?}",
        control_document.suppressions
    );

    // Negative case: the same directive source with an out-of-range span. An
    // implementation that scanned the complete source instead of the span
    // would still find the directive and fail the empty-suppressions check.
    let observation = observe_html_document(DIRECTIVE_SOURCE, DIRECTIVE, 999);
    let document = observation
        .value
        .as_ref()
        .expect("an out-of-source HTML span must not fail extraction");

    assert!(
        document.errors.is_empty(),
        "the skipped HTML scan must not add an IR error, got {:?}",
        document.errors
    );
    assert!(
        document.suppressions.is_empty(),
        "an out-of-source HTML span must not produce suppressions, got {:?}",
        document.suppressions
    );
    let events = observation.events();
    assert!(
        events.contains("HTML span falls outside the source; skipping suppression scan"),
        "expected the out-of-source HTML skip event, got {events:?}"
    );
    assert!(
        events.contains("node_kind=\"html\""),
        "expected the node_kind field in {events:?}"
    );
    assert!(
        events.contains("byte_start=0"),
        "expected the start offset in {events:?}"
    );
    assert!(
        events.contains("byte_end=999"),
        "expected the end offset in {events:?}"
    );
}
