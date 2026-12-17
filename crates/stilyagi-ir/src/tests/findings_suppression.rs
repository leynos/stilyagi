//! Finding tests that exercise `validate_envelope` end to end.
//!
//! The vocabulary tables in [`super::findings`] pin each variant's kind and
//! rendered text from a hand-built value. These cases instead drive a real
//! document through the validator, proving the suppression findings are
//! reachable and carry the suppression's own identity.

use rstest::rstest;

use crate::{
    DocumentMetadata,
    IrDocument,
    IrNode,
    IrSuppression,
    IrTree,
    NodeFlags,
    SourceSpan,
    SuppressionKind,
    validation::{EnvelopeFinding, SourceFormat, validate_envelope},
};

/// Source text shared by the suppression fixtures.
const SOURCE: &str = "# Heading\n\nBody";

/// A document whose envelope validates except for `suppression`.
fn document_with_suppression(suppression: IrSuppression) -> IrDocument {
    let mut document = IrDocument::empty(
        DocumentMetadata::new("markdown", None, None, SOURCE),
        Vec::new(),
        SOURCE,
    );
    document.suppressions.push(suppression);
    document
}

/// A suppression with a resolved-looking origin and an in-bounds span.
fn valid_suppression() -> IrSuppression {
    IrSuppression {
        id: "s0".to_owned(),
        kind: SuppressionKind::Inline,
        range_role: None,
        codes: vec!["MD001".to_owned()],
        span: SourceSpan {
            byte_start: 0,
            byte_end: 1,
        },
        origin: "n0".to_owned(),
    }
}

/// Add a node named `n0` so a suppression origin can resolve to it.
fn with_origin_node(document: &mut IrDocument) {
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
        children: Vec::new(),
        fields: std::collections::BTreeMap::new(),
        props: std::collections::BTreeMap::new(),
        span: SourceSpan {
            byte_start: 0,
            byte_end: SOURCE.len(),
        },
        flags: NodeFlags::named_source(),
    });
}

#[rstest]
fn an_unknown_suppression_origin_is_reported() {
    let document = document_with_suppression(valid_suppression());

    let Err(finding) = validate_envelope(&document, SOURCE) else {
        panic!("a suppression origin that no node declares must be rejected");
    };

    assert_eq!(
        finding,
        EnvelopeFinding::SuppressionOriginUnresolved {
            suppression: "s0".to_owned(),
            origin: "n0".to_owned(),
        },
        "the finding must carry the suppression id and its unresolved origin"
    );
}

#[rstest]
fn an_out_of_bounds_suppression_span_is_reported() {
    let mut suppression = valid_suppression();
    suppression.span = SourceSpan {
        byte_start: SOURCE.len() + 1,
        byte_end: SOURCE.len() + 2,
    };
    let mut document = document_with_suppression(suppression);
    with_origin_node(&mut document);

    let Err(finding) = validate_envelope(&document, SOURCE) else {
        panic!("a suppression span past the source end must be rejected");
    };

    assert_eq!(
        finding,
        EnvelopeFinding::SuppressionSpanInvalid {
            suppression: "s0".to_owned(),
            origin: "n0".to_owned(),
            span: SourceSpan {
                byte_start: SOURCE.len() + 1,
                byte_end: SOURCE.len() + 2,
            },
        },
        "the finding must carry the suppression id, origin, and bad span"
    );
}

#[rstest]
fn source_format_display_matches_its_stable_spelling() {
    for format in SourceFormat::ALL {
        assert_eq!(
            format.to_string(),
            format.as_str(),
            "display must reuse the stable spelling of {format:?}"
        );
    }

    let Err(error) = SourceFormat::try_from("scratch") else {
        panic!("an unknown format must be rejected");
    };

    assert_eq!(
        error.to_string(),
        "unknown IR source format 'scratch'",
        "the error must echo the rejected spelling"
    );
}
