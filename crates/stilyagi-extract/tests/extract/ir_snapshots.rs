//! Golden IR snapshots and extraction attachment for every v1 syntax.
//!
//! Each golden fixture is compared against a reviewed `insta` snapshot of its
//! canonical JSON. The production fixtures share one table because they differ
//! only in which extractor runs, which fixture it reads, and the fixture-specific
//! facts its snapshot does not state. Every row carries its snapshot name
//! explicitly, so the reviewed `.snap` files keep the names they were reviewed
//! under and a rename of the table does not strand them.

use std::error::Error;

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
    golden_markdown_ir_fixture,
    golden_python_ir_fixture,
    golden_rust_ir_fixture,
};

use crate::test_utils::{
    FixtureSource,
    shared_markdown_source,
    shared_python_source,
    shared_rust_source,
};

/// The extractor a golden case runs.
#[derive(Clone, Copy)]
enum GoldenSyntax {
    /// Python docstring extraction.
    Python,
    /// Rust doc-comment extraction.
    Rust,
}

impl GoldenSyntax {
    /// Build the production IR for `fixture`.
    fn build(self, fixture: &str) -> Result<IrDocument, Box<dyn Error>> {
        match self {
            Self::Python => Ok(golden_python_ir_fixture(fixture)?),
            Self::Rust => Ok(golden_rust_ir_fixture(fixture)?),
        }
    }

    /// The syntax name the built IR must record.
    const fn ir_syntax(self) -> &'static str {
        match self {
            Self::Python => "python",
            Self::Rust => "rust",
        }
    }
}

/// Facts a fixture states on its own, beyond what its snapshot pins.
#[derive(Clone, Copy)]
enum RegionFacts {
    /// Every region carries owner metadata and reconstructs its text.
    OwnerAware,
    /// Owner-aware, with the region count pinned.
    OwnerAwareCount(usize),
    /// Recovery kept exactly one region of this kind and text, and reported a
    /// parse anomaly.
    Recovered {
        /// Region kind the surviving region must have.
        kind: &'static str,
        /// Flattened text the surviving region must have.
        text: &'static str,
    },
}

/// One production golden fixture, its reviewed snapshot, and its own facts.
#[derive(Clone, Copy)]
struct GoldenIrCase {
    /// Which extractor produces the IR.
    syntax: GoldenSyntax,
    /// Repository-relative fixture path.
    fixture: &'static str,
    /// Reviewed snapshot name, committed beside this module.
    snapshot: &'static str,
    /// Facts asserted beside the snapshot.
    facts: RegionFacts,
}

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

/// Assert a malformed fixture kept one named region and reported a parse anomaly.
#[track_caller]
fn assert_single_recovered_region(document: &IrDocument, expected_kind: &str, expected_text: &str) {
    assert_eq!(
        document.regions.len(),
        1,
        "a malformed fixture contributes exactly one recovered region"
    );
    let Some(region) = document.regions.first() else {
        panic!("the recovered region is missing from the extracted document");
    };

    assert_eq!(
        region.kind, expected_kind,
        "the surviving region keeps its kind"
    );
    assert_eq!(
        region.text, expected_text,
        "the surviving region keeps its text"
    );
    assert!(
        !document.errors.is_empty(),
        "a malformed fixture must report its parse anomaly"
    );
}

/// Assert the fixture-specific facts a golden case states beside its snapshot.
#[track_caller]
fn assert_region_facts(document: &IrDocument, facts: RegionFacts) {
    match facts {
        RegionFacts::OwnerAware => assert_owner_aware_regions(document),
        RegionFacts::OwnerAwareCount(region_count) => {
            assert_eq!(
                document.regions.len(),
                region_count,
                "the fixture must contribute exactly {region_count} regions"
            );
            assert_owner_aware_regions(document);
        }
        RegionFacts::Recovered { kind, text } => {
            assert_single_recovered_region(document, kind, text);
        }
    }
}

#[rstest]
#[case::shared_python(GoldenIrCase {
    syntax: GoldenSyntax::Python,
    fixture: SHARED_PYTHON_FIXTURE_PATH,
    snapshot: "extraction_tests__shared_python_fixture_has_a_golden_ir_snapshot",
    facts: RegionFacts::OwnerAware,
})]
#[case::malformed_python(GoldenIrCase {
    syntax: GoldenSyntax::Python,
    fixture: MALFORMED_PYTHON_FIXTURE_PATH,
    snapshot: "extraction_tests__malformed_python_fixture_has_a_golden_ir_snapshot",
    facts: RegionFacts::Recovered {
        kind: "python_docstring",
        text: "Module docstring before malformed Python source.",
    },
})]
#[case::shared_rust(GoldenIrCase {
    syntax: GoldenSyntax::Rust,
    fixture: SHARED_RUST_FIXTURE_PATH,
    snapshot: "extraction_tests__shared_rust_fixture_has_a_golden_ir_snapshot",
    facts: RegionFacts::OwnerAwareCount(4),
})]
#[case::nested_rust(GoldenIrCase {
    syntax: GoldenSyntax::Rust,
    fixture: NESTED_RUST_FIXTURE_PATH,
    snapshot: "extraction_tests__nested_rust_fixture_has_a_golden_ir_snapshot",
    facts: RegionFacts::OwnerAware,
})]
#[case::malformed_rust(GoldenIrCase {
    syntax: GoldenSyntax::Rust,
    fixture: MALFORMED_RUST_FIXTURE_PATH,
    snapshot: "extraction_tests__malformed_rust_fixture_has_a_golden_ir_snapshot",
    facts: RegionFacts::Recovered {
        kind: "rust_doc_comment",
        text: " Crate-level documentation before malformed Rust source.",
    },
})]
fn corpus_fixture_has_a_golden_ir_snapshot(#[case] case: GoldenIrCase) {
    // A `match` rather than `unwrap_or_else`, because Whitaker's
    // `no_unwrap_or_else_panic` forbids a panicking closure, and rather than
    // `expect`, which cannot interpolate the fixture name into its message.
    let document = match case.syntax.build(case.fixture) {
        Ok(document) => document,
        Err(error) => panic!("fixture {} must produce golden IR: {error}", case.fixture),
    };

    assert_eq!(
        document.document.syntax,
        case.syntax.ir_syntax(),
        "fixture {} must extract as {}",
        case.fixture,
        case.syntax.ir_syntax()
    );
    assert_region_facts(&document, case.facts);
    let canonical_json = match document.to_canonical_json() {
        Ok(canonical_json) => canonical_json,
        Err(error) => panic!("fixture {} must serialize: {error}", case.fixture),
    };

    insta::assert_snapshot!(case.snapshot, canonical_json);
}

#[rstest]
fn shared_markdown_fixture_has_a_golden_ir_snapshot() {
    let document = golden_markdown_ir_fixture(SHARED_MARKDOWN_FIXTURE_PATH)
        .expect("shared Markdown fixture should produce golden IR");

    insta::assert_snapshot!(
        "extraction_tests__shared_markdown_fixture_has_a_golden_ir_snapshot",
        document.to_canonical_json()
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
        let Some(suppression) = ir.suppressions.first() else {
            panic!("{syntax} extraction of a suppression must record at least one");
        };

        assert_eq!(
            ir.suppressions.len(),
            1,
            "{syntax} extraction must record exactly one suppression"
        );
        assert_eq!(
            suppression.kind,
            SuppressionKind::Range,
            "{syntax} suppression must cover a byte range"
        );
        assert_eq!(
            suppression.codes,
            vec!["X001".to_owned()],
            "{syntax} suppression must name the code it disables"
        );
        assert_eq!(
            suppression.id, "s0",
            "{syntax} suppression must take the first stable identifier"
        );
    }
}

#[rstest]
#[case::markdown(shared_markdown_source(), ExtractSyntax::Markdown, "markdown", false)]
#[case::python(shared_python_source(), ExtractSyntax::PythonDocstring, "python", true)]
#[case::rust(shared_rust_source(), ExtractSyntax::RustDocComment, "rust", true)]
fn shared_corpus_extraction_attaches_ir(
    #[case] source: FixtureSource,
    #[case] syntax: ExtractSyntax,
    #[case] ir_syntax: &str,
    #[case] owner_aware: bool,
) {
    let text = source.expect("shared corpus fixture should be readable");
    let document = stilyagi_extract::extract_document(&text, syntax)
        .expect("shared corpus source should extract successfully");
    let ir = document.ir().expect("expected IR payload");

    assert_eq!(
        ir.document.syntax, ir_syntax,
        "the shared {ir_syntax} fixture must extract as {ir_syntax}"
    );
    assert_ne!(
        ir.regions,
        [],
        "the shared {ir_syntax} fixture must contribute at least one region"
    );
    assert!(
        ir.regions
            .iter()
            .all(stilyagi_ir::IrRegion::segments_reconstruct_text),
        "every region's segments must reconstruct its text"
    );
    if owner_aware {
        assert_owner_aware_regions(ir);
    }
}
