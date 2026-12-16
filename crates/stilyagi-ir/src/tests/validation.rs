//! Tests for the shared, syntax-neutral envelope validator.
//!
//! Each check gets a pristine pass case and a mutation that must be rejected
//! for its own reason, so a validator that silently accepted everything would
//! fail every negative case here.

use rstest::rstest;

use crate::{
    DocumentMetadata,
    IrDocument,
    IrNode,
    IrRegion,
    IrSegment,
    IrTree,
    NodeFlags,
    SegmentOrigin,
    SourceSpan,
    SyntheticReason,
    validation::{EnvelopeFinding, SourceFormat, validate_envelope},
};

/// Source text shared by the validator fixtures.
const SOURCE: &str = "# Heading\n\nBody";

/// A small, fully valid envelope whose tree, node, and region agree.
fn valid_document() -> IrDocument {
    let mut document = IrDocument::empty(
        DocumentMetadata::new("markdown", None, None, SOURCE),
        Vec::new(),
        SOURCE,
    );
    document.trees.push(IrTree {
        id: "t0".to_owned(),
        family: "mdast".to_owned(),
        syntax: "markdown".to_owned(),
        root: "n0".to_owned(),
    });
    document.nodes.push(IrNode {
        id: "n0".to_owned(),
        tree: "t0".to_owned(),
        kind: "root".to_owned(),
        parent: None,
        children: vec!["n1".to_owned()],
        fields: std::collections::BTreeMap::new(),
        props: std::collections::BTreeMap::new(),
        span: SourceSpan::new(0, SOURCE.len()).expect("span should be ordered"),
        flags: NodeFlags::named_source(),
    });
    document.nodes.push(IrNode {
        id: "n1".to_owned(),
        tree: "t0".to_owned(),
        kind: "heading".to_owned(),
        parent: Some("n0".to_owned()),
        children: Vec::new(),
        fields: std::collections::BTreeMap::new(),
        props: std::collections::BTreeMap::new(),
        span: SourceSpan::new(0, 9).expect("span should be ordered"),
        flags: NodeFlags::named_source(),
    });
    document.regions.push(IrRegion {
        id: "r0".to_owned(),
        kind: "heading".to_owned(),
        scope: vec!["markdown".to_owned(), "heading".to_owned()],
        syntax: "markdown".to_owned(),
        natural_language: None,
        text: "Heading".to_owned(),
        segments: vec![IrSegment::new(
            0,
            "Heading",
            SegmentOrigin::Source {
                span: SourceSpan::new(2, 9).expect("span should be ordered"),
                node: "n1".to_owned(),
            },
        )],
        origin_nodes: vec!["n1".to_owned()],
        owner: None,
        attrs: std::collections::BTreeMap::new(),
        parent_region: None,
    });
    document
}

#[rstest]
fn pristine_document_passes_every_check() {
    assert_eq!(
        validate_envelope(&valid_document(), SOURCE),
        Ok(()),
        "a consistent envelope must validate cleanly"
    );
}

#[rstest]
fn content_hash_mismatch_is_reported() {
    let mut document = valid_document();
    document.document.content_hash = "sha256:bad".to_owned();

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::ContentHashMismatch { .. })
    ));
}

#[rstest]
fn line_index_mismatch_is_reported() {
    let mut document = valid_document();
    document.line_index.push(usize::MAX);

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::LineIndexMismatch { .. })
    ));
}

#[rstest]
fn duplicate_node_ids_are_reported() {
    let mut document = valid_document();
    if let Some(node) = document.nodes.first().cloned() {
        document.nodes.push(node);
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::DuplicateNodeId { .. })
    ));
}

#[rstest]
fn duplicate_region_ids_are_reported() {
    let mut document = valid_document();
    if let Some(region) = document.regions.first().cloned() {
        document.regions.push(region);
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::DuplicateRegionId { .. })
    ));
}

#[rstest]
fn duplicate_tree_ids_are_reported() {
    let mut document = valid_document();
    if let Some(tree) = document.trees.first().cloned() {
        document.trees.push(tree);
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::DuplicateTreeId { .. })
    ));
}

#[rstest]
fn a_node_naming_an_undeclared_tree_is_reported() {
    let mut document = valid_document();
    if let Some(node) = document.nodes.get_mut(1) {
        node.tree = "missing".to_owned();
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::NodeTreeUnresolved { .. })
    ));
}

#[rstest]
fn a_tree_root_that_does_not_resolve_is_reported() {
    let mut document = valid_document();
    if let Some(tree) = document.trees.first_mut() {
        tree.root = "missing".to_owned();
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::TreeRootUnresolved { .. })
    ));
}

#[rstest]
fn a_root_node_with_a_parent_is_reported() {
    let mut document = valid_document();
    if let Some(root) = document.nodes.first_mut() {
        root.parent = Some("n1".to_owned());
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::RootNodeHasParent { .. })
    ));
}

#[rstest]
fn a_one_sided_parent_link_is_reported() {
    let mut document = valid_document();
    if let Some(parent) = document.nodes.first_mut() {
        parent.children.clear();
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::ParentChildAsymmetry { .. })
    ));
}

#[rstest]
fn a_one_sided_child_link_is_reported() {
    let mut document = valid_document();
    if let Some(child) = document.nodes.get_mut(1) {
        child.parent = None;
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::ChildParentAsymmetry { .. })
    ));
}

#[rstest]
fn a_region_with_a_foreign_syntax_is_reported() {
    let mut document = valid_document();
    if let Some(region) = document.regions.first_mut() {
        region.syntax = "python".to_owned();
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::RegionSyntaxMismatch { .. })
    ));
}

#[rstest]
fn a_tree_with_a_foreign_syntax_is_reported() {
    let mut document = valid_document();
    if let Some(tree) = document.trees.first_mut() {
        tree.syntax = "python".to_owned();
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::TreeSyntaxMismatch { .. })
    ));
}

#[rstest]
fn drifted_region_text_is_reported() {
    let mut document = valid_document();
    if let Some(region) = document.regions.first_mut() {
        region.text.push_str(" drift");
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::RegionTextMismatch { .. })
    ));
}

#[rstest]
fn a_segment_with_no_origin_is_reported() {
    let mut document = valid_document();
    if let Some(segment) = document
        .regions
        .first_mut()
        .and_then(|region| region.segments.first_mut())
    {
        segment.source = None;
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::SegmentOriginInvalid { .. })
    ));
}

#[rstest]
fn a_segment_claiming_both_origins_is_reported() {
    let mut document = valid_document();
    if let Some(segment) = document
        .regions
        .first_mut()
        .and_then(|region| region.segments.first_mut())
    {
        segment.synthetic = Some(SyntheticReason::DecodedText.as_str().to_owned());
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::SegmentOriginInvalid { .. })
    ));
}

#[rstest]
fn a_source_span_that_does_not_slice_to_its_text_is_reported() {
    let mut document = valid_document();
    if let Some(segment) = document
        .regions
        .first_mut()
        .and_then(|region| region.segments.first_mut())
    {
        segment.source = SourceSpan::new(0, segment.text.len());
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::SegmentSourceMismatch { .. })
    ));
}

#[rstest]
fn an_empty_origin_node_list_is_reported() {
    let mut document = valid_document();
    if let Some(region) = document.regions.first_mut() {
        region.origin_nodes.clear();
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::OriginNodeInvalid { origin: None, .. })
    ));
}

#[rstest]
fn an_unknown_origin_node_is_reported() {
    let mut document = valid_document();
    if let Some(region) = document.regions.first_mut() {
        region.origin_nodes = vec!["missing".to_owned()];
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::OriginNodeInvalid {
            origin: Some(_),
            ..
        })
    ));
}

#[rstest]
fn an_unresolved_parent_region_is_reported() {
    let mut document = valid_document();
    if let Some(region) = document.regions.first_mut() {
        region.parent_region = Some("missing".to_owned());
    }

    assert!(matches!(
        validate_envelope(&document, SOURCE),
        Err(EnvelopeFinding::ParentRegionUnresolved { .. })
    ));
}

#[rstest]
fn source_formats_round_trip_through_stable_spellings() {
    let spellings = SourceFormat::ALL
        .iter()
        .map(|format| format.as_str())
        .collect::<Vec<_>>();

    assert_eq!(spellings, vec!["markdown", "python", "rust"]);
    for format in SourceFormat::ALL {
        assert_eq!(SourceFormat::try_from(format.as_str()), Ok(*format));
    }
}

#[rstest]
fn an_unknown_source_format_is_rejected() {
    let Err(error) = SourceFormat::try_from("scratch") else {
        panic!("an unknown format should be rejected");
    };

    assert_eq!(error.value(), "scratch");
}

#[rstest]
#[case("markdown", Some(SourceFormat::Markdown))]
#[case("python", Some(SourceFormat::Python))]
#[case("rust", Some(SourceFormat::Rust))]
#[case("scratch", None)]
fn document_metadata_exposes_its_source_format(
    #[case] syntax: &str,
    #[case] expected: Option<SourceFormat>,
) {
    let metadata = DocumentMetadata::new(syntax, None, None, "");

    assert_eq!(metadata.source_format(), expected);
}

#[rstest]
#[case("1.0.0", true)]
#[case("1.2.0", true)]
#[case("1.99.9", true)]
#[case("0.9.0", false)]
#[case("2.0.0", false)]
#[case("current", false)]
fn schema_version_compatibility_is_major_scoped(#[case] version: &str, #[case] expected: bool) {
    assert_eq!(crate::is_compatible_schema_version(version), expected);
}
