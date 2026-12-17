//! Tests that fatal Markdown failures report one bounded phase and category.
//!
//! Parse and build failures are driven through the public document boundary
//! with an injected parser, so they exercise the single reporting point. The
//! validation case reuses the existing mutation helpers to corrupt an
//! otherwise valid document and then classifies the resulting diagnostic.

use markdown::mdast::{Node, Root, Yaml};
use rstest::rstest;
use stilyagi_ir::SourceIdentity;

use super::harness::observe;
use crate::{
    MarkdownDiagnosticContext,
    markdown_ir_document,
    markdown_ir_document_with_parser,
    observe::record_fatal_error,
    parse_markdown_ast,
    validate_ir_consistency,
};

#[rstest]
fn parser_panic_records_parse_phase_and_category() {
    let observation = observe(|| {
        markdown_ir_document_with_parser("content", SourceIdentity::anonymous(), |_| {
            panic!("forced parser panic")
        })
    });

    assert!(
        observation.value.is_err(),
        "a parser panic must surface as a structured error"
    );
    assert_eq!(
        observation.labelled_counter(
            "stilyagi_markdown_extraction_fatal_errors_total",
            &[("phase", "parse"), ("category", "parser-panic")],
        ),
        1,
        "expected one parse-phase parser-panic counter"
    );
    assert!(
        observation.events().contains("phase=\"parse\""),
        "expected the parse phase in {:?}",
        observation.events()
    );
    assert!(
        observation.events().contains("rule_id=\"parser-panic\""),
        "expected the parser-panic rule id in {:?}",
        observation.events()
    );
    assert_eq!(
        fatal_event_count(observation.events()),
        1,
        "a single fatal failure must emit exactly one error event, got {:?}",
        observation.events()
    );
}

/// Count the fatal-error events in captured output.
fn fatal_event_count(events: &str) -> usize {
    events
        .matches("markdown extraction failed before IR construction")
        .count()
}

#[rstest]
fn fatal_error_events_carry_only_bounded_fields() {
    let observation = observe(|| {
        markdown_ir_document_with_parser("content", SourceIdentity::anonymous(), |_| {
            panic!("forced parser panic")
        })
    });

    let events = observation.events();
    assert!(
        events.contains("rule_id=\"parser-panic\""),
        "the event must carry the bounded rule identifier, got {events:?}"
    );
    for unbounded in ["path=", "uri=", "error="] {
        assert!(
            !events.contains(unbounded),
            "the event must not carry the unbounded field {unbounded:?}, got {events:?}"
        );
    }
    for key in observation.counter_keys() {
        assert!(
            !key.contains("path=") && !key.contains("uri="),
            "metric key {key:?} must not carry an unbounded path or URI label"
        );
    }
}

#[rstest]
fn the_fatal_error_metric_uses_only_phase_and_category_labels() {
    let observation = observe(|| {
        markdown_ir_document_with_parser("content", SourceIdentity::anonymous(), |_| {
            panic!("forced parser panic")
        })
    });

    let key = observation
        .counter_keys()
        .into_iter()
        .find(|key| key.starts_with("stilyagi_markdown_extraction_fatal_errors_total"))
        .expect("expected a fatal-error counter key");
    let (_name, rendered_labels) = key
        .split_once('[')
        .expect("a labelled counter key must render its labels");
    let mut labels = rendered_labels
        .trim_end_matches(']')
        .split(',')
        .collect::<Vec<_>>();
    labels.sort_unstable();

    assert_eq!(
        labels,
        ["category=parser-panic", "phase=parse"],
        "the fatal-error counter must carry exactly the two bounded labels, got {key:?}"
    );
}

#[rstest]
fn missing_node_span_records_build_phase() {
    let node = Node::Root(Root {
        children: vec![Node::Yaml(Yaml {
            value: "title: Example".to_owned(),
            position: None,
        })],
        position: None,
    });
    let observation = observe(|| {
        markdown_ir_document_with_parser(
            "---\ntitle: Example\n---",
            SourceIdentity::anonymous(),
            move |_| Ok(node),
        )
    });

    assert!(
        observation.value.is_err(),
        "a node without a position must fail IR construction"
    );
    assert_eq!(
        observation.labelled_counter(
            "stilyagi_markdown_extraction_fatal_errors_total",
            &[("phase", "build"), ("category", "missing-node-span")],
        ),
        1,
        "expected one build-phase missing-node-span counter"
    );
    assert!(
        observation.events().contains("phase=\"build\""),
        "the structured phase must be build even though the reason says phase=parse, got {:?}",
        observation.events()
    );
}

#[rstest]
fn validation_failure_records_validate_phase() {
    let source = "# Heading\n\nBody";
    let mut document = markdown_ir_document(source, SourceIdentity::anonymous())
        .expect("expected a valid Markdown IR document");
    document.document.content_hash = "sha256:bad".to_owned();
    let context = MarkdownDiagnosticContext {
        phase: "validate",
        path: "docs/example.md",
        uri: "file:///repo/docs/example.md",
    };
    let error = validate_ir_consistency(&document, source, &context)
        .expect_err("expected a content hash validation failure");

    let observation = observe(|| {
        record_fatal_error(&error);
    });

    assert_eq!(
        observation.labelled_counter(
            "stilyagi_markdown_extraction_fatal_errors_total",
            &[
                ("phase", "validate"),
                ("category", "ir-content-hash-mismatch"),
            ],
        ),
        1,
        "expected one validate-phase content-hash counter"
    );
    assert!(
        observation
            .events()
            .contains("rule_id=\"ir-content-hash-mismatch\""),
        "expected the content-hash rule id in {:?}",
        observation.events()
    );
}

/// A validation failure cannot be provoked through the parser seam.
///
/// `IrDocument::empty` derives both `line_index` and `content_hash` from the
/// same `source` the validator compares against, and the builder can only
/// return build-phase rules, so every document the seam can construct is
/// already consistent. This pins that reachability fact: if the seam ever
/// gains a path to an inconsistent document, the assertion flips and the
/// caller must route it through the single reporting point instead.
#[rstest]
fn the_parser_seam_cannot_reach_a_validation_failure() {
    let injected = injected_document_ast("# Heading\n\nBody");

    let result = markdown_ir_document_with_parser(
        "# Heading\n\nBody",
        SourceIdentity::anonymous(),
        move |_| Ok(injected),
    );

    assert!(
        result.is_ok(),
        "an injected consistent AST must not reach validation, got {:?}",
        result.err()
    );
}

/// Build an AST for `source` that the builder accepts unchanged.
fn injected_document_ast(source: &str) -> Node {
    parse_markdown_ast(source).expect("expected a parseable source")
}
