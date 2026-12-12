"""Property tests for the structural performance probe's pure helpers.

The example tests in ``test_structural_performance_probe.py`` pin the report
against readings chosen by hand. These properties hold over generated
readings instead, so a summary, report, or redaction that is right about the
fixtures someone typed and wrong about another sequence fails here rather
than in a baseline comparison months later.

Path-normalization properties live in
``test_structural_performance_probe_path_properties.py`` to keep each module
under the size limit. The generated inputs for both modules live in
``tests.support.structural_probe_strategies`` so the report-building context
manager can be shared rather than restated.
"""

import copy
import pathlib

import hypothesis as hyp
from stilyagi import model

from tests.performance import structural_probe
from tests.support.assertions import assert_with_context
from tests.support.structural_probe_strategies import (
    DURATIONS,
    RUNS,
    built_report,
    fixture_corpora,
)


@hyp.given(durations=DURATIONS)
@hyp.settings(max_examples=64)
def test_summarize_durations_is_bounded_by_its_own_extremes(
    durations: list[int],
) -> None:
    """The summary is ordered, and its median is a plain ``int``.

    A floating-point mean for an even-length sequence could round outside the
    input's own extremes; the module computes the median in integer space, so
    every length and magnitude must stay bounded and integral.
    """
    summary = structural_probe.summarize_durations(durations)

    assert_with_context(
        summary["min"] <= summary["median"] <= summary["max"],
        "expected the summary to lie between its own minimum and maximum",
    )
    assert_with_context(
        type(summary["median"]) is int,
        "expected the median to be a plain int",
    )


def test_summarize_durations_keeps_an_exact_median_above_float_precision() -> None:
    """Two readings beyond ``2**53`` must not collapse to a float midpoint."""
    reading = 2**53 + 1

    summary = structural_probe.summarize_durations([reading, reading])

    assert_with_context(
        summary["median"] == reading,
        "expected the exact integer median beyond float precision",
    )


def test_summarize_durations_returns_a_plain_int_for_boolean_input() -> None:
    """A bool is an int subtype, but the summary must expose a plain ``int``."""
    summary = structural_probe.summarize_durations([True])

    assert_with_context(
        type(summary["median"]) is int,
        "expected a boolean middle value to be converted to int",
    )
    assert_with_context(
        summary["median"] == 1,
        "expected the boolean's integer value",
    )


@hyp.given(durations=DURATIONS)
@hyp.settings(max_examples=64)
def test_summarize_durations_reports_the_actual_minimum_and_maximum(
    durations: list[int],
) -> None:
    """Minimum and maximum are the input's extremes, not position-dependent."""
    summary = structural_probe.summarize_durations(durations)

    assert_with_context(
        summary["min"] == min(durations),
        "expected summary['min'] to be the input minimum",
    )
    assert_with_context(
        summary["max"] == max(durations),
        "expected summary['max'] to be the input maximum",
    )


@hyp.given(durations=DURATIONS)
@hyp.settings(max_examples=64)
def test_summarize_durations_median_is_the_lower_middle(
    durations: list[int],
) -> None:
    """Pin the integer median against an independently sorted middle.

    Odd lengths select the middle element; even lengths floor the exact
    integer mean of the two middle elements.
    """
    ordered = sorted(durations)
    middle = len(ordered) // 2
    expected = (
        ordered[middle]
        if len(ordered) % 2
        else (ordered[middle - 1] + ordered[middle]) // 2
    )

    summary = structural_probe.summarize_durations(durations)

    assert_with_context(
        summary["median"] == expected,
        "expected the lower middle value",
    )


@hyp.given(durations=DURATIONS)
@hyp.settings(max_examples=64)
def test_summarize_durations_ignores_input_order(durations: list[int]) -> None:
    """Reversing the readings cannot change the summary."""
    summary = structural_probe.summarize_durations(durations)

    assert_with_context(
        summary == structural_probe.summarize_durations(list(reversed(durations))),
        "expected the summary to be independent of input order",
    )


@hyp.given(fixture_specs=fixture_corpora(), runs=RUNS)
@hyp.settings(max_examples=64, deadline=None)
def test_build_report_pins_the_schema_identity(
    fixture_specs: list[tuple[pathlib.Path, int, model.Syntax]],
    runs: list[structural_probe.ProbeRun],
) -> None:
    """Every generated report names the same schema, probe, and entrypoint."""
    with built_report(fixture_specs, runs) as report:
        assert_with_context(
            report["schema_version"] == structural_probe.SCHEMA_VERSION,
            "expected the schema version to be the module constant",
        )
        assert_with_context(
            report["schema_version"] == 1,
            "expected the schema version to be 1",
        )
        assert_with_context(
            report["probe"] == structural_probe.PROBE_NAME,
            "expected the probe name to be the module constant",
        )
        assert_with_context(
            report["entrypoint"] == structural_probe.ENTRYPOINT,
            "expected the entrypoint to be the module constant",
        )


@hyp.given(fixture_specs=fixture_corpora(), runs=RUNS)
@hyp.settings(max_examples=64, deadline=None)
def test_build_report_corpus_totals_describe_the_supplied_fixtures(
    fixture_specs: list[tuple[pathlib.Path, int, model.Syntax]],
    runs: list[structural_probe.ProbeRun],
) -> None:
    """Corpus counts describe exactly the fixtures that were supplied."""
    with built_report(fixture_specs, runs) as report:
        corpus = report["corpus"]

        # Compare against the inputs, not against another field of the same
        # report: a build that dropped or duplicated a fixture could leave
        # ``file_count`` and ``fixture_paths`` agreeing with each other.
        assert_with_context(
            corpus["file_count"] == len(fixture_specs) == len(corpus["fixture_paths"]),
            "expected one corpus entry per supplied fixture",
        )
        assert_with_context(
            sorted(corpus["fixture_paths"])
            == sorted(path.as_posix() for path, _, _ in fixture_specs),
            "expected the corpus paths to be the supplied relative paths",
        )
        assert_with_context(
            all(
                not path.startswith("/") and "\\" not in path
                for path in corpus["fixture_paths"]
            ),
            "expected every corpus path to be relative POSIX text",
        )
        assert_with_context(
            corpus["total_bytes"]
            == sum(byte_count for _, byte_count, _ in fixture_specs),
            "expected corpus['total_bytes'] to be the supplied byte total",
        )
        assert_with_context(
            corpus["per_syntax"]
            == {
                syntax.value: {"file_count": 1, "total_bytes": byte_count}
                for _, byte_count, syntax in fixture_specs
            },
            "expected one unambiguous total per supplied syntax",
        )


@hyp.given(fixture_specs=fixture_corpora(), runs=RUNS)
@hyp.settings(max_examples=64, deadline=None)
def test_build_report_run_iterations_match_the_durations(
    fixture_specs: list[tuple[pathlib.Path, int, model.Syntax]],
    runs: list[structural_probe.ProbeRun],
) -> None:
    """Each run's iteration count is the length of its own durations."""
    with built_report(fixture_specs, runs) as report:
        assert_with_context(
            len(report["runs"]) == len(runs),
            "expected one payload per supplied run",
        )
        for payload, run in zip(report["runs"], runs, strict=True):
            durations_ns = payload["durations_ns"]
            assert isinstance(durations_ns, list), (
                "expected unredacted durations in a fresh report"
            )
            assert_with_context(
                payload["iterations"] == len(durations_ns),
                "expected run['iterations'] == len(run['durations_ns'])",
            )
            assert_with_context(
                durations_ns == list(run.durations_ns),
                "expected the payload to carry the measured durations in order",
            )


@hyp.given(fixture_specs=fixture_corpora(), runs=RUNS)
@hyp.settings(max_examples=64, deadline=None)
def test_build_report_run_summaries_match_the_durations(
    fixture_specs: list[tuple[pathlib.Path, int, model.Syntax]],
    runs: list[structural_probe.ProbeRun],
) -> None:
    """Every run's timing fields are derivable from its own durations."""
    with built_report(fixture_specs, runs) as report:
        for payload in report["runs"]:
            durations_ns = payload["durations_ns"]
            assert isinstance(durations_ns, list), (
                "expected unredacted durations in a fresh report"
            )
            expected = structural_probe.summarize_durations(durations_ns)
            summary = payload["summary_ns"]
            assert_with_context(
                summary == expected,
                "expected the run summary to summarize its own durations",
            )
            assert_with_context(
                payload["median_ns_per_file"] == expected["median"],
                "expected the median per file to reuse the summary median",
            )


@hyp.given(fixture_specs=fixture_corpora(), runs=RUNS)
@hyp.settings(max_examples=64, deadline=None)
def test_redact_report_preserves_structural_fields(
    fixture_specs: list[tuple[pathlib.Path, int, model.Syntax]],
    runs: list[structural_probe.ProbeRun],
) -> None:
    """Redaction replaces volatile values and leaves structure untouched."""
    with built_report(fixture_specs, runs) as report:
        original = copy.deepcopy(report)
        redacted = structural_probe.redact_report(report)

    # Compare against a pre-call copy, not the caller's object: a redaction
    # that mutated both would otherwise agree with itself.
    assert_with_context(
        report == original,
        "expected redaction to leave its input unchanged",
    )
    for key in ("schema_version", "probe", "entrypoint", "corpus"):
        assert_with_context(
            redacted[key] == original[key],
            f"expected redaction to preserve {key!r}",
        )


@hyp.given(fixture_specs=fixture_corpora(), runs=RUNS)
@hyp.settings(max_examples=64, deadline=None)
def test_redact_report_replaces_every_timing_and_environment_value(
    fixture_specs: list[tuple[pathlib.Path, int, model.Syntax]],
    runs: list[structural_probe.ProbeRun],
) -> None:
    """No timing or environment value survives redaction."""
    with built_report(fixture_specs, runs) as report:
        original = copy.deepcopy(report)
        redacted = structural_probe.redact_report(report)

    assert_with_context(
        redacted["environment"] == {"platform": "<redacted>", "python": "<redacted>"},
        "expected both environment values to be redacted",
    )
    assert_with_context(
        len(redacted["runs"]) == len(original["runs"]),
        "expected redaction to preserve the run count",
    )
    for redacted_payload, original_payload in zip(
        redacted["runs"], original["runs"], strict=True
    ):
        assert_with_context(
            redacted_payload["durations_ns"] == "<redacted>",
            "expected durations to be redacted",
        )
        summary = redacted_payload["summary_ns"]
        assert_with_context(
            isinstance(summary, dict),
            "expected a redacted summary mapping",
        )
        assert_with_context(
            set(summary) == set(original_payload["summary_ns"]),
            "expected redaction to preserve every summary key",
        )
        assert_with_context(
            set(summary.values()) == {"<redacted>"},
            "expected every summary value to be redacted",
        )
        assert_with_context(
            redacted_payload["median_ns_per_file"] == "<redacted>",
            "expected the median per file to be redacted",
        )
        assert_with_context(
            redacted_payload["throughput_mib_per_s"] == "<redacted>",
            "expected throughput to be redacted",
        )


@hyp.given(fixture_specs=fixture_corpora(), runs=RUNS)
@hyp.settings(max_examples=64, deadline=None)
def test_redact_report_preserves_non_timing_run_fields(
    fixture_specs: list[tuple[pathlib.Path, int, model.Syntax]],
    runs: list[structural_probe.ProbeRun],
) -> None:
    """Mode, syntax, byte count, and iteration count are not timing values."""
    with built_report(fixture_specs, runs) as report:
        original = copy.deepcopy(report)
        redacted = structural_probe.redact_report(report)

        for original_payload, redacted_payload in zip(
            original["runs"], redacted["runs"], strict=True
        ):
            for key in ("mode", "syntax", "byte_count", "iterations"):
                assert_with_context(
                    redacted_payload[key] == original_payload[key],
                    f"expected redaction to preserve run {key!r}",
                )
