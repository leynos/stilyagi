//! Canonical-JSON hydration portability across every v1 IR producer.
//!
//! Markdown was the first consumer of the IR envelope, so this suite pins the
//! property the envelope is supposed to generalize: canonical JSON emitted by
//! any supported producer must restore through the same schema, and the
//! schema-version policy must follow RFC 0001 §9 (reject an unknown major,
//! accept a same-major document).

use rstest::rstest;
use serde_json::Value;
use stilyagi_extract::{ExtractSyntax, IrHydrationError, extract_document, hydrate_ir_json};

/// Source text for each producer's smallest representative input.
const fn producer_source(syntax: ExtractSyntax) -> &'static str {
    match syntax {
        ExtractSyntax::Markdown => "# Heading\n",
        ExtractSyntax::PythonDocstring => "def f():\n    \"\"\"Doc.\"\"\"\n",
        ExtractSyntax::RustDocComment => "/// Doc.\npub fn f() {}\n",
    }
}

/// Rewrite the canonical document's schema version, or `None` on bad input.
fn with_schema_version(canonical_json: &str, version: &str) -> Option<String> {
    let mut payload: Value = serde_json::from_str(canonical_json).ok()?;
    let fields = payload.as_object_mut()?;
    fields.insert(
        "schema_version".to_owned(),
        Value::String(version.to_owned()),
    );
    serde_json::to_string(&payload).ok()
}

#[rstest]
#[case::markdown(ExtractSyntax::Markdown)]
#[case::python_docstring(ExtractSyntax::PythonDocstring)]
#[case::rust_doc_comment(ExtractSyntax::RustDocComment)]
fn canonical_ir_from_every_producer_hydrates_back(#[case] syntax: ExtractSyntax) {
    let source = producer_source(syntax);
    let extracted = extract_document(source, syntax)
        .expect("every supported producer should extract its representative source");
    let canonical_json = extracted
        .ir()
        .expect("every supported producer should attach canonical IR")
        .to_canonical_json()
        .expect("canonical IR should serialize");

    let Ok(restored) = hydrate_ir_json(&canonical_json) else {
        panic!("canonical IR from {syntax} should hydrate, but failed");
    };

    assert_eq!(
        restored.ir(),
        extracted.ir(),
        "hydration must restore the identical IR for {syntax}"
    );
    assert_eq!(
        restored.syntax(),
        syntax,
        "hydration must recover the extractor identity for {syntax}"
    );
}

#[rstest]
#[case::previous_minor("1.0.0")]
#[case::current_minor("1.2.0")]
#[case::next_minor("1.9.0")]
fn same_major_schema_versions_hydrate(#[case] version: &str) {
    let extracted =
        extract_document("# Heading\n", ExtractSyntax::Markdown).expect("Markdown should extract");
    let canonical_json = with_schema_version(
        &extracted
            .ir()
            .expect("Markdown should attach canonical IR")
            .to_canonical_json()
            .expect("canonical IR should serialize"),
        version,
    )
    .expect("canonical IR should rewrite");

    let Ok(restored) = hydrate_ir_json(&canonical_json) else {
        panic!("a same-major schema version ({version}) must hydrate per RFC 0001 §9");
    };
    assert_eq!(
        restored.syntax(),
        ExtractSyntax::Markdown,
        "hydration must still recover the Markdown extractor identity for {version}"
    );
    let Some(restored_ir) = restored.ir() else {
        panic!("hydration must attach the canonical IR for {version}");
    };
    assert_eq!(
        restored_ir.schema_version, version,
        "hydration must preserve the document's own schema version for {version}"
    );
}

#[rstest]
#[case::older_major("0.9.0")]
#[case::newer_major("2.0.0")]
#[case::unparsable_major("current")]
fn other_major_schema_versions_are_rejected(#[case] version: &str) {
    let extracted =
        extract_document("# Heading\n", ExtractSyntax::Markdown).expect("Markdown should extract");
    let canonical_json = with_schema_version(
        &extracted
            .ir()
            .expect("Markdown should attach canonical IR")
            .to_canonical_json()
            .expect("canonical IR should serialize"),
        version,
    )
    .expect("canonical IR should rewrite");

    let Err(error) = hydrate_ir_json(&canonical_json) else {
        panic!("schema version {version:?} has an incompatible major and must be rejected");
    };
    assert_eq!(
        error,
        IrHydrationError::UnsupportedSchemaVersion(version.to_owned()),
        "schema version {version:?} must be rejected by the compatibility check, not by parsing"
    );
}
