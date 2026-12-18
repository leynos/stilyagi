//! Tests for Markdown extraction observability.
//!
//! The harness installs a thread-scoped `tracing` subscriber and a local
//! `metrics` recorder, so assertions observe only the work performed by the
//! test body and never claim process-global state. Splitting the counters and
//! the outcome assertions into child modules keeps each file within the size
//! budget.

mod fatal_errors;
mod harness;
mod outcomes;
mod skip_paths;
