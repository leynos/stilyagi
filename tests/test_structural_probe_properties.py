"""Property coverage for the structural probe's data invariants.

The example tests name the known protocol hazards: the ``--text=<value>``
binding, the child-run parse, and the corpus totals. They sample one class of
each input. These properties state the invariants over arbitrary text and
arbitrary request lists, so an implementation that quotes, trims, re-encodes,
or drops part of the payload fails on some generated input rather than only on
the examples someone thought to write.

Run this module with:

    .venv/bin/python -m pytest tests/test_structural_probe_properties.py
"""

import contextlib
import io
import json
import pathlib
from unittest import mock

from hypothesis import given, settings
from hypothesis import strategies as st
from stilyagi import model

from tests.performance import structural_probe as probe
from tests.performance import structural_probe_boundary as boundary
from tests.performance import structural_probe_execution as execution
from tests.support.structural_probe_stubs import MARKDOWN_PATH

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[1]

#: Arbitrary text, biased toward the option-like prefixes `argparse` mishandles
#: when the value is not bound to its flag.
_SOURCE_TEXT = st.one_of(
    st.text(max_size=200),
    st.from_regex(r"-.*", fullmatch=True),
)

_FIXTURE_PATHS: dict[model.Syntax, pathlib.Path] = {
    model.Syntax.MARKDOWN: boundary.MARKDOWN_FIXTURE,
    model.Syntax.PYTHON_DOCSTRING: boundary.PYTHON_FIXTURE,
    model.Syntax.RUST_DOC_COMMENT: boundary.RUST_FIXTURE,
}


@settings(max_examples=100, deadline=None)
@given(source=_SOURCE_TEXT)
def test_cold_argv_carries_the_source_text_verbatim(source: str) -> None:
    """Send the request text as exactly one ``--text=<value>`` argument."""
    request = boundary.ProbeRequest(
        path=MARKDOWN_PATH,
        source=source,
        syntax=model.Syntax.MARKDOWN,
        byte_count=len(source.encode()),
    )

    argv = execution._child_command(request)

    prefix = f"{execution.TEXT_FLAG}="
    text_arguments = [argument for argument in argv if argument.startswith(prefix)]
    assert text_arguments == [f"{prefix}{source}"], (
        f"expected exactly {prefix}<source> in {argv}"
    )


@settings(max_examples=50, deadline=None)
@given(source=_SOURCE_TEXT)
def test_child_run_passes_transmitted_text_to_extraction(source: str) -> None:
    """Parse generated text verbatim and report the extractor's duration."""
    recorded: list[tuple[str, model.Syntax]] = []

    def record_extraction(text: str, syntax: model.Syntax) -> int:
        """Record the child's measurement inputs and report a duration."""
        recorded.append((text, syntax))
        return len(text.encode())

    output = io.StringIO()
    with (
        mock.patch.object(execution, "measure_extraction", record_extraction),
        contextlib.redirect_stdout(output),
    ):
        exit_code = probe.main([
            "--child-run",
            "--source",
            str(MARKDOWN_PATH),
            f"{execution.TEXT_FLAG}={source}",
            "--syntax",
            model.Syntax.RUST_DOC_COMMENT.value,
        ])

    assert exit_code == 0, f"expected exit 0, got {exit_code}"
    assert recorded == [(source, model.Syntax.RUST_DOC_COMMENT)], (
        f"expected the transmitted text and syntax, got {recorded!r}"
    )
    payload = json.loads(output.getvalue())
    assert payload["duration_ns"] == len(source.encode()), payload


@st.composite
def _probe_requests(draw: st.DrawFn) -> tuple[boundary.ProbeRequest, ...]:
    """Draw a bounded list of requests with arbitrary byte counts."""
    count = draw(st.integers(min_value=0, max_value=5))
    requests = []
    for _ in range(count):
        syntax = draw(st.sampled_from(tuple(_FIXTURE_PATHS)))
        requests.append(
            boundary.ProbeRequest(
                path=REPOSITORY_ROOT / _FIXTURE_PATHS[syntax],
                source="synthetic",
                syntax=syntax,
                byte_count=draw(st.integers(min_value=0, max_value=10**9)),
            )
        )
    return tuple(requests)


@settings(max_examples=50, deadline=None)
@given(requests=_probe_requests())
def test_build_report_sums_request_byte_counts(
    requests: tuple[boundary.ProbeRequest, ...],
) -> None:
    """Set ``total_bytes`` to the sum of the requests' byte counts."""
    corpus = boundary.ProbeCorpus(root=REPOSITORY_ROOT, requests=requests)

    report = probe.build_report(corpus=corpus, runs=[])

    corpus_payload = report["corpus"]
    expected_total = sum(request.byte_count for request in requests)
    assert corpus_payload["total_bytes"] == expected_total, (
        f"expected {expected_total} total bytes, got {corpus_payload['total_bytes']}"
    )
    assert corpus_payload["file_count"] == len(requests), (
        f"expected {len(requests)} files, got {corpus_payload['file_count']}"
    )
