"""Share narrow call-oracle helpers across extraction-cache tests.

Use the factories when a test needs an independent parser-call count or a
forbidden cache collaborator. Keep storage faults, assertions and expected
outcomes local to the test that owns each contract.
"""

import collections.abc as cabc
import contextlib
import dataclasses as dc
import typing as typ

import pytest
from stilyagi import engine, model
from stilyagi.cache.extraction import (
    CacheExtractionInput,
    CacheExtractionService,
    CacheServiceConfig,
)

if typ.TYPE_CHECKING:
    import pathlib

    from stilyagi.config import StilyagiConfig


#: Distinguishes "no IR path supplied" from an explicit ``None``, which is what
#: an unnamed stream records. A plain ``None`` default cannot express both.
_UNSET = object()


@dc.dataclass(frozen=True, slots=True)
class CacheTestRequest:
    """Collect per-request options varied by extraction cache tests.

    Parameters
    ----------
    source
        Source text to extract.
    identity
        Reporting name used to key the request.
    ir_source_path
        Path recorded in canonical IR. When omitted it follows *identity*,
        which is what a file-backed request does; pass ``None`` explicitly for
        an unnamed stream.
    from_stdin
        Whether the request came from standard input.
    force_fresh
        Whether the request must bypass any cached result.
    """

    source: str = "# Café\r\n"
    identity: str = "guide.md"
    ir_source_path: object = _UNSET
    from_stdin: bool = False
    force_fresh: bool = False

    def resolved_ir_source_path(self) -> str | None:
        """Return the IR path, defaulting to the reporting identity."""
        if self.ir_source_path is _UNSET:
            return self.identity
        return typ.cast("str | None", self.ir_source_path)


_DEFAULT_REQUEST = CacheTestRequest()

type CacheServiceRegistrar = cabc.Callable[
    [CacheExtractionService], CacheExtractionService
]


def counting_extractor(
    calls: list[str],
) -> cabc.Callable[[str, model.Syntax, str | None], engine.ExtractionResult]:
    """Count parser calls independently of cache-service metrics."""

    def extract(
        source: str,
        syntax: model.Syntax,
        ir_source_path: str | None,
    ) -> engine.ExtractionResult:
        """Record source bytes before delegating to the production engine."""
        calls.append(source)
        return engine.extract_document_result(source, syntax, path=ir_source_path)

    return extract


def forbidden_cache_callback(
    message: str,
) -> cabc.Callable[..., typ.NoReturn]:
    """Build a collaborator that fails if a strict bypass reaches cache work."""

    def forbidden(*_args: object, **_kwargs: object) -> typ.NoReturn:
        """Fail with the request-specific cache-boundary explanation."""
        raise AssertionError(message)

    return forbidden


@pytest.fixture
def close_cache_services() -> cabc.Generator[CacheServiceRegistrar]:
    """Register services for unconditional teardown after assertions."""
    with contextlib.ExitStack() as service_closers:

        def register(service: CacheExtractionService) -> CacheExtractionService:
            """Track one service and return it for direct use in the test."""
            service_closers.callback(service.close)
            return service

        yield register


@pytest.fixture
def cache_invocation(
    tmp_path: pathlib.Path,
    close_cache_services: CacheServiceRegistrar,
) -> tuple[CacheExtractionService, list[str]]:
    """Build a real-storage service with an independently counted extractor."""
    calls: list[str] = []
    service = CacheExtractionService(
        CacheServiceConfig(
            invocation_cwd=tmp_path,
            package_version="test-version",
            extractor=counting_extractor(calls),
            native_digest_factory=lambda: "native-digest",
            builtin_signature_factory=lambda _config: "builtin-signature",
        )
    )
    return close_cache_services(service), calls


def extract_cached_document(
    service: CacheExtractionService,
    config: StilyagiConfig,
    request: CacheTestRequest = _DEFAULT_REQUEST,
) -> engine.ExtractionResult:
    """Run the service with one stable Markdown request, publishing any miss."""
    lookup = service.lookup(
        CacheExtractionInput(
            source_text=request.source,
            syntax=model.Syntax.MARKDOWN,
            reported_identity=request.identity,
            ir_source_path=request.resolved_ir_source_path(),
            effective_config=config,
            cache_dir=config.cache_dir,
            from_stdin=request.from_stdin,
            force_fresh=request.force_fresh,
        )
    )
    service.publish(lookup)
    return lookup.result
