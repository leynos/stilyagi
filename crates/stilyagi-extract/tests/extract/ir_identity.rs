//! Integration tests for IR identity contracts across the v1 syntaxes.

use proptest::prelude::*;
use rstest::rstest;
use stilyagi_extract::{
    ExtractSyntax,
    SourceIdentity,
    extract_document,
    extract_document_with_source_identity,
};

/// Return a source that produces IR for `syntax`.
///
/// Identity is a contract of the extraction boundary, so the tables below need
/// one realistic source per syntax rather than Markdown alone.
const fn source_for_syntax(syntax: ExtractSyntax) -> &'static str {
    match syntax {
        ExtractSyntax::Markdown => "# Heading\n",
        ExtractSyntax::PythonDocstring => "\"\"\"Module docs.\"\"\"\n",
        ExtractSyntax::RustDocComment => "/// Doc comment\npub fn example() {}\n",
    }
}

/// Generate an optional identity component biased toward awkward spellings.
fn identity_component() -> impl Strategy<Value = Option<String>> {
    let fixed = prop_oneof![
        Just(None),
        Just(Some(String::new())),
        Just(Some("..".to_owned())),
        Just(Some("docs\\guide.md".to_owned())),
        Just(Some("café/文档.md".to_owned())),
        Just(Some("file:///repo/docs/guide.md".to_owned())),
        Just(Some("urn:stilyagi:example".to_owned())),
        Just(Some("<stdin>".to_owned())),
    ];
    prop_oneof![
        fixed,
        prop::collection::vec(any::<char>(), 0..24)
            .prop_map(|chars| Some(chars.into_iter().collect::<String>())),
    ]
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
    for syntax in ExtractSyntax::ALL {
        let label = syntax.as_str();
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
    for syntax in ExtractSyntax::ALL {
        let label = syntax.as_str();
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

    #[test]
    fn identity_changes_preserve_ir_for_generated_sources_in_every_syntax(
        generated in prop::collection::vec(
            prop_oneof![Just('a'), Just('Z'), Just('é'), Just(' '), Just('.'), Just('-')],
            0..32,
        )
    ) {
        let body: String = generated.into_iter().collect();
        let sources = [
            (
                ExtractSyntax::Markdown,
                format!("# Café {body}\r\n\r\nBody {body}\r\n"),
            ),
            (
                ExtractSyntax::PythonDocstring,
                format!("\"\"\"Module {body}.\"\"\"\n"),
            ),
            (
                ExtractSyntax::RustDocComment,
                format!("/// Doc comment {body}\npub fn example() {{}}\n"),
            ),
        ];
        for (syntax, source) in &sources {
            let anonymous = extract_document(source, *syntax)
                .expect("generated source should extract anonymously");
            let identified = extract_document_with_source_identity(
                source,
                *syntax,
                SourceIdentity::new(
                    Some("docs/generated.mdc".to_owned()),
                    Some("urn:stilyagi:generated".to_owned()),
                ),
            )
            .expect("generated source should extract with identity");
            let anonymous_ir = anonymous.ir().expect("expected anonymous IR");
            let identified_ir = identified.ir().expect("expected identified IR");

            prop_assert_eq!(&identified_ir.schema_version, &anonymous_ir.schema_version);
            prop_assert_eq!(
                &identified_ir.document.content_hash,
                &anonymous_ir.document.content_hash
            );
            prop_assert_eq!(
                &identified_ir.document.syntax,
                &anonymous_ir.document.syntax
            );
            prop_assert_eq!(
                &identified_ir.document.encoding,
                &anonymous_ir.document.encoding
            );
            prop_assert_eq!(
                &identified_ir.document.natural_language,
                &anonymous_ir.document.natural_language
            );
            prop_assert_eq!(&identified_ir.line_index, &anonymous_ir.line_index);
            prop_assert_eq!(&identified_ir.regions, &anonymous_ir.regions);
            prop_assert_eq!(&identified_ir.trees, &anonymous_ir.trees);
            prop_assert_eq!(&identified_ir.nodes, &anonymous_ir.nodes);
            prop_assert_eq!(
                &identified_ir.suppressions,
                &anonymous_ir.suppressions
            );
            prop_assert_eq!(&identified_ir.errors, &anonymous_ir.errors);
            prop_assert_eq!(&identified_ir.producers, &anonymous_ir.producers);
            prop_assert_eq!(&identified_ir.metadata, &anonymous_ir.metadata);
            prop_assert_eq!(
                identified_ir.document.path.as_deref(),
                Some("docs/generated.mdc")
            );
            prop_assert_eq!(
                identified_ir.document.uri.as_deref(),
                Some("urn:stilyagi:generated")
            );
        }
    }

    #[test]
    fn every_syntax_records_arbitrary_identity_verbatim(
        path in identity_component(),
        uri in identity_component(),
    ) {
        for syntax in ExtractSyntax::ALL {
            let identity = SourceIdentity::new(path.clone(), uri.clone());
            let document = extract_document_with_source_identity(
                source_for_syntax(syntax),
                syntax,
                identity,
            )
            .expect("arbitrary identity extraction should succeed for a v1 syntax");
            let ir = document.ir().expect("expected IR payload for a v1 syntax");

            prop_assert_eq!(
                ir.document.path.as_deref(),
                path.as_deref(),
                "{} extraction must record the generated path verbatim",
                syntax.as_str()
            );
            prop_assert_eq!(
                ir.document.uri.as_deref(),
                uri.as_deref(),
                "{} extraction must record the generated URI verbatim",
                syntax.as_str()
            );
        }
    }
}
