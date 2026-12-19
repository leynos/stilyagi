//! Integration tests for canonical Markdown metadata at the extraction
//! boundary.
//!
//! The Rust producer validates `content_hash` and `line_index` before it
//! returns IR. These tests call the public extraction API and compare the
//! returned metadata with the canonical helpers, so the bridge cannot silently
//! pass through stale metadata for an edge-case source.

use rstest::rstest;
use stilyagi_extract::{ExtractSyntax, extract_document};

#[rstest]
#[case::empty("")]
#[case::unicode("Zażółć gęślą jaźń 🫖")]
#[case::crlf("first\r\nsecond\r\n")]
#[case::trailing_newline("first\nsecond\n")]
fn markdown_extraction_metadata_matches_canonical_helpers(#[case] source: &str) {
    let document = extract_document(source, ExtractSyntax::Markdown)
        .expect("Markdown extraction should succeed");
    let ir = document.ir().expect("expected Markdown IR payload");

    assert_eq!(
        ir.document.content_hash,
        stilyagi_ir::content_hash_for(source),
        "content hash must match the source bytes"
    );
    assert_eq!(
        ir.line_index,
        stilyagi_ir::line_index_for(source),
        "line index must match the source line boundaries"
    );
}
