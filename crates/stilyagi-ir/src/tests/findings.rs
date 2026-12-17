//! Tests for the stable finding vocabulary shared by every producer.
//!
//! `EnvelopeFinding` exposes two machine- and human-facing surfaces: the
//! kebab-case [`kind`] slug and the rendered `Display` text. Adapters map one
//! or both into their own diagnostics, so a renamed or unrendered arm must
//! fail here rather than in a consumer's log. A new variant fails to compile:
//! [`assert_exhaustive`] matches it with no wildcard, so the author cannot add
//! one without visiting this table.

use rstest::rstest;

use crate::{SourceSpan, validation::EnvelopeFinding};

/// A span used by finding fixtures; its values are echoed by `Display`.
const SPAN: SourceSpan = SourceSpan {
    byte_start: 0,
    byte_end: 1,
};

/// One instance of every finding, paired with its kind and rendered text.
///
/// The variants are split by family so each builder stays inside the
/// function-length limit; together the lists are the vocabulary.
fn every_finding() -> Vec<(EnvelopeFinding, &'static str, &'static str)> {
    let mut findings = metadata_findings();
    findings.extend(graph_findings());
    findings.extend(region_findings());
    findings.extend(syntax_findings());
    findings.extend(suppression_findings());
    findings
}

/// One row per metadata and duplicate-identity finding.
fn metadata_findings() -> Vec<(EnvelopeFinding, &'static str, &'static str)> {
    vec![
        (
            EnvelopeFinding::ContentHashMismatch {
                actual: "sha256:bad".to_owned(),
                expected: "sha256:good".to_owned(),
            },
            "content-hash-mismatch",
            "content_hash mismatch expected=sha256:good actual=sha256:bad",
        ),
        (
            EnvelopeFinding::LineIndexMismatch {
                actual: vec![1],
                expected: vec![0],
            },
            "line-index-mismatch",
            "line_index mismatch expected=[0] actual=[1]",
        ),
        (
            EnvelopeFinding::DocumentSyntaxUnknown {
                syntax: "scratch".to_owned(),
            },
            "document-syntax-unknown",
            "document syntax unknown scratch",
        ),
        (
            EnvelopeFinding::DuplicateNodeId {
                id: "n1".to_owned(),
            },
            "duplicate-node-id",
            "duplicate node id n1",
        ),
        (
            EnvelopeFinding::DuplicateRegionId {
                id: "r1".to_owned(),
            },
            "duplicate-region-id",
            "duplicate region id r1",
        ),
        (
            EnvelopeFinding::DuplicateTreeId {
                id: "t1".to_owned(),
            },
            "duplicate-tree-id",
            "duplicate tree id t1",
        ),
    ]
}

/// One row per tree and node graph finding.
fn graph_findings() -> Vec<(EnvelopeFinding, &'static str, &'static str)> {
    vec![
        (
            EnvelopeFinding::NodeTreeUnresolved {
                node: "n1".to_owned(),
                tree: "missing".to_owned(),
            },
            "node-tree-unresolved",
            "node id=n1 tree=missing does not resolve",
        ),
        (
            EnvelopeFinding::TreeRootUnresolved {
                tree: "t1".to_owned(),
                root: "missing".to_owned(),
            },
            "tree-root-unresolved",
            "tree id=t1 root=missing does not resolve",
        ),
        (
            EnvelopeFinding::RootNodeHasParent {
                node: "n1".to_owned(),
                parent: "n0".to_owned(),
            },
            "root-node-has-parent",
            "root node id=n1 has parent n0",
        ),
        (
            EnvelopeFinding::ParentChildAsymmetry {
                node: "n1".to_owned(),
                parent: "n0".to_owned(),
            },
            "parent-child-asymmetry",
            "node id=n1 parent=n0 does not list it as a child",
        ),
        (
            EnvelopeFinding::ChildParentAsymmetry {
                parent: "n0".to_owned(),
                child: "n1".to_owned(),
            },
            "child-parent-asymmetry",
            "node id=n0 child=n1 does not name it as a parent",
        ),
        (
            EnvelopeFinding::NodeTreeMismatch {
                node: "n1".to_owned(),
                expected: "t0".to_owned(),
                actual: "t1".to_owned(),
            },
            "node-tree-mismatch",
            "node id=n1 tree mismatch expected=t0 actual=t1",
        ),
        (
            EnvelopeFinding::NodeUnreachable {
                tree: "t0".to_owned(),
                node: "n1".to_owned(),
            },
            "node-unreachable",
            "node id=n1 cannot be reached from tree t0 root",
        ),
        (
            EnvelopeFinding::NodeSpanInvalid {
                node: "n1".to_owned(),
                span: SPAN,
            },
            "node-span-invalid",
            "node id=n1 span=SourceSpan { byte_start: 0, byte_end: 1 } does not address the source",
        ),
    ]
}

/// One row per region and segment finding.
fn region_findings() -> Vec<(EnvelopeFinding, &'static str, &'static str)> {
    vec![
        (
            EnvelopeFinding::RegionTextMismatch {
                region: "r1".to_owned(),
            },
            "region-text-mismatch",
            "region text mismatch id=r1",
        ),
        (
            EnvelopeFinding::SegmentOriginInvalid {
                region: "r1".to_owned(),
                source_present: true,
                synthetic_present: false,
            },
            "segment-origin-invalid",
            "segment origin invalid region id=r1 source_present=true synthetic_present=false",
        ),
        (
            EnvelopeFinding::SegmentSourceMismatch {
                region: "r1".to_owned(),
                text: "abc".to_owned(),
                span: SPAN,
            },
            "segment-source-mismatch",
            concat!(
                "source segment mismatch region id=r1 segment_text_bytes=3 ",
                "span=SourceSpan { byte_start: 0, byte_end: 1 }",
            ),
        ),
        (
            EnvelopeFinding::SegmentNodeUnresolved {
                region: "r1".to_owned(),
                node: "n9".to_owned(),
            },
            "segment-node-unresolved",
            "region id=r1 segment names unknown node n9",
        ),
        (
            EnvelopeFinding::OriginNodeInvalid {
                region: "r1".to_owned(),
                origin: None,
            },
            "origin-node-invalid",
            "region id=r1 origin_nodes is empty",
        ),
        (
            EnvelopeFinding::ParentRegionUnresolved {
                region: "r1".to_owned(),
                parent: "r0".to_owned(),
            },
            "parent-region-unresolved",
            "region id=r1 parent_region=r0 does not resolve",
        ),
    ]
}

/// One row per region- and tree-syntax finding.
fn syntax_findings() -> Vec<(EnvelopeFinding, &'static str, &'static str)> {
    vec![
        (
            EnvelopeFinding::RegionSyntaxMismatch {
                region: "r1".to_owned(),
                expected: "markdown".to_owned(),
                actual: "python".to_owned(),
            },
            "region-syntax-mismatch",
            "region id=r1 syntax mismatch expected=markdown actual=python",
        ),
        (
            EnvelopeFinding::TreeSyntaxMismatch {
                tree: "t1".to_owned(),
                expected: "markdown".to_owned(),
                actual: "python".to_owned(),
            },
            "tree-syntax-mismatch",
            "tree id=t1 syntax mismatch expected=markdown actual=python",
        ),
    ]
}

/// One row per suppression finding.
fn suppression_findings() -> Vec<(EnvelopeFinding, &'static str, &'static str)> {
    vec![
        (
            EnvelopeFinding::SuppressionOriginUnresolved {
                suppression: "s1".to_owned(),
                origin: "n9".to_owned(),
            },
            "suppression-origin-unresolved",
            "suppression id=s1 origin=n9 does not resolve",
        ),
        (
            EnvelopeFinding::SuppressionSpanInvalid {
                suppression: "s1".to_owned(),
                origin: "n1".to_owned(),
                span: SPAN,
            },
            "suppression-span-invalid",
            concat!(
                "suppression span mismatch id=s1 origin=n1 ",
                "span=SourceSpan { byte_start: 0, byte_end: 1 }",
            ),
        ),
    ]
}

/// Force the compiler to reject a new variant until it has a table row.
///
/// The match is exhaustive with no wildcard arm, so adding a variant to
/// `EnvelopeFinding` fails to compile here rather than shipping untested.
const fn assert_exhaustive(finding: &EnvelopeFinding) {
    match finding {
        EnvelopeFinding::ContentHashMismatch { .. }
        | EnvelopeFinding::LineIndexMismatch { .. }
        | EnvelopeFinding::DocumentSyntaxUnknown { .. }
        | EnvelopeFinding::DuplicateNodeId { .. }
        | EnvelopeFinding::DuplicateRegionId { .. }
        | EnvelopeFinding::DuplicateTreeId { .. }
        | EnvelopeFinding::NodeTreeUnresolved { .. }
        | EnvelopeFinding::TreeRootUnresolved { .. }
        | EnvelopeFinding::RootNodeHasParent { .. }
        | EnvelopeFinding::ParentChildAsymmetry { .. }
        | EnvelopeFinding::ChildParentAsymmetry { .. }
        | EnvelopeFinding::NodeTreeMismatch { .. }
        | EnvelopeFinding::NodeUnreachable { .. }
        | EnvelopeFinding::NodeSpanInvalid { .. }
        | EnvelopeFinding::RegionTextMismatch { .. }
        | EnvelopeFinding::SegmentOriginInvalid { .. }
        | EnvelopeFinding::SegmentSourceMismatch { .. }
        | EnvelopeFinding::SegmentNodeUnresolved { .. }
        | EnvelopeFinding::OriginNodeInvalid { .. }
        | EnvelopeFinding::ParentRegionUnresolved { .. }
        | EnvelopeFinding::RegionSyntaxMismatch { .. }
        | EnvelopeFinding::TreeSyntaxMismatch { .. }
        | EnvelopeFinding::SuppressionOriginUnresolved { .. }
        | EnvelopeFinding::SuppressionSpanInvalid { .. } => {}
    }
}

#[rstest]
fn every_finding_reports_its_kind_and_renders_its_detail() {
    for (finding, kind, rendered) in every_finding() {
        assert_exhaustive(&finding);
        assert_eq!(
            finding.kind(),
            kind,
            "finding kind must be the stable kebab-case slug for {finding:?}"
        );
        assert_eq!(
            finding.to_string(),
            rendered,
            "finding display must render the adapter-facing detail for {finding:?}"
        );
    }
}

#[rstest]
fn finding_kinds_are_unique() {
    let mut kinds = every_finding()
        .iter()
        .map(|(finding, ..)| finding.kind())
        .collect::<Vec<_>>();
    kinds.sort_unstable();
    let unique = kinds.len();
    kinds.dedup();

    assert_eq!(
        kinds.len(),
        unique,
        "two finding variants must not share a kind slug"
    );
}

#[rstest]
fn an_unknown_origin_node_renders_its_identity() {
    // `OriginNodeInvalid` carries either an empty list or a bad identifier;
    // both shapes share the kind, so the second render arm is pinned here
    // rather than in the one-row-per-variant table above.
    let finding = EnvelopeFinding::OriginNodeInvalid {
        region: "r1".to_owned(),
        origin: Some("n9".to_owned()),
    };

    assert_eq!(
        finding.to_string(),
        "region id=r1 origin_nodes contains unknown node n9",
        "a named origin node must be echoed in the rendered detail"
    );
}
