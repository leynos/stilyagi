//! Tests for successful-extraction counters, outcome events, and stability.
//!
//! The recovery counter must exclude authored-directive errors, because those
//! describe a source the author can fix rather than degraded extraction. The
//! stability test proves observability never perturbs canonical IR output.

use rstest::rstest;
use stilyagi_ir::{DocumentMetadata, IrDocument, IrError, SourceIdentity};
use stilyagi_test_support::read_corpus_fixture;

use super::harness::observe;
use crate::{markdown_ir_document, observe::record_extraction_outcome};

#[rstest]
fn successful_extraction_records_documents_and_outcome() {
    let observation =
        observe(|| markdown_ir_document("# Heading\n\nBody", SourceIdentity::anonymous()));
    let document = observation
        .value
        .as_ref()
        .expect("expected a Markdown IR document");

    assert_eq!(
        observation.counter("stilyagi_markdown_extraction_documents_total"),
        1,
        "one document build must increment the documents counter once"
    );
    assert_eq!(
        observation.counter("stilyagi_markdown_extraction_recovery_errors_total"),
        0,
        "a clean document must not record recovery errors"
    );
    let events = observation.events();
    assert!(
        events.contains("markdown extraction completed"),
        "expected the completion debug event, got {events:?}"
    );
    assert!(
        events.contains(&format!("node_count={}", document.nodes.len())),
        "expected the node count in {events:?}"
    );
    assert!(
        events.contains(&format!("region_count={}", document.regions.len())),
        "expected the region count in {events:?}"
    );
    assert!(
        events.contains(&format!(
            "suppression_count={}",
            document.suppressions.len()
        )),
        "expected the suppression count in {events:?}"
    );
    assert!(
        events.contains(&format!("directive_error_count={}", document.errors.len())),
        "expected the directive error count in {events:?}"
    );
}

#[rstest]
fn authored_directive_errors_are_not_recovery_errors() {
    let mut document = empty_document();
    document.errors.push(error("suppression-blanket-forbidden"));

    let observation = observe(|| record_extraction_outcome(&document));

    assert_eq!(
        observation.counter("stilyagi_markdown_extraction_recovery_errors_total"),
        0,
        "authored directive errors must not count as recovery"
    );
    let events = observation.events();
    assert!(
        events.contains("directive_error_count=1"),
        "expected the directive error count in {events:?}"
    );
    assert!(
        !events.contains("markdown extraction recovered from parse anomalies"),
        "authored directive errors must not emit a recovery warning, got {events:?}"
    );
}

#[rstest]
fn extraction_anomalies_are_counted_as_recovery_errors() {
    let mut document = empty_document();
    document.errors.push(error("suppression-blanket-forbidden"));
    document.errors.push(error("markdown-parse-recovery"));

    let observation = observe(|| record_extraction_outcome(&document));

    assert_eq!(
        observation.counter("stilyagi_markdown_extraction_recovery_errors_total"),
        1,
        "only the extraction anomaly must count as recovery"
    );
    let events = observation.events();
    assert!(
        events.contains("recovery_error_count=1"),
        "expected the recovery count in {events:?}"
    );
    assert!(
        events.contains("markdown extraction recovered from parse anomalies"),
        "expected the recovery warning in {events:?}"
    );
    assert!(
        events.contains("directive_error_count=1"),
        "expected the directive error count in {events:?}"
    );
}

#[rstest]
fn malformed_fixture_canonical_json_is_unchanged_by_observability() {
    let relative_path = "tests/fixtures/corpus/markdown/malformed/unclosed-table.md.fixture";
    let source = read_corpus_fixture(relative_path).expect("expected malformed Markdown fixture");
    let identity = SourceIdentity::new(
        Some(relative_path.to_owned()),
        Some(format!("file:///repo/{relative_path}")),
    );

    let observed = observe(|| markdown_ir_document(&source, identity.clone()));
    let document = observed
        .value
        .expect("expected Markdown IR document for malformed fixture");
    let observed_json = document
        .to_canonical_json()
        .expect("expected canonical JSON for malformed fixture");

    let baseline = markdown_ir_document(&source, identity)
        .expect("expected a second Markdown IR document")
        .to_canonical_json()
        .expect("expected canonical JSON for the baseline document");

    assert_eq!(
        observed_json, baseline,
        "observability must not change canonical IR JSON"
    );
    assert_eq!(
        document.document.content_hash,
        stilyagi_ir::content_hash_for(&source),
        "malformed fixture metadata must still match its source"
    );
    assert_eq!(
        document.line_index,
        stilyagi_ir::line_index_for(&source),
        "malformed fixture line index must still match its source"
    );
}

/// Build an empty Markdown IR document for outcome-recording tests.
fn empty_document() -> IrDocument {
    IrDocument::empty(
        DocumentMetadata::markdown(SourceIdentity::anonymous(), ""),
        Vec::new(),
        "",
    )
}

/// Build one IR error with the supplied code.
fn error(code: &str) -> IrError {
    IrError {
        code: code.to_owned(),
        message: String::new(),
        span: None,
    }
}
