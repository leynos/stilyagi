//! Parser and IR envelope support for Python extraction.

use std::collections::BTreeMap;

use stilyagi_ir::{IrDocument, IrError, ProducerMetadata, validation::validate_envelope};
use tree_sitter::Parser;

use super::PythonExtractError;

/// Version of the vendored `tree-sitter-python` grammar, kept in step with the
/// workspace dependency.
const PYTHON_GRAMMAR_VERSION: &str = "0.25.0";

/// Parse UTF-8 Python source with the vendored tree-sitter grammar.
///
/// Returns the concrete syntax tree for `source`. Grammar installation
/// failures map to `GrammarLoad`; a parser refusal to produce a tree maps to
/// `NoParseTree`.
pub(super) fn parse_python(source: &str) -> Result<tree_sitter::Tree, PythonExtractError> {
    let mut parser = Parser::new();
    let language = tree_sitter_python::LANGUAGE.into();
    parser
        .set_language(&language)
        .map_err(|_| PythonExtractError::GrammarLoad)?;
    parser
        .parse(source, None)
        .ok_or(PythonExtractError::NoParseTree)
}

/// Build producer metadata for Python docstring IR.
///
/// The options record the extractor contract: docstring content is emitted
/// verbatim from source spans, the node store is bounded to module, owner, and
/// docstring nodes, and qualified names follow Python's `__qualname__`
/// convention.
pub(super) fn python_producer() -> ProducerMetadata {
    let mut options = BTreeMap::new();
    options.insert(
        "docstring_content".to_owned(),
        serde_json::json!("verbatim"),
    );
    options.insert("node_store".to_owned(), serde_json::json!("bounded"));
    options.insert("owner_qualname".to_owned(), serde_json::json!("python"));
    ProducerMetadata {
        kind: "tree-sitter".to_owned(),
        name: "tree-sitter-python".to_owned(),
        version: PYTHON_GRAMMAR_VERSION.to_owned(),
        options,
    }
}

/// Validate Python IR consistency using the shared envelope validator.
///
/// The check runs in release builds too, unlike the previous `debug_assert!`
/// subset, so a malformed envelope is reported rather than silently accepted.
/// A finding is recorded as a recoverable `python-envelope-invalid` error on
/// the document, keeping the partial-extraction contract used for other
/// anomalies.
pub(super) fn validate_ir_consistency(document: &mut IrDocument, source: &str) {
    if let Err(finding) = validate_envelope(document, source) {
        document.errors.push(IrError {
            code: "python-envelope-invalid".to_owned(),
            message: finding.to_string(),
            span: None,
        });
    }
}

#[cfg(test)]
mod tests {
    //! Regression guards for the grammar pin and the shared envelope check.

    use stilyagi_ir::{DocumentMetadata, IrDocument, IrSuppression, SourceSpan, SuppressionKind};

    use super::{PYTHON_GRAMMAR_VERSION, python_producer, validate_ir_consistency};

    /// A Python document whose only defect is an unresolved suppression
    /// origin, proving the shared validator runs in release builds too.
    #[test]
    fn validate_ir_consistency_records_suppression_findings_in_release_builds() {
        let source = "";
        let mut document = IrDocument::empty(
            DocumentMetadata::new("python", None, None, source),
            vec![python_producer()],
            source,
        );
        document.suppressions.push(IrSuppression {
            id: "s0".to_owned(),
            kind: SuppressionKind::Inline,
            range_role: None,
            codes: vec!["PY210".to_owned()],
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
            Some("python-envelope-invalid"),
            "an unresolved suppression origin must produce python-envelope-invalid"
        );
    }

    #[test]
    fn python_grammar_version_matches_the_pinned_dependency() {
        let manifest = stilyagi_test_fixtures::read_corpus_fixture("Cargo.toml")
            .expect("workspace manifest should be readable");
        let pinned = manifest
            .lines()
            .find(|line| line.trim_start().starts_with("tree-sitter-python "))
            .and_then(|line| line.split('"').nth(1))
            .expect("tree-sitter-python should be pinned in the workspace manifest");

        assert_eq!(
            pinned, PYTHON_GRAMMAR_VERSION,
            "PYTHON_GRAMMAR_VERSION must match the pinned tree-sitter-python version"
        );
    }
}
