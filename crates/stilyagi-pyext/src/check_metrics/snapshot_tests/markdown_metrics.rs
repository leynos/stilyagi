//! Snapshot tests for the Markdown extraction metrics collection path.

use pyo3::{
    prelude::*,
    types::{PyDict, PyTuple},
};
use rstest::rstest;
use stilyagi_extract::{ExtractError, MarkdownIrFailure};

use super::{
    super::{
        check_metrics_snapshot,
        record_extraction_failure,
        reset_metrics,
        with_metrics_test_lock,
    },
    assert_metric_values,
    dictionary,
    populated_snapshot,
};

#[rstest]
fn serializes_markdown_extraction_totals_and_fatal_categories() {
    let snapshot = populated_snapshot().expect("bounded metrics serialize");
    Python::attach(|py| {
        let bound_snapshot = snapshot.bind(py);
        assert_metric_values(
            bound_snapshot,
            &[
                ("stilyagi_markdown_extraction_documents_total", 1),
                ("stilyagi_markdown_extraction_recovery_errors_total", 2),
            ],
        );
        let fatal = dictionary(
            bound_snapshot,
            "stilyagi_markdown_extraction_fatal_errors_total",
        )
        .expect("Markdown fatal errors are present");
        let parse = dictionary(&fatal, "parse").expect("parse fatal errors are present");
        assert_metric_values(&parse, &[("parser-panic", 1)]);
    });
}

#[rstest]
fn serializes_unknown_markdown_rule_as_other_phase_and_category() {
    with_metrics_test_lock(|| {
        reset_metrics();
        record_extraction_failure(&ExtractError::MarkdownIr(MarkdownIrFailure::new(
            "test",
            "unknown-rule",
            "reason",
        )));
        let snapshot = Python::attach(check_metrics_snapshot).expect("bounded metrics serialize");
        Python::attach(|py| {
            let bound_snapshot = snapshot.bind(py);
            let fatal = dictionary(
                bound_snapshot,
                "stilyagi_markdown_extraction_fatal_errors_total",
            )
            .expect("Markdown fatal errors are present");
            let other = dictionary(&fatal, "other").expect("other phase is present");
            assert_metric_values(&other, &[("other", 1)]);
        });
    });
}

#[rstest]
fn extracts_markdown_through_bridge_and_records_snapshot_counter() {
    let snapshot = with_metrics_test_lock(|| -> PyResult<Py<PyDict>> {
        reset_metrics();
        Python::attach(|py| -> PyResult<()> {
            let args = PyTuple::new(py, ["# Heading\n\nBody", "markdown"])?;
            crate::extract_document_py(py, &args)?;
            Ok(())
        })?;
        Python::attach(check_metrics_snapshot)
    })
    .expect("bounded metrics serialize");
    Python::attach(|py| {
        assert_metric_values(
            snapshot.bind(py),
            &[
                ("stilyagi_markdown_extraction_documents_total", 1),
                ("stilyagi_markdown_extraction_recovery_errors_total", 0),
            ],
        );
    });
}
