"""Expose typed IR segments and source ranges for fix planning."""

import typing as typ

from stilyagi.engine.ir_mapping import merge_touching_spans
from stilyagi.model import IrSegment as SegmentView
from stilyagi.model import SourceSpan

if typ.TYPE_CHECKING:
    import collections.abc as cabc

    from stilyagi import model

__all__ = [
    "SegmentView",
    "SourceSpan",
    "iter_segments",
    "line_index",
    "segment_for_span",
    "source_backed_spans",
]


def iter_segments(document: model.Document) -> cabc.Iterator[SegmentView]:
    """Yield well-formed segments from every IR region in document order.

    Parameters
    ----------
    document:
        Extracted document whose IR may carry region segments.

    Yields
    ------
    SegmentView
        Source-backed or synthetic segments that can be interpreted safely.

    Examples
    --------
    >>> from stilyagi import model
    >>> tuple(iter_segments(model.Document(model.Syntax.MARKDOWN)))
    ()
    """
    if document.ir is None:
        return
    for region in document.ir.regions:
        yield from region.segments


def source_backed_spans(document: model.Document) -> tuple[SourceSpan, ...]:
    """Return sorted source-backed spans, merging touching ranges.

    Parameters
    ----------
    document:
        Extracted document whose segment provenance should be collected.

    Returns
    -------
    tuple[SourceSpan, ...]
        Disjoint source ranges suitable for later containment checks.

    Examples
    --------
    >>> from stilyagi import model
    >>> segment = SegmentView(SourceSpan(0, 4), "Text", None)
    >>> region = model.IrRegion("paragraph", (segment,))
    >>> ir = model.DocumentIr(regions=(region,))
    >>> source_backed_spans(model.Document(model.Syntax.MARKDOWN, ir=ir))
    (SourceSpan(byte_start=0, byte_end=4),)
    """
    spans = sorted(
        segment.span for segment in iter_segments(document) if segment.span is not None
    )
    return merge_touching_spans(spans)


def segment_for_span(
    document: model.Document,
    span: SourceSpan,
) -> SegmentView | None:
    """Return the source-backed segment that wholly contains a span.

    Parameters
    ----------
    document:
        Extracted document whose segment provenance should be inspected.
    span:
        Candidate byte span.

    Returns
    -------
    SegmentView | None
        The containing source-backed segment, or ``None`` when absent.

    Examples
    --------
    >>> from stilyagi import model
    >>> document = model.Document(model.Syntax.MARKDOWN)
    >>> segment_for_span(document, SourceSpan(0, 1)) is None
    True
    """
    return next(
        (
            segment
            for segment in iter_segments(document)
            if segment.span is not None
            and segment.span.byte_start <= span.byte_start
            and span.byte_end <= segment.span.byte_end
        ),
        None,
    )


def line_index(document: model.Document) -> tuple[int, ...] | None:
    """Return a valid IR line index, or ``None`` when the IR omits one.

    Parameters
    ----------
    document:
        Extracted document whose IR may carry line-start byte offsets.

    Returns
    -------
    tuple[int, ...] | None
        Typed line-start offsets, or ``None`` for malformed input.

    Examples
    --------
    >>> from stilyagi import model
    >>> ir = model.DocumentIr(line_index=(0, 8))
    >>> line_index(model.Document(model.Syntax.MARKDOWN, ir=ir))
    (0, 8)
    """
    return document.ir.line_index if document.ir is not None else None
