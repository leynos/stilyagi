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
fn run_probes() -> TestResult<Output> {
    let mut command = std::process::Command::new("cargo");
    command
        .arg("test")
        .arg("--lib")
        .args(["-p", "stilyagi-extract", "-p", "stilyagi-pyext"])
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
    /// Ordinary run against the staged stale snapshots.
    mismatch: Output,
    /// Snapshot texts read after the mismatch run.
    stale_snapshots: Vec<String>,
    /// Whether insta left a pending `.snap.new` for each staged probe, captured
    /// straight after the mismatch run: a later passing run cleans them up.
    stale_pending: Vec<bool>,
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
    let mismatch = run_probes()?;
    let stale_snapshots = staged_snapshot_texts(staged.root())?;
    let stale_pending = pending_snapshots_exist(staged.root());
    let update = run_update_target()?;
    let regenerated_snapshots = staged_snapshot_texts(staged.root())?;
    let accepted = run_probes()?;
    let evidence = SnapshotUpdateEvidence {
        mismatch,
        stale_snapshots,
        stale_pending,
        update,
        regenerated_snapshots,
        accepted,
    };
    // Remove the staged root while the lock is still held, so the next driver
    // starts from an absent tree rather than from this one's leftovers.
    drop(staged);
    Ok(evidence)
}

/// Report, per staged probe, whether insta wrote its pending `.snap.new`.
///
/// insta writes the pending file when a snapshot assertion fails and deletes it
/// once the snapshot passes again, so it must be read immediately after the
/// mismatch run.
fn pending_snapshots_exist(root: &Path) -> Vec<bool> {
    STAGED_PROBES
        .iter()
        .map(|probe| {
            root.join(probe.directory)
                .join(format!("{}.snap.new", probe.snapshot))
                .is_file()
        })
        .collect()
}

/// Assert the stale snapshots failed the ordinary run and stayed untouched.
///
/// A nonzero exit alone would also be produced by a build error, so this also
/// proves the failure was a snapshot assertion: insta writes a `.snap.new`
/// beside a failing snapshot, and at least one must exist. insta stops the
/// process on its first snapshot failure, and the extract probe runs first, so
/// the pyext probe never executes in this phase; the update phase below is what
/// proves the target reaches both crates. Asserting one pending file rather
/// than one per crate matches that stop-on-first-failure behaviour. Each staged
/// file must also keep its stale bytes, which proves the failing run neither
/// rewrote it nor deleted it.
fn assert_stale_run_failed(evidence: &SnapshotUpdateEvidence) {
    assert!(
        !evidence.mismatch.status.success(),
        "expected the stale snapshots to fail an ordinary run:\n{}",
        child_report(&evidence.mismatch)
    );
    for (probe, staged) in STAGED_PROBES.iter().zip(&evidence.stale_snapshots) {
        assert_eq!(
            staged,
            &stale_snapshot(probe.snapshot),
            "a failing probe must leave {}'s snapshot byte-identical, got:\n{staged}",
            probe.directory
        );
    }
    assert!(
        evidence.stale_pending.iter().any(|&pending| pending),
        "insta must leave a .snap.new behind the mismatch run, so the failure was a snapshot \
         assertion rather than a build error"
    );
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
