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
