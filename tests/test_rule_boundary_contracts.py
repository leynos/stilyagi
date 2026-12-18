"""Contract tests for the typed rule boundary introduced by roadmap 2.3.1."""

import pytest
from stilyagi import diagnostics, model
from stilyagi.engine import renderers, rule_view
from stilyagi.engine.ir_mapping import segment_with_text, source_span, span_fields
from stilyagi.engine.ir_payload import decode_document_ir
from stilyagi.model.ir_projection import IrNode, IrProjection, IrRuleRegion
from stilyagi.model.region import RegionSegment
from stilyagi.model.source import SourceSpan, source_text_matches

from tests.support.rule_fixtures import LintSetup, spans_of


class TestSourceSpan:
    """The shared source-coordinate type is total and never inverted."""

    def test_rejects_inverted_range(self) -> None:
        """An end before the start is refused at construction."""
        with pytest.raises(ValueError, match="must not precede"):
            SourceSpan(5, 4)

    def test_rejects_negative_start(self) -> None:
        """Negative byte offsets are not addressable."""
        with pytest.raises(ValueError, match="non-negative"):
            SourceSpan(-1, 4)

    def test_contains_is_inclusive_of_boundaries(self) -> None:
        """Containment admits spans that share an edge."""
        assert SourceSpan(0, 10).contains(SourceSpan(0, 10)), (
            "expected containment to include an identical span"
        )
        assert SourceSpan(0, 10).contains(SourceSpan(9, 10)), (
            "expected containment to include a span sharing an edge"
        )

    def test_overlaps_is_half_open(self) -> None:
        """Touching spans do not overlap, so adjacent edits never collide."""
        assert not SourceSpan(0, 4).overlaps(SourceSpan(4, 8)), (
            "expected touching spans not to overlap"
        )
        assert SourceSpan(0, 5).overlaps(SourceSpan(4, 8)), (
            "expected overlapping spans to be detected"
        )

    def test_source_text_matches_bounds_and_utf8(self) -> None:
        """Only an in-bounds, complete UTF-8 slice matches its segment text."""
        assert source_text_matches(b"hello", SourceSpan(0, 5), "hello"), (
            "expected an exact bounded slice to match"
        )
        assert not source_text_matches(b"hello", SourceSpan(0, 6), "hello"), (
            "expected a slice past the end to be rejected"
        )
        assert not source_text_matches("é".encode(), SourceSpan(0, 1), "é"), (
            "expected a split UTF-8 code point to be rejected"
        )


class TestRawSpanTolerance:
    """Malformed IR spans are absent to projection rather than fatal."""

    def test_a_negative_start_is_absent(self) -> None:
        """A negative offset cannot address the source and must not raise."""
        assert source_span({"byte_start": -1, "byte_end": 4}) is None, (
            "expected a negative byte start to be dropped"
        )
        assert source_span({"byte_start": -3, "byte_end": -1}) is None, (
            "expected an entirely negative span to be dropped"
        )

    def test_a_reversed_span_is_absent(self) -> None:
        """Ordering is still enforced alongside the non-negative bound."""
        assert source_span({"byte_start": 4, "byte_end": 1}) is None, (
            "expected a reversed span to be dropped"
        )

    def test_a_non_mapping_span_is_absent(self) -> None:
        """A span that is not a mapping cannot carry offsets."""
        assert source_span(42) is None, "expected a non-mapping span to be dropped"
        assert span_fields(42) is None, (
            "expected span_fields to reject a non-mapping value"
        )

    def test_a_non_integer_offset_is_absent(self) -> None:
        """Offsets must be integers, not strings that merely look numeric."""
        assert span_fields({"byte_start": "0", "byte_end": 4}) is None, (
            "expected a string offset to be rejected"
        )
        assert source_span({"byte_start": 0, "byte_end": None}) is None, (
            "expected a missing offset to be rejected"
        )

    def test_segment_with_text_rejects_a_non_mapping(self) -> None:
        """A segment that is not a mapping has no text to project."""
        assert segment_with_text(42) is None, (
            "expected a non-mapping segment to be rejected"
        )


class TestDiagnosticSpan:
    """Diagnostics carry an optional byte span without losing location data."""

    def test_diagnostic_defaults_to_no_span(self) -> None:
        """Operational diagnostics render a null span."""
        diagnostic = diagnostics.Diagnostic(
            path="docs/example.md", code="MD001", message="text"
        )
        assert diagnostic.span is None, "expected a diagnostic to default to no span"

    def test_diagnostic_accepts_span(self) -> None:
        """A rule diagnostic may carry a source-backed span."""
        diagnostic = diagnostics.Diagnostic(
            path="docs/example.md",
            code="STY001",
            message="repeated word",
            severity=diagnostics.Severity.WARNING,
            line=1,
            column=5,
            span=SourceSpan(4, 7),
        )
        assert diagnostic.span == SourceSpan(4, 7), (
            "expected the diagnostic to keep its source span"
        )
        assert diagnostics.is_failing_severity(diagnostic.severity) is False, (
            "expected a warning severity not to fail the run"
        )


class TestJsonSpanRendering:
    """The JSON contract exposes byte offsets next to line/column."""

    def test_span_is_rendered_as_byte_offsets(self) -> None:
        """A spanned diagnostic serializes byte_start and byte_end."""
        payload = _render_one(
            diagnostics.Diagnostic(
                path="docs/example.md",
                code="MD001",
                message="heading jump",
                line=3,
                column=1,
                span=SourceSpan(8, 18),
            )
        )
        assert payload["span"] == {"byte_start": 8, "byte_end": 18}, (
            "expected the span to render as byte offsets"
        )
        assert payload["location"] == {"line": 3, "column": 1}, (
            "expected the location to render line and column"
        )

    def test_operational_diagnostic_renders_null_span(self) -> None:
        """Diagnostics without a span keep the key with a null value."""
        payload = _render_one(
            diagnostics.Diagnostic(path="docs/example.md", code="MD001", message="text")
        )
        assert payload["span"] is None, "expected a missing span to render as null"


def _render_one(diagnostic: diagnostics.Diagnostic) -> dict[str, object]:
    """Render a single diagnostic through the real JSON renderer."""
    return renderers.diagnostic_payload(diagnostic)


class TestIrRegionView:
    """The region-aware view exposes the IR facts the builtin rules need."""

    def test_region_view_exposes_kind_scope_and_attrs(self) -> None:
        """Heading depth and scope survive the projection."""
        document = model.Document(
            syntax=model.Syntax.MARKDOWN,
            ir=model.DocumentIr(
                projection=IrProjection(
                    regions=(
                        IrRuleRegion(
                            "r0",
                            "heading",
                            scope=("markdown", "heading", "h1"),
                            heading_depth=1,
                            segments=(
                                RegionSegment(SourceSpan(2, 7), "Title", node="n1"),
                            ),
                        ),
                    )
                )
            ),
        )
        regions = list(rule_view.iter_regions(document))
        assert len(regions) == 1, "expected the document to expose one region"
        assert regions[0].kind == "heading", (
            "expected the region kind to survive the projection"
        )
        assert regions[0].scope == ("markdown", "heading", "h1"), (
            "expected the region scope to survive the projection"
        )
        assert regions[0].attrs["depth"] == 1, (
            "expected the region attrs to survive the projection"
        )
        assert regions[0].segments[0].node == "n1", (
            "expected the segment node id to survive the projection"
        )
        assert regions[0].segments[0].span == SourceSpan(2, 7), (
            "expected the segment source span to survive the projection"
        )

    def test_decoded_region_attributes_survive_the_projection(self) -> None:
        """Attributes beyond heading depth remain available to rules."""
        document = model.Document(
            syntax=model.Syntax.MARKDOWN,
            ir=decode_document_ir({
                "regions": [
                    {
                        "id": "r0",
                        "kind": "frontmatter",
                        "attrs": {"format": "yaml", "source_backed": True},
                        "segments": [],
                    }
                ]
            }),
        )

        regions = list(rule_view.iter_regions(document))

        assert regions[0].attrs == {"format": "yaml", "source_backed": True}, (
            "expected decoded region attributes to survive the projection"
        )

    def test_inline_code_spans_come_from_canonical_nodes(self) -> None:
        """Inline-code exclusion uses node spans rather than region ownership."""
        document = model.Document(
            syntax=model.Syntax.MARKDOWN,
            ir=model.DocumentIr(
                projection=IrProjection(
                    nodes=(
                        IrNode(SourceSpan(9, 17), node_id="n5", kind="inlineCode"),
                        IrNode(SourceSpan(17, 25), node_id="n6", kind="text"),
                    ),
                    regions=(),
                )
            ),
        )
        spans = rule_view.inline_code_spans(document)
        assert spans == (SourceSpan(9, 17),), (
            "expected inline-code spans to come from canonical nodes"
        )


def _heading_region(
    depth: int,
    *,
    origin_nodes: tuple[str, ...] = (),
) -> IrRuleRegion:
    """Build one heading region with no source-backed segments."""
    return IrRuleRegion(
        f"r{depth}",
        "heading",
        syntax="markdown",
        scope=("markdown", "heading", f"h{depth}"),
        origin_nodes=origin_nodes,
        heading_depth=depth,
        segments=(RegionSegment(None, "heading", synthetic_reason="placeholder"),),
    )


class TestNodeSpanValidation:
    """Node spans are kept only when they address real, aligned source bytes."""

    @pytest.mark.parametrize(
        "node_span",
        [
            pytest.param(SourceSpan(0, 99), id="past-end-of-file"),
            pytest.param(SourceSpan(0, 1), id="cuts-a-code-point"),
            pytest.param(SourceSpan(1, 2), id="starts-mid-point"),
        ],
    )
    def test_an_unaddressable_node_span_is_dropped(
        self,
        node_span: SourceSpan,
    ) -> None:
        """Out-of-bounds and mid-code-point node spans never reach a rule."""
        document = model.Document(
            syntax=model.Syntax.MARKDOWN,
            ir=model.DocumentIr(
                projection=IrProjection(
                    nodes=(IrNode(node_span, node_id="n1", kind="heading"),),
                    regions=(_heading_region(1, origin_nodes=("n1",)),),
                )
            ),
        )

        view = rule_view.project(document, source_bytes="é\n".encode())

        assert view.regions[0].node_span is None, (
            "expected an unaddressable node span to be dropped"
        )
        assert view.regions[0].span is None, (
            "expected the region span not to fall back to the dropped node span"
        )

    def test_an_aligned_node_span_is_kept(self) -> None:
        """A bounded, code-point-aligned span remains the canonical node span."""
        document = model.Document(
            syntax=model.Syntax.MARKDOWN,
            ir=model.DocumentIr(
                projection=IrProjection(
                    nodes=(IrNode(SourceSpan(0, 3), node_id="n1", kind="heading"),),
                    regions=(_heading_region(1, origin_nodes=("n1",)),),
                )
            ),
        )

        view = rule_view.project(document, source_bytes="é\n".encode())

        assert view.regions[0].node_span == SourceSpan(0, 3), (
            "expected the aligned node span to survive projection"
        )


def test_a_heading_without_a_node_span_is_omitted_but_still_sets_depth() -> None:
    """``MD001`` never reports an unlocatable heading, but its depth counts."""
    source = b"# One\n### Three\n##### Five\n"
    document = model.Document(
        syntax=model.Syntax.MARKDOWN,
        ir=model.DocumentIr(
            projection=IrProjection(
                nodes=(IrNode(SourceSpan(16, 26), node_id="n5", kind="heading"),),
                regions=(
                    _heading_region(1),
                    _heading_region(3),
                    _heading_region(5, origin_nodes=("n5",)),
                ),
            )
        ),
    )

    result = LintSetup().run_document(document, source)

    assert spans_of(result) == ((16, 26),), (
        "expected only the locatable h5 jump to report, from an h3 baseline"
    )
