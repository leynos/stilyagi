"""Diagnostic adapters for the check command."""

import logging

from stilyagi import diagnostics, model
from stilyagi.diagnostics_location import line_column_from_offset
from stilyagi.engine import extraction

_DEFAULT_IR_CODE = "IR000"

_LOGGER = logging.getLogger(__name__)


def map_ir_errors(
    document: model.Document,
    reported_path: str,
) -> list[diagnostics.Diagnostic]:
    """Map typed extraction errors into public diagnostics.

    Parameters
    ----------
    document:
        The extracted document whose IR may carry recoverable errors.
    reported_path:
        Command-line-relative POSIX path attributed to each diagnostic.

    Returns
    -------
    list[diagnostics.Diagnostic]
        One diagnostic per error, in extraction order. Missing or empty codes
        become ``IR000``. Only known authored-directive errors have error
        severity. An absent IR or an empty error tuple yields no diagnostics.

    Examples
    --------
    >>> from stilyagi import model
    >>> document = model.Document(
    ...     syntax=model.Syntax.MARKDOWN,
    ...     ir=model.DocumentIr(
    ...         line_index=(0, 6, 12),
    ...         errors=(model.IrError(code=None, message="Recovered", byte_start=7),),
    ...     ),
    ... )
    >>> diagnostic, = map_ir_errors(document, "docs/example.md")
    >>> diagnostic.code, diagnostic.line, diagnostic.column
    ('IR000', 2, 2)
    """
    ir = document.ir
    if ir is None or not ir.errors:
        _LOGGER.debug("no IR errors to map for %s", reported_path)
        return []

    mapped = [
        _map_one_error(error, ir.line_index, reported_path) for error in ir.errors
    ]
    _LOGGER.debug("mapped %d IR error(s) for %s", len(mapped), reported_path)
    return mapped


def _map_one_error(
    error: model.IrError,
    line_starts: tuple[int, ...] | None,
    reported_path: str,
) -> diagnostics.Diagnostic:
    """Map one extraction error using the document's line starts."""
    line, column = line_column_from_offset(line_starts, error.byte_start)
    code = error.code or _DEFAULT_IR_CODE
    severity = (
        diagnostics.Severity.ERROR
        if code in extraction.authored_directive_error_codes()
        else diagnostics.Severity.WARNING
    )
    return diagnostics.Diagnostic(
        path=reported_path,
        code=code,
        message=error.message,
        severity=severity,
        line=line,
        column=column,
    )
