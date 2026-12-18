//! Markdown AST traversal and IR node assembly.

use std::collections::BTreeMap;

use markdown::{mdast::Node, message::Message};
use stilyagi_ir::{
    IrNode,
    IrRegion,
    NodeFlags,
    SourceSpan,
    suppression::{SuppressionCandidate, scan_comment_spans},
};

use crate::{MarkdownDiagnosticContext, node_kind::node_kind, source_span};

/// Accumulates IR nodes and regions while walking a Markdown AST.
///
/// One recursive walk shares three stacks and a depth counter. Preorder
/// emission makes structural parents available before their children. The
/// innermost list supplies item metadata, the current table row determines
/// header status, and blockquote depth counts enclosing quotes.
///
/// Traversal restores these frames only on success. Errors propagate to
/// `lib.rs`, which discards the partial document. Slice 2.1.3 extended this
/// walk to collect suppression candidates. Slice 2.1.4 uses those candidates
/// downstream to preserve range polarity without another tree walk.
/// See the Decision Log in `docs/execplans/2-1-2-golden-fixture-coverage.md`.
pub(super) struct MarkdownIrBuilder<'source> {
    /// The Markdown source text that node spans index into.
    pub(super) source: &'source str,
    /// Counter used to allocate the next node identifier.
    pub(super) next_node: usize,
    /// Counter used to allocate the next region identifier.
    pub(super) next_region: usize,
    /// IR nodes emitted so far, in pre-order traversal order.
    pub(super) nodes: Vec<IrNode>,
    /// IR regions emitted so far, in emission order.
    pub(super) regions: Vec<IrRegion>,
    /// Suppression comments discovered in HTML nodes.
    pub(super) suppression_candidates: Vec<SuppressionCandidate>,
    /// Stack of structural regions enclosing the node being visited.
    pub(super) parent_regions: Vec<StructuralParent>,
    /// Stack of enclosing list contexts, innermost last.
    pub(super) list_contexts: Vec<ListContext>,
    /// Stack of enclosing table-row contexts, innermost last.
    pub(super) table_row_contexts: Vec<TableRowContext>,
    /// Current blockquote nesting depth.
    pub(super) blockquote_depth: usize,
}

/// A structural region that encloses the nodes currently being visited.
#[derive(Debug, Clone)]
pub(super) struct StructuralParent {
    /// Identifier of the enclosing region.
    pub(super) region_id: String,
    /// Scope segment appended to descendant region scopes.
    pub(super) scope_tag: &'static str,
}

/// List metadata inherited by the list items currently being visited.
#[derive(Debug, Clone, Copy)]
pub(super) struct ListContext {
    /// Whether the enclosing list is ordered.
    pub(super) ordered: bool,
    /// Starting number of an ordered list, when the parser reports one.
    pub(super) start: Option<u32>,
}

/// Table-row metadata inherited by the cells currently being visited.
#[derive(Debug, Clone, Copy)]
pub(super) struct TableRowContext {
    /// Whether the enclosing row is the table header row.
    pub(super) is_header: bool,
}

impl<'source> MarkdownIrBuilder<'source> {
    /// Creates an empty builder over `source` with all counters and stacks
    /// reset.
    pub(super) const fn new(source: &'source str) -> Self {
        Self {
            source,
            next_node: 0,
            next_region: 0,
            nodes: Vec::new(),
            regions: Vec::new(),
            suppression_candidates: Vec::new(),
            parent_regions: Vec::new(),
            list_contexts: Vec::new(),
            table_row_contexts: Vec::new(),
            blockquote_depth: 0,
        }
    }

    /// Recursively emits the IR node for `node` and its descendants, returning
    /// its identifier.
    pub(super) fn push_node(
        &mut self,
        node: &Node,
        parent: Option<&str>,
        context: &MarkdownDiagnosticContext<'_>,
    ) -> Result<String, Message> {
        let node_id = self.next_node_id();
        let node_index = self.nodes.len();
        let span = source_span(node, context)?;
        self.nodes.push(IrNode {
            id: node_id.clone(),
            tree: "t0".to_owned(),
            kind: node_kind(node).to_owned(),
            parent: parent.map(str::to_owned),
            children: Vec::new(),
            fields: BTreeMap::new(),
            props: node_props(node),
            span,
            flags: NodeFlags::named_source(),
        });
        if matches!(node, Node::Html(_)) {
            self.push_suppression_candidates_for_html(&node_id, span);
        }

        let has_structural_parent =
            if let Some(structural_region) = self.push_preorder_region_for_node(node, &node_id) {
                self.parent_regions.push(structural_region);
                true
            } else {
                false
            };
        let child_ids = self.child_node_ids(node, &node_id, context)?;
        if has_structural_parent {
            self.parent_regions.pop();
        }

        if let Some(stored_node) = self.nodes.get_mut(node_index) {
            stored_node.children = child_ids;
        }
        self.push_postorder_region_for_node(node, &node_id);
        Ok(node_id)
    }

    /// Emits child nodes, tracking list and table-row context for list and
    /// table nodes.
    fn child_node_ids(
        &mut self,
        node: &Node,
        node_id: &str,
        context: &MarkdownDiagnosticContext<'_>,
    ) -> Result<Vec<String>, Message> {
        match node {
            Node::List(list) => self.list_child_node_ids(list, node_id, context),
            Node::Table(table) => self.table_child_node_ids(table, node_id, context),
            _ => self.regular_child_node_ids(node, node_id, context),
        }
    }

    /// Emits the items of a list with the list's context pushed.
    fn list_child_node_ids(
        &mut self,
        list: &markdown::mdast::List,
        node_id: &str,
        context: &MarkdownDiagnosticContext<'_>,
    ) -> Result<Vec<String>, Message> {
        let mut child_ids = Vec::new();
        self.list_contexts.push(ListContext {
            ordered: list.ordered,
            start: list.start,
        });
        for child in &list.children {
            child_ids.push(self.push_node(child, Some(node_id), context)?);
        }
        self.list_contexts.pop();
        Ok(child_ids)
    }

    /// Emits the rows of a table, marking the first row as the header.
    fn table_child_node_ids(
        &mut self,
        table: &markdown::mdast::Table,
        node_id: &str,
        context: &MarkdownDiagnosticContext<'_>,
    ) -> Result<Vec<String>, Message> {
        let mut child_ids = Vec::new();
        for (row_index, child) in table.children.iter().enumerate() {
            self.table_row_contexts.push(TableRowContext {
                is_header: row_index == 0,
            });
            child_ids.push(self.push_node(child, Some(node_id), context)?);
            self.table_row_contexts.pop();
        }
        Ok(child_ids)
    }

    /// Emits the children of a node that needs no special context tracking.
    fn regular_child_node_ids(
        &mut self,
        node: &Node,
        node_id: &str,
        context: &MarkdownDiagnosticContext<'_>,
    ) -> Result<Vec<String>, Message> {
        let mut child_ids = Vec::new();
        let Some(children) = node.children() else {
            return Ok(child_ids);
        };
        for child in children {
            child_ids.push(self.push_node(child, Some(node_id), context)?);
        }
        Ok(child_ids)
    }

    /// Allocates the next region identifier, formatted as `r{n}`.
    pub(super) fn next_region_id(&mut self) -> String {
        let id = format!("r{}", self.next_region);
        self.next_region += 1;
        id
    }

    /// Records suppression comments found in the source span of an HTML node.
    ///
    /// An HTML span outside the source is diagnostic only: the extraction
    /// still succeeds, so this emits a debug event rather than an IR error.
    fn push_suppression_candidates_for_html(&mut self, node_id: &str, span: SourceSpan) {
        let Some(source_slice) = self.source.get(span.byte_start..span.byte_end) else {
            tracing::debug!(
                node_kind = "html",
                byte_start = span.byte_start,
                byte_end = span.byte_end,
                "HTML span falls outside the source; skipping suppression scan"
            );
            return;
        };

        for comment in scan_comment_spans(source_slice) {
            self.suppression_candidates.push(SuppressionCandidate {
                origin: node_id.to_owned(),
                span: SourceSpan {
                    byte_start: span.byte_start + comment.span.byte_start,
                    byte_end: span.byte_start + comment.span.byte_end,
                },
                body: comment.inner.trim().to_owned(),
            });
        }
    }

    /// Allocates the next node identifier, formatted as `n{n}`.
    fn next_node_id(&mut self) -> String {
        let id = format!("n{}", self.next_node);
        self.next_node += 1;
        id
    }
}

/// Builds the node properties recorded in IR metadata, such as heading depth.
fn node_props(node: &Node) -> BTreeMap<String, serde_json::Value> {
    let mut props = BTreeMap::new();
    if let Node::Heading(heading) = node {
        props.insert("depth".to_owned(), serde_json::json!(heading.depth));
    }
    props
}
