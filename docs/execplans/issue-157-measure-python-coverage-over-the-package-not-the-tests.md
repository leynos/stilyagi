# Measure Python coverage over the package, not the tests

This ExecPlan (execution plan) is a living document. The sections `Constraints`,
`Tolerances`, `Risks`, `Progress`, `Surprises & discoveries`, `Decision log`,
`Outcomes & retrospective`, `Conformance basis`, and `Verification plan` must
be kept up to date as work proceeds.

Status: IN PROGRESS (hosted CI is the test-gate authority)

Branch: `issue-157-measure-python-coverage-over-the-package-not-the-tests`

Roadmap item: none. This closes issue 157.

## Purpose / big picture

The repository's Python coverage gate has two lanes.
`.github/workflows/smoke.yml` measures a pull request and fails it when
coverage falls below the stored baseline; `.github/workflows/coverage-main.yml`
measures a push to `main` and writes that baseline. Both call the
`generate-coverage` composite action in `leynos/shared-actions`.

Until this change neither lane passed `python-source`, so SlipCover ran with no
source filter and measured every file it imported — `tests/` included. The df12
lint requires multi-line assertion messages, and a message line reads as
uncovered until its assertion fails. A pull request that adds tests and touches
no product code therefore lowered the measured total: pull request 136 measured
91.72% against a 93.08% baseline for exactly that reason, and passed only once
it added product-path tests as well.

After this change both lanes pass `python-source: python/stilyagi`. SlipCover
then measures the shipped package alone, so the figure moves with the package
rather than with the test corpus, and a test-heavy pull request can no longer
lower the ratchet. The cost is a one-off move of the baseline: test lines stop
counting, so the first report measured under the new scope is not comparable
with the baseline written under the old one.

The observable outcome is that `make all` passes, that
`tests/test_suite_runs_once.py` fails if either lane drops the scope or if the
two lanes' measured inputs diverge, and that the first `coverage-main.yml` run
on `main` after merge writes the new baseline.

## Constraints

- `python/stilyagi` is the only Python source tree. `tests/` and `scripts/` are
  not part of the measured package.
- Both lanes must carry the same `python-source`. A difference makes the
  ratchet compare two measurements rather than two commits.
- The coverage action stays pinned at
  `6f53870bc36cfac0c0c9893daaee77a5eb4327f4`; that revision already declares the
  `python-source` input and passes it unchanged as one `--source` argument.
- The CodeScene upload, its token-plus-main-ref guard, the `codescene`
  environment and the non-cancelling concurrency group in `coverage-main.yml`
  are unchanged. CV-005 still holds: no CodeScene action or token reaches a
  pull-request workflow.
- `smoke.yml` keeps `if: github.event_name == 'pull_request'`,
  `with-ratchet: 'true'` and `publish-artefact: 'false'`.
- `tests/test_suite_runs_once.py` stays under 400 lines, which is the
  repository's file-size limit in `AGENTS.md`.
- No workflow input may be loosened to make the ratchet pass. If the ratchet
  fails only because the scope moved, report the figures and leave the baseline
  decision to the maintainer.
- Documentation is en-GB-oxendict, wrapped at 80 columns.

## Tolerances (exception triggers)

- Files: escalate above 6 changed non-ExecPlan files. The change touches 4.
- Code and configuration: escalate above 200 net lines across the workflow and
  test changes. The change is 143 added and 10 removed, so 133 net.
- Documentation: escalate above 120 net lines in `docs/`. The change is 48
  added and 7 removed, so 41 net.
- Gates: a gate that fails for a reason outside these files is escalated
  rather than worked around. A gate that fails only because the ratchet now
  measures a narrower scope is reported, not patched.
- Verification: if the new contract test passes but does not fail when the
  scope is removed, the test is wrong and the milestone is not complete.

## Risks

- **The baseline moves once.** The first pull request measured after the merge
  may compare against the old, wider baseline until a push-triggered
  `coverage-main.yml` run lands on `main`. An automerged change fires no push
  event and a `workflow_dispatch` hands over no figure, because the hand-over
  step requires a push, so only the next push settles the baseline. The pull
  request states this.
- **The action's validation rejects a bad scope.** `run_python.py` refuses an
  empty entry, an entry with surrounding whitespace, and an entry that resolves
  outside the repository. `python/stilyagi` satisfies all three, and the new
  test checks the directory exists so a rename fails locally rather than in CI.
- **A third coverage lane escapes the parity rule.** The reading is driven by a
  file-name list, so a new workflow could invoke the action and be unexamined.
  `test_every_coverage_lane_is_named` refuses that.

## Progress

- [x] Confirm the pinned action revision declares `python-source` and passes it
      through unchanged.
- [x] Add `python-source: python/stilyagi` to `smoke.yml` and
      `coverage-main.yml`, with comments explaining the scope and the lane
      parity.
- [x] Extend the step comments and the `coverage-main.yml` header to name the
      source scope among the inputs that must match.
- [x] Extract `_coverage_inputs()` in `tests/test_suite_runs_once.py` and reuse
      it in the existing nextest test.
- [x] Add `test_coverage_lanes_measure_the_same_scope` and
      `test_every_coverage_lane_is_named`.
- [x] Verify each new assertion fails on the defect it claims to catch.
- [x] Document the matching scope, the excluded test files and the one-off
      baseline move in `docs/developers-guide.md` §6g.
- [x] Document the contract test in "The workflow readers".
- [x] `make test-workflow-contracts` passes, with `.github/cv005.toml`
      unchanged.
- [x] `make check-fmt` passes on the corrected tip (520 files formatted, 86
      Markdown files unchanged).
- [x] `make typecheck` passes (`All checks passed!`, ty 0.0.74).
- [x] `make lint` passes in full. Ruff, Interrogate at 100%, Pylint 10.00/10 and
      the df12 plugin 10.00/10, Skylos and the duplication gate all passed;
      `cargo doc` and `cargo clippy` were clean; Whitaker reported no findings;
      and yamllint and actionlint closed the gate with no errors.
- [x] `make markdownlint` passes: the spelling gate rewrote no `typos.toml`,
      and 87 Markdown files linted with no issues.
- [x] `make nixie` passes; every Mermaid diagram validates.
- [x] Clear the CodeScene advisory finding: the scope test was split into
      `_assert_lane_scope`, `_assert_scope_entry_is_usable`, `_measured_inputs`
      and `_measured_differences`, and CodeScene now passes (10.00).
- [ ] `make test` is **not** green locally. It ran 378 tests: 375 passed and
      two compile-bound tests timed out (`snapshot_update_e2e` at its 180 s
      default, `stilyagi-ir::ui` at its 1500 s trybuild budget), so `make`
      exited before the doctests and the two pytest passes. **Hosted CI ran the
      same target and passed**: `lint-test` on `113889fd` concluded `success`
      with every step green, including "Generate coverage", the step that
      consumes this change's `python-source`. The two timeout incidents, and
      the separate standalone Python run's five subprocess timeouts, are
      recorded under "Surprises & discoveries".
- [x] Push, open a draft pull request, and take it to equilibrium.

## Surprises & discoveries

- The hosted `lint-test` job on pull request 358 passed every step that runs
  before coverage — the CV-005 contracts, formatting, Markdown, spelling,
  Mermaid, typecheck, the full lint and dead-code detection, the dead-code and
  duplication gates, and the doctests — and then entered "Generate coverage",
  the step that consumes `python-source`. That is the first execution of the
  change's own subject on CI, and the local `make test` timeouts above never
  reached it.

- CodeScene's first verdict on the new test was an advisory "Complex Method"
  finding, dropping `tests/test_suite_runs_once.py` from 10.00 to 9.69 and
  failing the quality gate. The method held three separable rules, so it was
  decomposed rather than suppressed, and the re-run passes at 10.00.
  Suppression would have cleared the badge without removing the complexity,
  which is the gaming the repository forbids.

- The plan named `publish-artefact` as the sole input allowed to differ between
  the lanes. The tree has three: the publisher also sets
  `publish-baseline: never` and `baseline-artefact-name`, because its cache
  store is not the one the pull-request lanes read. The contract names all
  three in `LANE_SPECIFIC_INPUTS` rather than asserting a set that would fail
  on the publisher it describes.
- `coverage-main.yml` carries a third coverage-invoking step, `coverage-warmup`,
  which is `build-only: 'true'`. It measures nothing, so the reading skips it;
  a parity comparison that counted it would compare a compile against a
  measurement.
- The repository had no `.venv` in this worktree, and a bare `uv venv` selects
  Python 3.15, which fails the cp314 wheel snapshot. The venv was recreated with
  `UV_PYTHON=3.14` and dev dependencies synced with `--inexact`.
- `test_lint_policy_behaviour.py::test_rustdoc_rejects_a_broken_link_under_the_default_flags`
  failed with `cargo ('doc', ...) timed out after 240 s` while the host had
  around 400 compile-admission waiters and roughly 500 compiler processes. It
  builds scratch crates and touches no file this change edits, so the failure
  is compile-queue pressure rather than a regression. The serial `make all` run
  is the authoritative reading of it.
- A standalone `pytest -n auto` run of the whole Python suite gave 2,498
  passed, 3 failed and 2 errors. Every one of the five is a subprocess timeout
  in a test that compiles a throwaway crate or a wheel: the two
  `test_clippy_rejects_each_enabled_lint` cases, the rustdoc case above, and
  the two `test_maturin_build.py` cases, whose own budget is
  `_SUBPROCESS_TIMEOUT_SECONDS = 1200`. Re-running one failing clippy case on
  its own reproduced the cause verbatim —
  `cargo ('clippy', '--bin', 'environment_seam') timed out after 240 s` — while
  its sibling case passed in the same run, which a code defect could not
  produce. None of these tests reads a workflow file, the coverage contract or
  any Markdown; the change cannot reach them, so they are recorded as
  contention rather than regressions.
- `make test`'s nextest stage reported 377 of 378 passing and one timeout:
  `stilyagi-extract::extract_integration snapshot_update_e2e::make_update_snapshots_regenerates_stale_snapshots_for_both_crates`,
  terminated at `slow-timeout` 180 s. That test drives `make update-snapshots`
  against two scratch crates with real Cargo and then runs an ordinary test
  pass, so it performs three compilations. `.config/nextest.toml` raises the
  180 s default to 1500 s only for the two trybuild binaries, because those are
  the only tests its authors expected to spend their time in Cargo. Under this
  host's admission queue the snapshot-update test crosses the default as well,
  which the configuration does not anticipate. Re-running it alone reproduced
  the 180 s `TIMEOUT` exactly, so the budget, not the test, is what this host
  defeats. The same test ran and passed in CI: the `lint-test` job of Smoke run
  `49897179340` on branch `issue-237` executed
  `make_update_snapshots_regenerates_stale_snapshots_for_both_crates` and the
  run is green, on CI hardware where the queue is one job's own compile. The
  change touches no Rust file and no snapshot, so neither the target nor its
  probes can be affected by it.
- A terminated gate can leave a working grandchild behind. The first `make lint`
  was SIGTERMed inside `lint-whitaker` at 20:43; the `cargo-dylint` it had
  started at 20:18 survived, kept compiling through compile admission, and held
  the worktree's `target/debug/.cargo-lock`. The retry therefore reached its
  own Whitaker step and then sat on
  `Blocking waiting for file lock on build directory` for many minutes. The
  orphan was making real progress (its `rustc` children cycled through
  admission), so killing it would only have discarded the compile; the retry
  joins it, and both finish from the same cache entries. A future operator
  seeing that line should check whether a `cargo-dylint` or `cargo check` from
  an earlier run is still alive before concluding the gate is wedged.
- The measured figures were taken from the report of the last successful
  `coverage-main.yml` run before this branch, run `49157025416` on `7aeb6106`,
  which is this branch's base. That run's log states
  `Coverage command: format=cobertura, source scope=default` and reports
  `GC_PYTHON_PERCENT: 92.34`. Its `coverage` artefact holds the Cobertura XML
  the figure came from, so the change can be quantified rather than estimated:
  summing `//class/lines/line` the way the action's
  `get_line_coverage_percent_from_cobertura` does gives 41104/44516 =
  **92.34%** over every measured file. Restricting the same report to
  `python/stilyagi/` gives **96.48%** (7322/7589) — an over-estimate, for the
  reason recorded below it. The difference is the point of the issue: `tests/`
  alone contributes 28621/31303 = 91.43% and `scripts/` 689/777 = 88.67% of the
  old denominator, both below the package, so both pulled the total down, and a
  test-heavy pull request moved the figure because its test lines entered that
  denominator.
- The 96.48% estimate was wrong, and the hosted run shows why. It was the
  report's `python/stilyagi/` subset rather than a fresh slipcover run under
  `--source`, and I assumed the two agreed because the tests import the whole
  package. They do not: slipcover with `--source` also pins package modules the
  tests never import, which the unfiltered report omits entirely, so the scoped
  denominator is larger and the percentage lower.
- The authoritative figure comes from the pull-request lane, whose coverage
  step logged `python-source: python/stilyagi` and
  `Coverage command: format=cobertura, source scope=configured`. Its ratchet
  compared **93.94%** for Python against a **92.88%** baseline, and separately
  92.28% for Rust against 91.48%. So the scope change measures the package at
  93.94%, about one point above the old wide baseline rather than the four the
  subset suggested, and the ratchet passes and advances it by one run. The
  narrower scope is a smaller numerical move than the estimate, but it is the
  move the issue asked for: the figure now moves with the package, and `tests/`
  lines no longer enter it.
- The narrower scope cannot fail the ratchet. `ratchet_coverage.py` compares
  within a symmetric ±1.0 percentage-point dead-band: it fails only when the
  current figure is more than one point *below* the baseline, and advances the
  baseline when the figure is more than one point above. The scoped figure is
  about four points higher than the old baseline, so both the pull-request lane
  and the publisher pass and the publisher advances the baseline on its first
  run. This is why the plan's "if the ratchet fails only because of the scope
  change" arm is not reachable by this change; it stays in the pull request as
  the standing instruction rather than as a forecast.

## Decision log

- **Scope value `python/stilyagi` rather than a list.** The package is one
  directory. A list would invite drift between the lanes, which is the defect
  the contract test exists to catch.
- **Allow `publish-baseline` and `baseline-artefact-name` to differ.** Both
  decide where the baseline goes, not what is measured. Excluding them keeps
  the parity assertion about the measurement, and keeping them out of
  `LANE_SPECIFIC_INPUTS` would force a contract that fails on the correct tree.
- **Add a lane-enumeration test.** A parity rule that reads two named files
  proves nothing about a third, and the failure would be silent.
- **Do not touch `.github/cv005.toml`.** No CodeScene action or token reaches a
  pull-request workflow, so the repository's only CV-005 parameter is unchanged.

## Outcomes & retrospective

Both lanes now carry `python-source: python/stilyagi`, the contract test
refuses either lane dropping it or the two lanes diverging, and §6g records the
scope, the excluded test files and the one-off baseline move. The change is
delivered as draft pull request 358.

The scope change measures the package at 93.94%, against a Python baseline of
92.88% recorded under the old, wider scope. That is a rise of about one point —
the ratchet's own dead-band — so the pull-request lane passed on measurement
and the first push-triggered publisher run advances the baseline. An earlier
estimate in this plan said 96.48%; that was the report's package subset, which
omits package modules no test imports, and the hosted run corrected it.

The tree was merged as pull request 358, landing on `main` as `fbe26957`. The
post-merge `coverage-main.yml` run on that commit is the one that writes the
new baseline; a later reader can confirm it from that run's
`publish-coverage-baseline` job.

**What cost the most time was not the change.** Every gate but `make test`
passed locally, and hosted CI supplies the test verdict; but the host ran
between 300 and 600 queued compiler requests for hours, and five scratch-crate
or wheel-building tests crossed subprocess timeouts that CI passes easily — one
of them, the snapshot-update end-to-end test, reproduces its 180 s timeout even
alone, because nextest's budget does not anticipate a queue this deep. The
lesson for the next operator: separate the budget from the code by re-running
the single test, and check the same test's result in a green CI run, before
recording a timeout as a defect.

## Conformance basis

- Issue 157, "Measure Python coverage over the package, not the tests".
- `leynos/shared-actions` at `6f53870b`, `.github/actions/generate-coverage`
  inputs `python-source`, `publish-baseline` and `baseline-artefact-name`, and
  `scripts/run_python.py`'s `_resolve_python_source` validation.
- `docs/developers-guide.md` §6g, "CodeScene coverage belongs to main", which
  states the lane-parity rule this change extends.
- Estate rule `main-owned-codescene-coverage`, held by
  `make test-workflow-contracts`.
- Trace: issue 157 → `python-source` input → both lanes → `_coverage_inputs()`
  → `test_coverage_lanes_measure_the_same_scope` → §6g prose.

## Verification plan

The change introduces one invariant with two halves, and one axiom.

Invariant: the two coverage lanes present an identical measurement selection.
The half that this change adds is that both name `python/stilyagi` as the
Python scope; the other half is that every other input deciding what is
measured agrees.

Axiom: SlipCover's `--source` restricts the measured file set, and the pinned
action passes the input value to it unchanged. That is a third-party interface,
verified by reading the pinned revision rather than by a test here. The
repository-owned logic built on it — the value both lanes carry, and its
existence on disk — is verified by the contract test.

- `test_coverage_lanes_measure_the_same_scope` asserts a non-empty scope on
  each lane, that both equal `python/stilyagi`, that each comma-separated entry
  names a directory under the repository root, and that every input outside
  `LANE_SPECIFIC_INPUTS` agrees.
- Non-vacuity: the test was run against three seeded faults and failed each
  time for the intended reason. Widening one lane's scope to
  `python/stilyagi,tests` failed the equality assertion; deleting the scope from
  `smoke.yml` failed the non-empty assertion; changing `use-cargo-nextest` on
  one lane failed the measured-input comparison.
- `test_every_coverage_lane_is_named` asserts the set of workflows invoking the
  coverage action equals `COVERAGE_LANES`.
- `make all` runs the format check, typecheck, lint, the Rust and Python suites,
  Markdown lint and Mermaid validation. `make test-workflow-contracts` holds
  CV-005 and is expected to pass unchanged.
- The runtime half — that the publisher writes a narrower baseline — is
  observable only in the first `coverage-main.yml` run on `main` after merge.
  No pre-merge test establishes it.

## Revision note

Initial version, written after the workflow, test and documentation changes
were in place and their gates had not yet run.

Second revision, after the gates ran. It records the measured coverage figures
from the last main report, the CodeScene advisory finding and its
decomposition, the local `make test` timeouts and why they are contention
rather than regressions, and two corrections from a CodeRabbit review: that
only a push refreshes the ratchet baseline, never a dispatch, and that the gate
record must not call `make test` green when only hosted CI supplies that
verdict.
