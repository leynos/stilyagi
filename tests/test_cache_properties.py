"""Generated cache operations agree with an independent selection model."""

import collections.abc as cabc
import dataclasses as dc
import hashlib
import pathlib
import shutil
import types
import typing as typ

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from stilyagi import engine, model
from stilyagi.cache import ir
from stilyagi.cache.clean import clean_cache_tree
from stilyagi.cache.extraction import (
    CacheExtractionInput,
    CacheExtractionService,
    CacheServiceConfig,
)
from stilyagi.cache.model import (
    CACHE_NAMESPACE_NAME,
    ExtractionRequest,
    cache_entry_name,
    cache_key,
)
from stilyagi.config import StilyagiConfig
from stilyagi.config.inspection import _config_table

_FRONTMATTER_PREFIXES = (
    "",
    "---\ntitle: Café\n---\n",
    "---\ntitle: Café\nsummary: Longer\n---\r\n",
    "---\ntitle: Café\nsummary: Longer\nnotes: |\n  First line\n  Second line\n---\n",
)
_OPERATIONS = (
    "read",
    "source",
    "frontmatter",
    "config",
    "version",
    "corrupt",
    "clean",
    "bypass",
)


@dc.dataclass(slots=True)
class _GeneratedCacheRun:
    """Keep generated cache state and independent expected outcomes together."""

    root: pathlib.Path
    body: str
    frontmatter_index: int
    source: str
    effective_config: StilyagiConfig
    version: str
    calls: list[str]
    service: CacheExtractionService
    valid_keys: set[str] = dc.field(default_factory=set)
    corrupted_keys: set[str] = dc.field(default_factory=set)
    cache_store_open: bool = False
    storage_was_removed: bool = False
    expected_hits: int = 0
    expected_misses: int = 0
    expected_invalid: int = 0
    expected_bypasses: int = 0

    def run(self, operation: str) -> None:
        """Apply one generated mutation or extraction request."""
        handlers = {
            "read": self._read,
            "source": self._change_source,
            "frontmatter": self._change_frontmatter,
            "config": self._change_config,
            "version": self._change_version,
            "corrupt": self._corrupt_entry,
            "clean": self._clean,
            "bypass": self._bypass,
        }
        handlers[operation]()

    def key(self) -> str:
        """Compute current identity independently from coordinator counters."""
        return cache_key(
            ExtractionRequest(
                source_text=self.source,
                syntax=model.Syntax.MARKDOWN.value,
                reported_identity="generated.md",
                effective_config=_config_table(self.effective_config),
                native_extension_digest="native",
                package_version=self.version,
                builtin_pack_signature="builtin",
            )
        )

    def assert_counters(self) -> None:
        """Compare service events with the independent selection model."""
        assert self.service.counters.hits == self.expected_hits, (
            "cache hit events must match the independent selection model"
        )
        assert self.service.counters.misses == self.expected_misses, (
            "cache miss events must match the independent selection model"
        )
        assert self.service.counters.invalid == self.expected_invalid, (
            "invalid-entry events must match the independent selection model"
        )
        assert self.service.counters.bypasses == self.expected_bypasses, (
            "bypass events must match the independent selection model"
        )

    def _change_source(self) -> None:
        """Toggle the Markdown body while leaving other identity inputs fixed."""
        self.body = "# changed\n" if self.body != "# changed\n" else ""
        self._refresh_source()

    def _change_frontmatter(self) -> None:
        """Cycle through frontmatter byte variants used by generated runs."""
        original_body = self.source[
            len(_FRONTMATTER_PREFIXES[self.frontmatter_index]) :
        ]
        self.frontmatter_index = (self.frontmatter_index + 1) % len(
            _FRONTMATTER_PREFIXES
        )
        self._refresh_source()
        assert self.source[len(_FRONTMATTER_PREFIXES[self.frontmatter_index]) :] == (
            original_body
        ), "frontmatter-only mutations must leave the Markdown body unchanged"

    def _refresh_source(self) -> None:
        """Rebuild the exact source string from generated prefix and body."""
        prefix = _FRONTMATTER_PREFIXES[self.frontmatter_index]
        self.source = f"{prefix}{self.body}"

    def _change_config(self) -> None:
        """Toggle a resolved setting to produce a distinct cache identity."""
        current = self.effective_config.reserved.get("line-length", 88)
        next_length = 89 if current == 88 else 88
        self.effective_config = StilyagiConfig(
            cache_dir=self.effective_config.cache_dir,
            reserved={"line-length": next_length},
        )

    def _change_version(self) -> None:
        """Toggle the package version shared by the service and oracle."""
        self.version = "v2" if self.version == "v1" else "v1"
        self.service.package_version = self.version

    def _corrupt_entry(self) -> None:
        """Replace a known valid entry with malformed bytes for the next read."""
        key = self.key()
        if key not in self.valid_keys:
            return
        entry = self.root / "cache" / CACHE_NAMESPACE_NAME / cache_entry_name(key)
        entry.write_bytes(b"{")
        self.valid_keys.remove(key)
        self.corrupted_keys.add(key)

    def _clean(self) -> None:
        """Remove the disposable tree and reset modelled storage state."""
        self.storage_was_removed |= self.cache_store_open
        clean_cache_tree(self.root)
        self.valid_keys.clear()
        self.corrupted_keys.clear()
        self.cache_store_open = False

    def _read(self) -> None:
        """Request extraction through the ordinary cache-selection path."""
        self._extract(force_fresh=False)

    def _bypass(self) -> None:
        """Request extraction while bypassing every persistent cache entry."""
        self._extract(force_fresh=True)

    def _extract(self, *, force_fresh: bool) -> None:
        """Compare service output and parser calls with the independent oracle."""
        should_parse = self._predict_selection(force_fresh=force_fresh)
        before_calls = len(self.calls)
        lookup = self.service.lookup(
            CacheExtractionInput(
                source_text=self.source,
                syntax=model.Syntax.MARKDOWN,
                reported_identity="generated.md",
                ir_source_path="generated.md",
                effective_config=self.effective_config,
                cache_dir=self.effective_config.cache_dir,
                force_fresh=force_fresh,
            )
        )
        self.service.publish(lookup)
        result = lookup.result
        expected = engine.extract_document_result(
            self.source,
            model.Syntax.MARKDOWN,
            path="generated.md",
        )
        assert result == expected, "cache selection must not change canonical IR output"
        _assert_current_source_coordinates(result, self.source)
        assert len(self.calls) - before_calls == int(should_parse), (
            "the parser call count must match the independent selection prediction"
        )

    def _predict_selection(self, *, force_fresh: bool) -> bool:
        """Update the oracle and return whether Rust extraction must run."""
        if force_fresh:
            self.expected_bypasses += 1
            return True
        if self.storage_was_removed:
            self.storage_was_removed = False
            self.expected_bypasses += 1
            self.cache_store_open = False
            return True

        key = self.key()
        if key in self.corrupted_keys:
            self.corrupted_keys.remove(key)
            self.valid_keys.add(key)
            self.expected_invalid += 1
            self.expected_misses += 1
            self.cache_store_open = True
            return True
        if key in self.valid_keys:
            self.expected_hits += 1
            self.cache_store_open = True
            return False

        self.expected_misses += 1
        self.valid_keys.add(key)
        self.cache_store_open = True
        return True


def _generated_run(root: pathlib.Path, label: str) -> _GeneratedCacheRun:
    """Create an isolated service whose parser calls are counted separately."""
    shutil.rmtree(root)
    root.mkdir()
    body = f"# {label or 'Generated'}\r\n"
    source = f"{_FRONTMATTER_PREFIXES[0]}{body}"
    config = StilyagiConfig(cache_dir=pathlib.Path("cache"))
    version = "v1"
    calls: list[str] = []

    def extract(
        current_source: str,
        syntax: model.Syntax,
        ir_source_path: str | None,
    ) -> engine.ExtractionResult:
        """Count actual extractor calls independently of service counters."""
        calls.append(current_source)
        return engine.extract_document_result(
            current_source,
            syntax,
            path=ir_source_path,
        )

    service = CacheExtractionService(
        CacheServiceConfig(
            invocation_cwd=root,
            package_version=version,
            extractor=extract,
            native_digest_factory=lambda: "native",
            builtin_signature_factory=lambda _config: "builtin",
        )
    )
    return _GeneratedCacheRun(
        root=root,
        body=body,
        frontmatter_index=0,
        source=source,
        effective_config=config,
        version=version,
        calls=calls,
        service=service,
    )


def _assert_current_source_coordinates(
    result: engine.ExtractionResult,
    source: str,
) -> None:
    """Check the IR hash and every source-backed span against current bytes."""
    ir = result.document.ir
    assert ir is not None, "expected canonical IR in the extracted document"
    metadata = ir.get("document")
    assert isinstance(metadata, cabc.Mapping), "expected canonical document metadata"
    source_bytes = source.encode("utf-8")
    expected_hash = hashlib.sha256(source_bytes).hexdigest()
    assert metadata.get("content_hash") == f"sha256:{expected_hash}", (
        "the hydrated content hash must describe the current whole source"
    )

    regions = ir.get("regions")
    assert isinstance(regions, list), "expected canonical IR regions"
    for region in regions:
        assert isinstance(region, dict), "expected a canonical IR region object"
        segments = region.get("segments")
        assert isinstance(segments, list), "expected canonical IR segments"
        for segment in segments:
            assert isinstance(segment, dict), "expected a canonical IR segment object"
            span = segment.get("source")
            if span is None:
                continue
            assert isinstance(span, dict), "expected source span coordinates"
            byte_start = span.get("byte_start")
            byte_end = span.get("byte_end")
            text = segment.get("text")
            assert isinstance(byte_start, int), "expected an integer source start"
            assert isinstance(byte_end, int), "expected an integer source end"
            assert isinstance(text, str), "expected source-backed segment text"
            assert source_bytes[byte_start:byte_end].decode("utf-8") == text, (
                "every hydrated source span must re-slice the current bytes"
            )


@given(
    label=st.one_of(st.just(""), st.text(alphabet="abcé雪", max_size=8)),
    operations=st.lists(
        st.sampled_from(_OPERATIONS),
        min_size=1,
        max_size=20,
    ),
)
@settings(
    max_examples=20,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)
def test_generated_reads_mutations_corruption_clean_and_bypass(
    tmp_path: pathlib.Path,
    label: str,
    operations: list[str],
) -> None:
    """Track generated selections using an independent operation model."""
    run = _generated_run(tmp_path, label)
    try:
        for operation in operations:
            run.run(operation)
        run.assert_counters()
    finally:
        run.service.close()


_UTF8_SOURCES = st.one_of(
    st.text(max_size=16),
    st.lists(st.sampled_from(["a", "\r", "\n", "é", "雪"]), max_size=12).map("".join),
)


def _expected_line_index(source: str) -> list[int]:
    """Return byte-offset line starts via an independent byte scan."""
    encoded = source.encode("utf-8")
    offsets = [0, *(index + 1 for index, byte in enumerate(encoded) if byte == 0x0A)]
    return offsets if offsets[-1] == len(encoded) else [*offsets, len(encoded)]


def _validate_line_index(source: str, line_index: object) -> None:
    """Run the cache identity check for a generated source and candidate index."""
    request = ExtractionRequest(
        source, "markdown", "generated.md", {}, "native", "1.0", "builtin"
    )
    payload = {
        "document": {
            "content_hash": "sha256:" + hashlib.sha256(source.encode()).hexdigest(),
            "syntax": request.syntax,
            "path": request.reported_identity,
        },
        "line_index": line_index,
    }
    result = typ.cast(
        "engine.ExtractionResult",
        types.SimpleNamespace(document=types.SimpleNamespace(ir=payload)),
    )
    ir._validate_ir_identity(result, request)


@given(source=_UTF8_SOURCES)
@settings(max_examples=40, deadline=None)
def test_generated_cache_line_index_requires_exact_byte_offsets(source: str) -> None:
    """Accept only exact integer byte offsets and reject near matches."""
    expected = _expected_line_index(source)
    _validate_line_index(source, expected)
    rejected = (
        [False, *expected[1:]],
        [*expected[:-1], expected[-1] + 1],
    )
    for candidate in rejected:
        with pytest.raises(ir.InvalidCacheEntryError, match="line index differs"):
            _validate_line_index(source, candidate)
    character_offsets = [
        0,
        *(index + 1 for index, character in enumerate(source) if character == "\n"),
    ]
    if character_offsets[-1] != len(source):
        character_offsets.append(len(source))
    if character_offsets != expected:
        with pytest.raises(ir.InvalidCacheEntryError, match="line index differs"):
            _validate_line_index(source, character_offsets)
