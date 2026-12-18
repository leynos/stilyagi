"""Cold, warm, corrupt, and identity paths for persistent extraction."""

import hashlib
import json
import typing as typ

import pytest
from stilyagi.cache.extraction import CacheExtractionService, CacheServiceConfig
from stilyagi.cache.model import CACHE_NAMESPACE_NAME, MAX_CACHE_ENTRY_BYTES
from stilyagi.config import StilyagiConfig

from tests.support.assertions import assert_with_context
from tests.support.cache_extraction import (
    CacheServiceRegistrar,
    CacheTestRequest,
    counting_extractor,
    extract_cached_document,
)

if typ.TYPE_CHECKING:
    import pathlib

#: Padding that takes any stored entry past the cache-entry read bound. It is
#: written from the bound itself rather than a remembered figure, so the case
#: keeps meaning what it says if the bound is ever retuned. It is a zero-filled
#: write, so the file is cheap to create and the test does not measure I/O.
_OVERSIZED_ENTRY_BYTES = MAX_CACHE_ENTRY_BYTES + 1024 * 1024


def test_cold_and_warm_extraction_have_equal_ir_and_only_cold_parses(
    cache_invocation: tuple[CacheExtractionService, list[str]],
    tmp_path: pathlib.Path,
) -> None:
    """Read twice and verify only the cold extraction reaches Rust."""
    service, calls = cache_invocation
    config = StilyagiConfig(cache_dir=tmp_path / "cache")

    cold = extract_cached_document(service, config)
    warm = extract_cached_document(service, config)

    assert warm == cold, "warm extraction must restore the same canonical IR"
    assert calls == ["# Café\r\n"], "only the cold request should reach the extractor"
    assert service.counters.misses == 1, "the first request must be counted as a miss"
    assert service.counters.hits == 1, "the second request must be served from cache"
    service.close()


@pytest.mark.parametrize(
    ("changed", "identity"),
    [
        pytest.param("# Café\n", "guide.md", id="line-ending-bytes"),
        pytest.param("---\ntitle: Café\n---\n# Café\r\n", "guide.md", id="frontmatter"),
        pytest.param("# Café\r\n", "other.md", id="reported-identity"),
    ],
)
def test_source_and_identity_changes_miss_the_cache(
    cache_invocation: tuple[CacheExtractionService, list[str]],
    tmp_path: pathlib.Path,
    changed: str,
    identity: str,
) -> None:
    """Miss when source bytes or the reported source identity changes."""
    service, calls = cache_invocation
    config = StilyagiConfig(cache_dir=tmp_path / "cache")
    extract_cached_document(service, config)

    extract_cached_document(
        service,
        config,
        CacheTestRequest(source=changed, identity=identity),
    )

    assert len(calls) == 2, "each changed identity must reach the extractor"
    assert service.counters.misses == 2, "source or reported identity changes must miss"
    service.close()


@pytest.mark.parametrize("dimension", ["config", "extension", "version", "builtin"])
def test_each_runtime_key_dimension_prevents_reuse(
    cache_invocation: tuple[CacheExtractionService, list[str]],
    close_cache_services: CacheServiceRegistrar,
    tmp_path: pathlib.Path,
    dimension: str,
) -> None:
    """Changing effective or runtime identity forces a second extraction."""
    first_service, calls = cache_invocation
    config = StilyagiConfig(cache_dir=tmp_path / "cache")
    extract_cached_document(first_service, config)
    first_service.close()

    native_digest = "native-b" if dimension == "extension" else "native-digest"
    package_version = "other-version" if dimension == "version" else "test-version"
    builtin_signature = (
        "other-builtin" if dimension == "builtin" else "builtin-signature"
    )

    second_service = close_cache_services(
        CacheExtractionService(
            CacheServiceConfig(
                invocation_cwd=tmp_path,
                package_version=package_version,
                extractor=counting_extractor(calls),
                native_digest_factory=lambda: native_digest,
                builtin_signature_factory=lambda _config: builtin_signature,
            )
        )
    )
    second_config = (
        StilyagiConfig(cache_dir=config.cache_dir, reserved={"line-length": 89})
        if dimension == "config"
        else config
    )

    extract_cached_document(second_service, second_config)

    assert calls == ["# Café\r\n", "# Café\r\n"], (
        "a changed runtime identity must trigger a fresh extraction"
    )
    assert second_service.counters.misses == 1, "the changed runtime identity must miss"
    assert second_service.counters.hits == 0, "the old entry must not be reused"
    second_service.close()


def _corrupt_cache_entry(entry: pathlib.Path, corruption: str) -> None:
    """Apply one malformed, stale-checksum, or identity mutation."""
    if corruption == "truncated":
        entry.write_bytes(b"{")
        return

    envelope = json.loads(entry.read_bytes())
    if corruption == "checksum":
        envelope["ir_json"] = "{}"
    else:
        envelope["ir_json"] = _mutated_ir_json(envelope["ir_json"], corruption)
        if corruption != "frontmatter-checksum":
            envelope["ir_sha256"] = hashlib.sha256(
                envelope["ir_json"].encode("utf-8")
            ).hexdigest()
    entry.write_text(json.dumps(envelope), encoding="utf-8")


def _mutated_ir_json(ir_json: str, corruption: str) -> str:
    """Return re-serialized IR carrying one chosen semantic mutation."""
    payload = json.loads(ir_json)
    match corruption:
        case "line-index":
            # `# Café\r\n` is 8 characters but 9 UTF-8 bytes, so a
            # character-indexed sequence is structurally valid yet disagrees
            # with the byte offsets.
            payload["line_index"] = [0, 8]
        case "frontmatter-checksum" | "frontmatter-structure":
            _mutate_frontmatter(payload, corruption)
        case _:
            payload["document"]["path"] = "wrong.md"
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def _mutate_frontmatter(payload: dict[str, typ.Any], corruption: str) -> None:
    """Damage the YAML frontmatter region's structure or its format attribute."""
    frontmatter = next(
        region for region in payload["regions"] if region["kind"] == "frontmatter"
    )
    if corruption == "frontmatter-structure":
        frontmatter.pop("segments")
    else:
        frontmatter["attrs"]["format"] = "toml"


@pytest.mark.parametrize(
    "corruption",
    [
        "truncated",
        "checksum",
        "identity",
        "line-index",
        "frontmatter-checksum",
        "frontmatter-structure",
    ],
)
def test_corrupt_entry_is_an_invalid_miss_then_replaced(
    cache_invocation: tuple[CacheExtractionService, list[str]],
    tmp_path: pathlib.Path,
    corruption: str,
) -> None:
    """Treat malformed, checksummed, or identity-mismatched entries as misses."""
    service, calls = cache_invocation
    config = StilyagiConfig(cache_dir=tmp_path / "cache")
    request = (
        CacheTestRequest(
            source="---\ntitle: Café\n---\n# Body\r\n",
            identity="guide.md",
        )
        if corruption in {"frontmatter-checksum", "frontmatter-structure"}
        else CacheTestRequest()
    )
    extract_cached_document(service, config, request)
    namespace = config.cache_dir / CACHE_NAMESPACE_NAME
    entry = next(namespace.glob("[0-9a-f]*.json"))
    _corrupt_cache_entry(entry, corruption)

    cold_again = extract_cached_document(service, config, request)
    warm_after_repair = extract_cached_document(service, config, request)

    assert cold_again == warm_after_repair, "repaired entries must hydrate the same IR"
    assert calls == [request.source, request.source], (
        "a corrupt entry must be replaced after one fresh extraction"
    )
    assert service.counters.invalid == 1, "the corrupt entry must be counted once"
    assert service.counters.misses == 2, (
        "the corrupt entry must cause one replacement miss"
    )
    assert service.counters.hits == 1, (
        "the repaired entry must serve the following request"
    )
    service.close()


def test_the_entry_bound_admits_a_large_document(
    cache_invocation: tuple[CacheExtractionService, list[str]],
    tmp_path: pathlib.Path,
) -> None:
    """Prove the bound does not refuse the entries a real run produces.

    The bound exists to refuse a planted file, and an over-tight one would do
    that by refusing genuine entries instead — turning every warm run into a
    fresh extraction and never failing a test that only measured the refusal.
    The source here is far larger than any document in this repository, so a
    bound that admits it has room for the canonical IR's own expansion.
    """
    service, calls = cache_invocation
    config = StilyagiConfig(cache_dir=tmp_path / "cache")
    request = CacheTestRequest(source="# Heading\n\n" + "Prose. " * 60_000)

    extract_cached_document(service, config, request)
    entry = next((config.cache_dir / CACHE_NAMESPACE_NAME).glob("[0-9a-f]*.json"))

    assert_with_context(
        entry.stat().st_size < MAX_CACHE_ENTRY_BYTES,
        "the fixture's own IR must sit inside the bound for this case to mean "
        f"anything: {entry.stat().st_size} bytes",
    )
    warm = extract_cached_document(service, config, request)

    assert warm.canonical_json is not None, "a large document must still hydrate"
    assert_with_context(
        calls == [request.source],
        "a document inside the bound must be served from cache on the second run, "
        f"got {len(calls)} extraction(s)",
    )
    assert service.counters.hits == 1, "the large entry must count as a hit"
    service.close()


def test_an_oversized_entry_degrades_to_a_fresh_extraction(
    cache_invocation: tuple[CacheExtractionService, list[str]],
    tmp_path: pathlib.Path,
) -> None:
    """Refuse an oversized entry as a storage fault and extract afresh.

    A cache entry is a disposable artefact at a path another process can
    write, so its length is not a property this process controls. Reading it
    into memory to find out whether it is valid lets a file exhaust the
    process before any validation runs. The read is bounded instead: the
    oversized entry is reported as a storage fault, the store is discarded,
    and the request is served by a fresh extraction.
    """
    service, calls = cache_invocation
    config = StilyagiConfig(cache_dir=tmp_path / "cache")
    request = CacheTestRequest()
    extract_cached_document(service, config, request)
    entry = next((config.cache_dir / CACHE_NAMESPACE_NAME).glob("[0-9a-f]*.json"))
    entry.write_bytes(entry.read_bytes() + b" " * (_OVERSIZED_ENTRY_BYTES))

    oversized = extract_cached_document(service, config, request)

    assert_with_context(
        oversized.canonical_json is not None,
        "an oversized entry must still yield canonical IR",
    )
    assert_with_context(
        calls == [request.source, request.source],
        "an oversized entry must fall back to one fresh extraction, got "
        f"{len(calls)} extraction(s)",
    )
    assert_with_context(
        service.counters.bypasses >= 1,
        "the refused read must be counted as a bypass",
    )
    assert_with_context(
        service.counters.hits == 0,
        "an oversized entry must never be served as a hit",
    )
    service.close()
