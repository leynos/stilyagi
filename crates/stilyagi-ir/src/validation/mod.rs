//! Syntax-neutral envelope validation shared by every IR producer.
//!
//! An [`IrDocument`] is a contract between one Rust
//! extraction frontend and every downstream consumer, and its invariants do
//! not depend on Markdown, Python, or Rust. This module owns those invariants
//! so each producer enforces the same guarantees in release builds rather than
//! a per-producer subset.
//!
//! Validation reports a structured [`EnvelopeFinding`], never a rendered
//! string. Adapters own their own vocabulary: the Markdown crate maps findings
//! onto its frozen `ir-*` diagnostic rule ids, while a tree-sitter producer
//! records them as recoverable [`IrError`](crate::IrError)s. Keeping rendering
//! out of this crate is what lets one validation pass serve every producer
//! without coupling the IR domain to any one adapter's messages.

mod envelope;
mod graph;
mod region;

use std::fmt;

pub use envelope::{InvalidSourceFormat, SourceFormat};

use crate::{IrDocument, SourceSpan};

/// A broken envelope invariant, described independently of any adapter's
/// diagnostic vocabulary.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum EnvelopeFinding {
    /// `document.content_hash` does not describe the source text.
    ContentHashMismatch {
        /// Hash recorded in the envelope.
        actual: String,
        /// Hash recomputed from the source text.
        expected: String,
    },
    /// `line_index` does not describe the source text.
    LineIndexMismatch {
        /// Line index recorded in the envelope.
        actual: Vec<usize>,
        /// Line index recomputed from the source text.
        expected: Vec<usize>,
    },
    /// The document declares a source format outside the known vocabulary.
    DocumentSyntaxUnknown {
        /// The unrecognized format spelling.
        syntax: String,
    },
    /// Two nodes share an identifier.
    DuplicateNodeId {
        /// The repeated identifier.
        id: String,
    },
    /// Two regions share an identifier.
    DuplicateRegionId {
        /// The repeated identifier.
        id: String,
    },
    /// Two trees share an identifier.
    DuplicateTreeId {
        /// The repeated identifier.
        id: String,
    },
    /// A node names a tree the document does not declare.
    NodeTreeUnresolved {
        /// Node that carries the dangling reference.
        node: String,
        /// Tree identifier that does not resolve.
        tree: String,
    },
    /// A tree's root does not name a node in that tree.
    TreeRootUnresolved {
        /// Tree that carries the dangling reference.
        tree: String,
        /// Root node identifier that does not resolve.
        root: String,
    },
    /// A declared root node is attached to a parent.
    RootNodeHasParent {
        /// Node identifier declared as a tree root.
        node: String,
        /// Parent identifier unexpectedly recorded on that node.
        parent: String,
    },
    /// A node's parent does not list it as a child.
    ParentChildAsymmetry {
        /// Node whose parent link is one-sided.
        node: String,
        /// Recorded parent identifier.
        parent: String,
    },
    /// A node's child does not name it as a parent.
    ChildParentAsymmetry {
        /// Parent whose child link is one-sided.
        parent: String,
        /// Recorded child identifier.
        child: String,
    },
    /// A tree and one of its nodes disagree about the tree identifier.
    NodeTreeMismatch {
        /// Node that disagrees.
        node: String,
        /// Tree the node belongs to by document structure.
        expected: String,
        /// Tree the node records.
        actual: String,
    },
    /// A node in a tree is not reachable from that tree's root, indicating a
    /// disconnected component or a cycle.
    NodeUnreachable {
        /// Tree whose root does not reach the node.
        tree: String,
        /// Unreachable node identifier.
        node: String,
    },
    /// A node's span is out of bounds or not on UTF-8 character boundaries.
    NodeSpanInvalid {
        /// Node whose span does not address the source.
        node: String,
        /// Span that does not address the source.
        span: SourceSpan,
    },
    /// A region's segments do not reconstruct its text contiguously.
    RegionTextMismatch {
        /// Region whose text drifted.
        region: String,
    },
    /// A segment claims both a source span and a synthetic reason, or neither.
    SegmentOriginInvalid {
        /// Region that owns the segment.
        region: String,
        /// Whether a source span is present.
        source_present: bool,
        /// Whether a synthetic reason is present.
        synthetic_present: bool,
    },
    /// A source-backed segment's span does not slice to its text.
    SegmentSourceMismatch {
        /// Region that owns the segment.
        region: String,
        /// Segment text recorded in the envelope.
        text: String,
        /// Span the segment claims.
        span: SourceSpan,
    },
    /// A source-backed segment names a structural node the document lacks.
    SegmentNodeUnresolved {
        /// Region that owns the segment.
        region: String,
        /// Node identifier the segment records.
        node: String,
    },
    /// A region has no origin node, or names one the document lacks.
    OriginNodeInvalid {
        /// Region whose origin nodes are unusable.
        region: String,
        /// The offending origin node, absent when the list is empty.
        origin: Option<String>,
    },
    /// A region names a parent region the document lacks.
    ParentRegionUnresolved {
        /// Region whose parent does not resolve.
        region: String,
        /// Parent identifier that does not resolve.
        parent: String,
    },
    /// A region's syntax is not the document's syntax.
    RegionSyntaxMismatch {
        /// Region that disagrees.
        region: String,
        /// Syntax the document declares.
        expected: String,
        /// Syntax the region records.
        actual: String,
    },
    /// A tree's syntax is not the document's syntax.
    TreeSyntaxMismatch {
        /// Tree that disagrees.
        tree: String,
        /// Syntax the document declares.
        expected: String,
        /// Syntax the tree records.
        actual: String,
    },
    /// A suppression names an origin node the document lacks.
    SuppressionOriginUnresolved {
        /// Suppression whose origin does not resolve.
        suppression: String,
        /// Origin node identifier that does not resolve.
        origin: String,
    },
    /// A suppression's span is not a valid, in-bounds source range.
    SuppressionSpanInvalid {
        /// Suppression whose span is invalid.
        suppression: String,
        /// Origin node that produced the suppression.
        origin: String,
        /// Span that does not address the source.
        span: SourceSpan,
    },
}

impl EnvelopeFinding {
    /// Return the stable kebab-case kind for this finding.
    ///
    /// Adapters and tests use this as a machine-readable identity that does
    /// not depend on the human-readable detail string.
    ///
    /// # Returns
    ///
    /// The stable kebab-case kind, such as `"duplicate-node-id"`.
    ///
    /// # Examples
    ///
    /// ```
    /// use stilyagi_ir::validation::EnvelopeFinding;
    ///
    /// let finding = EnvelopeFinding::DuplicateNodeId {
    ///     id: "n1".to_owned(),
    /// };
    /// assert_eq!(
    ///     finding.kind(),
    ///     "duplicate-node-id",
    ///     "the kind must be the stable kebab-case slug",
    /// );
    /// ```
    #[must_use]
    pub const fn kind(&self) -> &'static str {
        match self {
            Self::ContentHashMismatch { .. } => "content-hash-mismatch",
            Self::LineIndexMismatch { .. } => "line-index-mismatch",
            Self::DocumentSyntaxUnknown { .. } => "document-syntax-unknown",
            Self::DuplicateNodeId { .. } => "duplicate-node-id",
            Self::DuplicateRegionId { .. } => "duplicate-region-id",
            Self::DuplicateTreeId { .. } => "duplicate-tree-id",
            Self::NodeTreeUnresolved { .. } => "node-tree-unresolved",
            Self::TreeRootUnresolved { .. } => "tree-root-unresolved",
            Self::RootNodeHasParent { .. } => "root-node-has-parent",
            Self::ParentChildAsymmetry { .. } => "parent-child-asymmetry",
            Self::ChildParentAsymmetry { .. } => "child-parent-asymmetry",
            Self::NodeTreeMismatch { .. } => "node-tree-mismatch",
            Self::NodeUnreachable { .. } => "node-unreachable",
            Self::NodeSpanInvalid { .. } => "node-span-invalid",
            Self::RegionTextMismatch { .. } => "region-text-mismatch",
            Self::SegmentOriginInvalid { .. } => "segment-origin-invalid",
            Self::SegmentSourceMismatch { .. } => "segment-source-mismatch",
            Self::SegmentNodeUnresolved { .. } => "segment-node-unresolved",
            Self::OriginNodeInvalid { .. } => "origin-node-invalid",
            Self::ParentRegionUnresolved { .. } => "parent-region-unresolved",
            Self::RegionSyntaxMismatch { .. } => "region-syntax-mismatch",
            Self::TreeSyntaxMismatch { .. } => "tree-syntax-mismatch",
            Self::SuppressionOriginUnresolved { .. } => "suppression-origin-unresolved",
            Self::SuppressionSpanInvalid { .. } => "suppression-span-invalid",
        }
    }
}

impl fmt::Display for EnvelopeFinding {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        // The arm list is exhaustive, so adding a variant fails to compile
        // until it is routed to a family renderer. Each family renderer lives
        // beside the check that produces its findings.
        match self {
            Self::ContentHashMismatch { .. }
            | Self::LineIndexMismatch { .. }
            | Self::DocumentSyntaxUnknown { .. } => envelope::render(self, formatter),
            Self::DuplicateNodeId { .. }
            | Self::DuplicateRegionId { .. }
            | Self::DuplicateTreeId { .. }
            | Self::NodeTreeUnresolved { .. }
            | Self::TreeRootUnresolved { .. }
            | Self::RootNodeHasParent { .. }
            | Self::ParentChildAsymmetry { .. }
            | Self::ChildParentAsymmetry { .. }
            | Self::NodeTreeMismatch { .. }
            | Self::NodeUnreachable { .. }
            | Self::NodeSpanInvalid { .. } => graph::render(self, formatter),
            Self::RegionTextMismatch { .. }
            | Self::SegmentOriginInvalid { .. }
            | Self::SegmentSourceMismatch { .. }
            | Self::SegmentNodeUnresolved { .. }
            | Self::OriginNodeInvalid { .. }
            | Self::ParentRegionUnresolved { .. }
            | Self::RegionSyntaxMismatch { .. }
            | Self::TreeSyntaxMismatch { .. }
            | Self::SuppressionOriginUnresolved { .. }
            | Self::SuppressionSpanInvalid { .. } => region::render(self, formatter),
        }
    }
}

impl std::error::Error for EnvelopeFinding {}

/// Validate every syntax-neutral invariant of `document` against `source`.
///
/// Checks run in a fixed order so a caller sees the same first failure for the
/// same envelope. Metadata and the tree/node graph are validated first, then
/// each region in document order, then suppressions. Suppression validation
/// reuses the directive module's existing source-backed checks.
///
/// # Parameters
///
/// - `document`: the envelope to validate.
/// - `source`: the exact text the envelope was built from.
///
/// # Returns
///
/// `Ok(())` when every invariant holds.
///
/// # Errors
///
/// Returns the first [`EnvelopeFinding`] encountered.
///
/// # Examples
///
/// ```
/// use stilyagi_ir::{DocumentMetadata, IrDocument, validation::validate_envelope};
///
/// let source = "# Heading";
/// let document = IrDocument::empty(
///     DocumentMetadata::new("markdown", None, None, source),
///     Vec::new(),
///     source,
/// );
///
/// assert!(
///     validate_envelope(&document, source).is_ok(),
///     "a consistent envelope must validate cleanly",
/// );
///
/// let mut corrupted = document;
/// corrupted.line_index.push(usize::MAX);
/// assert!(
///     validate_envelope(&corrupted, source).is_err(),
///     "a corrupted line index must be rejected",
/// );
/// ```
pub fn validate_envelope(document: &IrDocument, source: &str) -> Result<(), EnvelopeFinding> {
    envelope::validate_metadata(document, source)?;
    graph::validate_graph(document, source)?;
    region::validate_regions(document, source)?;
    Ok(())
}

/// Reject `ids` when it contains a duplicate, building the finding with `make`.
///
/// Shared by the tree, node, and region id checks so each collects its ids in
/// the same order, reports the same first duplicate, and names its own finding
/// variant.
pub(super) fn reject_duplicate<'id>(
    ids: impl IntoIterator<Item = &'id str>,
    make: impl Fn(String) -> EnvelopeFinding,
) -> Result<(), EnvelopeFinding> {
    let mut seen = std::collections::BTreeSet::new();
    ids.into_iter()
        .find(|id| !seen.insert(*id))
        .map_or(Ok(()), |id| Err(make(id.to_owned())))
}
