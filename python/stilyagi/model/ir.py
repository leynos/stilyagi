"""Immutable document facts shared by diagnostics, rules and fix planning."""

import dataclasses as dc
import typing as typ

from .ir_projection import IrProjection

if typ.TYPE_CHECKING:
    from .source import SourceSpan


@dc.dataclass(frozen=True, slots=True)
class IrSegment:
    """A fragment of prose with optional source coordinates.

    Parameters
    ----------
    span:
        Half-open UTF-8 byte offsets, or None for generated text. A span alone
        does not establish that editing the source is safe.
    text:
        Extracted prose.
    synthetic_reason:
        Reason for generating the fragment, if known.

    Examples
    --------
    >>> IrSegment(None, " ", "gap").text
    ' '
    """

    span: SourceSpan | None
    text: str
    synthetic_reason: str | None = None


@dc.dataclass(frozen=True, slots=True)
class IrRegion:
    """A group of fragments in extraction order.

    Parameters
    ----------
    kind:
        Open-ended region name, or None when unavailable.
    segments:
        Usable fragments in source order.
    is_yaml_frontmatter:
        Whether the extractor recognized YAML metadata.
    has_invalid_first_source:
        Whether the first source claim failed decoding. Later fragments
        cannot establish the safety of that prefix.

    Examples
    --------
    >>> IrRegion("future_kind", ()).kind
    'future_kind'
    """

    kind: str | None
    segments: tuple[IrSegment, ...]
    is_yaml_frontmatter: bool = False
    has_invalid_first_source: bool = False

    def first_source_segment(self) -> IrSegment | None:
        """Return the first source-backed segment when the opening claim held.

        Returns
        -------
        IrSegment | None
            The first source-backed segment, or ``None`` when no segment
            carries a span or an earlier source claim failed decoding.

        Examples
        --------
        >>> region = IrRegion("paragraph", (IrSegment(None, " "),))
        >>> region.first_source_segment() is None
        True
        """
        if self.has_invalid_first_source:
            return None
        return next(
            (segment for segment in self.segments if segment.span is not None),
            None,
        )


@dc.dataclass(frozen=True, slots=True)
class IrError:
    """An extraction anomaly before diagnostic policy is applied.

    Parameters
    ----------
    code:
        Extractor identifier when supplied.
    message:
        Description of the anomaly.
    byte_start:
        Reported UTF-8 byte offset, if available.

    Examples
    --------
    >>> IrError(None, "missing delimiter", 7).byte_start
    7
    """

    code: str | None
    message: str
    byte_start: int | None = None


@dc.dataclass(frozen=True, slots=True)
class DocumentMetadata:
    """Source identity and content metadata recorded with extracted IR.

    Parameters
    ----------
    path:
        Caller-supplied source path, recorded verbatim when provided.
    uri:
        Caller-supplied stable source identity, recorded verbatim when
        provided.
    syntax:
        Source syntax name from the IR document metadata.
    natural_language:
        Dominant natural language when the IR records one.
    encoding:
        Source encoding name, normally ``utf-8``.
    content_hash:
        Stable content hash of the extracted source text.

    Examples
    --------
    >>> DocumentMetadata(path="docs/guide.md").path
    'docs/guide.md'
    """

    path: str | None = None
    uri: str | None = None
    syntax: str | None = None
    natural_language: str | None = None
    encoding: str | None = None
    content_hash: str | None = None


@dc.dataclass(frozen=True, slots=True)
class DocumentIr:
    """Typed facts extracted from a source document.

    Parameters
    ----------
    regions:
        Regions in extraction order.
    errors:
        Extraction anomalies in reporting order.
    line_index:
        UTF-8 byte offsets of line starts, if available.
    projection:
        Additional facts used to build rule views.
    metadata:
        Source identity and content metadata when the extractor supplies it.

    Examples
    --------
    >>> DocumentIr(line_index=(0, 6)).errors
    ()
    >>> DocumentIr(metadata=DocumentMetadata(path="notes.md")).metadata.path
    'notes.md'
    """

    regions: tuple[IrRegion, ...] = ()
    errors: tuple[IrError, ...] = ()
    line_index: tuple[int, ...] | None = None
    projection: IrProjection = dc.field(default_factory=IrProjection)
    metadata: DocumentMetadata = dc.field(default_factory=DocumentMetadata)
