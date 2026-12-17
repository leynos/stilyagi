//! Tree and node graph checks for the IR envelope.
//!
//! RFC 0001 §5 allows several structural trees in one document and requires
//! nodes to reference the tree that owns them. These checks make the graph
//! self-consistent regardless of which producer built it: ids are unique,
//! every reference resolves, roots have no parent, and parent/child links are
//! reciprocal.

use std::{
    collections::{BTreeMap, BTreeSet},
    fmt,
};

use crate::{
    IrDocument,
    IrNode,
    validation::{EnvelopeFinding, reject_duplicate},
};

/// Render a tree/node graph finding for [`EnvelopeFinding`]'s `Display`.
pub(super) fn render(finding: &EnvelopeFinding, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
    match finding {
        EnvelopeFinding::DuplicateNodeId { id } => write!(formatter, "duplicate node id {id}"),
        EnvelopeFinding::DuplicateRegionId { id } => write!(formatter, "duplicate region id {id}"),
        EnvelopeFinding::DuplicateTreeId { id } => write!(formatter, "duplicate tree id {id}"),
        EnvelopeFinding::NodeTreeUnresolved { node, tree } => {
            write!(formatter, "node id={node} tree={tree} does not resolve")
        }
        EnvelopeFinding::TreeRootUnresolved { tree, root } => {
            write!(formatter, "tree id={tree} root={root} does not resolve")
        }
        EnvelopeFinding::RootNodeHasParent { node, parent } => {
            write!(formatter, "root node id={node} has parent {parent}")
        }
        EnvelopeFinding::ParentChildAsymmetry { node, parent } => {
            write!(
                formatter,
                "node id={node} parent={parent} does not list it as a child"
            )
        }
        EnvelopeFinding::ChildParentAsymmetry { parent, child } => {
            write!(
                formatter,
                "node id={parent} child={child} does not name it as a parent"
            )
        }
        EnvelopeFinding::NodeTreeMismatch {
            node,
            expected,
            actual,
        } => write!(
            formatter,
            "node id={node} tree mismatch expected={expected} actual={actual}"
        ),
        EnvelopeFinding::NodeUnreachable { tree, node } => write!(
            formatter,
            "node id={node} cannot be reached from tree {tree} root"
        ),
        EnvelopeFinding::NodeSpanInvalid { node, span } => write!(
            formatter,
            "node id={node} span={span:?} does not address the source"
        ),
        _ => super::envelope::render_unexpected(finding, formatter),
    }
}

/// Identifier index over the declared trees and nodes.
struct GraphIndex<'document> {
    /// Declared tree identifiers, mapped to their declared syntax.
    trees: BTreeMap<&'document str, &'document str>,
    /// Declared nodes by identifier.
    nodes: BTreeMap<&'document str, &'document IrNode>,
    /// Every `(parent, child)` edge, so parent membership is an O(1) lookup
    /// rather than a linear scan of the parent's child list per node.
    edges: BTreeSet<(&'document str, &'document str)>,
}

/// Check the tree and node graph of `document` for self-consistency.
pub(super) fn validate_graph(document: &IrDocument, source: &str) -> Result<(), EnvelopeFinding> {
    reject_duplicate(document.trees.iter().map(|tree| tree.id.as_str()), |id| {
        EnvelopeFinding::DuplicateTreeId { id }
    })?;
    reject_duplicate(document.nodes.iter().map(|node| node.id.as_str()), |id| {
        EnvelopeFinding::DuplicateNodeId { id }
    })?;

    let index = GraphIndex {
        trees: document
            .trees
            .iter()
            .map(|tree| (tree.id.as_str(), tree.syntax.as_str()))
            .collect(),
        nodes: document
            .nodes
            .iter()
            .map(|node| (node.id.as_str(), node))
            .collect(),
        edges: document
            .nodes
            .iter()
            .flat_map(|node| {
                node.children
                    .iter()
                    .map(move |child| (node.id.as_str(), child.as_str()))
            })
            .collect(),
    };

    validate_tree_syntax(document, &index)?;
    validate_tree_roots(document, &index)?;
    validate_node_trees(&index)?;
    validate_node_spans(document, source)?;
    validate_node_links(&index)?;
    validate_reachability(document, &index)?;
    Ok(())
}

/// Check that every node's span is in bounds and on UTF-8 boundaries.
///
/// Rules and diagnostics anchor to node spans, so a span past the end of the
/// source or one that splits a character would misaddress the file.
fn validate_node_spans(document: &IrDocument, source: &str) -> Result<(), EnvelopeFinding> {
    for node in &document.nodes {
        let span = node.span;
        let in_bounds = span.byte_end <= source.len() && span.byte_start <= span.byte_end;
        let aligned =
            source.is_char_boundary(span.byte_start) && source.is_char_boundary(span.byte_end);
        if !in_bounds || !aligned {
            return Err(EnvelopeFinding::NodeSpanInvalid {
                node: node.id.clone(),
                span,
            });
        }
    }
    Ok(())
}

/// Check that every node in a tree is reachable from that tree's root.
///
/// A tree that has a disconnected component, or a cycle among its nodes,
/// cannot have every node reached by a single descent from the declared root.
/// Traversing from each root and requiring the visited set to cover every node
/// in that tree rejects both, while leaving a proper connected acyclic tree
/// untouched.
fn validate_reachability(
    document: &IrDocument,
    index: &GraphIndex<'_>,
) -> Result<(), EnvelopeFinding> {
    for tree in &document.trees {
        let mut reached = BTreeSet::new();
        let mut pending = vec![tree.root.as_str()];
        while let Some(node_id) = pending.pop() {
            if !reached.insert(node_id) {
                // A node revisited during traversal is a cycle off a
                // well-formed root; treat it as unreachable structure.
                continue;
            }
            if let Some(node) = index.nodes.get(node_id) {
                pending.extend(node.children.iter().map(String::as_str));
            }
        }
        if let Some(unreachable) = index
            .nodes
            .values()
            .find(|node| node.tree == tree.id && !reached.contains(node.id.as_str()))
        {
            return Err(EnvelopeFinding::NodeUnreachable {
                tree: tree.id.clone(),
                node: unreachable.id.clone(),
            });
        }
    }
    Ok(())
}

/// Check that every tree records the document's own syntax.
fn validate_tree_syntax(
    document: &IrDocument,
    index: &GraphIndex<'_>,
) -> Result<(), EnvelopeFinding> {
    for (tree_id, syntax) in &index.trees {
        if *syntax != document.document.syntax {
            return Err(EnvelopeFinding::TreeSyntaxMismatch {
                tree: (*tree_id).to_owned(),
                expected: document.document.syntax.clone(),
                actual: (*syntax).to_owned(),
            });
        }
    }
    Ok(())
}

/// Check that every tree root resolves, belongs to its tree, and has no
/// parent.
fn validate_tree_roots(
    document: &IrDocument,
    index: &GraphIndex<'_>,
) -> Result<(), EnvelopeFinding> {
    for tree in &document.trees {
        let Some(root) = index.nodes.get(tree.root.as_str()) else {
            return Err(EnvelopeFinding::TreeRootUnresolved {
                tree: tree.id.clone(),
                root: tree.root.clone(),
            });
        };
        if root.tree != tree.id {
            return Err(EnvelopeFinding::NodeTreeMismatch {
                node: root.id.clone(),
                expected: tree.id.clone(),
                actual: root.tree.clone(),
            });
        }
        if let Some(parent) = &root.parent {
            return Err(EnvelopeFinding::RootNodeHasParent {
                node: root.id.clone(),
                parent: parent.clone(),
            });
        }
    }
    Ok(())
}

/// Check that every node names a declared tree.
fn validate_node_trees(index: &GraphIndex<'_>) -> Result<(), EnvelopeFinding> {
    for node in index.nodes.values() {
        if !index.trees.contains_key(node.tree.as_str()) {
            return Err(EnvelopeFinding::NodeTreeUnresolved {
                node: node.id.clone(),
                tree: node.tree.clone(),
            });
        }
    }
    Ok(())
}

/// Check that every parent/child pair agrees in both directions.
fn validate_node_links(index: &GraphIndex<'_>) -> Result<(), EnvelopeFinding> {
    for node in index.nodes.values() {
        validate_parent_links(index, node)?;
        validate_child_links(index, node)?;
    }
    Ok(())
}

/// Check that a node's declared parent exists and lists it as a child.
fn validate_parent_links(index: &GraphIndex<'_>, node: &IrNode) -> Result<(), EnvelopeFinding> {
    let Some(parent_id) = &node.parent else {
        return Ok(());
    };
    if index
        .edges
        .contains(&(parent_id.as_str(), node.id.as_str()))
    {
        return Ok(());
    }
    Err(EnvelopeFinding::ParentChildAsymmetry {
        node: node.id.clone(),
        parent: parent_id.clone(),
    })
}

/// Check that a node's declared children exist and name it as their parent.
///
/// A cross-tree edge cannot survive this check together with the reachability
/// check: a node has one `parent`, so if its parent is in another tree it is
/// either unreachable from its own tree's root or leaves a stale reciprocal
/// link. There is therefore no need for a separate same-tree comparison here.
fn validate_child_links(index: &GraphIndex<'_>, node: &IrNode) -> Result<(), EnvelopeFinding> {
    for child_id in &node.children {
        let recorded = index
            .nodes
            .get(child_id.as_str())
            .and_then(|child| child.parent.as_deref());
        if recorded != Some(node.id.as_str()) {
            return Err(EnvelopeFinding::ChildParentAsymmetry {
                parent: node.id.clone(),
                child: child_id.clone(),
            });
        }
    }
    Ok(())
}
