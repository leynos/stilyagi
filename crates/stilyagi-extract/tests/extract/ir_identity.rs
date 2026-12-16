//! Integration tests for Markdown IR identity contracts.

use proptest::prelude::*;
use rstest::rstest;
use stilyagi_extract::{
    ExtractDocument,
    ExtractError,
    ExtractSyntax,
    SourceIdentity,
    extract_document,
    extract_document_with_source_identity,
};

use crate::test_utils::extracted_markdown;

/// Return a source that produces IR for `syntax`.
///
/// Identity is a contract of the extraction boundary, so the table below needs
/// one realistic source per syntax rather than Markdown alone.
const fn source_for_syntax(syntax: ExtractSyntax) -> &'static str {
    match syntax {
        ExtractSyntax::Markdown => "# Heading\n",
        ExtractSyntax::PythonDocstring => "\"\"\"Module docs.\"\"\"\n",
        ExtractSyntax::RustDocComment => "/// Doc comment\npub fn example() {}\n",
    }
}

/// Index every v1 syntax so a table row can name the one it exercises.
const fn v1_syntaxes() -> [(&'static str, ExtractSyntax); 3] {
    [
        ("markdown", ExtractSyntax::Markdown),
        ("python_docstring", ExtractSyntax::PythonDocstring),
        ("rust_doc_comment", ExtractSyntax::RustDocComment),
    ]
}

#[rstest]
fn markdown_extraction_uses_anonymous_ir_identity_by_default(
    extracted_markdown: Result<ExtractDocument, ExtractError>,
) {
    let document = extracted_markdown.expect("extracted_markdown fixture should extract");
    let ir = document.ir().expect("expected Markdown IR payload");

    assert_eq!(ir.document.path, None);
    assert_eq!(ir.document.uri, None);
}

#[rstest]
#[case::markdown(ExtractSyntax::Markdown)]
#[case::python_docstring(ExtractSyntax::PythonDocstring)]
#[case::rust_doc_comment(ExtractSyntax::RustDocComment)]
fn every_syntax_defaults_to_anonymous_identity(#[case] syntax: ExtractSyntax) {
    let document = extract_document(source_for_syntax(syntax), syntax)
        .expect("anonymous extraction should succeed for a v1 syntax");
    let ir = document.ir().expect("expected IR payload for a v1 syntax");

    assert_eq!(
        ir.document.path, None,
        "{syntax} extraction without identity must record a null path"
    );
    assert_eq!(
        ir.document.uri, None,
        "{syntax} extraction without identity must record a null URI"
    );
}

#[rstest]
#[case::anonymous(None, None)]
#[case::path_only(Some("docs/example.md"), None)]
#[case::uri_only(None, Some("urn:stilyagi:example"))]
#[case::path_and_file_uri(Some("docs/example.md"), Some("file:///repo/docs/example.md"))]
fn every_syntax_records_the_caller_supplied_identity(
    #[case] path: Option<&str>,
    #[case] uri: Option<&str>,
) {
    for (label, syntax) in v1_syntaxes() {
        let identity = SourceIdentity::new(path.map(str::to_owned), uri.map(str::to_owned));
        let document =
            extract_document_with_source_identity(source_for_syntax(syntax), syntax, identity)
                .expect("extraction with caller-supplied identity should succeed");
        let ir = document.ir().expect("expected IR payload for a v1 syntax");

        assert_eq!(
            ir.document.path.as_deref(),
            path,
            "{label} extraction must record the caller's path verbatim"
        );
        assert_eq!(
            ir.document.uri.as_deref(),
            uri,
            "{label} extraction must record the caller's URI verbatim"
        );
    }
}

#[rstest]
fn source_identity_does_not_change_the_content_hash() {
    for (label, syntax) in v1_syntaxes() {
        let source = source_for_syntax(syntax);
        let anonymous = extract_document(source, syntax)
            .expect("anonymous extraction should succeed for a v1 syntax");
        let identified = extract_document_with_source_identity(
            source,
            syntax,
            SourceIdentity::new(
                Some("docs/example.md".to_owned()),
                Some("urn:stilyagi:example".to_owned()),
            ),
        )
        .expect("identified extraction should succeed for a v1 syntax");
        let anonymous_ir = anonymous.ir().expect("expected anonymous IR payload");
        let identified_ir = identified.ir().expect("expected identified IR payload");

        assert_eq!(
            identified_ir.document.content_hash, anonymous_ir.document.content_hash,
            "{label} content hash must depend on the source bytes alone"
        );
        assert_eq!(
            identified_ir.line_index, anonymous_ir.line_index,
            "{label} line index must depend on the source bytes alone"
        );
        assert_eq!(
            identified_ir.regions, anonymous_ir.regions,
            "{label} regions must depend on the source bytes alone"
        );
        assert_eq!(
            identified_ir.errors, anonymous_ir.errors,
            "{label} extraction errors must depend on the source bytes alone"
        );
    }
}

proptest! {
    #[test]
    fn markdown_identity_changes_preserve_source_ir_and_detect_byte_mutations(
        generated in prop::collection::vec(any::<char>(), 0..48)
    ) {
        let body: String = generated.into_iter().collect();
        let source = format!("# Café {body}\r\n\r\nBody {body}\r\n");
        let anonymous = extract_document(&source, ExtractSyntax::Markdown)
            .expect("generated Markdown should extract anonymously");
        let identified = extract_document_with_source_identity(
            &source,
            ExtractSyntax::Markdown,
            SourceIdentity::new(Some("docs/generated.mdc".to_owned()), None),
        )
        .expect("generated Markdown should extract with identity");
        let anonymous_ir = anonymous.ir().expect("expected anonymous Markdown IR");
        let identified_ir = identified.ir().expect("expected identified Markdown IR");

        prop_assert_eq!(
            &identified_ir.document.content_hash,
            &anonymous_ir.document.content_hash
        );
        prop_assert_eq!(&identified_ir.line_index, &anonymous_ir.line_index);
        prop_assert_eq!(&identified_ir.regions, &anonymous_ir.regions);
        prop_assert_eq!(&identified_ir.trees, &anonymous_ir.trees);
        prop_assert_eq!(&identified_ir.nodes, &anonymous_ir.nodes);
        prop_assert_eq!(&identified_ir.suppressions, &anonymous_ir.suppressions);
        prop_assert_eq!(&identified_ir.errors, &anonymous_ir.errors);
        prop_assert_eq!(&identified_ir.producers, &anonymous_ir.producers);
        prop_assert_eq!(identified_ir.document.path.as_deref(), Some("docs/generated.mdc"));
        prop_assert_eq!(identified_ir.document.uri.as_deref(), None);

        let source_without_last_line_feed = source
            .strip_suffix('\n')
            .expect("generated Markdown should end in a line feed");
        let truncated = extract_document(
            source_without_last_line_feed,
            ExtractSyntax::Markdown,
        )
            .expect("Markdown without its final line feed should still extract");
        let normalized_source = source.replace("\r\n", "\n");
        let normalized = extract_document(&normalized_source, ExtractSyntax::Markdown)
            .expect("LF-normalized Markdown should extract");
        let truncated_ir = truncated.ir().expect("expected truncated Markdown IR");
        let normalized_ir = normalized.ir().expect("expected normalized Markdown IR");

        prop_assert_ne!(
            &truncated_ir.document.content_hash,
            &anonymous_ir.document.content_hash
        );
        prop_assert_ne!(
            &normalized_ir.document.content_hash,
            &anonymous_ir.document.content_hash
        );
        prop_assert_ne!(&normalized_ir.line_index, &anonymous_ir.line_index);
    }
}
