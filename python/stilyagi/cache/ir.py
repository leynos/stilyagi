"""Encode, validate and hydrate canonical IR cache envelopes."""

import collections.abc as cabc
import hashlib
import json
import re
import typing as typ

from stilyagi import engine

from .model import CACHE_FORMAT_VERSION, ExtractionRequest

_ENVELOPE_FIELDS = frozenset({"format", "key", "ir_sha256", "ir_json"})
_DIGEST_PATTERN = re.compile(r"[0-9a-f]{64}\Z")


class InvalidCacheEntryError(ValueError):
    """One serialized entry failed its format or request-identity checks."""


def _reject_cache_entry(message: str, cause: Exception | None = None) -> typ.NoReturn:
    """Raise a classified cache-entry failure with its validation detail."""
    if cause is None:
        raise InvalidCacheEntryError(message)
    raise InvalidCacheEntryError(message) from cause


def encode_cache_entry(key: str, canonical_json: str) -> bytes:
    """Serialize canonical IR with an independent checksum."""
    checksum = hashlib.sha256(canonical_json.encode()).hexdigest()
    envelope = {
        "format": CACHE_FORMAT_VERSION,
        "ir_json": canonical_json,
        "ir_sha256": checksum,
        "key": key,
    }
    encoded = json.dumps(
        envelope,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return f"{encoded}\n".encode()


def _line_index_for(source_text: str) -> list[int]:
    """Return byte offsets for each line start plus the document end."""
    encoded = source_text.encode("utf-8")
    offsets = [0]
    for offset, byte in enumerate(encoded):
        if byte == ord("\n"):
            offsets.append(offset + 1)
    if offsets[-1] != len(encoded):
        offsets.append(len(encoded))
    return offsets


def _line_index_matches(actual: object, expected: list[int]) -> bool:
    """Return whether a hydrated line index is the expected exact integer list."""
    if not isinstance(actual, list) or len(actual) != len(expected):
        return False
    return all(
        type(value) is int and value == wanted
        for value, wanted in zip(actual, expected, strict=True)
    )


def _validate_ir_identity(
    result: engine.ExtractionResult,
    request: ExtractionRequest,
) -> None:
    """Reject hydrated IR whose source metadata disagrees with its cache key.

    The IR path is compared against the request's reporting identity. The two
    can differ only for an unnamed stream, which records no IR path, and a
    stream never reaches persistent storage: `_should_bypass` excludes every
    `from_stdin` request. A file's reported name is therefore both its cache
    key component and its IR path, and this comparison is exact.
    """
    payload = result.document.ir
    if not isinstance(payload, cabc.Mapping):
        _reject_cache_entry("canonical IR has no document mapping")
    document = payload.get("document")
    if not isinstance(document, cabc.Mapping):
        _reject_cache_entry("canonical IR has no source identity")
    expected_hash = hashlib.sha256(request.source_text.encode()).hexdigest()
    if document.get("content_hash") != f"sha256:{expected_hash}":
        _reject_cache_entry("canonical IR source hash differs from its cache key")
    if document.get("syntax") != request.syntax:
        _reject_cache_entry("canonical IR syntax differs from its cache key")
    if document.get("path") != request.reported_identity:
        _reject_cache_entry("canonical IR path differs from its cache key")
    expected_line_index = _line_index_for(request.source_text)
    if not _line_index_matches(payload.get("line_index"), expected_line_index):
        _reject_cache_entry("canonical IR line index differs from its cache key")


def _parse_envelope(content: bytes, key: str) -> cabc.Mapping[str, object]:
    """Decode outer JSON and validate its version and key before IR parsing."""
    # `json.loads` refuses input a caller did not compose in more ways than
    # `JSONDecodeError`: CPython's integer conversion limit makes a long
    # integer a plain `ValueError`, and deep nesting exhausts the decoder's
    # recursion budget with `RecursionError`. Both describe a spoilt entry
    # exactly as a syntax error does, and both would escape the caller's
    # `InvalidCacheEntryError` recovery and fail the command. Catching the
    # whole `ValueError` family covers the two observed refusals and any
    # future one.
    try:
        envelope = json.loads(content)
    except (RecursionError, ValueError) as error:
        _reject_cache_entry("cache envelope is not valid JSON", error)
    if not isinstance(envelope, dict) or set(envelope) != _ENVELOPE_FIELDS:
        _reject_cache_entry("cache envelope has unexpected fields")
    if (
        type(envelope.get("format")) is not int
        or envelope["format"] != CACHE_FORMAT_VERSION
    ):
        _reject_cache_entry("cache envelope format is unsupported")
    if envelope.get("key") != key:
        _reject_cache_entry("cache envelope key differs from its filename")
    return typ.cast("cabc.Mapping[str, object]", envelope)


def _canonical_ir(envelope: cabc.Mapping[str, object]) -> str:
    """Validate the serialized IR and its independent checksum."""
    checksum = envelope.get("ir_sha256")
    canonical_json = envelope.get("ir_json")
    if not isinstance(checksum, str) or _DIGEST_PATTERN.fullmatch(checksum) is None:
        _reject_cache_entry("cache envelope checksum is malformed")
    if not isinstance(canonical_json, str):
        _reject_cache_entry("cache envelope IR is not a string")
    try:
        encoded_json = canonical_json.encode()
    except UnicodeEncodeError as error:
        # `json.loads` accepts an escaped lone surrogate, but the bytes could
        # never have been written by this package and cannot be checksummed.
        # Classifying it here keeps a malformed entry a cache miss instead of
        # letting the error escape the caller's recovery path.
        _reject_cache_entry("cache envelope IR is not UTF-8 encodable", error)
    actual_checksum = hashlib.sha256(encoded_json).hexdigest()
    if checksum != actual_checksum:
        _reject_cache_entry("cache envelope IR checksum does not match")
    return canonical_json


def decode_cache_entry(
    content: bytes,
    *,
    key: str,
    request: ExtractionRequest,
) -> engine.ExtractionResult:
    """Validate an outer envelope and hydrate its IR through Rust."""
    envelope = _parse_envelope(content, key)
    canonical_json = _canonical_ir(envelope)
    try:
        hydrated = engine.hydrate_ir_json(canonical_json)
    except (engine.BridgeExtractionError, TypeError, ValueError, RuntimeError) as error:
        _reject_cache_entry("Rust rejected cached canonical IR", error)
    _validate_ir_identity(hydrated, request)
    return hydrated
