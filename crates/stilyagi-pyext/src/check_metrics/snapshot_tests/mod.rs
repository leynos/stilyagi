//! Tests for the Python snapshot boundary of the check metrics recorder.

use std::{sync::atomic::Ordering, time::Duration};

use pyo3::{
    exceptions::PyRuntimeError,
    prelude::*,
    types::{PyDict, PyTuple},
};
use rstest::rstest;
use stilyagi_extract::{
    ExtractError,
    ExtractSyntax,
    MarkdownIrFailure,
    PythonExtractError,
    RustExtractError,
};

use super::{
    EXTRACTION_RECOVERY_ERRORS,
    check_metrics_snapshot,
    record_check_run,
    record_checked_file,
    record_diagnostic_severity,
    record_extraction_attempt,
    record_extraction_failure,
    record_extraction_outcome,
    record_operational_failure,
    record_phase_duration,
    record_projection_anomaly,
    record_skipped_candidates,
    record_unreadable_file,
    reset_metrics,
    with_metrics_test_lock,
};
use crate::tests::payload::{dict_dict, dict_item};

mod duration_tests;
mod markdown_metrics;

fn populated_snapshot() -> PyResult<Py<PyDict>> {
    with_metrics_test_lock(|| {
        reset_metrics();
        seed_check_counters()?;
        seed_extraction_counters();
        seed_phase_durations()?;
        Python::attach(check_metrics_snapshot)
    })
}

/// Record one of every check counter a populated snapshot carries.
fn seed_check_counters() -> PyResult<()> {
    for outcome in ["success", "diagnostic_error", "operational_error"] {
        record_check_run(outcome)?;
    }
    for syntax in ["markdown", "python", "rust"] {
        record_checked_file(syntax)?;
    }
    record_diagnostic_severity("error", 2)?;
    record_diagnostic_severity("warning", 3)?;
    for reason in [
        "unregistered_candidate",
        "symlinked_directory_target",
        "unsupported_candidate_type",
    ] {
        record_skipped_candidates(reason, 2)?;
    }
    record_unreadable_file();
    for kind in ["discovery", "read", "extract", "config", "rules", "render"] {
        record_operational_failure(kind)?;
    }
    for kind in [
        "malformed_node",
        "invalid_node_span",
        "malformed_region",
        "malformed_segment",
        "invalid_segment_span",
        "source_mismatch",
    ] {
        record_projection_anomaly(kind, 1)?;
    }
    Ok(())
}

/// Record one of every extraction counter a populated snapshot carries.
fn seed_extraction_counters() {
    for syntax in [
        ExtractSyntax::Markdown,
        ExtractSyntax::PythonDocstring,
        ExtractSyntax::RustDocComment,
    ] {
        record_extraction_attempt(syntax);
        record_extraction_outcome(syntax, 2);
    }
    for error in [
        ExtractError::PythonIr(PythonExtractError::GrammarLoad),
        ExtractError::PythonIr(PythonExtractError::NoParseTree),
        ExtractError::RustIr(RustExtractError::GrammarLoad),
        ExtractError::RustIr(RustExtractError::NoParseTree),
        ExtractError::UnsupportedSyntax(ExtractSyntax::Markdown),
        ExtractError::UnknownSyntax("unknown".to_owned()),
        ExtractError::MarkdownIr(MarkdownIrFailure::new("test", "parser-panic", "reason")),
    ] {
        record_extraction_failure(&error);
    }
}

/// Record one sample for every phase histogram a populated snapshot carries.
fn seed_phase_durations() -> PyResult<()> {
    for (phase, duration) in [
        ("discovery", Duration::from_micros(500)),
        ("read", Duration::from_millis(5)),
        ("extract", Duration::from_millis(50)),
        ("config", Duration::from_millis(500)),
        ("rules", Duration::from_secs(2)),
        ("render", Duration::from_secs(2)),
        ("total", Duration::from_secs(3)),
    ] {
        let nanoseconds = u64::try_from(duration.as_nanos())
            .map_err(|error| PyRuntimeError::new_err(error.to_string()))?;
        record_phase_duration(phase, nanoseconds)?;
    }
    Ok(())
}

fn dictionary<'py>(snapshot: &Bound<'py, PyDict>, key: &str) -> PyResult<Bound<'py, PyDict>> {
    dict_dict(snapshot, key)
}

fn integer(snapshot: &Bound<'_, PyDict>, key: &str) -> PyResult<u64> {
    dict_item(snapshot, key)?.extract()
}

/// Read the current value of each named counter, in the order requested.
fn metric_values<'name>(
    metrics: &Bound<'_, PyDict>,
    names: &[(&'name str, u64)],
) -> PyResult<Vec<(&'name str, u64)>> {
    names
        .iter()
        .map(|(name, _)| integer(metrics, name).map(|value| (*name, value)))
        .collect()
}

/// Assert that each named counter holds its expected value.
///
/// A failed lookup panics here rather than being returned, so the failure
/// is reported against the caller's line.
#[track_caller]
fn assert_metric_values(metrics: &Bound<'_, PyDict>, expected: &[(&str, u64)]) {
    let actual = match metric_values(metrics, expected) {
        Ok(actual) => actual,
        Err(error) => panic!("metric counter lookup failed: {error}"),
    };
    assert_eq!(actual, expected, "metric counters");
}

fn bridge_recovery_count(
    source: &str,
    syntax: ExtractSyntax,
    counter_index: usize,
) -> PyResult<u64> {
    reset_metrics();
    Python::attach(|py| -> PyResult<()> {
        let args = PyTuple::new(py, [source, syntax.as_str()])?;
        crate::extract_document_py(py, &args)?;
        Ok(())
    })?;
    EXTRACTION_RECOVERY_ERRORS
        .get(counter_index)
        .map(|counter| counter.load(Ordering::Relaxed))
        .ok_or_else(|| {
            PyRuntimeError::new_err(format!(
                "extraction syntax counter index {counter_index} is out of range"
            ))
        })
}

struct RecoveryMetricFixture {
    syntax: ExtractSyntax,
    counter_index: usize,
    authored_only_source: &'static str,
    recovery_only_source: &'static str,
    mixed_source: &'static str,
}

struct RecoveryMetricCounts {
    authored_only: u64,
    recovery_only: u64,
    mixed: u64,
}

fn recovery_metric_counts(fixture: &RecoveryMetricFixture) -> PyResult<RecoveryMetricCounts> {
    with_metrics_test_lock(|| {
        Ok(RecoveryMetricCounts {
            authored_only: bridge_recovery_count(
                fixture.authored_only_source,
                fixture.syntax,
                fixture.counter_index,
            )?,
            recovery_only: bridge_recovery_count(
                fixture.recovery_only_source,
                fixture.syntax,
                fixture.counter_index,
            )?,
            mixed: bridge_recovery_count(
                fixture.mixed_source,
                fixture.syntax,
                fixture.counter_index,
            )?,
        })
    })
}

fn assert_authored_suppression_errors_are_excluded(
    syntax: ExtractSyntax,
    counts: &RecoveryMetricCounts,
) {
    assert_eq!(
        counts.authored_only, 0,
        "{syntax} authored-only errors are not parser recovery",
    );
    assert!(
        counts.recovery_only > 0,
        "{syntax} parser recovery remains counted",
    );
    assert_eq!(
        counts.mixed, counts.recovery_only,
        "{syntax} authored errors do not inflate recovery",
    );
}

#[rstest]
fn serializes_run_file_skip_and_operational_totals() {
    let snapshot = populated_snapshot().expect("bounded metrics serialize");
    Python::attach(|py| {
        let bound_snapshot = snapshot.bind(py);
        let runs = dictionary(bound_snapshot, "stilyagi_check_runs_total")
            .expect("run outcomes are present");
        assert_metric_values(
            &runs,
            &[
                ("success", 1),
                ("diagnostic_error", 1),
                ("operational_error", 1),
            ],
        );
    });
}

#[rstest]
fn serializes_syntax_skip_and_diagnostic_categories() {
    let snapshot = populated_snapshot().expect("bounded metrics serialize");
    Python::attach(|py| {
        let bound_snapshot = snapshot.bind(py);
        let files = dictionary(bound_snapshot, "stilyagi_check_files_total")
            .expect("syntax counts are present");
        assert_metric_values(&files, &[("markdown", 1), ("python", 1), ("rust", 1)]);
        let skipped = dictionary(bound_snapshot, "stilyagi_check_skipped_candidates_total")
            .expect("skip reasons are present");
        assert_metric_values(
            &skipped,
            &[
                ("unregistered_candidate", 2),
                ("symlinked_directory_target", 2),
                ("unsupported_candidate_type", 2),
            ],
        );
        let diagnostics = dictionary(bound_snapshot, "stilyagi_check_diagnostics_total")
            .expect("diagnostic severities are present");
        assert_metric_values(&diagnostics, &[("error", 2), ("warning", 3)]);
    });
}

#[rstest]
fn check_metrics_exclude_authored_python_suppression_errors() {
    let fixture = RecoveryMetricFixture {
        syntax: ExtractSyntax::PythonDocstring,
        counter_index: 0,
        authored_only_source: "# stilyagi: disable\nvalue = 1\n",
        recovery_only_source: "value = \"unterminated\n",
        mixed_source: "# stilyagi: disable\nvalue = \"unterminated\n",
    };
    let counts = recovery_metric_counts(&fixture).expect("Python recovery fixtures extract");
    assert_authored_suppression_errors_are_excluded(fixture.syntax, &counts);
}

#[rstest]
fn check_metrics_exclude_authored_rust_suppression_errors() {
    let fixture = RecoveryMetricFixture {
        syntax: ExtractSyntax::RustDocComment,
        counter_index: 1,
        authored_only_source: "pub fn stable() {\n    // stilyagi: disable\n}\n",
        recovery_only_source: "pub fn broken() { let value = \"unterminated; }\n",
        mixed_source: concat!(
            "pub fn stable() {\n",
            "    // stilyagi: disable\n",
            "}\n",
            "pub fn broken() { let value = \"unterminated; }\n",
        ),
    };
    let counts = recovery_metric_counts(&fixture).expect("Rust recovery fixtures extract");
    assert_authored_suppression_errors_are_excluded(fixture.syntax, &counts);
}

#[rstest]
fn serializes_unreadable_and_operational_failure_totals() {
    let snapshot = populated_snapshot().expect("bounded metrics serialize");
    Python::attach(|py| {
        let bound_snapshot = snapshot.bind(py);
        assert_metric_values(
            bound_snapshot,
            &[("stilyagi_check_unreadable_files_total", 1)],
        );
        let failures = dictionary(bound_snapshot, "stilyagi_check_operational_failures_total")
            .expect("operational failure categories are present");
        assert_metric_values(
            &failures,
            &[
                ("discovery", 1),
                ("read", 1),
                ("extract", 1),
                ("config", 1),
                ("rules", 1),
                ("render", 1),
            ],
        );
    });
}

#[rstest]
fn serializes_extraction_document_and_recovery_counts() {
    let snapshot = populated_snapshot().expect("bounded metrics serialize");
    Python::attach(|py| {
        let bound_snapshot = snapshot.bind(py);
        assert_metric_values(
            bound_snapshot,
            &[
                ("stilyagi_python_extraction_documents_total", 1),
                ("stilyagi_rust_extraction_documents_total", 1),
                ("stilyagi_markdown_extraction_documents_total", 1),
                ("stilyagi_python_extraction_recovery_errors_total", 2),
                ("stilyagi_rust_extraction_recovery_errors_total", 2),
                ("stilyagi_markdown_extraction_recovery_errors_total", 2),
            ],
        );
    });
}

#[rstest]
fn serializes_fatal_extraction_error_categories() {
    let snapshot = populated_snapshot().expect("bounded metrics serialize");
    Python::attach(|py| {
        let bound_snapshot = snapshot.bind(py);
        let python = dictionary(
            bound_snapshot,
            "stilyagi_python_extraction_fatal_errors_total",
        )
        .expect("Python fatal errors are present");
        let rust = dictionary(
            bound_snapshot,
            "stilyagi_rust_extraction_fatal_errors_total",
        )
        .expect("Rust fatal errors are present");
        assert_metric_values(&python, &[("grammar_load", 1), ("no_parse_tree", 1)]);
        assert_metric_values(&rust, &[("grammar_load", 1), ("no_parse_tree", 1)]);
    });
}

#[rstest]
fn serializes_projection_anomaly_categories() {
    let snapshot = populated_snapshot().expect("bounded metrics serialize");
    Python::attach(|py| {
        let bound_snapshot = snapshot.bind(py);
        let anomalies = dictionary(bound_snapshot, "stilyagi_check_projection_anomalies_total")
            .expect("projection anomalies are present");
        assert_metric_values(
            &anomalies,
            &[
                ("malformed_node", 1),
                ("invalid_node_span", 1),
                ("malformed_region", 1),
                ("malformed_segment", 1),
                ("invalid_segment_span", 1),
                ("source_mismatch", 1),
            ],
        );
    });
}
