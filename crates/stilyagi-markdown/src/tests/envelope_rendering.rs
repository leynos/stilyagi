//! Adapter rendering tests for every envelope finding the Markdown suite pins.
//!
//! The shared validator reports structure; this crate owns the frozen `ir-*`
//! rule ids that users, snapshots, and downstream integrations match on. Each
//! case corrupts an otherwise valid document in exactly one way and asserts
//! the id and reason fragments, so renaming or rerouting a renderer arm fails
//! here rather than in a consumer.

use std::path::Path;

use rstest::rstest;
use stilyagi_ir::{
    IrDocument,
    IrSuppression,
    IrTree,
    SourceSpan,
    SuppressionKind,
    validation::{EnvelopeFinding, validate_envelope},
};

use super::{
    source_identity,
    validation_support::{assert_validation_reports, validation_failure_for},
};
use crate::markdown_ir_document;

/// Mutate a pristine Markdown document so exactly one invariant breaks.
type Mutation = fn(&mut IrDocument);

fn clone_first_tree(document: &mut IrDocument) {
    if let Some(tree) = document.trees.first().cloned() {
        document.trees.push(tree);
    }
}

fn give_document_foreign_syntax(document: &mut IrDocument) {
    document.document.syntax = "scratch".to_owned();
}

fn point_node_at_missing_tree(document: &mut IrDocument) {
    // The first node is the tree root, whose tree id is cross-checked against
    // its declared tree; a non-root node exercises the dangling-reference check
    // on its own.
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
    if let Some(root) = document.nodes.first_mut() {
        root.children.clear();
    }
}

fn point_second_tree_at_first_tree_root(document: &mut IrDocument) {
    // A second tree that declares the first tree's root as its own: the root
    // resolves, but it records the other tree, which is the mismatch.
    let (tree_id, root) = match document.trees.first() {
        Some(tree) => (tree.id.clone(), tree.root.clone()),
        None => return,
    };
    document.trees.push(IrTree {
        id: format!("{tree_id}-copy"),
        family: "mdast".to_owned(),
        syntax: "markdown".to_owned(),
        root,
    });
}

fn drop_first_child_parent(document: &mut IrDocument) {
    if let Some(child) = document.nodes.get_mut(1) {
        child.parent = None;
    }
}

fn add_orphan_node(document: &mut IrDocument) {
    if let Some(node) = document.nodes.first().cloned() {
        let mut orphan = node;
        orphan.id = "orphan".to_owned();
        orphan.parent = None;
        orphan.children.clear();
        document.nodes.push(orphan);
    }
}

fn push_node_span_past_end(document: &mut IrDocument) {
    if let Some(node) = document.nodes.first_mut() {
        node.span = SourceSpan {
            byte_start: usize::MAX - 1,
            byte_end: usize::MAX,
        };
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

fn point_first_segment_at_missing_node(document: &mut IrDocument) {
    if let Some(segment) = document
        .regions
        .first_mut()
        .and_then(|region| region.segments.first_mut())
    {
        segment.node = Some("missing-node".to_owned());
    }
}

fn add_unresolved_suppression(document: &mut IrDocument) {
    document.suppressions.push(IrSuppression {
        id: "s0".to_owned(),
        kind: SuppressionKind::Inline,
        range_role: None,
        codes: vec!["MD001".to_owned()],
        span: SourceSpan {
            byte_start: 0,
            byte_end: 1,
        },
        origin: "missing-node".to_owned(),
    });
}

#[rstest]
#[case::document_syntax(
    give_document_foreign_syntax,
    "ir-document-syntax-unknown",
    &["document syntax unknown scratch"]
)]
#[case::duplicate_tree(clone_first_tree, "ir-duplicate-tree-id", &["duplicate tree id"])]
#[case::node_tree(
    point_node_at_missing_tree,
    "ir-node-tree-unresolved",
    &["tree=missing does not resolve"]
)]
#[case::tree_root(
    point_tree_at_missing_root,
    "ir-tree-root-unresolved",
    &["root=missing does not resolve"]
)]
#[case::root_parent(
    give_root_a_parent,
    "ir-root-node-has-parent",
    &["has parent n1"]
)]
#[case::node_link(
    clear_parent_children,
    "ir-node-link-asymmetry",
    &["does not list it as a child"]
)]
#[case::child_link(
    drop_first_child_parent,
    "ir-node-link-asymmetry",
    &["does not name it as a parent"]
)]
#[case::node_tree_mismatch(
    point_second_tree_at_first_tree_root,
    "ir-node-tree-mismatch",
    &["tree mismatch"]
)]
#[case::node_unreachable(
    add_orphan_node,
    "ir-node-unreachable",
    &["cannot be reached from tree"]
)]
#[case::node_span(
    push_node_span_past_end,
    "ir-node-span-invalid",
    &["does not address the source"]
)]
#[case::region_syntax(
    give_region_foreign_syntax,
    "ir-region-syntax-mismatch",
    &["syntax mismatch expected=markdown actual=python"]
)]
#[case::tree_syntax(
    give_tree_foreign_syntax,
    "ir-tree-syntax-mismatch",
    &["syntax mismatch expected=markdown actual=python"]
)]
#[case::segment_node(
    point_first_segment_at_missing_node,
    "ir-segment-node-unresolved",
    &["segment names unknown node missing-node"]
)]
#[case::suppression_origin(
    add_unresolved_suppression,
    "ir-suppression-origin-unresolved",
    &["does not resolve"]
)]
fn every_graph_and_region_finding_keeps_its_rule_id(
    #[case] mutation: Mutation,
    #[case] expected_rule_id: &str,
    #[case] expected_fragments: &[&str],
) {
    let failure =
        validation_failure_for(mutation).expect("the mutation should be rejected by validation");

    assert_validation_reports!(failure, expected_rule_id, expected_fragments);
}

#[rstest]
fn every_rendered_finding_matches_the_shared_detail() {
    // The adapter must not paraphrase the shared detail: a user correlating a
    // Markdown diagnostic with a tree-sitter `IrError` needs the same text.
    // Build one corrupted document, take the shared rendering from it, and
    // require the adapter's reason to contain that rendering verbatim.
    const SOURCE: &str = "# Heading\n\nBody";
    let mut document = markdown_ir_document(SOURCE, source_identity(Path::new("docs/example.md")))
        .expect("the Markdown fixture must extract");
    clone_first_tree(&mut document);

    let shared = validate_envelope(&document, SOURCE)
        .err()
        .map(|finding: EnvelopeFinding| finding.to_string())
        .expect("a duplicated tree must fail the shared validator");
    let failure = validation_failure_for(clone_first_tree).expect("adapter rejection");

    assert!(
        failure.reason.contains(&shared),
        "adapter reason {:?} must contain the shared detail {shared:?}",
        failure.reason
    );
}
