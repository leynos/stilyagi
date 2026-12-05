"""Measure cold and warm structural extraction runs.

Each measurement reaches the outside world through a port supplied by
:class:`~tests.performance.structural_probe_boundary.ProbeDependencies`, so a
test can drive the cold path with a stub runner and the warm path with a stub
clock. Source text arrives in the request rather than being read here, so a
test can measure text that was never written to disk.
"""

import json
import logging
import subprocess  # ruff: ignore[suspicious-subprocess-import] -- justified: naming the child-failure exception the injected runner raises
import sys

from stilyagi import engine, model

from tests.performance import structural_probe as probe

#: Argument that switches a child process into single-extraction mode.
CHILD_RUN_FLAG = "--child-run"
#: Argument naming the file to measure, used only to locate the source text.
SOURCE_FLAG = "--source"
#: Argument naming the transport for source text. The value is either the
#: sentinel below (read standard input) or, for a manual reproduction that
#: wants a literal string, the text itself.
TEXT_FLAG = "--text"
#: `--text=-` tells the child to read the source from standard input. Standard
#: input carries arbitrary text, including NUL characters and strings larger
#: than the platform's per-argument limit, which argv cannot.
STDIN_TEXT_SENTINEL = "-"

logger = logging.getLogger(__name__)
# Without a handler, logging falls back to its last-resort stderr handler and
# duplicates the traceback of a failure we re-raise. A NullHandler keeps an
# unconfigured probe quiet while records still propagate to a configured root.
logger.addHandler(logging.NullHandler())


def measure_probe(
    *,
    mode: str,
    iterations: int,
    corpus: probe.ProbeCorpus,
    dependencies: probe.ProbeDependencies = probe.DEFAULT_DEPENDENCIES,
) -> probe.ReportPayload:
    """Measure the requested structural probe mode and return a report.

    Parameters
    ----------
    mode:
        Either ``"cold"``, ``"warm"``, or ``"both"``.
    iterations:
        Measurements per mode. Must be at least 1.
    corpus:
        Fixtures already read into memory, with the root they came from.
    dependencies:
        The clock, subprocess runner, and environment provider to measure
        through.

    Returns
    -------
    probe.ReportPayload
        The structural probe report covering every fixture and requested mode.

    Raises
    ------
    ValueError
        ``iterations`` is below 1, or ``mode`` is not a known probe mode.

    Examples
    --------
    >>> report = measure_probe(
    ...     mode="warm",
    ...     iterations=1,
    ...     corpus=probe.read_probe_corpus(probe.repository_root()),
    ... )
    >>> report["probe"]
    'structural-syntax'
    """
    if iterations < 1:
        msg = "iterations must be at least 1"
        raise ValueError(msg)

    modes = _modes(mode)
    runs = [
        _measure_run(
            mode=run_mode,
            iterations=iterations,
            request=request,
            dependencies=dependencies,
        )
        for request in corpus.requests
        for run_mode in modes
    ]
    return probe.build_report(
        corpus=corpus,
        runs=runs,
        environment_provider=dependencies.environment_provider,
    )


def measure_extraction(
    source: str,
    syntax: model.Syntax,
    *,
    clock: probe.ClockFn = probe.DEFAULT_DEPENDENCIES.clock,
) -> int:
    """Measure one structural extraction in nanoseconds.

    Parameters
    ----------
    source:
        Source text to extract.
    syntax:
        The extractor syntax applied to ``source``.
    clock:
        Reads the nanosecond counter. Defaults to the production monotonic
        clock; a test substitutes a counter it controls.

    Returns
    -------
    int
        Elapsed nanoseconds across the extraction.

    Examples
    --------
    >>> measure_extraction("# Title", model.Syntax.MARKDOWN) >= 0
    True
    """
    started_ns = clock()
    engine.extract_document(source, syntax)
    return clock() - started_ns


def _modes(mode: str) -> tuple[probe.ProbeMode, ...]:
    """Return the concrete run modes requested by the command line."""
    match mode:
        case "cold":
            return ("cold",)
        case "warm":
            return ("warm",)
        case "both":
            return ("cold", "warm")
        case _:
            msg = f"unknown probe mode: {mode}"
            raise ValueError(msg)


def _measure_run(
    *,
    mode: probe.ProbeMode,
    iterations: int,
    request: probe.ProbeRequest,
    dependencies: probe.ProbeDependencies = probe.DEFAULT_DEPENDENCIES,
) -> probe.ProbeRun:
    """Measure one concrete structural probe mode for one request.

    Cold mode measures each iteration in a fresh interpreter through the
    injected subprocess runner and never reads the clock here; the child process
    reports its own elapsed time. Warm mode primes the extractor once, then
    times each iteration through the injected clock in this interpreter.

    Parameters
    ----------
    mode:
        The run mode to measure.
    iterations:
        Measured iterations to perform.
    request:
        Source text, syntax, and byte count to measure.
    dependencies:
        The clock and subprocess runner to measure through.

    Returns
    -------
    probe.ProbeRun
        The mode, syntax, byte count, and measured nanosecond durations.
    """
    logger.debug(
        "measurement run starting: mode=%s iterations=%d",
        mode,
        iterations,
    )
    if mode == "cold":
        durations = tuple(
            _measure_cold_iteration(
                request,
                mode=mode,
                iteration_index=iteration_index,
                dependencies=dependencies,
            )
            for iteration_index in range(iterations)
        )
    else:
        engine.extract_document(request.source, request.syntax)
        durations = tuple(
            measure_extraction(
                request.source,
                request.syntax,
                clock=dependencies.clock,
            )
            for _ in range(iterations)
        )
    logger.debug(
        "measurement run finished: mode=%s iterations=%d",
        mode,
        iterations,
    )
    return probe.ProbeRun(
        mode=mode,
        syntax=request.syntax,
        byte_count=request.byte_count,
        durations_ns=durations,
    )


def _measure_cold_iteration(
    request: probe.ProbeRequest,
    *,
    mode: probe.ProbeMode = "cold",
    iteration_index: int = 0,
    dependencies: probe.ProbeDependencies = probe.DEFAULT_DEPENDENCIES,
) -> int:
    """Measure one syntax extraction in a fresh Python interpreter.

    Parameters
    ----------
    request:
        The fixture to measure. Its path, syntax, and source text all reach the
        child, so an in-memory request is measured as its own text.
    mode:
        The run mode, recorded with the invocation diagnostics.
    iteration_index:
        Zero-based position of this measurement within the run.
    dependencies:
        Supplies the subprocess runner.

    Returns
    -------
    int
        Elapsed nanoseconds reported by the child process.

    Raises
    ------
    TypeError
        The child process reported a non-integer duration.
    subprocess.CalledProcessError
        The child process exited non-zero; its captured standard error is
        logged before the exception propagates.

    Notes
    -----
    Child output that is not JSON propagates ``json.JSONDecodeError`` from
    ``json.loads``.
    """
    root = probe.repository_root()
    command = _child_command(request)
    logger.debug(
        "cold iteration subprocess: mode=%s iteration=%d command=%s",
        mode,
        iteration_index,
        command,
    )
    try:
        completed = dependencies.subprocess_runner(
            command,
            check=True,
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            input=request.source,
        )
    except subprocess.CalledProcessError as exc:
        # Issue #19 requires the child stderr at ERROR level, and
        # CalledProcessError.__str__ omits it, so log before re-raising.
        logger.exception(
            "cold iteration subprocess failed: mode=%s iteration=%d stderr=%s",
            mode,
            iteration_index,
            exc.stderr,
        )
        raise
    payload = json.loads(completed.stdout)
    duration_ns = payload["duration_ns"]
    if not isinstance(duration_ns, int):
        msg = "child probe did not return an integer duration"
        raise TypeError(msg)
    return duration_ns


def _child_command(request: probe.ProbeRequest) -> list[str]:
    """Return the argv that measures one request in a fresh interpreter.

    The source text travels on standard input, so it is not re-parsed by a
    shell or by the child's `argparse`, and it may contain NUL characters or be
    larger than the platform's per-argument limit. The runner encodes stdin as
    UTF-8 and the child decodes those bytes as UTF-8, so a stream encoding
    configured for the child cannot change the measured text. ``path`` still
    travels so error messages name the fixture and a manual reproduction can
    fall back to the file. The single ``--text=-`` element is bound to its flag,
    so the child sees one value and knows to read standard input.

    Returns
    -------
    list[str]
        Arguments for the child interpreter; the source travels on stdin.
    """
    return [
        sys.executable,
        "-m",
        "tests.performance.structural_probe",
        CHILD_RUN_FLAG,
        SOURCE_FLAG,
        str(request.path),
        f"{TEXT_FLAG}={STDIN_TEXT_SENTINEL}",
        "--syntax",
        request.syntax.value,
    ]
