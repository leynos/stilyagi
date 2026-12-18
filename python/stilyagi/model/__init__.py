"""Document-model package boundary for Stilyagi."""

from .document import Document, Syntax
from .ir import DocumentIr, DocumentMetadata, IrError, IrRegion, IrSegment
from .region import Region
from .sentence import Sentence
from .source import SourceSpan
from .token import Token

__all__ = [
    "Document",
    "DocumentIr",
    "DocumentMetadata",
    "IrError",
    "IrRegion",
    "IrSegment",
    "Region",
    "Sentence",
    "SourceSpan",
    "Syntax",
    "Token",
]
