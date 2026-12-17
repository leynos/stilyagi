"""Typed adapter for the narrow Rust extraction bridge.

Use this module when Python code needs typed `stilyagi.model` documents backed
by the embedded Rust extractor instead of the raw PyO3 payload. It validates
the bridge payload, converts each region into `model.Region`, and returns a
`model.Document` for the requested syntax. Call `extract_document` when you
want the public typed API rather than the raw extension payload.

Example: `from stilyagi import model`
`from stilyagi.engine.extraction import extract_document`
`result = extract_document("# Heading", model.Syntax.MARKDOWN)`

Process-wide bridge vocabulary state is loaded lazily. Region-kind caches use
`functools.cache`, and syntax-vocabulary validation is guarded by a module lock
so concurrent callers share one validated state. Tests that patch bridge
functions must call `reset_extraction_state_for_tests` before observing patched
vocabulary behaviour.
"""

import dataclasses as dc
import logging
import threading
import typing as typ
from functools import cache

from stilyagi import model
from stilyagi._stilyagi_rs import (
    authored_directive_error_codes as bridge_authored_directive_error_codes,
)
from stilyagi._stilyagi_rs import (
    extract_document_with_source_identity as extract_document_with_identity_bridge,
)
from stilyagi._stilyagi_rs import (
    supported_region_kinds as bridge_supported_region_kinds,
)
from stilyagi._stilyagi_rs import supported_syntaxes as bridge_supported_syntaxes

from .bridge_adapter import adapt_bridge_payload


class BridgeExtractionError(Exception):
    """Represent a documented, recoverable Rust extraction bridge failure.

    The Rust bridge reports unsupported or unknown syntaxes as
    ``NotImplementedError`` or ``ValueError`` and parser or IR failures as
    ``RuntimeError``. This boundary preserves those documented failures without
    allowing unrelated adapter, JSON, or vocabulary-invariant failures to be
    mistaken for recoverable input errors.

    Examples
    --------
    >>> raise BridgeExtractionError("unsupported syntax")
    Traceback (most recent call last):
    ...
    stilyagi.engine.extraction.BridgeExtractionError: unsupported syntax
    """


_PYTHON_SYNTAX_SPELLINGS = frozenset(syntax.value for syntax in model.Syntax)
_syntax_vocab_validated = False
_SYNTAX_VOCAB_LOCK = threading.Lock()
_LOGGER = logging.getLogger(__name__)

if typ.TYPE_CHECKING:
    import collections.abc as cabc


class UnknownIrRegionKind(typ.NamedTuple):
    """Diagnostic for one canonical IR region kind unknown to Python."""

    region_index: int
    kind: str


@dc.dataclass(frozen=True, slots=True)
class ExtractionResult:
    r"""Typed document plus the unmodified canonical JSON from Rust.

    Examples
    --------
    >>> from stilyagi import engine, model
    >>> result = engine.extract_document_result(
    ...     "# Title", model.Syntax.MARKDOWN
    ... )
    >>> result.document.regions[0].text
    'Title'
    >>> result.canonical_json.endswith("\n")
    True
    """

    document: model.Document
    canonical_json: str | None


def _validate_syntax_vocab_once() -> None:
    """Fail fast once if the Python and Rust syntax vocabularies drift apart."""
    global _syntax_vocab_validated
    if _syntax_vocab_validated:
        return

    with _SYNTAX_VOCAB_LOCK:
        if _syntax_vocab_validated:
            return

        rust_syntax_spellings = frozenset(bridge_supported_syntaxes())
        if rust_syntax_spellings != _PYTHON_SYNTAX_SPELLINGS:
            msg = (
                "Python and Rust syntax spellings differ: "
                f"python={sorted(_PYTHON_SYNTAX_SPELLINGS)!r}, "
                f"rust={sorted(rust_syntax_spellings)!r}"
            )
            raise RuntimeError(msg)
        _syntax_vocab_validated = True
        return


def reset_extraction_state_for_tests() -> None:
    """Reset process-wide extraction state after bridge patching in tests."""
    global _syntax_vocab_validated
    with _SYNTAX_VOCAB_LOCK:
        _syntax_vocab_validated = False
        supported_region_kinds.cache_clear()
        _known_ir_region_kinds.cache_clear()
        authored_directive_error_codes.cache_clear()
        return


@cache
def supported_region_kinds() -> tuple[str, ...]:
    """Return bridge region kinds without importing the bridge eagerly.

    Returns
    -------
    tuple[str, ...]
        Canonical region-kind names supplied by the Rust bridge.
    """
    return bridge_supported_region_kinds()


@cache
def _known_ir_region_kinds() -> frozenset[str]:
    """Return the cached canonical region-kind lookup set."""
    return frozenset(supported_region_kinds())


@cache
def authored_directive_error_codes() -> frozenset[str]:
    """Return the cached set of Rust-owned authored-directive error codes.

    Returns
    -------
    frozenset[str]
        The error codes that describe incorrect directives a user authored.
    """
    return frozenset(bridge_authored_directive_error_codes())


def extract_document(
    source: str,
    syntax: model.Syntax,
    *,
    path: str | None = None,
    uri: str | None = None,
) -> model.Document:
    """Extract one minimal document payload through the Rust extension.

    Parameters
    ----------
    source:
        Source text to extract.
    syntax:
        Source syntax understood by the extractor.
    path:
        Optional reported path recorded verbatim in canonical IR. It names the
        source for reporting and is never resolved against the filesystem,
        normalized, or used to authorize a write. ``None`` records ``null``.
    uri:
        Optional stable source identity recorded verbatim in canonical IR. Any
        stable identity is accepted, including a ``file:`` URL, a ``urn:``, or
        a package resource name. ``None`` records ``null``.

    Returns
    -------
    model.Document
        Narrow document payload adapted onto the Python model surface.

    Examples
    --------
    >>> document = extract_document(
    ...     "# Title", model.Syntax.MARKDOWN, path="README.md"
    ... )
    >>> document.ir["document"]["path"]
    'README.md'
    >>> document.ir["document"]["uri"] is None
    True
    """
    return extract_document_result(source, syntax, path=path, uri=uri).document


def extract_document_result(
    source: str,
    syntax: model.Syntax,
    *,
    path: str | None = None,
    uri: str | None = None,
) -> ExtractionResult:
    r"""Return the typed document and Rust's original canonical JSON string.

    Parameters
    ----------
    source:
        Source text to extract.
    syntax:
        Source syntax understood by the extractor.
    path:
        Optional reported path recorded verbatim in canonical IR.
    uri:
        Optional stable source identity recorded verbatim in canonical IR.

    Returns
    -------
    ExtractionResult
        The adapted Python document and the canonical JSON string emitted by
        Rust, without parsing and serializing that string again.

    Examples
    --------
    >>> result = extract_document_result(
    ...     "# Title",
    ...     model.Syntax.MARKDOWN,
    ...     path="README.md",
    ...     uri="urn:stilyagi:readme",
    ... )
    >>> result.document.ir["document"]["uri"]
    'urn:stilyagi:readme'
    >>> result.canonical_json.endswith("\n")
    True
    """
    _validate_syntax_vocab_once()
    document, canonical_json = adapt_bridge_payload(
        _extract_bridge_payload(source, syntax, path=path, uri=uri)
    )
    return ExtractionResult(document, canonical_json)


def _extract_bridge_payload(
    source: str,
    syntax: model.Syntax,
    *,
    path: str | None,
    uri: str | None,
) -> object:
    """Return one raw bridge payload, translating documented bridge failures."""
    try:
        return extract_document_with_identity_bridge(source, syntax.value, path, uri)
    except (NotImplementedError, ValueError, RuntimeError) as exc:
        raise BridgeExtractionError(str(exc)) from exc


def _iter_unknown_region_kinds(
    regions: list[object],
    known_region_kinds: frozenset[str],
) -> cabc.Iterator[UnknownIrRegionKind]:
    """Yield diagnostics for every unknown region kind."""
    for index, region in enumerate(regions):
        if not isinstance(region, dict):
            continue
        kind = typ.cast("dict[str, object]", region).get("kind")
        if isinstance(kind, str) and kind not in known_region_kinds:
            yield UnknownIrRegionKind(region_index=index, kind=kind)


def _unknown_ir_region_kinds(
    ir_payload: cabc.Mapping[str, object] | None,
) -> tuple[UnknownIrRegionKind, ...]:
    """Return unknown canonical IR region-kind diagnostics."""
    if ir_payload is None:
        return ()
    regions = ir_payload.get("regions")
    if not isinstance(regions, list):
        return ()
    regions = typ.cast("list[object]", regions)
    return tuple(_iter_unknown_region_kinds(regions, _known_ir_region_kinds()))


# R503 requires the explicit terminal return below.
# pylint: disable=useless-return
def warn_unknown_ir_region_kinds(
    ir_payload: cabc.Mapping[str, object] | None,
    *,
    operation: str,
) -> None:
    """Warn when canonical IR includes region kinds unknown to Python."""
    for diagnostic in _unknown_ir_region_kinds(ir_payload):
        _LOGGER.warning(
            "Unknown IR region kind from Rust bridge during %s: index=%s kind=%r",
            operation,
            diagnostic.region_index,
            diagnostic.kind,
        )
    return  # ruff: ignore[useless-return]  # R503 requires this explicit terminal return.


# pylint: enable=useless-return
