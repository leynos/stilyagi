# Redesign Markdown extraction source identity for IR metadata

This ExecPlan (execution plan) is a living document. The sections `Constraints`,
`Tolerances`, `Risks`, `Progress`, `Surprises & discoveries`, `Decision log`,
`Outcomes & retrospective`, `Conformance basis`, and `Verification plan` must
be kept up to date as work proceeds.

Status: DELIVERED — merged to `main` as
`99f2867175ad14629e3628f52169d8203f67a3a0` on 17 December 2026, with the
post-merge `Smoke` (run 50163652299) and `Coverage (main)` (run 50163652226)
jobs green. The plan records the delivery checkpoint and outcome below; it is
otherwise the document as implemented.

Branch: `issue-23-redesign-markdown-extraction-source-identity-for-ir-metadata`

Roadmap item: none. The work closes GitHub issue 23.

Issue: <https://github.com/leynos/stilyagi/issues/23>

## Purpose / big picture

Stilyagi extracts prose from Markdown, Python docstrings, and Rust doc comments
into a canonical intermediate representation (IR). Each IR document carries a
`document` object naming its source. That object has two optional fields,
`path` and `uri`, and until now the extraction boundary offered only a single
`source_path` argument that was copied into `path` while `uri` stayed `null`.

A caller that has only text — no file — must be able to say so. A caller that
has a stable identifier such as a `urn:` or a package-relative name must be
able to record it. And the command line must not fabricate a source identity:
an unnamed stream piped into `stilyagi check -` is currently recorded in
canonical IR as the literal string `<stdin>`, which looks like a path and is
not one.

After this change a caller can run:

```python
from stilyagi import engine, model

engine.extract_document(
    "# Title",
    model.Syntax.MARKDOWN,
    path="docs/guide.md",
    uri="urn:stilyagi:guide",
)
```

and the returned `document.ir["document"]` carries `path == "docs/guide.md"` and
`uri == "urn:stilyagi:guide"`. Calling the same function with no identity
keywords still records `path is None` and `uri is None`. Running
`stilyagi check -` with no `--stdin-filename` records `path is None` in the IR
it internally builds, while still naming the stream `<stdin>` in diagnostics —
the two are separate concerns and stay separate.

Terms used below. The *extraction boundary* is the pair of Rust functions in
`crates/stilyagi-extract/src/lib.rs` that turn source text into an
`ExtractDocument`. The *bridge* is the PyO3 module `stilyagi._stilyagi_rs`
built from `crates/stilyagi-pyext/src/lib.rs`. *Source identity* is the
caller-supplied `path` and `uri` recorded in IR metadata; it is not a write
target, not a cache key, and not a content hash. The *reported path* is the
name the command line shows the user for a document.

## Constraints

- The IR schema version stays `1.1.0`. No IR field is renamed, added, or
  removed. `path` and `uri` already exist and are already optional.
- The domain layer must not synthesize identity. Production Rust code must
  continue to construct no `<memory>` path or `memory://` URI. `SourceIdentity`
  stays a plain optional pair owned by the caller.
- Source identity must not affect `content_hash`, `line_index`, regions, trees,
  nodes, suppressions, or extraction errors. Two extractions of the same text
  that differ only in identity must agree on all of those.
- Source identity must not affect write authority.
  `python/stilyagi/fix_execution.py` keeps `resolved_path`, `from_stdin`, and
  the original-byte check as the only authority to write. No code path may
  authorize a write from IR identity.
- The existing two-argument native function `extract_document(source, syntax)`
  and its payload shape stay byte-identical in behaviour.
- The path recorded in IR is the *reported* path, never the resolved absolute
  path and never a generated `file://` URI. Unnamed stdin records `None`.
- Repository limits: no source file over 400 lines
  (`AGENTS.md`, "Keep file size manageable"). Every touched module keeps or
  gains a `//!` or module docstring. Rust assertions carry diagnostics; Python
  assertions carry a message. Python docstrings stay at 100% coverage.
- Gate order for this candidate is sequential and single-owner:
  `make check-fmt`, `make typecheck`, `make lint`, `make test`,
  `make markdownlint`, `make nixie`. No gate is parallelized or overlapped.
- No new dependency is required by this change. No Cargo or `pyproject.toml`
  entry changes.
- Completed ExecPlans are historical. This plan is the only ExecPlan file this
  change adds.

If satisfying the objective appears to require violating a constraint, stop and
record the conflict in `Decision log` rather than proceeding.

## Tolerances (exception triggers)

Comparison base is the merge base with `origin/main`, `308045f0`. Counts are
net lines (additions minus deletions) from `git diff --numstat`. This ExecPlan
file is excluded from every count, including the file count.

Budget survey. The change touches a Rust value object (25 lines), two Rust
extraction entry points (291 and 249 lines), the PyO3 bridge (286 lines), three
Rust test modules, five Python modules, roughly nine Python test modules, and
four documentation files. Comparable historical work is the archived session
`eb891e4e` backup commit `821715e9`, which implemented the same feature against
an October base in 26 files for 777 insertions and 76 deletions, and the merged
PR #15 that introduced `SourceIdentity`. The archived attempt is evidence of
scale, not a template: it predates the cache, `dump-ir`, and the current bridge
test layout, so the same feature now touches more call sites and needs its
regression tests rewritten rather than ported. Its 26-file, ~700-line footprint
informs the budgets below. No comparable plan shows repeated budget increases.

- Files: stop and escalate if more than 52 non-ExecPlan files change. Revised
  three times. First from 30 to 36 at the first gate run: the measured count
  was 32, because eleven test modules and one support helper carry the renamed
  keyword and the survey had said "roughly nine". Then to 39 once the 400-line
  rule forced two splits: `ir_identity.rs` was 407 lines so its golden
  snapshots moved to a new `ir_snapshots.rs`, and a cache-path regression test
  was added for the D3a defect. Then to 52 in the review-fix round (D12): two
  new property-test modules, the review-requested user's-guide and RFC edits,
  and the named-placeholder regression tests.
- Code (production Rust, production Python, and tests): stop and escalate
  above 1600 net lines. Revised from 900 in the review-fix round (D12): the
  snapshot split moves 297 lines into `ir_snapshots.rs`, and the hosted
  pre-merge check required generated-input property tests across the extractor,
  bridge, and Python boundaries. Measured 1544 net code lines across 52
  non-ExecPlan files (92 documentation lines) at the revision.
- Configuration: stop and escalate above 24 net lines. Revised once from 0.
  D6 required a reasoned duplication exception in `pyproject.toml` (2 added, 2
  deleted). D7's nextest override was reverted after the rebase, so
  `.config/nextest.toml` is unchanged from `main`. No dependency change.
- Documentation (Markdown under `docs/`, excluding ExecPlan files): stop and
  escalate above 300 net lines. Measured 92 net lines at the revision.
- Interface: stop and escalate if an interface beyond these changes is needed:
  new keyword-only `path` and `uri` on `engine.extract_document` and
  `engine.extract_document_result` and their `engine.extraction` counterparts;
  a new four-argument native export `extract_document_with_source_identity`; a
  new module constant `STDIN_PLACEHOLDER` in `python/stilyagi/cli_io.py`; a new
  private helper in `python/stilyagi/check_execution.py`.
- Dependencies, architecture: stop and escalate on any dependency change or on
  any move of policy into `crates/`.
- Iterations: stop and escalate if a single gate still fails after three
  attempts, or if the same CodeRabbit finding survives two evidence-backed
  rebuttals.
- Ambiguity: stop and present options if the meaning of "identity" or "write
  authority" turns out to admit incompatible readings.

## Risks

- Risk: a caller-visible keyword rename (`source_path` to `path`) breaks
  callers inside the repository that the plan did not enumerate. Severity:
  medium. Likelihood: medium. Mitigation: `grep -rn source_path` across
  `python/`, `tests/`, `scripts/`, and `docs/` before editing, and change every
  call site in the same commit; the package is pre-1.0 with no released
  consumer of the keyword.
- Risk: routing every Python call through the new native export changes the
  bridge error text and breaks a snapshot or an error-contract test. Severity:
  low. Likelihood: medium. Mitigation: the new export reuses the same
  `map_extract_error` and the same payload builder; the invalid-syntax snapshot
  stays pinned, and the error tests exercise both exports.
- Risk: recording `None` for unnamed stdin changes a canonical IR snapshot.
  Severity: low. Likelihood: low. Mitigation: `tests/support/ir_identity.py`
  normalizes `path` and `uri`; any snapshot change must be reviewed against the
  contract rather than accepted with `make update-snapshots`.
- Risk: the cache validates `document.path` against its key's
  `reported_identity` (`python/stilyagi/cache/ir.py`), so an identity mismatch
  turns every lookup into a miss. Severity: medium. Likelihood: low.
  Mitigation: files keep `reported_identity == reported_path`, and stdin
  bypasses persistent storage entirely; the cache tests assert hit/miss counts,
  so a mismatch surfaces as a gate failure rather than silent slowdown.
- Risk: build admission is saturated by other agents, so gates take much longer
  than usual. Severity: low. Likelihood: high. Mitigation: allow generous
  timeouts, never bypass `RUSTC_WRAPPER`, never start a second build.

## Progress

- [x] (2026-12-16 00:00Z) Reconnaissance: read the extraction boundary, the
      bridge, the Python engine adapter, the check pipeline, the cache identity
      contract, the three RFC/guide sections, and the archived attempt.
- [x] (2026-12-16 00:00Z) Drafted this ExecPlan.
- [x] `EP-M1` Rust identity contract written: parameterized identity table over
      all three syntaxes, path-only/URI-only/`urn:` cases, content-hash
      independence case, extended property test, caller-ownership doc comments.
      Gates passed (`make lint`, `make check-fmt`, and hosted `lint-test`).
- [x] `EP-M2` Identity-aware native export and Python `path`/`uri` keywords
      written, with bridge arity/type/error tests, a registration BDD scenario,
      a Python explicit-identity test, and doubled wrapper coverage of unknown
      IR kinds. Gates passed (`make lint`, `make typecheck`, hosted
      `lint-test`).
- [x] `EP-M3` CLI reporting identity written: `SourcedInput.ir_source_path`,
      `STDIN_PLACEHOLDER`, the cache's separate `ir_source_path` field, and
      check-pipeline plus stdin-write-refusal tests. A defect found during this
      milestone is recorded as D3a. Gates passed (`make lint`, `make test` on
      CPython 3.14, hosted `lint-test`).
- [x] `EP-M4` Documentation written: developer's guide, RFC 0001, RFC 0003,
      user's guide, and the documentation index.
- [x] (2026-12-16) `make check-fmt` passed.
- [x] (2026-12-17) `make typecheck` passed, after fixing one real
      `ty` diagnostic: an unguarded `result.document.ir["document"]` subscript
      in a new test.
- [x] (2026-12-17) `make lint` passed with `MAKE_EXIT=0`: clippy, rustdoc,
      Whitaker, Skylos, duplication, ruff, interrogate, both Pylint stages,
      yamllint and actionlint. Three real failures were fixed on the way: four
      clippy findings in the new test code, the duplication family recorded in
      D6, and two `no_unwrap_or_else_panic` sites after the rebase, which
      brought a Whitaker lint this branch predated.
- [x] (2026-12-17) `make test` on the sixth attempt: 395 of 396 tests passed,
      including `stilyagi-ir::ui` (208 s) and `snapshot_update_e2e` (615 s)
      under the since-reverted budgets described in D7. The single failure is
      `stilyagi-pyext::compile_tests::compile_time_ui`, a pre-existing trybuild
      test that exhausted 1500 s waiting on this host's compile queue; it is
      green in `smoke.yml`. Two earlier attempts exposed the venv rebuild to
      3.15t and a transient `/tmp` write failure; the rest were compile-queue
      wait. After the rebase the suite must be re-run without the reverted
      overrides.
- [x] (2026-12-17) Post-rebase `make test`: 394 of 396 Rust tests passed, three
      skipped, and the sole failure was `snapshot_update_e2e` at its restored
      180 s budget after 180.004 s. This is the contention D7 describes, not a
      regression: the same test takes 31 s on the hosted runner. The Python
      suite did not run because nextest failed first, so it was run directly
      against a `.venv` repinned to CPython 3.14.7: **2849 passed**,
      `PYTEST_EXIT=0`. That run includes the `cp314` wheel snapshot, which the
      3.15t venv would have failed.
- [x] (2026-12-17) `make markdownlint` passed (87 files, 0 issues) and
      `make spelling` reported a current `typos.toml`. `make nixie` is not
      applicable: this change adds no Mermaid diagram.
- [x] (2026-12-17) `cs delta main HEAD` reports zero new issues, after three
      CodeScene-driven commits: the BDD helper extraction, the collapse of the
      duplicated snapshot and identity assertions, and the parameterization of
      the five production-IR golden snapshot tests into one `rstest` table whose
      rows carry their reviewed snapshot names explicitly.
- [x] (2026-12-17) Rebased onto `origin/main` (`308045f0`) after `main` gained
      eleven commits. One conflict, in `docs/contents.md`, resolved by keeping
      both sides' ExecPlan entries. The rebase invalidated D7: `main` now holds
      an exactly-one-nextest-override contract, so the scoped e2e override was
      removed and `.config/nextest.toml` restored to `main`'s text.
- [x] (2026-12-17) First CodeRabbit review requested on the rebased tip and
      all nine findings addressed in `de2c76d5`: the stdin predicate now
      records whether a name was supplied (D8), bridge BDD and identity test
      helpers became fallible, a missing identity key is an error rather than
      anonymous identity, the identity tests reuse `ExtractSyntax::ALL` and
      `as_str()`, and three prose points were corrected. After the fix,
      `make lint` passed (`MAKE_EXIT=0`), `make check-fmt` passed, 66 targeted
      Python tests and 147 targeted Rust tests passed, Markdown lint was clean,
      and spelling and Mermaid checks were unchanged.
- [x] (2026-12-17) Rebased branch re-gated: `make lint` and `make check-fmt`
      passed on the rebased tip; the Python suite passed 2849 tests on CPython
      3.14.7. A `make typecheck` run reported success but its log and the
      worktree's `target/` directory were removed by an external sweep before
      they could be inspected, so typecheck on the final head is confirmed by
      the hosted `smoke.yml` run rather than locally.
- [x] (2026-12-17) Hosted `smoke.yml` run 50126822856 on `903c17aa` failed at
      `Check formatting`: `mdtablefix` wanted to reflow the ExecPlan edited in
      the checkpoint commit. The fix is applied locally and the formatting
      check passes.
- [x] (2026-12-17) Second CodeRabbit review requested after that CI run and
      its three findings addressed: diagnostic messages added to the ten doc
      example assertions in `source_identity.rs` and `stilyagi-extract`'s
      `lib.rs`, and the verification model's `R` and `INV-cli-mapping` updated
      to read `stream_has_name` (D8) instead of comparing against the
      placeholder spelling.
- [x] (2026-12-17) Hosted `smoke.yml` run 50132211188 passed on `39eb2e0d`
      with every required job green, and the draft PR #364 was marked ready.
- [x] (2026-12-17) Addressed the hosted CodeRabbit pre-merge checks (D9–D11):
      property tests for arbitrary identity spellings at the extractor, bridge
      and Python engine boundaries; properties for the stdin name mapping; a
      named-placeholder regression at `stdin_check_input`, `SourcedInput`,
      `check_one_file`, and the cache path; user's-guide documentation for the
      `path`/`uri` keywords and the `dump-ir` stdin rule; and the RFC 0003 and
      developer's-guide wording fixes raised in the same review.
- [x] (2026-12-17) Review-fix commit `054b18a0` pushed; hosted `smoke.yml`
      run 50158333197 passed every job (`lint-test` and all six release-smoke
      jobs, including `verify-wheel-install`), and CodeScene and Gecko passed.
- [x] (2026-12-17) CodeRabbit hosted review on `054b18a0` approved after the
      approval request in [issue comment
      7821511527](https://github.com/leynos/stilyagi/pull/364#issuecomment-7821511527).
      The two inline RFC-0003 comments were fixed in `054b18a0` and resolved;
      the four pre-merge rows (one error, three warnings) were dispositioned
      in the same comment and acknowledged by CodeRabbit in [issue comment
      7821566529](https://github.com/leynos/stilyagi/pull/364#issuecomment-7821566529).
- [x] (2026-12-17) PR #364 squash-merged to `main` as
      `99f2867175ad14629e3628f52169d8203f67a3a0`, guarded by
      `--match-head-commit 054b18a0`. Post-merge `Smoke` run 50163652299 and
      `Coverage (main)` run 50163652226 both passed, and issue #23 closed.

## Surprises & discoveries

- Observation: most of issue 23 was already implemented on `main` before this
  session. `SourceIdentity` exists, `extract_document_with_source_identity`
  exists in Rust, the bridge accepts a third positional `source_path`, and
  `check` already passes `reported_path`. Evidence:
  `crates/stilyagi-ir/src/source_identity.rs`,
  `crates/stilyagi-extract/src/lib.rs:169`,
  `crates/stilyagi-pyext/src/lib.rs:60`,
  `python/stilyagi/check_execution.py:250`. Impact: the remaining gap is
  narrower and more precise than the issue text suggests. It is (a) no `uri`
  slot at the bridge or Python surface, (b) no identity-parameter coverage
  across all three syntaxes, (c) unnamed stdin recording the literal
  `"<stdin>"` as a path, and (d) documentation that still describes the older
  single-argument shape. The plan targets exactly these.
- Observation: no production Rust code constructs `<memory>` or
  `memory://stilyagi/markdown`.
  `grep -rn "<memory>\|memory://" crates python tests` returns nothing.
  Evidence: the grep above, at `7aeb6106`. Impact: Task 1's "remove stale
  references" work is a no-op; the plan records that finding instead of
  inventing edits.
- Observation: a stale local branch of exactly this name existed, holding a
  Lody archive backup commit (`821715e9`, "chore: archive backup for session
  eb891e4e") from 2026-12-03. It is not on the remote. Evidence:
  `git branch --list 'issue-23*'`, `git ls-remote --heads`. Impact: it was
  preserved as `archive/session-eb891e4e-issue-23-backup` so the requested
  branch name could be reused without discarding anyone's work. It is read as
  evidence and not merged.
- Observation: local `main` was 36 commits behind `origin/main`, so an early
  `git rebase main` replayed 222 commits and moved the branch sideways.
  Evidence: `git log --oneline main..HEAD` after the rebase. Impact: the branch
  was reset to `7aeb6106` and local `main` was fast-forwarded to `origin/main`.
  Always rebase onto `origin/main`, not `main`, in this cloned worktree.
- Observation: `make build` created its `.venv` as CPython 3.15t rather than the
  repository's 3.14 baseline, because a bare `uv venv` picks the newest
  interpreter. Evidence: the build log reported `Found CPython 3.15t`, and
  `tests/__snapshots__/test_maturin_build.ambr` pins `cp314-cp314-<platform>`.
  Impact: the venv was recreated with `uv venv --python 3.14` and re-synced
  before any gate ran; otherwise `make test` would have failed on the wheel-tag
  snapshot for a reason unrelated to this change.
- Observation: the same trap recurs after any `pyproject.toml` edit. The
  `pyproject.toml` change in D6 made `make test` rebuild `.venv` from scratch,
  and the rebuild again chose CPython 3.15.2+freethreaded. Evidence: the gate
  log line `Using CPython 3.15.2+freethreaded`, and
  `.venv/bin/python --version` after the rebuild. Impact: the run was stopped,
  the venv repinned with `uv venv --python 3.14` and `uv sync --python 3.14`,
  and `make test` restarted. A future edit to `pyproject.toml` must be followed
  by the repin before the next gate.
- Observation: `make typecheck` reached the compiler queue at roughly 470
  waiters and was still queue-bound after an hour. Evidence: the background
  task hit its time limit while `[build-limits] ... waiting for a compile slot`
  lines were still appearing. Impact: the gate was restarted with the longest
  allowed timeout. `build-limits-status` reported `healthy` throughout and the
  queue simply refilled from other agents' work, so this is waiting, not a
  failure.
- Observation: piping a gate into `tail` reports the pipe's exit status, not
  `make`'s. Twice a background `make <gate> | tee ... | tail -N` was reported
  "completed (exit code 0)" while the captured log ended in
  `make: *** [Makefile:NNN: <gate>] Error 1`. Evidence: `make typecheck` and
  `make lint` both did this. Impact: every gate result here is read from the
  log's `make: ***` line and the stage summaries, not from the wrapper's exit
  code. A future run should use `set -o pipefail` or read the log.
- Observation: clippy rejected four constructs in the new test code that the
  test design did not anticipate: `vec!` for a fixed argument table, slice
  indexing for the arity cases, and two helpers that qualify as `const fn`.
  Evidence: `make lint` failed at `lint-clippy` with `clippy::useless-vec`,
  `clippy::indexing-slicing`, and `clippy::missing-const-for-fn`. Impact: the
  fixes use an array with `get(..arity)` and `const fn`; the workspace lint
  table is stricter than the test code first assumed.
- Observation: moving the snapshot tests from `ir_identity.rs` to
  `ir_snapshots.rs` changed insta's auto-generated snapshot filenames, because
  the module path is part of the name. Evidence: six `FAILED` results, each
  reporting a new `.snap.new` file under
  `extract_integration__ir_snapshots__...`. Impact: the six existing snapshots
  were moved with `git mv` to the new names and the pending `.new` files
  deleted, so the reviewed content is preserved rather than regenerated. Two
  Python tests that read these snapshots by path were updated too; their own
  comments already warned that moving the Rust test would break them.
- Observation: `make test` failed with `MAKE_EXIT=2` and exactly two `TIMEOUT`
  results, both compile-bound: `snapshot_update_e2e::...` at its 180 s per-test
  budget and `stilyagi-ir::ui::sha2_0_11_...` at the trybuild 1500 s budget.
  Evidence: the nextest log shows no assertion failure, only those two
  timeouts, and each test spawns its own `cargo`, which then waited in the
  shared compile queue behind 300-450 other requests. Impact: these are
  environment failures, not code defects. The 393 tests that ran all passed.
  Both timed-out tests were then run directly with `cargo test`, which has no
  per-test timeout, and both passed: `snapshot_update_e2e` in 986 s and
  `stilyagi-ir::ui` in 922 s. Those durations, against budgets of 180 s and
  1500 s, are the proof the failures were wait time rather than a defect.
- Observation: one `make test` run failed in `maturin develop` with
  `failed to create file '/tmp/.tmpiRiKcX/stilyagi-...whl': No such file or
  directory`,
  after the Rust build had already finished. Evidence: the log line quoted
  above; `/tmp` was `drwxrwxrwt` with 137 GB free immediately after. Impact: a
  transient temporary-directory race under many concurrent agents, not a change
  in this work. `make build` succeeded on an immediate retry, and `make test`
  was restarted from the warm build. No code or configuration was touched in
  response.
- Observation: something sweeps `/tmp` on this host while gates run. One
  `make test` run lost its own redirect target file mid-run, so its
  `MAKE_EXIT=2` arrived with no captured log to diagnose. Evidence: the
  `/tmp/test-...out` path returned "No such file or directory" while the run
  was still in progress, and the directory holds many other agents' logs whose
  timestamps keep changing. Impact: gate logs were moved to `target/` inside
  the worktree, which is ignored by Git. **Corrected on 2026-12-17**: that
  directory is swept too. A `make typecheck` run reported success and then both
  its `target/` log and the whole `target/` tree were gone, so the sweep
  reaches ignored build directories as well. Final-state gate evidence is
  therefore taken from the hosted CI run, whose logs persist on GitHub, and
  local logs are written outside the worktree.
- Observation: `snapshot_update_e2e` timed out again on the third `make test`
  run, at 180.013 s, while every other test passed, including the trybuild UI
  case in 146 s once the nested build cache was warm. Evidence: the in-tree log
  shows `PASS ... (394/396) stilyagi-ir::ui` and one
  `TIMEOUT … (395/396) snapshot_update_e2e`. Impact: the test's budget is the
  defect, not this change. The test runs three nested `cargo`/`make`
  invocations, each of which can compile, and needs 986 s even when run alone
  with no timeout. The repository already grants that class of test a larger
  budget for the two trybuild binaries, which is the precedent the fix follows.
- Observation: a second warm run of `snapshot_update_e2e`, with every artefact
  already cached and no other builds from this worktree in the queue, still
  took 833 s. Its nested `make update-snapshots` runs `cargo test` on two
  packages under `INSTA_UPDATE=always`, which relinks their cdylibs. Evidence:
  `EXIT=0 ELAPSED=833s` from the timed run, and the nested build observed
  queued for `_stilyagi_rs`. Impact: originally read as a compile-bound test
  needing a larger budget, and this plan briefly added a scoped override for
  it. **Corrected**: both local figures are dominated by this host's shared
  compile queue, and on the hosted runner the same test passes at the default
  180 s budget in 31 s. The override was reverted; see D7.
- Observation: the plan's original "no configuration change" budget was wrong
  at the time, because D7 added a nextest override. After D7's reversal,
  `.config/nextest.toml` is byte-identical to `main`'s and the original
  tolerance holds. Impact: recorded rather than quietly dropped.
- Observation: with the e2e budget fixed, the sixth `make test` passed 395 of
  396 tests; the single failure was
  `stilyagi-pyext::compile_tests::compile_time_ui`, a pre-existing trybuild
  test at its 1500 s budget. Evidence: `TIMEOUT [1500.019s] (396/396)`, and
  `crates/stilyagi-pyext/tests/compile_tests.rs` is untouched by this change.
  Impact: this host's compile queue is the constraint, not the test. It is an
  out-of-scope pre-existing condition to report, not a change to make here, and
  raising every trybuild budget again would only move the same wall. The
  `smoke.yml` runs on `main` are green, so the test passes on a clean CI
  runner. A direct re-run here spent eight minutes and had completed none of
  its five trybuild cases, each queued behind 389 other requests, so the run
  was stopped rather than measured further: the wait, not the work, is the
  cost, and that wait does not exist in CI.
- Observation: the hosted CodeRabbit pre-merge checks failed on
  `39eb2e0d` even though the local `coderabbit review --agent` rounds had
  returned zero findings. Evidence: PR comment 7794882939 reported 1 error
  (`Testing (Overall)`, no test for the placeholder-spelled named stream) and 3
  warnings (users-guide keyword documentation, stale ExecPlan milestone text,
  and missing property tests). Impact: the hosted pre-merge checks are a
  separate surface from the local review and need their own resolution; the
  review-fix round addresses all four (D9–D12).
- Observation: `cli.main(["check", "-", "--stdin-filename", "<stdin>"])` exits
  `0` after skipping the stream with
  `skipping stdin without a registered extractor: <stdin>`, and `dump-ir`
  rejects the same name. Evidence: a direct interpreter run and
  `check_targets._stdin_check_input`. Impact: the placeholder-spelled named
  stream cannot reach extraction through either command today, so the
  regression is pinned at `stdin_check_input`, `SourcedInput`,
  `check_one_file`, and the cache service (D10).
- Observation: `stdin_check_input("")` previously set `stream_has_name=True`
  (the check was `is not None`) while the reported path fell back to the
  placeholder (the check was truthiness). Evidence: reading
  `python/stilyagi/cli_io.py`. Impact: the flag now uses `bool(stdin_filename)`
  so an empty string consistently supplies no name (D11).

## Decision log

- D1. Decision: rename the Python keyword `source_path` to `path` and add a
  sibling `uri`, rather than keeping `source_path` as an alias. Rationale: the
  issue asks for "explicit source paths, URIs, or other stable identities at
  the extractor boundary". Keeping `source_path` alongside `path` would leave
  two spellings for one concept and no obvious slot for a URI. The package is
  pre-1.0 with no released consumer of the keyword, so a clean rename beats
  compatibility theatre. Every in-repository call site changes in the same
  commit. Date/Author: 2026-12-16, implementer.
- D2. Decision: add a new four-argument native export rather than widening the
  existing one to four arguments. Rationale: the existing native contract
  accepts two or three positional arguments, and a third positional argument
  already means "path". Adding a fourth to the same function would make
  `(source, syntax, None)` and `(source, syntax, None, "urn:x")` both legal but
  differently shaped, and any future optional argument would collide again. A
  separate export states the full identity shape once, and the Python layer
  always calls it. Date/Author: 2026-12-16, implementer.
- D3. Decision (superseded): compute IR identity for the CLI with a private
  helper in `check_execution.py` that maps the `<stdin>` placeholder to `None`.
  Rationale: `<stdin>` is a diagnostic label, not a source identity, so turning
  it into `null` belongs beside the extraction call. Date/Author: 2026-12-16,
  implementer.
- D3a. Decision: put that mapping on `SourcedInput.ir_source_path` instead, and
  give `CacheExtractionInput` a separate `ir_source_path` field. Rationale: the
  first attempt passed the mapped value only to the *fresh* extraction branch.
  Every check run actually goes through the cache service, whose `_fresh` used
  `reported_identity`, so an unnamed stream still recorded `<stdin>` in
  production and only the no-cache branch was correct. The defect was found by
  tracing the cache path rather than by a failing test, which is why the
  cache-path test now exists. Placing the mapping on `SourcedInput` gives one
  definition both branches consult; adding the field to `CacheExtractionInput`
  is what lets a request key on its reporting name while recording a different
  IR path. `reported_identity` is unchanged and still keys the cache (D4).
  Date/Author: 2026-12-16, implementer.
- D4. Decision: leave `CacheExtractionInput.reported_identity` and the cache
  key untouched. Rationale: cache identity is a keying concern, not an IR
  concern, and for every cacheable input (a file) the two values coincide.
  Standard input always bypasses persistent storage, so the divergence cannot
  reach a stored entry. Changing the cache key would invalidate existing caches
  for no behavioural gain. Date/Author: 2026-12-16, implementer.
- D5. Decision: raise the file-count tolerance from 30 to 39 for this change.
  Rationale: measured at 38 non-ExecPlan files. The first 32 came from test
  doubles and one support helper that must follow the `source_path` to `path`
  rename; the survey said "roughly nine Python test modules" and the real
  number is eleven plus `tests/support/cache_extraction.py`. Six more followed:
  `ir_snapshots.rs` split out under the 400-line rule, and the cache-path
  regression test for D3a. No dependency changed and no production file was
  added beyond the plan, so the code, configuration, and documentation budgets
  remain unspent (about 800 of 900, 0 of 0, 52 of 300). Date/Author:
  2026-12-16, implementer.
- D6. Decision: record a reasoned duplication exception for the three-member
  value-object family `CacheExtractionInput` ~ `FixRequest` ~ `PlannedFile`,
  replacing the existing two-member `FixRequest` ~ `PlannedFile` entry, rather
  than removing the `ir_source_path` field. Rationale: the extra field pushed
  the cache request into a family the gate already accepted for the planner's
  two types. A throwaway worktree at `7aeb6106` ran the gate clean, so the
  change did cause it. Removing the field is not an option: D3a established
  that keying and IR identity are different questions, and the cache-path
  regression test fails without the separation. The family has no shared method
  or invariant, only the annotations a record names about one file, so there is
  nothing to extract; a shared base would couple cache keying to planner inputs
  and outputs. This follows the repository's documented route for a deliberate
  parallel, with a reason that names every location in the family. Removing the
  field's only alternative was a compatibility shim for a private DTO, which
  the plan's tolerance for compatibility theatre forbids. Date/Author:
  2026-12-16, implementer.
- D7. Superseded on 2026-12-17 after rebasing onto `main`.
  Original decision: give `snapshot_update_e2e` a 1500 s nextest budget through
  a new `[[profile.default.overrides]]` entry, rather than raising the 180 s
  default for every test. Rationale: the test drives the real
  `make update-snapshots` recipe three times, and each run is a `cargo test` on
  two packages under `INSTA_UPDATE=always`, which relinks their cdylibs. It is
  compile-bound, measured at 986 s alone and 833 s warm on this host. Why it
  was reversed: `main` gained `tests/test_trybuild_timeout_contract.py` from
  issue 137 while this branch was in flight, and its
  `test_the_trybuild_override_is_the_only_override` requires that the only
  override in any profile is the trybuild one. A second override fails that
  contract, and the contract is right to refuse it: it exists so no later entry
  can quietly widen the budget for tests that do not need it. The 986 s
  measurement was this host's compile queue, not the test. On the hosted runner
  the same test passes at the default budget in **31 s**
  (`PASS [31.233s] (377/378)` in the `lint-test` job of smoke run 49979891430),
  so the override was compensating for local contention and is not a repository
  defect. The override is removed, `main`'s single-override policy and its
  comment are restored, and local `make test` may again time out on this test
  under a heavy compile queue; that is a host condition to report, not a change
  to make. Date/Author: 2026-12-17, implementer.
- D8. Decision: `ir_source_path` decides whether a stream had a supplied name
  from a `stream_has_name` flag on `CheckInput` and `SourcedInput`, not from
  the reported spelling. Rationale: the first CodeRabbit review observed that
  `--stdin-filename <stdin>` would be read as unnamed, because the predicate
  compared the reported path against the `STDIN_PLACEHOLDER` literal. That name
  is rejected before extraction today because neither `check` nor `dump-ir`
  accepts a filename without a registered Markdown suffix, so the divergence is
  currently unreachable; the rule was nevertheless wrong in principle, and the
  flag makes "a name was supplied" a fact the reader records rather than a
  spelling the consumer infers. Date/Author: 2026-12-17, implementer.
- D9. Decision: do not add a `docs/v0-3-0-migration-guide.md` for the
  `source_path` → `path` rename; instead users-guide §1a states the replacement
  and this plan records why no migration guide is required. Rationale: the
  hosted user-facing documentation check made the guide conditional on whether
  `source_path` shipped in v0.2.0. It did not: the repository has only the
  v0.1.0 tag (`dff60b0c`, 2025-11-29, predating the engine API), PyPI publishes
  only 0.1.0, and `pyproject.toml`'s 0.2.0 has no tag or GitHub release.
  `source_path` was introduced on 2026-11-15 (commit `2ea363c8`) and renamed by
  this branch, which is the first change to ship the keyword. The unnamed-stdin
  `path: null` change is likewise unreleased. Date/Author: 2026-12-17,
  implementer.
- D10. Decision: pin the placeholder-spelled named stream at the boundary the
  CLI delegates to (`cli_io.stdin_check_input`, `SourcedInput.ir_source_path`,
  `check_execution.check_one_file`, and the cache service) rather than through
  `cli.main(["check", "-", "--stdin-filename", "<stdin>"])`. Rationale: neither
  command accepts that spelling today. `check` resolves the stream syntax from
  the filename suffix, finds none for `<stdin>`, and skips the stream with a
  warning; `dump-ir` rejects a non-Markdown name. A CLI-level test would
  capture an empty argument list and never exercise the predicate. The boundary
  tests fail if `ir_source_path` compares the reported spelling against
  `STDIN_PLACEHOLDER`, which is the defect the check exists to catch.
  Date/Author: 2026-12-17, implementer.
- D11. Decision: an empty `--stdin-filename ""` supplies no name:
  `stream_has_name = bool(stdin_filename)`, matching the fallback to
  `STDIN_PLACEHOLDER` for the reporting path. Rationale: `stdin_check_input`
  previously tested `is not None` for the flag and truthiness for the path, so
  the empty string recorded namedness but reported the placeholder. The CLI
  rejects an empty filename before extraction (no suffix), but the input record
  should be internally consistent. Date/Author: 2026-12-17, implementer.
- D12. Decision: raise the file tolerance from 39 to 52 and the code-net
  tolerance from 900 to 1600 for the review-fix round. Rationale: measured 52
  non-ExecPlan files and 1544 net code lines against the merge base `308045f0`
  after the review-driven additions. The increase is accounted for by the
  snapshot split's moved 297 lines and the hosted pre-merge check's requirement
  for generated-input property tests (extract, bridge, Python engine, stdin
  mapping) plus the named-placeholder regressions and user's-guide example. No
  dependency, configuration, or architectural boundary changed. Date/Author:
  2026-12-17, implementer.

## Outcomes & retrospective

Delivered: canonical IR records caller-supplied `path` and `uri` verbatim
across the Rust extractor, the PyO3 bridge and the Python engine; the CLI
passes the reported name for files and named streams and records an unnamed
stream as anonymous; `fix` write authority is unchanged. Identity remains
outside the content hash and IR schema `1.1.0` is unchanged. The local
CodeRabbit review rounds ended with zero findings; the hosted pre-merge checks
then raised one error and three warnings, all addressed in the review-fix round
(D9–D12). Hosted `smoke.yml` run 50158333197 passed all jobs on `054b18a0`,
CodeRabbit approved that head, and PR #364 squash-merged to `main` as
`99f2867175ad14629e3628f52169d8203f67a3a0`; the post-merge `Smoke` and
`Coverage (main)` runs passed and issue #23 closed.

Lessons:

- Most of issue 23 was already implemented on `main`; checking the code and
  history before editing avoided redoing it and corrected the issue's stale
  `<memory>` premise in the PR description.
- The local-looking predicate fix had to live on the input record, because
  every check run passes through the cache service and its fresh-extraction
  branch read `reported_identity`. Tracing the live path rather than the
  immediate call site found the defect recorded as D3a.
- Comparing a reported name against a sentinel spelling is fragile even when
  the case is unreachable today; recording whether a name was supplied as a
  flag removed the ambiguity (D8).
- The hosted CodeRabbit pre-merge checks are a separate surface from the local
  `coderabbit review --agent` rounds: the latter returned zero findings while
  the former still failed on property coverage, the named-placeholder test, the
  user's guide, and stale plan text. Check both.
- A branch whose CLI rejects an edge-case spelling must still pin the predicate
  it delegates to; a CLI-level test that skips before extraction proves nothing
  (D10).
- Hosted CI, not this host's compile queue, is the authority for nextest
  budgets. The local `snapshot_update_e2e` timeouts were contention, and the
  exactly-one-override contract `main` now enforces showed the temporary
  override was both disallowed and unnecessary (D7).
- A log written under `target/` is not durable on this host either; final-state
  gate evidence is taken from hosted CI, whose logs persist.

## Context and orientation

Inspected base: `origin/main` at `7aeb6106`. The work happens in a linked Git
worktree; all commands run from its root.

The path a Markdown document travels today:

```plaintext
python/stilyagi/cli_io.py::read_source            -> SourcedInput
python/stilyagi/check_execution.py::_extract_document
  -> engine.extract_document(source_text, syntax, source_path=reported_path)   [fresh]
  -> CacheExtractionService.lookup(CacheExtractionInput(...))                  [cached]
python/stilyagi/engine/api.py::extract_document
  -> python/stilyagi/engine/extraction.py::extract_document_result
  -> _extract_bridge_payload
  -> stilyagi._stilyagi_rs.extract_document(source, syntax[, path])
crates/stilyagi-pyext/src/lib.rs::extract_document_py
  -> stilyagi_extract::extract_document_with_source_identity
crates/stilyagi-extract/src/lib.rs
  -> stilyagi_markdown::markdown_ir_document / python / rust IR builders
crates/stilyagi-ir/src/document.rs::DocumentMetadata::new
```

`python/stilyagi/cli_dump_ir.py` reaches the same cache service through
`CacheExtractionInput.reported_identity` and therefore already records the
reported path; `dump-ir` requires `--stdin-filename`, so it never sees an
unnamed stream.

Relevant symbols and their homes:

- `SourceIdentity` (`crates/stilyagi-ir/src/source_identity.rs`) — two
  `Option<String>` fields with `anonymous()` and `new(path, uri)`.
- `extract_document` and `extract_document_with_source_identity`
  (`crates/stilyagi-extract/src/lib.rs`) — the extraction boundary.
- `markdown_ir_document` (`crates/stilyagi-markdown/src/lib.rs:138`) — the only
  place that substitutes a diagnostic label, `"<anonymous>"`, for an absent
  identity; that label is passed to error messages only and is never serialized.
- `DocumentMetadata::new` (`crates/stilyagi-ir/src/document.rs:135`) — records
  `path` and `uri` verbatim and computes `content_hash` from the source alone.
- `ExtractDocumentRequest` and `extract_document_function`
  (`crates/stilyagi-pyext/src/lib.rs`) — the native argument boundary.
- `extract_document` / `extract_document_result` in
  `python/stilyagi/engine/extraction.py` and `python/stilyagi/engine/api.py` —
  the Python surface.
- `_extract_document` (`python/stilyagi/check_execution.py:242`) — the one
  per-file extraction call for `check`.
- `SourcedInput` and `stdin_check_input` (`python/stilyagi/cli_io.py:52,191`) —
  where `<stdin>` is currently written twice as a literal.
- `cache/lookup.py::CacheExtractionInput`, `cache/model.py::ExtractionRequest`,
  `cache/ir.py::_validate_ir_identity` — cache identity, left unchanged (D4).

Testing tools present: `cargo nextest` wrapped by `make test`, `rstest` and
`rstest-bdd` for Rust, `pytest` with `pytest-bdd` and `syrupy` for Python,
`insta` snapshots for Rust payload rendering. Gate commands are the Makefile
targets named in `Constraints`.

## Conformance basis

Upstream artefacts inspected at `7aeb6106`:

- `docs/rfcs/rfc-0001-stilyagi-intermediate-representation.md` §4 and §10 —
  `document` SHALL include `uri`, `path`, `syntax`, `encoding`, `content_hash`;
  the illustrative envelope shows `"uri": "file:///repo/docs/guide.md"` and
  `"path": "docs/guide.md"`.
- `docs/rfcs/rfc-0003-stilyagi-cli-contract.md` §3.1, §3.6, §5, §10 —
  `--stdin-filename` "names the input for reporting only and never identifies a
  file to write"; the cache key includes "syntax and reported source identity".
- `docs/developers-guide.md` §"Rust and Python boundaries" (around lines
  1840–1890 and 2100–2130) — the current bridge contract.
- `docs/users-guide.md` §"Standard input" and §"Fixes and standard input".
- Issue 23 body, including its backlink to merged PR #15.
- `AGENTS.md` — code style, file size, testing, and documentation rules.

Derived requirements and gaps:

- `REQ-identity-optional`: IR records caller-supplied `path` and `uri`
  independently, each `null` when absent.
- `REQ-identity-verbatim`: the IR records what the caller supplied and never
  normalizes, validates, or synthesizes it.
- `REQ-identity-hash-independent`: identity never changes `content_hash`.
- `REQ-bridge-identity`: the bridge exposes both slots; the existing
  two-argument native contract is unchanged.
- `REQ-cli-reported`: `check` records the reported path, never the resolved
  path, and records `null` for an unnamed stream.
- `REQ-write-authority`: identity never authorizes a write.
- `GAP-uri-slot`: no `uri` reaches the bridge or the Python surface.
- `GAP-syntax-coverage`: identity tests cover Markdown only, not Python or Rust.
- `GAP-stdin-label`: unnamed stdin is recorded as `"<stdin>"`.

Trace links:

```plaintext
REQ-identity-optional, REQ-identity-verbatim, REQ-identity-hash-independent
  -> EP-M1 -> crates/stilyagi-extract/tests/extract/ir_identity.rs
REQ-bridge-identity, GAP-uri-slot
  -> EP-M2 -> crates/stilyagi-pyext/src/tests/identity.rs,
              tests/test_package_skeleton_extraction.py,
              tests/test_engine_identity_properties.py
REQ-cli-reported, REQ-write-authority, GAP-stdin-label
  -> EP-M3 -> tests/test_check_files.py, tests/test_check_pipeline_units.py,
              tests/test_stdin_identity_mapping.py,
              tests/test_stdin_identity_properties.py
GAP-syntax-coverage -> EP-M1 -> the parameterized identity table and
                               generated-source property
```

## Verification plan

### Abstract model

Inputs: source text `s`, syntax `y` in {markdown, python_docstring,
rust_doc_comment}, and identity `i = (p, u)` with `p, u` each `string | None`.
Extraction is a function `E(s, y, i) -> D`. `D.document` carries `path = p`,
`uri = u`, and `content_hash = H(s)`.

The CLI adds a mapping `R(reported, from_stdin, stream_has_name) -> i`, where
`stream_has_name` records whether `--stdin-filename` supplied the stream's name:

```plaintext
R(reported, from_stdin, stream_has_name)
    = (None, None)      if from_stdin and not stream_has_name
    = (reported, None)  otherwise
```

Write authority is a separate predicate
`W(from_stdin, resolved_path, current_bytes, original_bytes)` that does not read
`D`.

### Invariants and lemmas

- `INV-identity-verbatim` (`REQ-identity-optional`, `REQ-identity-verbatim`):
  for all `s, y, p, u`, `E(s, y, (p, u)).document.path == p` and `.uri == u`,
  for each syntax in `ExtractSyntax::ALL`.
- `INV-identity-ir-independent` (`REQ-identity-hash-independent`): for all
  `s, y, i1, i2`, `E(s, y, i1)` and `E(s, y, i2)` agree on `content_hash`,
  `line_index`, `regions`, `trees`, `nodes`, `suppressions`, `errors`,
  `schema_version`, and `producers`.
- `INV-anonymous-default` (`REQ-identity-optional`): `E(s, y, anonymous)`
  yields `path == None` and `uri == None` for every syntax.
- `INV-bridge-arity` (`REQ-bridge-identity`): the native function rejects
  keyword arguments, rejects any positional count other than four, and raises
  `TypeError` for a non-string, non-`None` `path` or `uri`.
- `INV-cli-mapping` (`REQ-cli-reported`, `GAP-stdin-label`): `R` above reads
  the supplied-name flag rather than the reported spelling, so an unnamed
  stream is anonymous and every supplied name is preserved, including a name
  spelled `"<stdin>"`. `STDIN_PLACEHOLDER` is the only place the diagnostic
  label is produced, and `R` is the only place it is interpreted.
- `INV-write-authority` (`REQ-write-authority`): a stream input is never
  written, whatever identity the IR carries, including a `--stdin-filename`
  that names a real file.
- Lemma `L-identity-plumbing`: the value a caller supplies at the Python
  keyword reaches `DocumentMetadata.path`/`uri` unchanged, i.e. no layer
  rebuilds identity from the source or the syntax.

### Axioms (trusted, not verified here)

- `AXIOM-tree-sitter`: `tree-sitter` and `tree-sitter-python`/`-rust` produce
  deterministic parse trees for the fixtures used. Third-party internals are
  not verified; the repository only checks that identity survives its own
  plumbing.
- `AXIOM-markdown-rs`: `markdown-rs` parses the fixtures with the options in
  `markdown_parse_options`, and `MarkdownDiagnosticContext` only affects error
  text.
- `AXIOM-serde`: `serde_json` round-trips `Option<String>` as `null`/string,
  which the golden snapshots already demonstrate.
- `AXIOM-pyo3`: `PyCFunction::new_closure` argument and keyword handling behaves
  as the crate documents; the bridge tests exercise the real boundary rather
  than a model of it.

### Methods per obligation

- Obligation: `INV-identity-verbatim`.
  Method: `proptest` property in `crates/stilyagi-extract/tests/extract/`
  generating arbitrary `Option<String>` path and URI values, biased toward
  empty strings, `..`, backslashes, non-ASCII text, `file:` and `urn:` prefixes
  and the `<stdin>` spelling, over every `ExtractSyntax::ALL`. The fixed
  `rstest` table rows remain as normative examples, not as the proof.
  Rationale: "verbatim for any string" quantifies over an unbounded input
  space, so a finite table cannot establish it. Non-vacuity: the generator
  always includes `None` and non-`None` cases across all three syntaxes, and
  the property asserts the exact recorded value, so an implementation that
  normalized, validated, stripped, or synthesized identity fails. Artefact:
  `crates/stilyagi-extract/tests/extract/ir_identity.rs`.
- Obligation: `INV-anonymous-default`.
  Method: parameterized `rstest` over the three syntaxes. Rationale: finite
  truth table; a single Markdown row would let a regression in the Python or
  Rust builder pass. Artefact: same module.
- Obligation: `INV-identity-ir-independent`.
  Method: `proptest` properties comparing two extractions of the same generated
  source for all three syntaxes, plus the byte-mutation property for Markdown
  and a `rstest` case comparing `content_hash` for one fixed source per syntax.
  Rationale: "identity changes nothing else" is a relation over a broad input
  space for every syntax, not Markdown alone. Non-vacuity: the generators
  include empty, multi-line, and non-ASCII bodies; the Markdown property's
  byte-mutation assertions prove the comparison is not trivially equal, and the
  every-syntax property asserts the identity itself was recorded. Artefact:
  same module.
- Obligation: `INV-bridge-arity`.
  Method: named Rust unit tests driving the registered callable through
  `PyCFunction`, covering all four rejections plus a successful four-argument
  call whose `ir_json` is parsed and checked. Rationale: the contract is about
  the real Python call shape, not a helper. Artefact:
  `crates/stilyagi-pyext/src/tests/identity.rs`, with the module-level BDD
  scenario in `bridge_identity_bdd.rs` proving the export is registered under
  its public name.
- Obligation: `INV-cli-mapping`.
  Method: `pytest` cases capturing the keyword arguments the CLI passes to
  `engine.extract_document`, for a discovered file, a named stdin, and an
  unnamed stdin; a named-placeholder regression at `stdin_check_input`,
  `SourcedInput.ir_source_path`, `check_one_file`, and the cache service; and a
  Hypothesis property over generated `--stdin-filename` spellings asserting the
  flag, reporting label, and IR identity. Rationale: the mapping is a pure
  function over arbitrary names, so the property checks the invariant, while
  the named tests keep the three origins readable. The real CLI rejects a
  suffix-less `--stdin-filename` before extraction (D10), so the
  placeholder-spelled case is pinned at the boundary the CLI delegates to.
  Artefact: `tests/test_check_files.py`,
  `tests/test_extraction_cache_bypass.py`,
  `tests/test_stdin_identity_mapping.py`,
  `tests/test_stdin_identity_properties.py`.
- Obligation: `INV-write-authority`.
  Method: existing behavioural test extended to assert that a stdin fix is
  refused and nothing is written when `--stdin-filename` names a real file.
  Rationale: negative test with the precondition that would expose the defect
  (a real file exists at the named path). Artefact:
  `tests/test_check_mutation.py` (or the nearest existing module).
- Obligation: `L-identity-plumbing`.
  Method: `proptest` at the Rust extractor and at the PyO3 bridge, plus a
  Hypothesis property through `engine.extract_document_result` across all three
  syntaxes, each asserting that generated `path` and `uri` values reappear
  verbatim in the typed IR and canonical JSON while the content hash stays the
  anonymous one. Rationale: the lemma connects three real boundaries rather
  than one mock; each property fails if a layer normalizes, drops, or
  substitutes identity. Property coverage is proportionate here: the plumbing
  is a straight pass-through of two optional strings with no branching in the
  domain, so no Kani or Verus proof adds rigour over the generated-input
  properties. Artefact: `crates/stilyagi-extract/tests/extract/ir_identity.rs`,
  `crates/stilyagi-pyext/src/tests/identity.rs`,
  `tests/test_engine_identity_properties.py`.
- Vacuity control: the identity table would pass vacuously if the extractor
  ignored identity and returned `None` for everything, so each table row
  asserts a non-`None` expected value alongside the `None` row, the property
  generators emit both `None` and non-`None` values, and the `urn:` case proves
  the URI slot is not a `file:`-only path.

## Milestones

### EP-M1 — Rust identity contract locked

End state: the domain model is unchanged, and every identity claim in
`REQ-identity-optional`, `REQ-identity-verbatim`, and
`REQ-identity-hash-independent` is pinned by a test over all three syntaxes.
`SourceIdentity`, `extract_document`, and `markdown_ir_document` document
caller ownership and state that the IR neither normalizes, validates, nor
synthesizes identity, and that the `<anonymous>` diagnostic label is never
persisted.

Steps: parameterize the two existing identity tests over `ExtractSyntax::ALL`;
add path-only, URI-only, and `urn:` cases; add the `content_hash` equality
case; extend the property test to assert the identity non-serialized
collections are equal; update the three doc comments.

Acceptance: `cargo nextest run -p stilyagi-extract` passes, and the new table
fails if `DocumentMetadata::new` is changed to drop `uri`.

### EP-M2 — Identity-aware bridge and Python surface

End state:
`stilyagi._stilyagi_rs.extract_document_with_source_identity(
source, syntax, path, uri)`
exists with the four-argument contract; the Python `extract_document` /
`extract_document_result` accept keyword-only `path` and `uri` and always call
the new export; the `.pyi` stub matches.

Steps: register the new closure and its request validator in
`crates/stilyagi-pyext/src/lib.rs`; add the stub; rename `source_path` to
`path` and thread `uri` through `engine/extraction.py`, `engine/api.py`, and
`cache/extraction.py`; update every Python test double; add bridge tests for
explicit identity, `None` as `null`, rejected keywords, rejected wrong types,
and unchanged invalid-syntax error mapping; add the Python explicit
path-and-URI test; extend the unknown-region-kind parameterization to cover
both wrapper entry points.

Acceptance: `make test`, `make lint`, `make check-fmt`, `make typecheck` pass.

### EP-M3 — CLI reporting identity into extraction

End state: `check` records the reported path for files, the supplied filename
for named stdin, and `None` for unnamed stdin, with `uri` always `None`. Write
authority is provably unchanged.

Steps: promote `"<stdin>"` to `STDIN_PLACEHOLDER` in `cli_io.py`; add the
private mapping helper in `check_execution.py`; pass its result as `path=`; add
the capture tests and the stdin-fix refusal test; review every snapshot diff.

Acceptance: `make test` passes; parity snapshots are unchanged; no snapshot is
accepted automatically.

### EP-M4 — Documentation and delivery

End state: developer's guide, RFC 0001, RFC 0003, and the user's guide describe
the identity contract; all gates pass; a draft PR references issue 23 and this
session.

## Recovery paths

Each milestone ends green, so a later failure is repaired by reverting only
that milestone's commits. Commits are small and separately gateable;
`git revert` of the last commit restores the previous plateau. Nothing in this
change rewrites tracked snapshots, so a bad snapshot edit is repaired with
`git checkout --`.

## Revision note

Initial draft: the discovered baseline (most of the Rust work already merged),
the narrowed remaining gaps, and the four milestones that close them. Revised
through implementation to record the rebase onto `main`, the reversal of D7, D8
and the observations of the first two CodeRabbit rounds.

2026-12-17, implementation and review rounds: rebased onto `origin/main`
(`308045f0`); reversed D7's nextest override after `main` added the
exactly-one-override contract; added D8 (`stream_has_name`); recorded the local
CodeRabbit round findings (nine, then three, then zero) and hosted `smoke.yml`
run 50132211188 on `39eb2e0d`.

2026-12-17, review-fix round: recorded the hosted CodeRabbit pre-merge check
failures and their resolutions, added D9–D12 (no v0-3-0 migration guide because
`source_path` never shipped, boundary-level placeholder regression,
empty-string stdin name, and the revised tolerances), updated the verification
plan to rely on generated-input property tests for `INV-identity-verbatim`,
`INV-identity-ir-independent`, the stdin mapping, and `L-identity-plumbing`,
and marked the completed milestone gates in `Progress`.

2026-12-17, delivery record: recorded PR #364's squash landing (`99f28671`),
its post-merge `Smoke` and `Coverage (main)` runs, and updated the status line
to DELIVERED.
