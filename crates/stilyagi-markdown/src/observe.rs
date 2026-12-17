//! Structured logs and metrics for the Markdown extraction boundary.
//!
//! The extractor is a library, so it only emits `tracing` events and `metrics`
//! counters; installing subscribers or recorders is left to the host binary.
//! This mirrors the tree-sitter extractors' `observe` module so every syntax
//! frontend reports failures and outcomes the same way.

use markdown::message::Message;
use stilyagi_ir::{AUTHORED_DIRECTIVE_ERROR_CODES, IrDocument, IrError};

use crate::{MarkdownIrPhase, rule_ids};

/// Emit a log and metric for a fatal extraction failure at the document
/// boundary.
///
/// The metric and the event both carry only bounded classification: the
/// `phase` label, the catalogue `category`, and the rule identifier. Source
/// paths, URIs, and the raw reason text are deliberately omitted. The reason
/// embeds the path and URI on every parser and validation diagnostic, so
/// repeating them here would duplicate document identity in the log, and the
/// raw text is arbitrary. Callers that need to locate the failing document
/// correlate the event with the document they are already processing.
pub(super) fn record_fatal_error(error: &Message) {
    let phase = MarkdownIrPhase::from_rule_id(&error.rule_id);
    let category = rule_ids::rule_category(&error.rule_id);
    metrics::counter!(
        "stilyagi_markdown_extraction_fatal_errors_total",
        "phase" => phase.as_str(),
        "category" => category,
    )
    .increment(1);
    tracing::error!(
        phase = phase.as_str(),
        rule_id = error.rule_id.as_ref(),
        "markdown extraction failed before IR construction"
    );
}

/// Record one Markdown IR build attempt.
pub(super) fn record_document_attempt() {
    metrics::counter!("stilyagi_markdown_extraction_documents_total").increment(1);
}

/// Emit logs and metrics summarizing a completed extraction, including any
/// recoverable anomalies surfaced through the IR `errors` list.
pub(super) fn record_extraction_outcome(document: &IrDocument) {
    let recovery_error_count = recovery_error_count(&document.errors);
    let directive_error_count = document.errors.len().saturating_sub(recovery_error_count);
    if recovery_error_count > 0 {
        metrics::counter!("stilyagi_markdown_extraction_recovery_errors_total")
            .increment(recovery_error_count as u64);
        tracing::warn!(
            recovery_error_count,
            "markdown extraction recovered from parse anomalies"
        );
    }
    tracing::debug!(
        node_count = document.nodes.len(),
        region_count = document.regions.len(),
        suppression_count = document.suppressions.len(),
        directive_error_count,
        "markdown extraction completed"
    );
}

/// Count extraction errors excluding authored-directive diagnostics.
///
/// A directive a human wrote incorrectly describes their source, not degraded
/// extraction, so it must not inflate the recovery counter.
fn recovery_error_count(errors: &[IrError]) -> usize {
    errors
        .iter()
        .filter(|error| !AUTHORED_DIRECTIVE_ERROR_CODES.contains(&error.code.as_str()))
        .count()
}

#[cfg(test)]
mod tests {
    //! Tests for authored-directive exclusion from parser recovery metrics.

    use rstest::rstest;
    use stilyagi_ir::{AUTHORED_DIRECTIVE_ERROR_CODES, IrError};

    use super::recovery_error_count;

    fn error(code: &str) -> IrError {
        IrError {
            code: code.to_owned(),
            message: String::new(),
            span: None,
        }
    }

    #[rstest]
    fn authored_only_errors_do_not_count_as_recovery() {
        let errors = AUTHORED_DIRECTIVE_ERROR_CODES
            .iter()
            .map(|code| error(code))
            .collect::<Vec<_>>();

        assert_eq!(
            recovery_error_count(&errors),
            0,
            "authored directive errors describe the source, not degraded extraction"
        );
    }

    #[rstest]
    fn extraction_anomalies_count_as_recovery() {
        let errors = [error("markdown-parse-recovery")];

        assert_eq!(
            recovery_error_count(&errors),
            1,
            "an extractor anomaly must count as one recovery error"
        );
    }

    #[rstest]
    fn mixed_errors_count_only_extraction_anomalies() {
        let errors = [
            error("suppression-blanket-forbidden"),
            error("markdown-parse-recovery"),
        ];

        assert_eq!(
            recovery_error_count(&errors),
            1,
            "only the non-directive error must count as recovery"
        );
    }
}
