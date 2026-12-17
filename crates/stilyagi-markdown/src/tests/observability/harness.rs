//! Thread-scoped tracing and metrics capture for observability tests.
//!
//! Both capture mechanisms are scoped to the calling thread for the duration
//! of one closure. The Markdown crate must never install a process-global
//! subscriber or recorder, so the tests use exactly the host-owned scoping
//! that a real application would, and assertions see only their own events.

use std::{
    collections::BTreeMap,
    io,
    sync::{Arc, Mutex},
};

use metrics::{Counter, Gauge, Histogram, Key, KeyName, Metadata, Recorder, SharedString, Unit};
use tracing_subscriber::fmt;

/// Shared counter storage for the local metrics recorder.
type CounterStore = Arc<Mutex<BTreeMap<String, u64>>>;

/// A local `metrics` recorder that keeps counter totals in memory.
#[derive(Clone, Default)]
struct RecordingMetrics {
    /// Counter totals keyed by metric name and rendered labels.
    counters: CounterStore,
}

impl RecordingMetrics {
    /// Return a snapshot of the recorded counter totals.
    fn snapshot(&self) -> BTreeMap<String, u64> {
        match self.counters.lock() {
            Ok(counters) => counters.clone(),
            Err(poisoned) => poisoned.into_inner().clone(),
        }
    }
}

/// One counter handle registered by [`RecordingMetrics`].
struct RecordingCounter {
    /// Rendered metric name and labels.
    key: String,
    /// Shared counter storage.
    counters: CounterStore,
}

impl metrics::CounterFn for RecordingCounter {
    fn increment(&self, value: u64) {
        let mut counters = match self.counters.lock() {
            Ok(counters) => counters,
            Err(poisoned) => poisoned.into_inner(),
        };
        let entry = counters.entry(self.key.clone()).or_default();
        *entry = entry.saturating_add(value);
    }

    fn absolute(&self, value: u64) {
        let mut counters = match self.counters.lock() {
            Ok(counters) => counters,
            Err(poisoned) => poisoned.into_inner(),
        };
        counters.insert(self.key.clone(), value);
    }
}

impl Recorder for RecordingMetrics {
    fn describe_counter(&self, _key: KeyName, _unit: Option<Unit>, _description: SharedString) {}

    fn describe_gauge(&self, _key: KeyName, _unit: Option<Unit>, _description: SharedString) {}

    fn describe_histogram(&self, _key: KeyName, _unit: Option<Unit>, _description: SharedString) {}

    fn register_counter(&self, key: &Key, _metadata: &Metadata<'_>) -> Counter {
        Counter::from_arc(Arc::new(RecordingCounter {
            key: metric_key(key),
            counters: Arc::clone(&self.counters),
        }))
    }

    fn register_gauge(&self, _key: &Key, _metadata: &Metadata<'_>) -> Gauge { Gauge::noop() }

    fn register_histogram(&self, _key: &Key, _metadata: &Metadata<'_>) -> Histogram {
        Histogram::noop()
    }
}

/// Return the metric name portion of a rendered key.
fn metric_name(key: &str) -> &str { key.split_once('[').map_or(key, |(name, _labels)| name) }

/// Return the rendered labels of a key as `[a=b,c=d]`, or an empty string.
fn rendered_labels(key: &str) -> &str { key.split_once('[').map_or("", |(_name, labels)| labels) }

/// Render a metric key and its labels into one lookup string.
fn metric_key(key: &Key) -> String {
    let labels = key
        .labels()
        .map(|label| format!("{}={}", label.key(), label.value()))
        .collect::<Vec<_>>()
        .join(",");
    if labels.is_empty() {
        key.name().to_owned()
    } else {
        format!("{}[{labels}]", key.name())
    }
}

/// A thread-scoped buffer that captures formatted `tracing` output.
#[derive(Clone, Default)]
struct CaptureBuffer(Arc<Mutex<Vec<u8>>>);

impl CaptureBuffer {
    /// Return the captured output as UTF-8 text.
    fn contents(&self) -> String {
        let bytes = match self.0.lock() {
            Ok(buffer) => buffer.clone(),
            Err(poisoned) => poisoned.into_inner().clone(),
        };
        String::from_utf8_lossy(&bytes).into_owned()
    }
}

impl io::Write for CaptureBuffer {
    fn write(&mut self, buffer: &[u8]) -> io::Result<usize> {
        let mut guard = match self.0.lock() {
            Ok(guard) => guard,
            Err(poisoned) => poisoned.into_inner(),
        };
        guard.extend_from_slice(buffer);
        Ok(buffer.len())
    }

    fn flush(&mut self) -> io::Result<()> { Ok(()) }
}

impl<'writer> fmt::MakeWriter<'writer> for CaptureBuffer {
    type Writer = Self;

    fn make_writer(&'writer self) -> Self::Writer { self.clone() }
}

/// Observations captured from one thread-scoped run.
pub(super) struct Observation<T> {
    /// Value returned by the observed closure.
    pub(super) value: T,
    /// Formatted `tracing` output.
    events: String,
    /// Recorded counter totals keyed by rendered name and labels.
    counters: BTreeMap<String, u64>,
}

impl<T> Observation<T> {
    /// Return the total for an unlabelled counter, or zero when absent.
    pub(super) fn counter(&self, name: &str) -> u64 {
        self.counters.get(name).copied().unwrap_or(0)
    }

    /// Return the total for counters that carry exactly the supplied labels.
    ///
    /// Values compare for equality rather than as substrings, so `phase=parse`
    /// cannot match a hypothetical `phase=parse_extra` label.
    pub(super) fn labelled_counter(&self, name: &str, labels: &[(&str, &str)]) -> u64 {
        self.counters
            .iter()
            .filter(|(key, _value)| {
                metric_name(key) == name
                    && labels.iter().all(|(label, value)| {
                        rendered_labels(key).contains(&format!("{label}={value}"))
                    })
            })
            .map(|(_key, value)| *value)
            .sum()
    }

    /// Return the rendered counter keys, so a test can prove the label set.
    pub(super) fn counter_keys(&self) -> Vec<&str> {
        self.counters.keys().map(String::as_str).collect()
    }

    /// Return the captured `tracing` output.
    pub(super) fn events(&self) -> &str { &self.events }
}

/// Run `run` with a thread-scoped tracing subscriber and metrics recorder.
pub(super) fn observe<T>(run: impl FnOnce() -> T) -> Observation<T> {
    let recorder = RecordingMetrics::default();
    let buffer = CaptureBuffer::default();
    let subscriber = fmt::Subscriber::builder()
        .with_writer(buffer.clone())
        .with_max_level(tracing::Level::DEBUG)
        .with_ansi(false)
        .finish();

    let (value, events) = metrics::with_local_recorder(&recorder, || {
        tracing::subscriber::with_default(subscriber, || {
            let result = run();
            (result, buffer.contents())
        })
    });

    Observation {
        value,
        events,
        counters: recorder.snapshot(),
    }
}
