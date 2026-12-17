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
    validation::{SourceFormat, validate_envelope},
};

/// Source text shared by the validator fixtures.
const SOURCE: &str = "# Heading\n\nBody";

/// A small, fully valid envelope whose tree, node, and region agree.
#[rstest::fixture]
fn valid_document() -> IrDocument {
    // Spans are constructed directly from their public offsets: the ranges are
    // fixed and ordered, so no fallible constructor is needed.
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
        span: SourceSpan {
            byte_start: 0,
            byte_end: SOURCE.len(),
        },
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
        span: SourceSpan {
            byte_start: 0,
            byte_end: 9,
        },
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
                span: SourceSpan {
                    byte_start: 2,
                    byte_end: 9,
                },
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
fn pristine_document_passes_every_check(valid_document: IrDocument) {
    assert_eq!(
        validate_envelope(&valid_document, SOURCE),
        Ok(()),
        "a consistent envelope must validate cleanly"
    );
}

/// Mutate a pristine document so exactly one invariant breaks.
type Mutation = fn(&mut IrDocument);

/// Apply `mutation` to a pristine document and return the finding kind.
fn finding_after(mutation: Mutation) -> &'static str {
    let mut document = valid_document();
    mutation(&mut document);
    let finding = validate_envelope(&document, SOURCE)
        .err()
        .unwrap_or_else(|| panic!("expected {mutation:?} to break an invariant"));
    finding.kind()
}

fn set_bad_content_hash(document: &mut IrDocument) {
    document.document.content_hash = "sha256:bad".to_owned();
}

fn push_line_index(document: &mut IrDocument) { document.line_index.push(usize::MAX); }

fn clone_first_node(document: &mut IrDocument) {
    if let Some(node) = document.nodes.first().cloned() {
        document.nodes.push(node);
    }
}

fn clone_first_region(document: &mut IrDocument) {
    if let Some(region) = document.regions.first().cloned() {
        document.regions.push(region);
    }
}

fn clone_first_tree(document: &mut IrDocument) {
    if let Some(tree) = document.trees.first().cloned() {
        document.trees.push(tree);
    }
}

fn point_node_at_missing_tree(document: &mut IrDocument) {
    if let Some(node) = document.nodes.get_mut(1) {
        node.tree = "missing".to_owned();
    }
}

fn point_tree_at_missing_root(document: &mut IrDocument) {
    if let Some(tree) = document.trees.first_mut() {
        tree.root = "missing".to_owned();
    }
}

fn give_root_a_parent(document: &mut IrDocument) {
    if let Some(root) = document.nodes.first_mut() {
        root.parent = Some("n1".to_owned());
    }
}

fn clear_parent_children(document: &mut IrDocument) {
    if let Some(parent) = document.nodes.first_mut() {
        parent.children.clear();
    }
}

fn clear_child_parent(document: &mut IrDocument) {
    if let Some(child) = document.nodes.get_mut(1) {
        child.parent = None;
    }
}

fn give_region_foreign_syntax(document: &mut IrDocument) {
    if let Some(region) = document.regions.first_mut() {
        region.syntax = "python".to_owned();
    }
}

fn give_tree_foreign_syntax(document: &mut IrDocument) {
    if let Some(tree) = document.trees.first_mut() {
        tree.syntax = "python".to_owned();
    }
}

fn drift_region_text(document: &mut IrDocument) {
    if let Some(region) = document.regions.first_mut() {
        region.text.push_str(" drift");
    }
}

fn strip_segment_source(document: &mut IrDocument) {
    if let Some(segment) = first_segment(document) {
        segment.source = None;
    }
}

fn add_segment_synthetic(document: &mut IrDocument) {
    if let Some(segment) = first_segment(document) {
        segment.synthetic = Some(SyntheticReason::DecodedText.as_str().to_owned());
    }
}

fn mangle_segment_span(document: &mut IrDocument) {
    if let Some(segment) = first_segment(document) {
        segment.source = SourceSpan::new(0, segment.text.len());
    }
}

fn first_segment(document: &mut IrDocument) -> Option<&mut IrSegment> {
    document
        .regions
        .first_mut()
        .and_then(|region| region.segments.first_mut())
}

fn empty_origin_nodes(document: &mut IrDocument) {
    if let Some(region) = document.regions.first_mut() {
        region.origin_nodes.clear();
    }
}

fn unknown_origin_node(document: &mut IrDocument) {
    if let Some(region) = document.regions.first_mut() {
        region.origin_nodes = vec!["missing".to_owned()];
    }
}

fn missing_parent_region(document: &mut IrDocument) {
    if let Some(region) = document.regions.first_mut() {
        region.parent_region = Some("missing".to_owned());
    }
}

fn cross_tree_child_edge(document: &mut IrDocument) {
    // A second tree t1 rooted at n3, plus node n2 in t1 that is listed as a
    // child of t0's root n0. The n0<->n2 edge is reciprocal but its endpoints
    // record different trees, which a proper IR tree forbids. n3 is t1's
    // ancestor so t1 still has a reachable, parentless root.
    document.trees.push(IrTree {
        id: "t1".to_owned(),
        family: "mdast".to_owned(),
        syntax: "markdown".to_owned(),
        root: "n3".to_owned(),
    });
    for (id, parent, children) in [
        ("n3", None, vec!["n2".to_owned()]),
        ("n2", Some("n3"), vec![]),
    ] {
        document.nodes.push(IrNode {
            id: id.to_owned(),
            tree: "t1".to_owned(),
            kind: "text".to_owned(),
            parent: parent.map(str::to_owned),
            children,
            fields: std::collections::BTreeMap::new(),
            props: std::collections::BTreeMap::new(),
            span: SourceSpan {
                byte_start: 0,
                byte_end: 1,
            },
            flags: NodeFlags::named_source(),
        });
    }
    // n2 also names n0 as its parent, crossing the tree boundary from t0.
    if let Some(n2) = document.nodes.iter_mut().find(|node| node.id == "n2") {
        n2.parent = Some("n0".to_owned());
    }
    if let Some(root) = document.nodes.iter_mut().find(|node| node.id == "n0") {
        root.children.push("n2".to_owned());
    }
}

fn disconnected_cycle(document: &mut IrDocument) {
    // Add two extra nodes in t0 that name each other, unreachable from the
    // declared root.
    document.nodes.push(IrNode {
        id: "n2".to_owned(),
        tree: "t0".to_owned(),
        kind: "text".to_owned(),
        parent: Some("n3".to_owned()),
        children: vec!["n3".to_owned()],
        fields: std::collections::BTreeMap::new(),
        props: std::collections::BTreeMap::new(),
        span: SourceSpan {
            byte_start: 0,
            byte_end: 1,
        },
        flags: NodeFlags::named_source(),
    });
    document.nodes.push(IrNode {
        id: "n3".to_owned(),
        tree: "t0".to_owned(),
        kind: "text".to_owned(),
        parent: Some("n2".to_owned()),
        children: vec!["n2".to_owned()],
        fields: std::collections::BTreeMap::new(),
        props: std::collections::BTreeMap::new(),
        span: SourceSpan {
            byte_start: 0,
            byte_end: 1,
        },
        flags: NodeFlags::named_source(),
    });
}

#[rstest]
#[case::content_hash(set_bad_content_hash, "content-hash-mismatch")]
#[case::line_index(push_line_index, "line-index-mismatch")]
#[case::duplicate_node(clone_first_node, "duplicate-node-id")]
#[case::duplicate_region(clone_first_region, "duplicate-region-id")]
#[case::duplicate_tree(clone_first_tree, "duplicate-tree-id")]
#[case::node_tree(point_node_at_missing_tree, "node-tree-unresolved")]
#[case::tree_root(point_tree_at_missing_root, "tree-root-unresolved")]
#[case::root_parent(give_root_a_parent, "root-node-has-parent")]
#[case::parent_link(clear_parent_children, "parent-child-asymmetry")]
#[case::child_link(clear_child_parent, "child-parent-asymmetry")]
#[case::region_syntax(give_region_foreign_syntax, "region-syntax-mismatch")]
#[case::tree_syntax(give_tree_foreign_syntax, "tree-syntax-mismatch")]
#[case::region_text(drift_region_text, "region-text-mismatch")]
#[case::segment_no_origin(strip_segment_source, "segment-origin-invalid")]
#[case::segment_both_origins(add_segment_synthetic, "segment-origin-invalid")]
#[case::segment_span(mangle_segment_span, "segment-source-mismatch")]
#[case::origin_empty(empty_origin_nodes, "origin-node-invalid")]
#[case::origin_unknown(unknown_origin_node, "origin-node-invalid")]
#[case::parent_region(missing_parent_region, "parent-region-unresolved")]
#[case::cross_tree_edge(cross_tree_child_edge, "child-parent-asymmetry")]
#[case::disconnected_cycle(disconnected_cycle, "node-unreachable")]
fn a_single_break_is_reported_as_its_finding(
    #[case] mutation: Mutation,
    #[case] expected_variant: &str,
) {
    assert_eq!(
        finding_after(mutation),
        expected_variant,
        "each mutation must surface the finding kind it breaks"
    );
}

#[rstest]
fn source_formats_round_trip_through_stable_spellings() {
    let spellings = SourceFormat::ALL
        .iter()
        .map(|format| format.as_str())
        .collect::<Vec<_>>();

    assert_eq!(spellings, vec!["markdown", "python", "rust"]);
    for format in SourceFormat::ALL {
        assert_eq!(
            SourceFormat::try_from(format.as_str()),
            Ok(*format),
            "every format must round-trip through its stable spelling"
        );
    }
}

#[rstest]
fn an_unknown_source_format_is_rejected() {
    let Err(error) = SourceFormat::try_from("scratch") else {
        panic!("an unknown format should be rejected");
    };

    assert_eq!(
        error.value(),
        "scratch",
        "the rejected spelling must be preserved for echoing back"
    );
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

    assert_eq!(
        metadata.source_format(),
        expected,
        "metadata must expose the source format for {syntax:?}"
    );
}

#[rstest]
#[case("1.0.0", true)]
#[case("1.2.0", true)]
#[case("1.99.9", true)]
#[case("0.9.0", false)]
#[case("2.0.0", false)]
#[case("current", false)]
#[case::one_part("1", false)]
#[case::non_numeric_minor("1.x.0", false)]
#[case::too_many_parts("1.2.3.4", false)]
fn schema_version_compatibility_is_major_scoped(#[case] version: &str, #[case] expected: bool) {
    assert_eq!(
        crate::is_compatible_schema_version(version),
        expected,
        "compatibility for schema version {version:?} must be major-scoped"
    );
}
