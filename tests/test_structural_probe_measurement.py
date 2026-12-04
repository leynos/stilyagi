"""Measurement-oracle tests for the structural probe's warm path.

The injected-dependency tests prove which port each mode reaches for. They do
not prove that the warm path measures the request it was handed: a probe that
extracted a constant string, hardcoded a syntax, or returned a fixed duration
would still satisfy them. These tests replace the engine's extractor with a
recorder and use a non-uniform clock, so removing or corrupting the measurement
work fails them.

Run this module with:

    .venv/bin/python -m pytest tests/test_structural_probe_measurement.py
"""

import pathlib
import typing as typ

import pytest
from stilyagi import model

from tests.performance import structural_probe_boundary as boundary
from tests.performance import structural_probe_execution as execution
from tests.performance.structural_probe_reporting import EnvironmentPayload
from tests.support.assertions import assert_with_context
from tests.support.structural_probe_stubs import StubRunner

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[1]

_FIXTURES: dict[model.Syntax, pathlib.Path] = {
    model.Syntax.MARKDOWN: boundary.MARKDOWN_FIXTURE,
    model.Syntax.PYTHON_DOCSTRING: boundary.PYTHON_FIXTURE,
    model.Syntax.RUST_DOC_COMMENT: boundary.RUST_FIXTURE,
}

_SOURCES: dict[model.Syntax, str] = {
    model.Syntax.MARKDOWN: "# Recorded heading\n",
    model.Syntax.PYTHON_DOCSTRING: 'def recorded() -> None:\n    """Recorded."""\n',
    model.Syntax.RUST_DOC_COMMENT: "/// Recorded.\nfn recorded() {}\n",
}


class SequenceClock:
    """Return a fixed tick sequence and fail when it is over-read.

    Examples
    --------
    >>> clock = SequenceClock((100, 350))
    >>> (clock(), clock())
    (100, 350)
    """

    def __init__(self, ticks: tuple[int, ...]) -> None:
        """Store the ticks to return in order."""
        self._ticks = iter(ticks)
        self.calls = 0

    def __call__(self) -> int:
        """Return the next tick."""
        self.calls += 1
        return next(self._ticks)


class ExtractionRecorder:
    """Record every extraction call instead of doing extraction work.

    Examples
    --------
    >>> recorder = ExtractionRecorder()
    >>> recorder("text", model.Syntax.MARKDOWN)
    >>> len(recorder.calls)
    1
    """

    def __init__(self) -> None:
        """Start with no recorded calls."""
        self.calls: list[tuple[str, model.Syntax]] = []

    def __call__(self, source: str, syntax: model.Syntax) -> None:
        """Record one extraction call."""
        self.calls.append((source, syntax))


@pytest.fixture
def recorded_extraction(monkeypatch: pytest.MonkeyPatch) -> ExtractionRecorder:
    """Replace the engine's extractor with a recorder for one test."""
    recorder = ExtractionRecorder()
    monkeypatch.setattr(execution.engine, "extract_document", recorder)
    return recorder


def _request(syntax: model.Syntax) -> boundary.ProbeRequest:
    """Return a request for one syntax carrying synthetic source text."""
    source = _SOURCES[syntax]
    return boundary.ProbeRequest(
        path=REPOSITORY_ROOT / _FIXTURES[syntax],
        source=source,
        syntax=syntax,
        byte_count=len(source.encode()),
    )


@pytest.mark.parametrize(
    "syntax",
    tuple(_SOURCES),
    ids=[syntax.value for syntax in _SOURCES],
)
def test_warm_mode_extracts_the_requests_own_source_and_syntax(
    syntax: model.Syntax,
    recorded_extraction: ExtractionRecorder,
) -> None:
    """Pass the request's own text and syntax to the extractor."""
    request = _request(syntax)

    execution._measure_run(
        mode="warm",
        iterations=1,
        request=request,
        dependencies=boundary.ProbeDependencies(clock=SequenceClock((0, 1))),
    )

    expected = [(request.source, syntax), (request.source, syntax)]
    assert_with_context(
        recorded_extraction.calls == expected,
        f"expected the request's source and syntax, got {recorded_extraction.calls}",
    )


def test_warm_mode_runs_extraction_once_per_iteration(
    recorded_extraction: ExtractionRecorder,
) -> None:
    """Run the extractor once to prime and once per measured iteration."""
    request = _request(model.Syntax.MARKDOWN)

    execution._measure_run(
        mode="warm",
        iterations=3,
        request=request,
        dependencies=boundary.ProbeDependencies(
            clock=SequenceClock((0, 10, 20, 30, 40, 50)),
        ),
    )

    assert_with_context(
        len(recorded_extraction.calls) == 4,
        "expected one prime plus three measured extractions, got "
        f"{len(recorded_extraction.calls)}",
    )
    assert_with_context(
        all(
            call == (request.source, request.syntax)
            for call in recorded_extraction.calls
        ),
        "expected every extraction to measure the request, got "
        f"{recorded_extraction.calls}",
    )


def test_warm_mode_reports_a_non_uniform_clock_difference(
    recorded_extraction: ExtractionRecorder,
) -> None:
    """Report the clock delta so a constant or wrong arithmetic fails."""
    clock = SequenceClock((100, 350))

    run = execution._measure_run(
        mode="warm",
        iterations=1,
        request=_request(model.Syntax.MARKDOWN),
        dependencies=boundary.ProbeDependencies(clock=clock),
    )

    assert_with_context(
        run.durations_ns == (250,),
        f"expected the 250 ns clock difference, got {run.durations_ns}",
    )
    assert_with_context(
        clock.calls == 2,
        f"expected two clock reads, got {clock.calls}",
    )


def test_measurement_resolves_no_paths_and_reads_no_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Measure a prevalidated corpus without touching filesystem metadata.

    The request is constructed directly rather than read from a fixture, so
    this covers callers that supply their own text. Building the corpus records
    each repository-relative path and byte count while path resolution is still
    allowed. Measurement and reporting then use those values, so they resolve
    no path, stat no file, and read no fixture content.
    """
    source = "# Synthetic heading\n"
    request = boundary.ProbeRequest(
        path=REPOSITORY_ROOT / boundary.MARKDOWN_FIXTURE,
        source=source,
        syntax=model.Syntax.MARKDOWN,
        byte_count=len(source.encode()),
    )
    corpus = boundary.ProbeCorpus(root=REPOSITORY_ROOT, requests=(request,))
    assert_with_context(
        corpus.normalized_paths == (boundary.MARKDOWN_FIXTURE.as_posix(),),
        f"expected the recorded corpus path, got {corpus.normalized_paths}",
    )
    runner = StubRunner(stdout='{"duration_ns": 5}')

    def pinned_environment() -> EnvironmentPayload:
        """Report fixed environment metadata without consulting the platform."""
        return EnvironmentPayload(platform="TestOS", python="3.99")

    dependencies = boundary.ProbeDependencies(
        subprocess_runner=runner,
        environment_provider=pinned_environment,
    )

    def forbidden(*args: object, **kwargs: object) -> typ.NoReturn:
        """Fail the test if measurement touches a filesystem API."""
        msg = "measurement must not touch filesystem metadata"
        raise AssertionError(msg)

    for name in ("read_text", "read_bytes", "resolve", "stat"):
        monkeypatch.setattr(pathlib.Path, name, forbidden)

    for mode in ("cold", "warm"):
        report = execution.measure_probe(
            mode=mode,
            iterations=1,
            corpus=corpus,
            dependencies=dependencies,
        )
        assert_with_context(
            report["corpus"]["file_count"] == len(corpus.requests),
            f"expected {len(corpus.requests)} files in {mode} mode",
        )
        assert_with_context(
            all(
                not pathlib.PurePath(path).is_absolute()
                for path in report["corpus"]["fixture_paths"]
            ),
            f"expected repository-relative paths in {mode} mode, "
            f"got {report['corpus']['fixture_paths']}",
        )
