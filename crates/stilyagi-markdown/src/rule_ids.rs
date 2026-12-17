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
    /// # Examples
    ///
    /// ```
    /// use stilyagi_markdown::MarkdownIrPhase;
    ///
    /// assert_eq!(MarkdownIrPhase::Parse.as_str(), "parse");
    /// assert_eq!(MarkdownIrPhase::Other.as_str(), "other");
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
    /// # Examples
    ///
    /// ```
    /// use stilyagi_markdown::MarkdownIrPhase;
    ///
    /// assert_eq!(
    ///     MarkdownIrPhase::from_rule_id("parser-panic"),
    ///     MarkdownIrPhase::Parse
    /// );
    /// assert_eq!(
    ///     MarkdownIrPhase::from_rule_id("missing-node-span"),
    ///     MarkdownIrPhase::Build
    /// );
    /// assert_eq!(
    ///     MarkdownIrPhase::from_rule_id("ir-content-hash-mismatch"),
    ///     MarkdownIrPhase::Validate
    /// );
    /// assert_eq!(
    ///     MarkdownIrPhase::from_rule_id("unknown-rule"),
    ///     MarkdownIrPhase::Other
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
/// # Examples
///
/// ```
/// use stilyagi_markdown::rule_category;
///
/// assert_eq!(rule_category("parser-panic"), "parser-panic");
/// assert_eq!(rule_category("unknown-rule"), "other");
/// ```
#[must_use]
pub fn rule_category(rule_id: &str) -> &'static str {
    ALL.iter()
        .copied()
        .find(|known| *known == rule_id)
        .unwrap_or("other")
}

#[cfg(test)]
mod tests {
    //! Tests for the Markdown rule catalogue and phase classification.

    use rstest::rstest;

    use super::{ALL, CATALOGUE, MarkdownIrPhase, rule_category};

    #[rstest]
    fn every_catalogue_rule_has_a_known_category_and_phase() {
        for rule_id in ALL {
            assert_eq!(
                rule_category(rule_id),
                rule_id,
                "catalogue rule {rule_id} must be its own category"
            );
            assert_ne!(
                MarkdownIrPhase::from_rule_id(rule_id),
                MarkdownIrPhase::Other,
                "catalogue rule {rule_id} must have a known phase"
            );
        }
    }

    /// Guards the direction `every_catalogue_rule_has_a_known_category_and_phase`
    /// cannot see: an identifier given a phase arm but omitted from `ALL`.
    ///
    /// `rule_category` looks an identifier up in `ALL`, so such an identifier
    /// would classify with a real phase yet collapse to `"other"` as a
    /// category. The fixed expected length is the drift detector: adding a
    /// phase arm without adding the identifier to `ALL` leaves the classified
    /// count above the expected length.
    #[rstest]
    fn every_emitted_identifier_is_in_the_catalogue() {
        // Independent of `ALL`: these are the literals the producer emits at
        // each site. A constant added to `CATALOGUE` or its projection but
        // never emitted is harmless; an identifier emitted at a site and
        // missing from the catalogue is the drift this test exists to catch.
        const EMITTED: [&str; 14] = [
            "parser-panic",
            "missing-node-span",
            "invalid-node-span",
            "ir-content-hash-mismatch",
            "ir-line-index-mismatch",
            "ir-duplicate-node-id",
            "ir-duplicate-region-id",
            "ir-region-text-mismatch",
            "ir-parent-region-unresolved",
            "ir-origin-nodes-invalid",
            "ir-segment-origin-invalid",
            "ir-segment-source-mismatch",
            "ir-suppression-origin-unresolved",
            "ir-suppression-source-mismatch",
        ];

        for rule_id in EMITTED {
            assert!(
                ALL.contains(&rule_id),
                "emitted rule {rule_id} is missing from the catalogue"
            );
            assert_ne!(
                MarkdownIrPhase::from_rule_id(rule_id),
                MarkdownIrPhase::Other,
                "emitted rule {rule_id} has no phase"
            );
        }
        assert_eq!(
            EMITTED.len(),
            ALL.len(),
            "the catalogue holds an identifier the producer never emits"
        );
    }

    #[rstest]
    fn the_catalogue_table_and_projection_agree() {
        assert_eq!(
            ALL.len(),
            CATALOGUE.len(),
            "the projected identifier list must match the table length"
        );
        for (index, (rule_id, phase)) in CATALOGUE.iter().enumerate() {
            assert_eq!(
                ALL.get(index),
                Some(rule_id),
                "the projection must preserve table order at index {index}"
            );
            assert_eq!(
                MarkdownIrPhase::from_rule_id(rule_id),
                *phase,
                "classification of {rule_id} must match its table entry"
            );
        }
    }

    #[rstest]
    fn the_catalogue_has_no_duplicate_identifiers() {
        let mut sorted = ALL.to_vec();
        sorted.sort_unstable();
        sorted.dedup();

        assert_eq!(
            sorted.len(),
            ALL.len(),
            "the catalogue must not repeat an identifier"
        );
    }

    #[rstest]
    fn unknown_rule_ids_fall_back_to_other() {
        assert_eq!(
            rule_category("unknown-rule"),
            "other",
            "an unknown identifier must collapse to the other category"
        );
        assert_eq!(
            MarkdownIrPhase::from_rule_id("unknown-rule"),
            MarkdownIrPhase::Other,
            "an unknown identifier must not claim a known phase"
        );
    }

    #[rstest]
    fn parser_and_node_span_rules_use_their_expected_phases() {
        assert_eq!(
            MarkdownIrPhase::from_rule_id("parser-panic"),
            MarkdownIrPhase::Parse,
            "a parser panic must classify as the parse phase"
        );
        assert_eq!(
            MarkdownIrPhase::from_rule_id("missing-node-span"),
            MarkdownIrPhase::Build,
            "a missing node span must classify as the build phase"
        );
        assert_eq!(
            MarkdownIrPhase::from_rule_id("invalid-node-span"),
            MarkdownIrPhase::Build,
            "an invalid node span must classify as the build phase"
        );
    }

    #[rstest]
    fn every_ir_rule_uses_the_validate_phase() {
        for rule_id in ALL.iter().filter(|rule_id| rule_id.starts_with("ir-")) {
            assert_eq!(
                MarkdownIrPhase::from_rule_id(rule_id),
                MarkdownIrPhase::Validate,
                "IR rule {rule_id} must validate"
            );
        }
    }

    #[rstest]
    fn phase_spellings_are_stable() {
        let spellings = [
            MarkdownIrPhase::Parse.as_str(),
            MarkdownIrPhase::Build.as_str(),
            MarkdownIrPhase::Validate.as_str(),
            MarkdownIrPhase::Other.as_str(),
        ];

        assert_eq!(
            spellings,
            ["parse", "build", "validate", "other"],
            "the phase spellings are a metric contract and must not drift"
        );
    }
}
