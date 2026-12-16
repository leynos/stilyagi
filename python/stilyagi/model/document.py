"""Document model placeholders for Stilyagi."""

import dataclasses as dc
import enum
import typing as typ

if typ.TYPE_CHECKING:
    import collections.abc as cabc

    from .region import Region


class Syntax(enum.StrEnum):
    """Closed *extractor* vocabulary for the initial document skeleton.

    A member names the frontend that produced a document, not the source
    format it read. The distinction matters because the canonical IR envelope
    records the *source format* (``markdown``, ``python``, ``rust``) in its
    ``document.syntax`` field, while this enum carries the extractor identity
    (``python_docstring`` reads Python source). Use :attr:`source_format` to
    move between them.

    Examples
    --------
    >>> Syntax.PYTHON_DOCSTRING.source_format
    'python'
    >>> Syntax.PYTHON_DOCSTRING.value
    'python_docstring'
    """

    MARKDOWN = "markdown"
    PYTHON_DOCSTRING = "python_docstring"
    RUST_DOC_COMMENT = "rust_doc_comment"

    @property
    def source_format(self) -> str:
        """Return the source format this extractor reads.

        Returns
        -------
        str
            The spelling the canonical IR envelope records in
            ``document.syntax``.

        Examples
        --------
        >>> Syntax.MARKDOWN.source_format
        'markdown'
        >>> Syntax.RUST_DOC_COMMENT.source_format
        'rust'
        """
        return _SOURCE_FORMATS[self]


_SOURCE_FORMATS: typ.Final[dict[Syntax, str]] = {
    Syntax.MARKDOWN: "markdown",
    Syntax.PYTHON_DOCSTRING: "python",
    Syntax.RUST_DOC_COMMENT: "rust",
}


@dc.dataclass(frozen=True, slots=True)
class Document:
    """Placeholder document model for the package skeleton.

    Parameters
    ----------
    syntax:
        Source syntax represented by the document.
    regions:
        Flattened future prose regions contained by the document.
    ir:
        Full IR document envelope when the extractor provides one.
    """

    syntax: Syntax
    regions: tuple[Region, ...] = ()
    ir: cabc.Mapping[str, object] | None = None
