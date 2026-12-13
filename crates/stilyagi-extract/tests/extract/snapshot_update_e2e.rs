//! End-to-end coverage for the `make update-snapshots` target itself.
//!
//! The target is deliberately absent from `test` and CI, so nothing else would
//! notice if it stopped reaching one of the two snapshot-bearing crates. This
//! driver stages a stale snapshot for each crate in an isolated scratch root,
//! runs the real recipe with real Cargo, and checks that both probes
//! regenerated their staged snapshot and that the next ordinary run passes.
//!
//! Recursion is the hazard: the driver runs inside the suite the recipe
//! invokes. The recipe receives `SNAPSHOT_UPDATE_ARGS`, which narrows the run
//! to the two ignored lib probes, so the target cannot select this integration
//! test again. A developer's real `make update-snapshots` does run this driver,
//! and its own narrowed run then completes normally beside it.
//!
//! The probes assert against the repository's untracked `target/tmp`
//! directory, so no tracked snapshot is touched. The nested Cargo runs inherit
//! this process's environment, including any `RUSTFLAGS` and
//! `CARGO_TARGET_DIR`, so they reuse the parent build instead of starting a
//! parallel one.
//!
//! The probes derive their snapshot directory from a compiled-in path, so each
//! run addresses the same files and cannot be redirected to a private root
//! without an environment override the probes deliberately never read. One
//! driver therefore takes an exclusive cross-process lock over the staged root
//! for the whole reset-stage-run-read sequence, and the next waits for it. The
//! staged root is removed before the lock is released, so a later run never
//! inherits a half-written tree.
//!
//! The driver is Unix-only: it drives the repository's `make` recipe and its
//! cross-process guard is a POSIX advisory lock. The parent module declares it
//! under `cfg(unix)`, so nothing here needs a second platform story.

use std::{error::Error, path::Path, process::Output};

#[path = "snapshot_update_staging.rs"]
mod staging;

use cap_std::{ambient_authority, fs::Dir};
use rstest::rstest;
use staging::StagedProbeRoot;
use stilyagi_test_support::{
    repository_root,
    snapshot_update::{
        EXTRACT_PROBE_ACCEPTED,
        EXTRACT_PROBE_DIR,
        EXTRACT_PROBE_SNAPSHOT,
        PYEXT_PROBE_ACCEPTED,
        PYEXT_PROBE_DIR,
        PYEXT_PROBE_SNAPSHOT,
        SNAPSHOT_PROBE_FILTER,
        SNAPSHOT_PROBE_STALE,
    },
};

use super::test_utils::child_report;

/// Fallible driver step, propagated to the test body with `?`.
type TestResult<T = ()> = Result<T, Box<dyn Error>>;

/// One crate's staged probe: where it lives and what it must produce.
#[derive(Clone, Copy)]
struct StagedProbe {
    directory: &'static str,
    snapshot: &'static str,
    accepted: &'static str,
}

/// The two staged probes, in the order the driver stages and reads them.
const STAGED_PROBES: [StagedProbe; 2] = [
    StagedProbe {
        directory: EXTRACT_PROBE_DIR,
        snapshot: EXTRACT_PROBE_SNAPSHOT,
        accepted: EXTRACT_PROBE_ACCEPTED,
    },
    StagedProbe {
        directory: PYEXT_PROBE_DIR,
        snapshot: PYEXT_PROBE_SNAPSHOT,
        accepted: PYEXT_PROBE_ACCEPTED,
    },
];

/// Render the stale snapshot file `insta` must replace.
fn stale_snapshot(snapshot: &str) -> String {
    format!("---\nsource: {snapshot}.rs\n---\n{SNAPSHOT_PROBE_STALE}\n")
}

/// Run both probes through Cargo without insta's update mode.
fn run_probes() -> TestResult<Output> { run_probes_mode(MismatchProbe::FailFast) }

/// Which probe-failure behaviour a [`run_probes`] phase needs.
#[derive(Clone, Copy)]
enum MismatchProbe {
    /// Stop at the first failing test, as a default `cargo test` does.
    FailFast,
    /// Run every probe even after one fails, so both crates report a mismatch.
    NoFailFast,
}

/// Run both probes through Cargo without insta's update mode.
fn run_probes_mode(mode: MismatchProbe) -> TestResult<Output> {
    let mut command = std::process::Command::new("cargo");
    command
        .arg("test")
        .arg("--lib")
        .args(["-p", "stilyagi-extract", "-p", "stilyagi-pyext"]);
    if let MismatchProbe::NoFailFast = mode {
        command.arg("--no-fail-fast");
    }
    command
        .arg("--")
        .args(["--ignored", SNAPSHOT_PROBE_FILTER])
        .current_dir(repository_root()?);
    remove_insta_overrides(&mut command);
    Ok(command.output()?)
}

/// Run the real `make update-snapshots` recipe, narrowed to the probes.
fn run_update_target() -> TestResult<Output> {
    let mut command = std::process::Command::new("make");
    command
        .arg("-s")
        .arg("update-snapshots")
        .arg(format!(
            "SNAPSHOT_UPDATE_ARGS=--lib -- --ignored {SNAPSHOT_PROBE_FILTER}"
        ))
        .current_dir(repository_root()?);
    remove_insta_overrides(&mut command);
    Ok(command.output()?)
}

/// Strip insta's ambient overrides so each phase chooses its own mode.
fn remove_insta_overrides(command: &mut std::process::Command) {
    command
        .env_remove("INSTA_UPDATE")
        .env_remove("INSTA_FORCE_PASS")
        .env_remove("INSTA_OUTPUT");
}

/// Return a staged snapshot's text.
fn staged_snapshot_text(root: &Path, directory: &str, snapshot: &str) -> TestResult<String> {
    let staged = Dir::open_ambient_dir(root, ambient_authority())?;
    Ok(staged.read_to_string(Path::new(directory).join(format!("{snapshot}.snap")))?)
}

/// Return both crates' staged snapshot texts, in staging order.
fn staged_snapshot_texts(root: &Path) -> TestResult<Vec<String>> {
    STAGED_PROBES
        .iter()
        .map(|probe| staged_snapshot_text(root, probe.directory, probe.snapshot))
        .collect()
}

/// Facts one driver run produces, asserted by the test afterwards.
struct SnapshotUpdateEvidence {
    /// Ordinary run against the staged stale snapshots, with failures not
    /// stopping the run, so both crates' probes report their own mismatch.
    mismatch: Output,
    /// Snapshot texts read after the mismatch run.
    stale_snapshots: Vec<String>,
    /// The `make update-snapshots` run.
    update: Output,
    /// Snapshot texts read after the update run.
    regenerated_snapshots: Vec<String>,
    /// Ordinary run after the snapshots were regenerated.
    accepted: Output,
}

/// Run the three driver phases and collect what they produced.
///
/// Kept free of assertions so the failure reporting can live in plain
/// functions: a function that returns `Result` must report a problem by
/// returning it, and an assertion there would panic past the caller's `?`.
fn run_snapshot_update_phases() -> TestResult<SnapshotUpdateEvidence> {
    let staged = StagedProbeRoot::create()?;
    let mismatch = run_probes_mode(MismatchProbe::NoFailFast)?;
    let stale_snapshots = staged_snapshot_texts(staged.root())?;
    let update = run_update_target()?;
    let regenerated_snapshots = staged_snapshot_texts(staged.root())?;
    let accepted = run_probes()?;
    let evidence = SnapshotUpdateEvidence {
        mismatch,
        stale_snapshots,
        update,
        regenerated_snapshots,
        accepted,
    };
    // Remove the staged root while the lock is still held, so the next driver
    // starts from an absent tree rather than from this one's leftovers.
    drop(staged);
    Ok(evidence)
}

/// Assert the stale snapshots failed the ordinary run and stayed untouched.
///
/// A nonzero exit alone would also be produced by a build error, so the report
/// must also report each crate's probe as a snapshot-assertion failure. A
/// pending `.snap.new` is not usable evidence: insta's default `auto` mode
/// writes one locally but resolves to no-update under `CI`, so the file is
/// absent on the hosted runner. A bare name match is not usable either: insta
/// prints the name before it writes the pending snapshot and before it raises
/// the assertion, so a write error would print the name without the failure.
/// Matching insta's `snapshot assertion for '<name>' failed` line proves the
/// assertion itself ran, and does so in both modes. The mismatch run keeps going
/// after a failure (`--no-fail-fast`), so both crates' probes report. Every
/// staged file must also keep its stale bytes, proving the run neither rewrote
/// nor deleted it.
fn assert_stale_run_failed(evidence: &SnapshotUpdateEvidence) {
    assert!(
        !evidence.mismatch.status.success(),
        "expected the stale snapshots to fail an ordinary run:\n{}",
        child_report(&evidence.mismatch)
    );
    let report = child_report(&evidence.mismatch);
    for (probe, staged) in STAGED_PROBES.iter().zip(&evidence.stale_snapshots) {
        assert_eq!(
            staged,
            &stale_snapshot(probe.snapshot),
            "a failing probe must leave {}'s snapshot byte-identical, got:\n{staged}",
            probe.directory
        );
        let failure = format!("snapshot assertion for '{}' failed", probe.snapshot);
        assert!(
            report.contains(&failure),
            "the mismatch run must report {}'s `{failure}`:\n{report}",
            probe.directory
        );
    }
}

/// Assert the target succeeded and rewrote both staged snapshots.
fn assert_target_regenerated_snapshots(evidence: &SnapshotUpdateEvidence) {
    assert!(
        evidence.update.status.success(),
        "expected make update-snapshots to succeed:\n{}",
        child_report(&evidence.update)
    );
    for (probe, staged) in STAGED_PROBES.iter().zip(&evidence.regenerated_snapshots) {
        assert!(
            staged.contains(probe.accepted) && !staged.contains(SNAPSHOT_PROBE_STALE),
            "the target must regenerate {}'s snapshot, got:\n{staged}",
            probe.directory
        );
    }
}

/// Assert the regenerated snapshots pass an ordinary run.
fn assert_probes_pass_after_update(evidence: &SnapshotUpdateEvidence) {
    assert!(
        evidence.accepted.status.success(),
        "expected the regenerated snapshots to pass an ordinary run:\n{}",
        child_report(&evidence.accepted)
    );
}

/// The target must regenerate a stale snapshot for both crates with real Cargo.
#[rstest]
fn make_update_snapshots_regenerates_stale_snapshots_for_both_crates() -> TestResult {
    let evidence = run_snapshot_update_phases()?;
    assert_stale_run_failed(&evidence);
    assert_target_regenerated_snapshots(&evidence);
    assert_probes_pass_after_update(&evidence);
    Ok(())
}
