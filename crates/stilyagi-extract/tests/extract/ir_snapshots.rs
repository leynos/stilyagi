//! Golden IR snapshots and extraction attachment for every v1 syntax.
//!
//! Each golden fixture is compared against a reviewed `insta` snapshot of its
//! canonical JSON. The snapshot name is the insta default derived from the test
//! name, and the `.snap` file lives beside this module under `snapshots/`.

use rstest::rstest;
use stilyagi_extract::ExtractSyntax;
use stilyagi_ir::{IrDocument, SuppressionKind};
use stilyagi_test_support::{
    MALFORMED_PYTHON_FIXTURE_PATH,
    MALFORMED_RUST_FIXTURE_PATH,
    NESTED_RUST_FIXTURE_PATH,
    SHARED_MARKDOWN_FIXTURE_PATH,
    SHARED_PYTHON_FIXTURE_PATH,
    SHARED_RUST_FIXTURE_PATH,
    golden_rust_ir_fixture,
};

use crate::test_utils::{
    FixtureSource,
    shared_markdown_source,
    shared_python_source,
    shared_rust_source,
};

/// Assert every region of a tree-sitter extraction carries owner metadata and
/// reconstructs its own text.
#[track_caller]
fn assert_owner_aware_regions(document: &IrDocument) {
    assert!(
        document.regions.iter().all(|region| region.owner.is_some()),
        "every region of a tree-sitter extraction must carry owner metadata"
    );
    assert!(
        document
            .regions
            .iter()
            .all(stilyagi_ir::IrRegion::segments_reconstruct_text),
        "every region's segments must reconstruct its text"
    );
}

#[rstest]
fn shared_python_fixture_has_a_golden_ir_snapshot() {
    let document = stilyagi_test_support::golden_python_ir_fixture(SHARED_PYTHON_FIXTURE_PATH)
        .expect("shared Python fixture should produce golden IR");
    let canonical_json = document
        .to_canonical_json()
        .expect("shared Python golden IR should serialize to canonical JSON");

    insta::assert_snapshot!(
        "extraction_tests__shared_python_fixture_has_a_golden_ir_snapshot",
        canonical_json
    );
}

#[rstest]
fn malformed_python_fixture_has_a_golden_ir_snapshot() {
    let document = stilyagi_test_support::golden_python_ir_fixture(MALFORMED_PYTHON_FIXTURE_PATH)
        .expect("malformed Python fixture should produce golden IR");

    assert_eq!(
        document.regions.len(),
        1,
        "the malformed Python fixture contributes exactly one region"
    );
    let region = document
        .regions
        .first()
        .expect("expected one malformed Python docstring region");
    assert_eq!(region.kind, "python_docstring");
    assert_eq!(
        region.text,
        "Module docstring before malformed Python source."
    );
    assert_ne!(
        document.errors,
        [],
        "the malformed Python fixture must report its parse anomaly"
    );
    let canonical_json = document
        .to_canonical_json()
        .expect("malformed Python golden IR should serialize to canonical JSON");

    insta::assert_snapshot!(
        "extraction_tests__malformed_python_fixture_has_a_golden_ir_snapshot",
        canonical_json
    );
}

#[rstest]
fn shared_rust_fixture_has_a_golden_ir_snapshot() {
    let document = golden_rust_ir_fixture(SHARED_RUST_FIXTURE_PATH)
        .expect("shared Rust fixture should produce golden IR");

    assert_eq!(document.document.syntax, "rust");
    assert_eq!(document.regions.len(), 4);
    assert_owner_aware_regions(&document);
    let canonical_json = document
        .to_canonical_json()
        .expect("shared Rust golden IR should serialize to canonical JSON");

    insta::assert_snapshot!(
        "extraction_tests__shared_rust_fixture_has_a_golden_ir_snapshot",
        canonical_json
    );
}

#[rstest]
fn nested_rust_fixture_has_a_golden_ir_snapshot() {
    let document = golden_rust_ir_fixture(NESTED_RUST_FIXTURE_PATH)
        .expect("nested Rust fixture should produce golden IR");

    assert_eq!(document.document.syntax, "rust");
    assert_owner_aware_regions(&document);
    let canonical_json = document
        .to_canonical_json()
        .expect("nested Rust golden IR should serialize to canonical JSON");

    insta::assert_snapshot!(
        "extraction_tests__nested_rust_fixture_has_a_golden_ir_snapshot",
        canonical_json
    );
}

#[rstest]
fn malformed_rust_fixture_has_a_golden_ir_snapshot() {
    let document = golden_rust_ir_fixture(MALFORMED_RUST_FIXTURE_PATH)
        .expect("malformed Rust fixture should produce golden IR");

    assert_eq!(document.document.syntax, "rust");
    assert_eq!(
        document.regions.len(),
        1,
        "the malformed Rust fixture contributes exactly one region"
    );
    let region = document
        .regions
        .first()
        .expect("expected one malformed Rust doc-comment region");
    assert_eq!(region.kind, "rust_doc_comment");
    assert_eq!(
        region.text,
        " Crate-level documentation before malformed Rust source."
    );
    assert_ne!(
        document.errors,
        [],
        "the malformed Rust fixture must report its parse anomaly"
    );
    let canonical_json = document
        .to_canonical_json()
        .expect("malformed Rust golden IR should serialize to canonical JSON");

    insta::assert_snapshot!(
        "extraction_tests__malformed_rust_fixture_has_a_golden_ir_snapshot",
        canonical_json
    );
}

#[rstest]
fn suppressions_are_shape_parity_across_the_v1_syntaxes() {
    let sources = [
        (ExtractSyntax::Markdown, "<!-- stilyagi: disable X001 -->\n"),
        (ExtractSyntax::PythonDocstring, "# stilyagi: disable X001\n"),
        (ExtractSyntax::RustDocComment, "// stilyagi: disable X001\n"),
    ];

    for (syntax, source) in sources {
        let document = stilyagi_extract::extract_document(source, syntax)
            .expect("supported syntax should extract successfully");
        let ir = document.ir().expect("expected IR payload");
        let suppression = ir
            .suppressions
            .first()
            .expect("expected a single suppression");

        assert_eq!(ir.suppressions.len(), 1);
        assert_eq!(suppression.kind, SuppressionKind::Range);
        assert_eq!(suppression.codes, vec!["X001".to_owned()]);
        assert_eq!(suppression.id, "s0");
    }
}

#[rstest]
fn markdown_extraction_attaches_markdown_ir(shared_markdown_source: FixtureSource) {
    let source = shared_markdown_source.expect("shared Markdown corpus fixture should be readable");
    let document =
        stilyagi_extract::extract_document(&source, stilyagi_extract::ExtractSyntax::Markdown)
            .expect("shared Markdown source should extract successfully");
    let ir = document.ir().expect("expected Markdown IR payload");

    assert_eq!(ir.document.syntax, "markdown");
    assert!(
        ir.regions
            .iter()
            .all(stilyagi_ir::IrRegion::segments_reconstruct_text),
        "every Markdown region's segments must reconstruct its text"
    );
}

#[rstest]
fn python_extraction_attaches_owner_aware_ir(shared_python_source: FixtureSource) {
    let source = shared_python_source.expect("shared Python corpus fixture should be readable");
    let document = stilyagi_extract::extract_document(
        &source,
        stilyagi_extract::ExtractSyntax::PythonDocstring,
    )
    .expect("shared Python source should extract successfully");
    let ir = document.ir().expect("expected Python IR payload");

    assert_eq!(ir.document.syntax, "python");
    assert_ne!(ir.regions, [], "the shared Python fixture has regions");
    assert_owner_aware_regions(ir);
}

#[rstest]
fn rust_extraction_attaches_owner_aware_ir(shared_rust_source: FixtureSource) {
    let source = shared_rust_source.expect("shared Rust corpus fixture should be readable");
    let document = stilyagi_extract::extract_document(
        &source,
        stilyagi_extract::ExtractSyntax::RustDocComment,
    )
    .expect("shared Rust source should extract successfully");
    let ir = document.ir().expect("expected Rust IR payload");

    assert_eq!(ir.document.syntax, "rust");
    assert_eq!(ir.regions.len(), 4);
    assert_owner_aware_regions(ir);
}

#[rstest]
fn shared_markdown_fixture_has_a_golden_ir_snapshot() {
    let document = stilyagi_test_support::golden_markdown_ir_fixture(SHARED_MARKDOWN_FIXTURE_PATH)
        .expect("shared Markdown fixture should produce golden IR");

    insta::assert_snapshot!(
        "extraction_tests__shared_markdown_fixture_has_a_golden_ir_snapshot",
        document.to_canonical_json()
    );
}
