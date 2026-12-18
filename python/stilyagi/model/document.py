"""Source documents and their supported syntaxes."""

import dataclasses as dc
import enum
import typing as typ

if typ.TYPE_CHECKING:
    from .ir import DocumentIr
    from .region import Region


class Syntax(enum.StrEnum):
    """Closed syntax vocabulary for the initial document skeleton."""

    MARKDOWN = "markdown"
    PYTHON_DOCSTRING = "python_docstring"
    RUST_DOC_COMMENT = "rust_doc_comment"


@dc.dataclass(frozen=True, slots=True)
class Document:
    """Extracted prose and optional structured source information.

    Parameters
    ----------
    syntax:
        Source syntax represented by the document.
    regions:
        Flattened prose regions in extraction order.
    ir:
        Typed source facts when the extractor provides them.

    Examples
    --------
    >>> from stilyagi.model import DocumentIr
    >>> document = Document(Syntax.MARKDOWN, ir=DocumentIr(line_index=(0,)))
    >>> document.ir.line_index
    (0,)
    """

    syntax: Syntax
    regions: tuple[Region, ...] = ()
    ir: DocumentIr | None = None
