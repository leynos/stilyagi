//! Parser and IR envelope support for Rust extraction.

use std::collections::BTreeMap;

use stilyagi_ir::{IrDocument, IrError, ProducerMetadata, validation::validate_envelope};
use tree_sitter::Parser;

use super::RustExtractError;

/// Version of the vendored `tree-sitter-rust` grammar.
const RUST_GRAMMAR_VERSION: &str = "0.24.2";

/// Parse UTF-8 Rust source with the vendored tree-sitter grammar.
///
/// Returns the concrete syntax tree for `source`. Grammar installation
/// failures map to `GrammarLoad`; a parser refusal to produce a tree maps to
/// `NoParseTree`.
pub(super) fn parse_rust(source: &str) -> Result<tree_sitter::Tree, RustExtractError> {
    let mut parser = Parser::new();
    let language = tree_sitter_rust::LANGUAGE.into();
    parser
        .set_language(&language)
        .map_err(|_| RustExtractError::GrammarLoad)?;
    parser
        .parse(source, None)
        .ok_or(RustExtractError::NoParseTree)
}

/// Build producer metadata for Rust doc-comment IR.
pub(super) fn rust_producer() -> ProducerMetadata {
    let mut options = BTreeMap::new();
    options.insert(
        "doc_comment_content".to_owned(),
        serde_json::json!("verbatim"),
    );
    options.insert("node_store".to_owned(), serde_json::json!("bounded"));
    options.insert("owner_qualname".to_owned(), serde_json::json!("rust"));
    ProducerMetadata {
        kind: "tree-sitter".to_owned(),
        name: "tree-sitter-rust".to_owned(),
        version: RUST_GRAMMAR_VERSION.to_owned(),
        options,
    }
}

/// Validate Rust IR consistency using the shared envelope validator.
///
/// The check runs in release builds too, unlike the previous `debug_assert!`
/// subset, so a malformed envelope is reported rather than silently accepted.
/// A finding is recorded as a recoverable `rust-envelope-invalid` error on the
/// document, keeping the partial-extraction contract used for other
/// anomalies.
pub(super) fn validate_ir_consistency(document: &mut IrDocument, source: &str) {
    if let Err(finding) = validate_envelope(document, source) {
        document.errors.push(IrError {
            code: "rust-envelope-invalid".to_owned(),
            message: finding.to_string(),
            span: None,
        });
    }
}

#[cfg(test)]
mod tests {
    //! Regression guard keeping the grammar version metadata pinned in step
    //! with the `tree-sitter-rust` dependency.

    use stilyagi_ir::{DocumentMetadata, IrDocument, IrSuppression, SourceSpan, SuppressionKind};

    use super::{RUST_GRAMMAR_VERSION, rust_producer, validate_ir_consistency};

    #[test]
    fn rust_grammar_version_matches_the_pinned_dependency() {
        let manifest = stilyagi_test_fixtures::read_corpus_fixture("Cargo.toml")
            .expect("workspace manifest should be readable");
        let pinned = manifest
            .lines()
            .find(|line| line.trim_start().starts_with("tree-sitter-rust "))
            .and_then(|line| line.split('"').nth(1))
            .expect("tree-sitter-rust should be pinned in the workspace manifest");

        assert_eq!(
            pinned, RUST_GRAMMAR_VERSION,
            "RUST_GRAMMAR_VERSION must match the pinned tree-sitter-rust version"
        );
    }

    #[test]
    fn validate_ir_consistency_records_suppression_findings_in_release_builds() {
        let source = "";
        let mut document = IrDocument::empty(
            DocumentMetadata::new("rust", None, None, source),
            vec![rust_producer()],
            source,
        );
        document.suppressions.push(IrSuppression {
            id: "s0".to_owned(),
            kind: SuppressionKind::Inline,
            range_role: None,
            codes: vec!["RUST210".to_owned()],
            span: SourceSpan::new(0, 0).expect("expected valid empty span"),
            origin: "n1".to_owned(),
        });

        validate_ir_consistency(&mut document, source);

        assert_eq!(
            document.errors.len(),
            1,
            "an unresolved suppression origin must be recorded, not asserted away"
        );
        assert_eq!(
            document.errors.first().map(|error| error.code.as_str()),
            Some("rust-envelope-invalid"),
            "an unresolved suppression origin must produce rust-envelope-invalid"
        );
    }
}
