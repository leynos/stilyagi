//! Stable rule identifiers and phase classification for Markdown diagnostics.
//!
//! Callers and metrics need to classify a failure without parsing the
//! human-readable reason text. The catalogue below is the single source of
//! truth for every rule identifier the Markdown producer can emit, and the
//! phase mapping is the contract that consumers such as
//! `stilyagi_extract::MarkdownIrFailure` delegate to.

/// Rule identifier for a panic contained at the Markdown parser boundary.
pub(crate) const PARSER_PANIC: &str = "parser-panic";

/// Rule identifier for an AST node that carries no source position.
pub(crate) const MISSING_NODE_SPAN: &str = "missing-node-span";

/// Rule identifier for an AST node whose source span is inverted.
pub(crate) const INVALID_NODE_SPAN: &str = "invalid-node-span";

/// Rule identifier for a document content hash that does not match its source.
pub(crate) const IR_CONTENT_HASH_MISMATCH: &str = "ir-content-hash-mismatch";

/// Rule identifier for a document line index that does not match its source.
pub(crate) const IR_LINE_INDEX_MISMATCH: &str = "ir-line-index-mismatch";

/// Rule identifier for a duplicated IR node identifier.
pub(crate) const IR_DUPLICATE_NODE_ID: &str = "ir-duplicate-node-id";

/// Rule identifier for a duplicated IR region identifier.
pub(crate) const IR_DUPLICATE_REGION_ID: &str = "ir-duplicate-region-id";

/// Rule identifier for a region whose segments do not reconstruct its text.
pub(crate) const IR_REGION_TEXT_MISMATCH: &str = "ir-region-text-mismatch";

/// Rule identifier for a parent region identifier that does not resolve.
pub(crate) const IR_PARENT_REGION_UNRESOLVED: &str = "ir-parent-region-unresolved";

/// Rule identifier for missing or unknown region origin nodes.
pub(crate) const IR_ORIGIN_NODES_INVALID: &str = "ir-origin-nodes-invalid";

/// Rule identifier for a segment with neither or both origin kinds.
pub(crate) const IR_SEGMENT_ORIGIN_INVALID: &str = "ir-segment-origin-invalid";

/// Rule identifier for a source segment whose span text does not match.
pub(crate) const IR_SEGMENT_SOURCE_MISMATCH: &str = "ir-segment-source-mismatch";

/// Rule identifier for a suppression origin that does not resolve.
pub(crate) const IR_SUPPRESSION_ORIGIN_UNRESOLVED: &str = "ir-suppression-origin-unresolved";

/// Rule identifier for a suppression span that does not match its source.
pub(crate) const IR_SUPPRESSION_SOURCE_MISMATCH: &str = "ir-suppression-source-mismatch";

/// One catalogue entry: a rule identifier and the phase that produces it.
///
/// This table is the single declaration. `ALL` and `from_rule_id` both derive
/// from it, so an identifier cannot be classified without also entering the
/// catalogue, or the reverse.
const CATALOGUE: [(&str, MarkdownIrPhase); 14] = [
    (PARSER_PANIC, MarkdownIrPhase::Parse),
    (MISSING_NODE_SPAN, MarkdownIrPhase::Build),
    (INVALID_NODE_SPAN, MarkdownIrPhase::Build),
    (IR_CONTENT_HASH_MISMATCH, MarkdownIrPhase::Validate),
    (IR_LINE_INDEX_MISMATCH, MarkdownIrPhase::Validate),
    (IR_DUPLICATE_NODE_ID, MarkdownIrPhase::Validate),
    (IR_DUPLICATE_REGION_ID, MarkdownIrPhase::Validate),
    (IR_REGION_TEXT_MISMATCH, MarkdownIrPhase::Validate),
    (IR_PARENT_REGION_UNRESOLVED, MarkdownIrPhase::Validate),
    (IR_ORIGIN_NODES_INVALID, MarkdownIrPhase::Validate),
    (IR_SEGMENT_ORIGIN_INVALID, MarkdownIrPhase::Validate),
    (IR_SEGMENT_SOURCE_MISMATCH, MarkdownIrPhase::Validate),
    (IR_SUPPRESSION_ORIGIN_UNRESOLVED, MarkdownIrPhase::Validate),
    (IR_SUPPRESSION_SOURCE_MISMATCH, MarkdownIrPhase::Validate),
];
/// Project the identifiers out of [`CATALOGUE`] at compile time.
///
/// Indexing is the only way to build a fixed-length array in a constant
/// context, and both bounds are compile-time constants that agree, so the
/// index cannot panic. The lint is scoped to this function for that reason.
#[expect(
    clippy::indexing_slicing,
    reason = "constant-context projection over two equal fixed lengths"
)]
const fn catalogue_ids() -> [&'static str; 14] {
    let mut ids = [""; 14];
    let mut index = 0;
    while index < CATALOGUE.len() {
        ids[index] = CATALOGUE[index].0;
        index += 1;
    }
    ids
}

/// Return every rule identifier the Markdown producer can emit.
///
/// The list is projected from [`CATALOGUE`], so it cannot drift from the phase
/// mapping. The parameterized tests iterate it, so an identifier added to the
/// table without a phase is impossible by construction, and an identifier
/// added anywhere else has no way to enter the catalogue unnoticed.
pub(crate) const ALL: [&str; 14] = catalogue_ids();

/// Pipeline phase that produced a Markdown diagnostic.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum MarkdownIrPhase {
    /// The Markdown parser failed or panicked.
    Parse,
    /// The Markdown AST could not be turned into IR nodes or regions.
    Build,
    /// The built IR document failed consistency validation.
    Validate,
    /// The rule identifier is not part of the Markdown catalogue.
    Other,
}

impl MarkdownIrPhase {
    /// Return the stable lowercase spelling used in logs and metrics.
    ///
    /// # Returns
    ///
    /// One of `"parse"`, `"build"`, `"validate"`, or `"other"`.
    ///
    /// # Examples
    ///
    /// ```
    /// use stilyagi_markdown::MarkdownIrPhase;
    ///
    /// assert_eq!(
    ///     MarkdownIrPhase::Parse.as_str(),
    ///     "parse",
    ///     "the parse phase must render as its metric label"
    /// );
    /// assert_eq!(
    ///     MarkdownIrPhase::Other.as_str(),
    ///     "other",
    ///     "the fallback phase must render as its metric label"
    /// );
    /// ```
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Parse => "parse",
            Self::Build => "build",
            Self::Validate => "validate",
            Self::Other => "other",
        }
    }

    /// Classify a rule identifier by the phase that produces it.
    ///
    /// Builder-produced node-span reasons still read `phase=parse` because
    /// that text is part of the existing diagnostic contract. The structured
    /// phase for those identifiers is [`MarkdownIrPhase::Build`], so consumers
    /// should read this classification rather than parse the reason string.
    ///
    /// # Parameters
    ///
    /// - `rule_id`: the stable diagnostic identifier to classify.
    ///
    /// # Returns
    ///
    /// The phase that owns the identifier, or [`MarkdownIrPhase::Other`] when
    /// the identifier is outside the catalogue.
    ///
    /// # Examples
    ///
    /// ```
    /// use stilyagi_markdown::MarkdownIrPhase;
    ///
    /// assert_eq!(
    ///     MarkdownIrPhase::from_rule_id("parser-panic"),
    ///     MarkdownIrPhase::Parse,
    ///     "a parser panic must classify as the parse phase"
    /// );
    /// assert_eq!(
    ///     MarkdownIrPhase::from_rule_id("missing-node-span"),
    ///     MarkdownIrPhase::Build,
    ///     "a node-span failure must classify as the build phase"
    /// );
    /// assert_eq!(
    ///     MarkdownIrPhase::from_rule_id("ir-content-hash-mismatch"),
    ///     MarkdownIrPhase::Validate,
    ///     "an IR metadata failure must classify as the validate phase"
    /// );
    /// assert_eq!(
    ///     MarkdownIrPhase::from_rule_id("unknown-rule"),
    ///     MarkdownIrPhase::Other,
    ///     "an unknown identifier must fall back to the other phase"
    /// );
    /// ```
    #[must_use]
    pub fn from_rule_id(rule_id: &str) -> Self {
        CATALOGUE
            .iter()
            .find_map(|(known, phase)| (*known == rule_id).then_some(*phase))
            .unwrap_or(Self::Other)
    }
}

/// Return the catalogue rule identifier, or `"other"` for an unknown id.
///
/// The result is bounded by construction, which makes it safe as a metric
/// label. Any identifier outside the catalogue collapses to `"other"` instead
/// of creating an unbounded label series.
///
/// # Parameters
///
/// - `rule_id`: the stable diagnostic identifier to map to a category.
///
/// # Returns
///
/// The catalogue identifier, or `"other"` when the identifier is outside the
/// catalogue.
///
/// # Examples
///
/// ```
/// use stilyagi_markdown::rule_category;
///
/// assert_eq!(
///     rule_category("parser-panic"),
///     "parser-panic",
///     "a catalogue rule must be its own category"
/// );
/// assert_eq!(
///     rule_category("unknown-rule"),
///     "other",
///     "an unknown identifier must collapse to the other category"
/// );
/// ```
#[must_use]
pub fn rule_category(rule_id: &str) -> &'static str {
    ALL.iter()
        .copied()
        .find(|known| *known == rule_id)
        .unwrap_or("other")
}

#[cfg(test)]
#[path = "rule_ids/tests.rs"]
mod tests;
