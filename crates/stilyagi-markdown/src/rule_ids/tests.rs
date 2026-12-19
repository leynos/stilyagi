//! Tests for the Markdown rule catalogue and phase classification.

use proptest::prelude::*;
use rstest::rstest;

use super::{
    CATALOGUE,
    INVALID_NODE_SPAN,
    IR_CONTENT_HASH_MISMATCH,
    IR_DUPLICATE_NODE_ID,
    IR_DUPLICATE_REGION_ID,
    IR_LINE_INDEX_MISMATCH,
    IR_ORIGIN_NODES_INVALID,
    IR_PARENT_REGION_UNRESOLVED,
    IR_REGION_TEXT_MISMATCH,
    IR_SEGMENT_ORIGIN_INVALID,
    IR_SEGMENT_SOURCE_MISMATCH,
    IR_SUPPRESSION_ORIGIN_UNRESOLVED,
    IR_SUPPRESSION_SOURCE_MISMATCH,
    MISSING_NODE_SPAN,
    MarkdownIrPhase,
    PARSER_PANIC,
    rule_category,
};

#[rstest]
fn every_catalogue_rule_has_a_known_category_and_phase() {
    for (rule_id, phase) in CATALOGUE {
        assert_eq!(
            rule_category(rule_id),
            rule_id,
            "catalogue rule {rule_id} must be its own category"
        );
        assert_eq!(
            MarkdownIrPhase::from_rule_id(rule_id),
            phase,
            "catalogue rule {rule_id} must classify as its table phase"
        );
        assert_ne!(
            phase,
            MarkdownIrPhase::Other,
            "catalogue rule {rule_id} must have a known phase"
        );
    }
}

/// Guards the populating direction: every rule identifier the producer emits
/// must have a catalogue entry, and no catalogue entry may be left unemitted.
///
/// The emitted list references the producer constants directly; no string
/// literals are copied into the test. A constant added to `CATALOGUE` but
/// never emitted is harmless in production, but it would still mean the
/// catalogue and the emission sites disagree, so the lengths are compared as
/// well.
#[rstest]
fn every_emitted_identifier_is_in_the_catalogue() {
    // Derived from the producer constants so a rename updates this list and
    // the catalogue together. An identifier emitted at a site and missing from
    // the catalogue is the drift this test exists to catch.
    const EMITTED: [&str; 14] = [
        PARSER_PANIC,
        MISSING_NODE_SPAN,
        INVALID_NODE_SPAN,
        IR_CONTENT_HASH_MISMATCH,
        IR_LINE_INDEX_MISMATCH,
        IR_DUPLICATE_NODE_ID,
        IR_DUPLICATE_REGION_ID,
        IR_REGION_TEXT_MISMATCH,
        IR_PARENT_REGION_UNRESOLVED,
        IR_ORIGIN_NODES_INVALID,
        IR_SEGMENT_ORIGIN_INVALID,
        IR_SEGMENT_SOURCE_MISMATCH,
        IR_SUPPRESSION_ORIGIN_UNRESOLVED,
        IR_SUPPRESSION_SOURCE_MISMATCH,
    ];

    for rule_id in EMITTED {
        assert!(
            CATALOGUE.iter().any(|(known, _phase)| *known == rule_id),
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
        CATALOGUE.len(),
        "the catalogue holds an identifier the producer never emits"
    );
}

#[rstest]
fn the_catalogue_has_no_duplicate_identifiers() {
    let mut sorted = CATALOGUE
        .iter()
        .map(|(rule_id, _phase)| *rule_id)
        .collect::<Vec<_>>();
    sorted.sort_unstable();
    sorted.dedup();

    assert_eq!(
        sorted.len(),
        CATALOGUE.len(),
        "the catalogue must not repeat an identifier"
    );
}

proptest! {
    #[test]
    fn unknown_rule_ids_fall_back_to_other(rule_id in any::<String>()) {
        prop_assume!(!CATALOGUE.iter().any(|(known, _phase)| *known == rule_id));
        prop_assert_eq!(
            rule_category(&rule_id),
            "other",
            "an unknown identifier must collapse to the other category"
        );
        prop_assert_eq!(
            MarkdownIrPhase::from_rule_id(&rule_id),
            MarkdownIrPhase::Other,
            "an unknown identifier must not claim a known phase"
        );
    }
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
    let ir_rules = CATALOGUE
        .iter()
        .filter(|(rule_id, _phase)| rule_id.starts_with("ir-"));
    for (rule_id, phase) in ir_rules {
        assert_eq!(
            *phase,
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
