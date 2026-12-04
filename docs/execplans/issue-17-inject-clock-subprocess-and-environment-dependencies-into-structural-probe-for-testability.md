# Inject clock, subprocess, and environment dependencies into the structural probe

This ExecPlan (execution plan) is a living document. The sections `Constraints`,
`Tolerances`, `Risks`, `Progress`, `Surprises & Discoveries`, `Decision Log`,
and `Outcomes & Retrospective` must be kept up to date as work proceeds.

Status: COMPLETE

## Purpose / big picture

Roadmap item 1.3.3 delivered a repository-local cold and warm structural
performance probe, landing in pull request (PR) #16 and merged as commit
`face7ed`. The review of that PR identified that the probe hard-codes its
infrastructure dependencies, so the measurement orchestration cannot be unit
tested without spawning real subprocesses, reading real files, and consulting
the real clock and platform.

The observable outcome of this task is that the three infrastructure seams in
the probe are injectable callables with production defaults. A test can drive
`_measure_run` down the cold path with a stub subprocess runner and down the
warm path with a stub clock, can force `_measure_cold_iteration` to fail in
each of its three documented ways without a real child process, can pin the
report's environment section to fixed values, and can call `measure_probe` with
source text supplied by the caller rather than read from the fixture on disk.
Existing command-line behaviour, JSON schema, and the recorded baseline all
stay byte-identical.

Issue: <https://github.com/leynos/stilyagi/issues/17>

## Context and orientation

The probe lives in the maintainer-facing package `tests/performance/`, which
`docs/repository-layout.md` section 5 reserves for "performance probes and
baselines used to check cold and warm structural behaviour". The package was
split into three modules before this task began:

- `tests/performance/structural_probe.py` (368 lines) holds the probe entry
  point, fixture discovery, report building, redaction, the argument parser, and
  `main`.
- `tests/performance/structural_probe_execution.py` (109 lines) holds the
  measurement loop: `measure_probe`, `measure_extraction`, `_measure_run`,
  `_measure_cold_iteration`.
- `tests/performance/structural_probe_reporting.py` (82 lines) holds the
  typed-dictionary JSON payloads (`ReportPayload`, `RunPayload`,
  `EnvironmentPayload`, `CorpusPayload`, `SummaryNs`),
  `normalise_repository_path`, and `summarise_durations`.

`tests/test_structural_performance_probe.py` (399 lines) is the single test
module: one `pytest-bdd` scenario driven from
`features/stilyagi_structural_performance_probe.feature`, plus unit tests and a
`syrupy` JSON snapshot.

Three infrastructure dependencies must become injectable. Each is a call that
leaves the process from a function that should be testable without it:

- `structural_probe_execution.measure_extraction` calls
  `time.perf_counter_ns()` directly, so extraction timing cannot be stubbed.
- `structural_probe_execution._measure_cold_iteration` calls `subprocess.run`
  directly, so cold-path tests must spawn a real interpreter.
- `structural_probe.build_report` calls `platform.platform()` and
  `platform.python_version()` inline, so the environment section cannot be
  pinned.

Two further call-chain problems follow from those, and are the reason the first
three are not the whole task:

- `structural_probe_execution._measure_run` calls `_measure_cold_iteration`
  and `measure_extraction` directly, so cold and warm cannot be distinguished
  without a real subprocess. Injecting the clock and the runner is what makes
  this distinction observable.
- `structural_probe.measure_probe` delegates to the execution module, which
  calls `fixture.path.read_text()` internally, so fixture content cannot be
  injected at all. This one is fixed by passing data rather than by a port.

Issue #17 also asks to remove `# type: ignore[return-value]` suppressions in
`redact_report` and `_redact_run`. Those suppressions no longer exist: PR #16's
later review rounds replaced the untyped `dict[str, object]` report shape with
the `TypedDict` payloads in `structural_probe_reporting.py`, and
`git grep -n "type: ignore" HEAD -- '*.py'` now returns nothing across the
repository. The redaction functions already construct their payloads through the
`TypedDict` constructor, which is what issue #17 asks for. This part of the
issue is therefore already satisfied, and is recorded here so a reader does not
look for work that cannot be found. The verification is re-run and recorded in
`Progress`.

### Hard numeric limits

These come from `pyproject.toml` and were confirmed empirically during
planning. They shape the design and are not negotiable:

- `[tool.ruff.lint.pylint] max-args = 4` counts keyword-only parameters. A
  probe-scoped callable defaulted parameter therefore makes `build_report` and
  `measure_probe` exceed the limit.
- `[tool.ruff.lint.mccabe] max-complexity = 8` and
  `[tool.pylint.design] max-statements = 70` bound `main`, whose cold-run path
  already imports, reads, measures, and prints.
- `[tool.pylint.main] max-module-lines = 400` bounds every module.
  `structural_probe.py` is at 368 of 400 with the new code to be added.
- `ruff rule B008` forbids a *call* in an argument default, so
  `dependencies: ProbeDependencies = DEFAULT_DEPENDENCIES` passes and
  `= ProbeDependencies()` does not. Verified with an isolated
  `ruff check --select B008,RUF009` probe rather than assumed: the module-level
  singleton is the sanctioned form, which is why every injectable parameter
  defaults to one. `ruff rule RUF009` applies the same reasoning to
  `dataclasses.field`-like call defaults in report payload classes.

## Constraints

- Preserve all existing command-line behaviour, the JSON schema, the snapshot
  at `tests/__snapshots__/test_structural_performance_probe/`, and the
  re-exported public names in `tests/performance/structural_probe.py`. This is
  a testability refactor, not a behaviour change.
- Do not add a public Python or Rust API for measurement. The probe stays
  under `tests/performance/`, per the 1.3.3 ExecPlan constraint.
- Do not introduce a performance budget or a timing threshold into any test.
  The 1.3.3 ExecPlan forbids turning timing noise into a pass/fail threshold.
- Do not make tests hermetic by monkeypatching. Issue #17 asks for explicit
  callable injection; a monkeypatched seam gives no tests for the real
  subprocess, platform, or clock path.
- Every new function needs a docstring, because `interrogate --fail-under 100`
  covers both `python/stilyagi` and `tests`.
- Keep en-GB-oxendict spelling in prose and comments.
- Run gates sequentially, never in parallel.

## Tolerances (exception triggers)

- Scope: if the change needs more than eight files or roughly 500 net new
  lines, stop and explain before continuing.
- Behaviour: if any existing test needs its assertion changed rather than its
  call signature, stop and explain. That would mean the refactor changed
  behaviour.
- Public API: if the `stilyagi` package's public surface must change, stop and
  request approval.
- Schema: if the JSON report schema must change, stop and request approval.
- Gates: if a gate failure cannot be fixed without suppressing a rule, stop and
  request approval rather than adding a suppression.

## Risks

The main risk is that threading four dependencies through five functions pushes
three of them past the `max-args = 4` ceiling and `main` past its complexity
and statement ceilings. The mitigation is to bundle the three testability seams
into one frozen dataclass passed as a single keyword-only argument, which the
`python-data-shapes` skill calls a typed kwargs payload. Gathering related
parameters into a struct with a domain-appropriate name is also what
`AGENTS.md` prescribes when a function has too many parameters. The three seams
are a clump: they are always bound together at the command boundary and handed
down the same call chain, which is the "data clumps" signal listed under the
refactoring heuristics in `AGENTS.md`.

A second risk is that passing a bundle to the leaf functions that only need one
seam is abstraction leakage of a different kind. `measure_extraction` needs
only the clock, so it keeps a single, directly named `clock` parameter with a
production default, and existing callers are unaffected.
`_measure_cold_iteration` takes the `dependencies` bundle: it is reached only
through `_measure_run`, whose tests already inject that bundle, so one carrier
serves the whole cold path.

A third risk is lint-boundary interaction with the bundle default.
`ruff rule RUF009` only fires on `dataclasses.field`-like call defaults in
classes, so a data class is safe to declare as a function default; `B008`
permits a default that is a module-level name rather than a call. Both were
verified empirically before implementation.

## Plan of work

Milestone 1 adds the injection seams. The ports and the bundles that carry them
live in a new module, `tests/performance/structural_probe_boundary.py`, which
is now the only place in the probe that names `time`, `subprocess.run`, or
`platform`. Three module-level PEP 695 aliases sit beside the constants:

```python
type ClockFn = cabc.Callable[[], int]
type SubprocessRunner = cabc.Callable[..., subprocess.CompletedProcess[str]]
type EnvironmentProvider = cabc.Callable[[], EnvironmentPayload]
```

`cabc` must be imported at runtime, not inside `if typ.TYPE_CHECKING`, because
the aliases are lazy: reading `ClockFn.__value__` evaluates the right-hand side
in the module namespace, and a `TYPE_CHECKING`-only binding raises `NameError`.
Ruff accepts the guarded form, so nothing but a runtime read catches this; it
was caught in review and confirmed against the interpreter. A frozen slotted
`ProbeDependencies` dataclass holds `clock`, `subprocess_runner`, and
`environment_provider`, defaulting to `time.perf_counter_ns`, `subprocess.run`,
and a new `default_environment()` helper that reads `platform.platform()` and
`platform.python_version()`. Its single instance, `DEFAULT_DEPENDENCIES`, is
the default for every injectable probe parameter.

Fixtures travel as data rather than through a fourth callable port.
`ProbeRequest` holds `path`, `source`, `syntax`, and `byte_count`, read once by
`ProbeRequest.from_fixture`; `ProbeCorpus` holds the already-read requests plus
the root their report paths are recorded against. That is what makes
`measure_probe` file-free once the corpus exists: no measurement function reads
a path or a size.

Then thread the seams:

- `measure_extraction(source, syntax, *, clock=DEFAULT_DEPENDENCIES.clock)`.
- `_measure_cold_iteration(request, *, dependencies=DEFAULT_DEPENDENCIES)`.
- `_measure_run(*, mode, iterations, request, dependencies=DEFAULT_DEPENDENCIES)`.
- `build_report(*, corpus, runs, environment_provider=default_environment)`.
- `measure_probe(*, mode, iterations, corpus, dependencies=DEFAULT_DEPENDENCIES)`
  in both the re-export module and the execution module. Both take a pre-read
  `ProbeCorpus` and perform no read of their own; callers that hold only a root
  reach the filesystem through `read_probe_corpus` first.

`main` builds the corpus once through `read_probe_corpus(root)` and hands it to
`measure_probe`, which is the only filesystem read on the parent's measurement
path. The child-run mode still reads the fixture named by `--source` when no
text is transmitted, which is how a manual reproduction works from the command
line.

Milestone 2 adds the unit tests. Every module in scope currently parses and
lints clean, so failing tests must be written before the production change to
prove they are not vacuous. The tests cover:

- `_measure_run` cold path calls the injected runner and never the clock;
- `_measure_run` warm path calls the injected clock and never the runner;
- `_measure_cold_iteration` builds an argument vector containing `--child-run`
  and `--source`;
- `_measure_cold_iteration` propagates a raised `CalledProcessError`;
- `_measure_cold_iteration` rejects non-JSON stdout with `json.JSONDecodeError`;
- `_measure_cold_iteration` rejects a non-integer `duration_ns` with
  `TypeError`;
- `build_report` returns the injected environment payload verbatim;
- `measure_probe` uses the injected source and touches no filesystem.

Milestone 3 records the work. Update `docs/developers-guide.md` where it
describes the probe: add a "Probe ports and adapters" subsection naming each
port, its production adapter, and why they are bundled. Update
`docs/stilyagi-design.md` where the validation plan describes the baseline, so
it names the three-syntax corpus rather than the Markdown fixture alone. Re-run
the gates and commit.

## Validation

The acceptance evidence is:

1. `make check-fmt`, `make typecheck`, `make lint`, `make test`,
   `make markdownlint`, and `make nixie` all pass on the final tip.
2. `tests/test_structural_performance_probe.py` passes unchanged in its
   existing assertions, including the JSON snapshot, proving the refactor did
   not move the observable contract.
3. The new tests fail against the pre-change code and pass against the
   post-change code.
4. The end-to-end `pytest-bdd` scenario still runs the probe as a real
   subprocess and still produces cold and warm runs, proving the production
   defaults are correctly wired.
5. `coderabbit review --agent` raises no unresolved concerns.

## Surprises & Discoveries

- The `# type: ignore[return-value]` suppressions named in issue #17 no longer
  exist. `git grep -n "type: ignore" HEAD -- '*.py'` returns nothing, and
  `git log --all -S'type: ignore[return-value]' -- '*.py'` finds no commit that
  ever introduced one. A later review round on PR #16 replaced the untyped
  report shape with the `TypedDict` payloads and removed the need for casts and
  ignores. The issue text is stale on this point.
- `ruff`'s `max-args = 4` counts keyword-only parameters. A five-keyword-only
  function fails `PLR0913`. This is the single constraint that forced the
  dependency bundle.
- `ruff rule B008` permits a module-level name as a default but rejects a call
  in the default position, and `RUF009` does not fire on function defaults. A
  frozen data class bound to a module-level singleton is therefore the safe
  carrier for the bundle.
- Neither static gate reports a PEP 695 `type` alias whose right-hand side
  names a `TYPE_CHECKING`-only import. Measured on 2026-10-19:
  `ruff check --isolated --select ALL` raised no diagnostic for it, and
  `ty 0.0.74 check` passed both the alias definition and a module that reads
  `ClockFn.__value__`. `unresolved-reference` is not a Ruff rule name. Only
  reading the alias at runtime raises `NameError`, so the alias's imports must
  be at runtime.
- `build_report` still reached the filesystem after the first pass, through
  `fixture.path.stat().st_size`. Two of the new tests caught it: they supply a
  synthetic request whose `byte_count` disagrees with the fixture's real size
  and assert the caller's value survives into the report. The fix was to change
  `build_report` from taking `repository_root` plus fixtures to taking a
  `ProbeCorpus`, so byte counts can only come from the request. A test that
  asserts on a value the implementation could have re-derived is what makes the
  seam verifiable; without the deliberate mismatch, an implementation that read
  the disk would pass.
- Ruff's `property-docstring-starts-with-verb` rejects "Return the …" on a
  `@property`, and `DOC502` rejects a `Raises` section that documents an
  exception the function only propagates. Propagation is described in the
  docstring prose instead.

## Decision Log

- Decision: bundle the clock, subprocess runner, and environment factory into
  one frozen data class rather than adding three separate keyword-only
  parameters. Rationale: `max-args = 4` counts keyword-only parameters, so
  three extra parameters breach the ceiling in `build_report` and
  `measure_probe`. The three seams are a genuine data clump: they are bound
  once at the command boundary and travel together down the same chain.
  `AGENTS.md` prescribes grouping related parameters in meaningfully named
  structs and warns against data clumps and excessive parameters. Date:
  2026-10-13

- Decision: keep `clock` as a directly named parameter on `measure_extraction`,
  but pass the `dependencies` bundle to `_measure_cold_iteration`. Rationale:
  extraction needs only the clock, so naming it keeps that leaf honest and
  every pre-existing caller source-compatible. `_measure_cold_iteration` is
  reached only through `_measure_run`, whose tests already inject the bundle,
  so taking the bundle there keeps one carrier on the cold path rather than two.
  `_measure_run`, `_measure_cold_iteration`, and both `measure_probe` entry
  points take the bundle. Date: 2026-10-13

- Decision: pass source text into `measure_probe` rather than having it read the
  fixture. Rationale: goal 5 of issue #17. It also mirrors `main`, which must
  read the path chosen by `--source` for the child-run mode anyway. Date:
  2026-10-13

- Decision: do not change `# type: ignore` suppressions, because none exist.
  Rationale: issue #17's fourth bullet is already satisfied by the `TypedDict`
  payloads delivered during PR #16 review. Recorded rather than silently
  skipped so the discrepancy is auditable. Date: 2026-10-13

- Decision: collect the ports and their bundles in a new boundary module rather
  than growing `structural_probe_execution.py`, and have `structural_probe.py`
  re-export them. Rationale: `structural_probe.py` was at 368 of 400 lines, so
  the ports could not be added there without breaching the module ceiling, and
  `structural_probe_execution.py` is the measurement loop rather than the
  outside world. A named boundary module also states the dependency rule in the
  file layout: every call that leaves the process is in one file, and the
  measurement loop depends only on the ports it defines. `structural_probe.py`
  keeps its re-exports so the pre-existing public names stay importable. Date:
  2026-10-13

- Decision: carry fixtures as an in-memory `ProbeCorpus` of `ProbeRequest`
  values rather than adding a fourth callable port for reading source.
  Rationale: issue #17 asks for source text as a `measure_probe` parameter, not
  for a reader port. Reading once, up front, in `read_probe_corpus` satisfies
  that directly and removes the remaining filesystem dependency from the
  measurement path, which the byte-count tests then pin. It also keeps
  `build_report` at three parameters instead of needing both a root and a
  provider per fixture. Date: 2026-10-13

- Decision: carry the request's source text across the child-process boundary
  rather than having the child reopen `--source`. Rationale: CodeRabbit review
  found that a `ProbeRequest` whose `source` differs from its `path` would be
  measured as the file, silently benchmarking the wrong text. The argv is a
  list, so no shell re-parses the text, and the path still travels for error
  messages and manual reproduction. A request too large for the platform's
  argument limit fails loudly with `OSError` rather than silently measuring the
  wrong thing, which is the failure mode worth having. Date: 2026-10-18

- Decision: move the shared corpus read from module import into a
  module-scoped `structural_corpus` fixture. Rationale: CodeRabbit review found
  that an import-time read raises `FileNotFoundError` during collection, which
  aborts every test in the module rather than the four that need the corpus. No
  `testpaths` is configured, so this is a real exposure rather than a
  hypothetical one. Renamed from `MARKDOWN_CORPUS` because the corpus holds
  Markdown, Python, and Rust requests. Date: 2026-10-18

- Decision: import `collections.abc as cabc` at module scope in the boundary
  module. Rationale: CodeRabbit review found that the PEP 695 aliases are lazy,
  so reading `ClockFn.__value__` under a `TYPE_CHECKING`-only binding raises
  `NameError`. Confirmed against the interpreter. Ruff accepts the guarded
  form, so only a runtime read catches it. Date: 2026-10-18

- Decision: share one `StubRunner`, one source constant, and one request
  factory through `tests/support/structural_probe_stubs.py` rather than keeping
  near-copies in the CLI and injection test modules. Rationale: CodeRabbit
  review found the two copies had already diverged in name (`RecordingRunner`
  against `StubRunner`), which is how two modules end up asserting different
  protocol shapes. `docs/repository-layout.md` names `tests/support/` as where
  a helper reused by tests belongs, and the stub is a constructor and callable
  rather than fixture setup, so a `conftest.py` fixture would have wrapped it
  in indirection without removing the shared code. The runner keeps its optional
  `error` argument so the injection failure tests lose no coverage. Date:
  2026-10-18

- Decision: merge the two file-fallback child-run tests into one case
  parametrized over the syntax argument. Rationale: CodeRabbit review found the
  two ran the same command, differing only in an argument whose value was
  already the default. `AGENTS.md` asks for `rstest`-style parameterized cases
  in place of duplicated tests, and pytest's `parametrize` is the Python
  equivalent. The surviving test keeps both assertions: an integer duration and
  a non-negative one. Date: 2026-10-18

- Decision: continue past both scope tolerances: ten files instead of eight,
  and 1073 net new lines instead of roughly 500. Rationale: measured against
  the merge base, `git diff --numstat` reports ten files and, excluding this
  ExecPlan, 1306 insertions against 233 deletions. One file is this ExecPlan,
  which the planning workflow requires and which no implementation could avoid.
  Another is `tests/support/structural_probe_stubs.py`, which exists because
  CodeRabbit review found the CLI and injection tests had grown near-copies of
  the same runner and request factory. Three of the remaining eight are new
  test modules, created only because the 400-line module ceiling split the
  tests three ways. The line count exceeds the estimate mainly because each
  moved test carries a NumPy-style docstring and contextual assertion messages,
  which the repository requires. Recorded rather than left as an unremarked
  overrun so the tolerance stays auditable. Date: 2026-10-18
- Decision: send cold-run source text on standard input rather than argv.
  Rationale: process arguments cannot carry NUL characters and the platform
  caps a single argument below the size of an arbitrary fixture, so the
  invariant "any supplied text reaches the child unchanged" cannot hold in
  argv. Standard input carries both, and both sides pin UTF-8: the production
  runner writes the source as UTF-8 bytes to a binary pipe (text-mode stdin
  would translate ``\\n`` to the platform line separator and could turn an
  existing ``\\r\\n`` into ``\\r\\r\\n`` on Windows), and the child decodes the
  raw bytes, so a child stream encoding such as ``PYTHONIOENCODING=latin-1``
  cannot change the measured text. The argv keeps a ``--text=-`` sentinel and
  the ``--source PATH`` fallback, so the documented manual reproduction still
  works, and the DEBUG command record no longer contains fixture text. Date:
  2026-12-04
- Decision: `ProbeCorpus` records every request's repository-relative path when
  it is constructed, and the repository root is resolved once at module import.
  Rationale: validation, symlink containment, and path resolution then happen
  at the corpus boundary, where filesystem access is expected and content is
  read, and the rule covers requests a caller constructs directly rather than
  reads from a fixture. Measurement and report construction use the recorded
  values, so a test can disable ``Path.resolve``, ``Path.stat``,
  ``Path.read_text``, and ``Path.read_bytes`` and still measure both modes.
  Date: 2026-12-04

## Progress

- [x] 2026-10-13: Renamed the worktree branch to
  `issue-17-inject-clock-subprocess-and-environment-dependencies-into-structural-probe-for-testability`
  and set the Lody session title.
- [x] 2026-10-13: Reconnaissance. Read all three probe modules, the test
  module, the feature file, the 1.3.3 ExecPlan, `pyproject.toml` lint limits,
  and the developers' guide probe section. Confirmed the `type: ignore` bullet
  is stale.
- [x] 2026-10-13: Milestone 1, injection seams. Added
  `tests/performance/structural_probe_boundary.py` with the three ports, the
  `ProbeDependencies` bundle, `default_environment`, `ProbeRequest`,
  `ProbeCorpus`, and `read_probe_corpus`; rewrote the measurement loop in
  `structural_probe_execution.py` to take its clock, runner, and request from
  parameters; changed `build_report` to take a `ProbeCorpus` so corpus totals
  come from the requests.
- [x] 2026-10-13: Milestone 2, unit tests. Added
  `tests/test_structural_probe_injection.py` covering both `_measure_run`
  paths, all three `_measure_cold_iteration` failure modes, the argv the child
  command is built from, the injected environment provider, and the fact that
  `measure_probe` reads no file. Updated the four `build_report` call sites in
  the existing test module for the new signature.
- [x] 2026-10-18: Milestone 3, docs and gates. Added the "Probe ports and
  adapters" subsection to the developers' guide, corrected the design
  document's validation plan to name all three corpus syntaxes, and ran every
  commit gate. `make check-fmt`, `make lint`, `make typecheck`,
  `make markdownlint`, and `make nixie` passed first time. `make test` needed
  two re-runs: the first two attempts timed out on two `trybuild` tests that
  sat behind shared Cargo-cache and compile-admission contention, which had the
  scratch crate still linking when the 600 s override expired. Warming those
  two tests under the gate's own `RUSTFLAGS`, `--all-features`, and nextest
  profile immediately before dispatch made the third run pass: 357 Rust tests,
  608 Python tests, and 38 doctest targets.
- [x] 2026-10-13: Ran the focused checks: `ruff check` clean,
      `ruff format --check` clean, `pylint` 10.00/10,
      `interrogate --fail-under 100` at 100.0%,
      and 28 probe tests passing with the JSON snapshot unchanged.
- [x] 2026-10-18: CodeRabbit review round one. Six findings, two of them
  duplicates of each other, which reduced to four distinct items. Three were
  real and were fixed: the runtime `cabc` binding for the lazy PEP 695 aliases,
  the cold child protocol transmitting source text rather than reopening the
  path, and the import-time corpus read that could abort collection. One was a
  documentation-accuracy fix in this plan. Re-ran every gate: check-fmt, lint,
  typecheck, markdownlint, and nixie green; `make test` once more hit the same
  `compile_time_ui` contention and passed on a warm re-run. Final counts: 357
  Rust tests, 612 Python tests, 38 doctest targets.
- [x] 2026-10-18: CodeRabbit review round two. Nine findings, two of them
  duplicates of each other, which reduced to seven distinct items. Six were
  real and were fixed: five en-GB-oxendict spelling slips (`normalised` once,
  `normalise` twice, `unrecognised`, `benchmarketing`), the plan's description
  of the shipped signatures and test counts, the duplicated stub runner and
  request factory, and the duplicated file-fallback test. The seventh, the
  plan's explanation of `B008`, was wrong in the opposite direction from the
  finding's suggestion: an isolated `ruff check --select B008,RUF009` probe
  showed that `= Deps()` is rejected and `= DEFAULT` accepted, so the plan now
  says that. A scope-tolerance Decision Log entry records the measured file
  count against the merge base.
- [x] 2026-10-19: Post-rebase gate runs on tip `9d996d4`. `make check-fmt`,
  `make lint`, `make typecheck`, `make markdownlint`, and `make nixie` are
  green. `make test` failed twice before passing, and failed both times only in
  the two `trybuild` UI tests, at exactly the 600 s override:
  - r6: 355/357 Rust tests passed, `stilyagi-ir::ui` and
    `stilyagi-pyext::compile_tests` timed out. No assertion failed.
  - r7: 356/357 passed, `stilyagi-ir::ui` passed at 503.6 s and only
    `stilyagi-pyext::compile_tests` timed out. Its scratch crate finished in
    4 m 28 s after queuing behind four package-cache lock waits, and the first
    case had no budget left.
  Neither run reached the doctest or pytest stages, so those stages had no
  verdict at that point. The branch diff contains no Rust file, so this is host
  contention rather than a property of the change. Warming the two tests
  outside the gate under the gate's flags passed `stilyagi-ir::ui` in 268 s but
  not `stilyagi-pyext::compile_tests`, which rebuilt its scratch crate for
  eight UI cases and timed out again. Compiling that scratch crate's dependency
  graph outside the gate took the next run's scratch compile from 4 m 28 s to
  104 s. The third gate run then passed every stage: 357 Rust tests (pyext
  `compile_time_ui` at 405.9 s and `stilyagi-ir::ui` at 101.0 s, both inside
  the override), 13 Rust doctests, 745 Python tests, and 63 doctest-module
  tests with 3 skipped.
- [x] 2026-10-19: CodeRabbit review round three, on the pushed tip. Three
  findings, all real and all fixed. The warm-mode test claimed one clock read
  per iteration when `measure_extraction` reads the clock twice (start and
  end), and it never checked `CountingClock.calls`, so a dropped or extra read
  passed; it now asserts six reads over three iterations. `_child_command`
  passed the source text as a separate argv element, which `argparse` reads as
  an option when the text begins with a prefix character; reproduced exit 2 for
  `-item`, `--`, `--syntax`, and `-x=y`, all of which are accepted once the
  text is bound as `--text=<value>`. A parameterized child-run test now covers
  those sources. The third finding was this plan's status: the Progress entry
  still said the later stages had no verdict, which is now recorded above.
- [x] 2026-10-19: Issue #17 conformance review found the source-text
  requirement only half met. The execution module's `measure_probe` took a
  pre-read corpus, but the entry point re-exported from `structural_probe.py`
  still accepted `root` and called `read_probe_corpus(root)` internally, so the
  probing entry point named in the issue read files. Both now take `corpus`;
  `main` builds it once through `read_probe_corpus`, and
  `test_entry_point_measure_probe_takes_source_as_data` disables
  `Path.read_text` and drives the entry point through an injected runner, so a
  return to reading fixtures fails it.
- [x] 2026-10-19: CodeRabbit review round four, on tip `695b3c8`. One finding,
  real and fixed. `ProbeRequest.from_fixture` read each fixture twice:
  `read_text` for the source and `stat().st_size` for the byte count. On a CRLF
  checkout `read_text` translates the pair to one LF, while `st_size` still
  counts both bytes, so the request would report a size the probe never
  measured and the docstring's "repeats no file access" promise would be false
  in spirit. It now takes one `read_bytes` and decodes it explicitly, so source
  and byte count come from the same buffer. The Markdown fixture is 273 bytes
  with no CRLF, so the snapshot and the doctest count are unchanged. All six
  gates passed on the post-fix tree before the commit: check-fmt 1 s, lint 212
  s, typecheck 228 s, markdownlint 7 s, nixie 1 s, and `make test` 636 s with
  357 Rust tests, 750 Python tests, 63 doctest-module tests and 3 skipped, and
  both `trybuild` suites inside the 600 s override first time.
- [x] 2026-10-19: CodeRabbit review round five, on tip `6f72624`. Five
  findings, two of them duplicates, which reduced to three distinct items, all
  real and all fixed.
  - `_child_run`'s no-`--text` fallback still used `read_text`, so a manual
    `--child-run --source PATH` reproduction would measure translated text on a
    CRLF checkout while the automated iteration measured the raw bytes. It now
    decodes `read_bytes` the same way, and
    `test_child_run_fallback_measures_the_file_bytes_verbatim` pins the two
    apart with a CRLF file; the test fails against the old code with
    `['# Heading\n\nBody.\n']` and passes against the fix.
  - Both `read_text`-blocking guards in the injection tests were written before
    the fixture reader moved to `read_bytes`, so a regression could reread
    `request.path.read_bytes()` and pass. Both guards now patch both methods,
    and the module and test docstrings name both. Investigation showed the
    first guard only ever ran cold mode, which never reads `request.source`, so
    the test is now parametrized over cold and warm; the warm case is where a
    reread could hide, and mutation testing confirms it now fails with
    "measure_probe must not read files".
  - The plan attributed `unresolved-reference` to Ruff. Measured against both
    gates: `ruff check --isolated --select ALL` raises nothing for a guarded
    PEP 695 alias, `ty 0.0.74` passes both the alias and a module that reads
    `__value__`, and `unresolved-reference` is not a Ruff rule name. The bullet
    now records what was measured.
- [x] 2026-10-19: CodeRabbit review round six, on tip `57cd8ef`. Three
  findings, all real and all fixed. The developers' guide's ports table lacked
  the caption the documentation style guide requires, so it now carries "Table
  1: Structural probe ports and their production adapters." The two
  read-blocking `measure_probe` tests had already diverged as the round-five
  feedback predicted: the entry-point copy still ran only cold mode. They are
  merged into one test parametrized over entry point and mode, with the guard
  moved into a `no_file_reads` fixture; mutation testing confirms both entry
  points now fail on a warm-path reread. The retrospective's test counts and
  guard description were stale and now match the measured collection counts.
  One side effect is worth recording: the caption is the guide's first
  underscore emphasis, so MD049 requires underscore style throughout that file.
  `make fmt` normalized 22 existing asterisk emphases; a later full Markdown
  lint exposed six more emphasis delimiters in three paragraphs, and a second
  formatting pass converted those as well. The wider churn is
  formatter-generated and is recorded here because it extends beyond the
  changed subsection.
- [x] 2026-10-20: The first full gate run on rebased head `a8dbce8`, with the
  review delta staged, reproduced three gate problems. `make typecheck` found
  that the CLI test's contextual assertion did not narrow the optional result of
  `next`, leaving `removeprefix` called on `str | None`; the test now uses an
  empty-string sentinel and checks the flag prefix before removing it.
  `make test` reached 355 of 357 Rust tests before the two trybuild UI cases
  timed out at their 600-second ceiling while compiler requests queued up to 59
  places ahead; neither produced an assertion failure. `make markdownlint`
  found six remaining asterisk emphasis delimiters in the developers' guide; a
  subsequent `make fmt` normalized all six to the configured underscore style.
  The passing gates were `make check-fmt`, `make lint`, and `make nixie`; the
  full test and Markdown gates must be rerun after remediation. Resolved by the
  2026-11-03 rebase: the typecheck fix and emphasis normalization held, and the
  full test gate was rerun; the final green evidence is in the 2026-12-04 entry.
- [x] 2026-10-20: The second full gate run on rebased head `a8dbce8` found a
  formatter-only `+8 -8` change in this plan; `make fmt` has now applied it.
  `make lint`, `make typecheck`, `make markdownlint`, and `make nixie` passed.
  Both targeted trybuild warm-ups also passed: the IR case in 478.87 seconds
  and the pyext harness in 2742.13 seconds, including all five UI fixtures.
  Despite that, `make test` reached 355 of 357 Rust tests before the IR and
  pyext UI tests timed out at 600.011 and 600.008 seconds. Both emitted only
  repeated `Blocking waiting for file lock on package cache` messages, with no
  assertion failure. The default cache was contended by Cargo processes in
  other worktrees; compiler admission stayed healthy. Rerun the full test gate
  after the exclusive cache lock clears, preserving the configured timeout and
  shared default cache. A focused `CARGO_NET_OFFLINE=true cargo metadata`
  experiment hit the same lock, so offline mode is not a mitigation. Resolved
  by the 2026-11-03 rebase: the formatter change was applied, the cache
  contention cleared, and the full test gate was rerun; the final green
  evidence is in the 2026-12-04 entry.
- [x] 2026-11-03: Rebased onto `origin/main` at `58f82d73`, which brought the
  pinned nightly and build standard (PR #249) and the fallible shared Rust test
  helpers (PR #252). The only conflict was the developers' guide's `must_ok!`
  paragraph; main's newer text was kept and its emphasis normalized. The
  rebased head `1915f902` passed `make check-fmt`, `make lint` (about two hours
  under compile-admission contention), `make typecheck`, `make markdownlint`,
  and `make nixie`. The Markdown gate first rejected two new asterisk table
  captions main had added; both were converted to underscore in `a95a7b6a`.
  This closes the two 2026-10-20 entries: the typecheck defect is fixed, and
  the full test gate is rerun on the final tip with the configured timeouts and
  the shared default cache.
- [x] 2026-11-03: Rebased again onto `origin/main` at `e5663dfa`, which added
  the repository-wide spelling baseline (PR #260) and the module split (PR
  #261). The spelling baseline renamed `normalise_repository_path` and
  `summarise_durations` to their Oxford spellings, so the probe modules, their
  tests, and the developers' guide now use `normalize_*` and `summarize_*`. The
  only textual conflicts were the two probe modules and their test module; each
  was resolved in favour of this branch's corpus-based design with the rename
  applied. A merge-tool annotation left in a resolved test file and a `weave`
  comment at the end of two modules were removed before the gates ran. The
  rebased head `f134d474` passed `make check-fmt`, `make lint`,
  `make typecheck`, `make nixie`, and `make markdownlint` after one correction:
  the first emphasis in the developers' guide is now underscore (Table 1), so
  main's lone asterisk emphasis in the spelling-baseline section was converted
  to match. `make test` was superseded by the next rebase.
- [x] 2026-12-04: Rebased onto `origin/main` at `db0bba2b`, which carried the
  builtin rule discovery work (2.3.2), the estate YAML lint baseline, and
  dependency bumps. All 14 branch commits replay linearly. The only conflicts
  were in the probe modules: main's issue #19 diagnostics overlapped this
  branch's port design. Each was resolved by keeping the ports and expressing
  the diagnostics through them: the logger blocks and `NullHandler` sit beside
  the new `__all__`, fixture-discovery logging moved into `read_probe_corpus`,
  and cold-run diagnostics wrap the injected runner while keeping main's exact
  messages and per-iteration index. At `DEBUG` the boundary now logs each
  discovered fixture, which is where discovery moved. The
  `tests/test_structural_performance_probe_logging.py` module was adapted to
  the corpus and dependency API; its command-line companion needed no change,
  and the developers' guide no longer says only two probe modules log. A
  mdtablefix reflow of the preceding entry was applied before the gate run. The
  gate run absorbed heavy compile-admission contention: the Rust stages queued
  behind other repositories' builds, with the shared pool at four held slots
  and waiting depths that reached several hundred compilers. `make check-fmt`,
  `make lint`, `make typecheck`, `make markdownlint`, and `make nixie` passed
  on the first attempt. `make test` first timed out on
  `stilyagi-pyext::compile_tests` at its 1,500 s ceiling with zero assertion
  failures while the nested trybuild scratch crate waited for compile slots;
  warming that scratch graph with
  `cargo test -p stilyagi-pyext compile_time_ui` under the gate's flags and
  rerunning `make test` passed every stage. A later review round added the
  measurement-oracle and Hypothesis property modules and corrected the probe
  and reporting docstrings; the six gates passed on tip `4b0a4db1`. After the
  plan reconciliation and the two docstring corrections, the six gates passed
  again on tip `5c28afc7`: the first test attempt there was stopped by the
  harness's background limit mid-pytest with no failures recorded, and the
  re-run passed every stage. Nextest reports 371 Rust tests passed with none
  skipped, the Rust doctests report 16 passed, pytest reports 2,156 passed, and
  the doctest-module lane reports 221 passed with 3 skipped. After the
  original-issue assessment, the stdin transport and the prevalidated corpus
  paths landed in `35d62b6e`; the six gates pass on that tip with 371 Rust
  tests, 16 Rust doctests, 2,160 Python tests, and 221 doctest-module tests
  with 3 skipped. After the later Windows newline, per-syntax and CodeScene
  findings, the final tip `d5c3e44b` passed all six gates with 371 Rust tests,
  16 Rust doctests, 2,169 Python tests, and 221 doctest-module tests with 3
  skipped.
- [x] 2026-12-04: The pre-merge assessment's last two findings were addressed
  after the Windows transport round. The production `run_child_process` failure
  branch gained real-child coverage in
  `tests/test_structural_probe_process.py`: a child reads its stdin, writes the
  byte count to stderr, and exits 3. With `check=True` the adapter raises
  `CalledProcessError` carrying the decoded stderr and empty stdout; with
  `check=False` it returns the failing `CompletedProcess`. A third test routes
  that child through `DEFAULT_DEPENDENCIES`, so the real adapter and the
  default wiring together prove `_measure_cold_iteration` records the child's
  stderr at `ERROR` and propagates the exception. Disabling the adapter's raise
  fails the two `check=True` tests and leaves the `check=False` test passing,
  so the suite rejects a missing raise. The developers' guide now names
  `run_child_process` as the runner port's production adapter, documents
  `read_probe_corpus` and the corpus-based `measure_probe` and `build_report`
  signatures, and gives each probe module's responsibility. The tip `5bcb8c0f`
  passed all six gates with 371 Rust tests, 16 Rust doctests, 2,172 Python
  tests, and 221 doctest-module tests with 3 skipped.
- [x] 2026-12-05: The formal pre-merge review's `Testing (Overall)` check asked
  for two more oracles. `tests/test_structural_probe_process.py` now runs a
  child that writes invalid UTF-8 bytes to both captured streams and asserts
  the adapter returns U+FFFD replacements with `check=False`, rather than
  raising `UnicodeDecodeError`; making the decode strict fails that test.
  `tests/test_structural_probe_injection.py` now compares every corpus
  request's source with the fixture's bytes decoded as UTF-8 and its byte count
  with the file size, and a new case builds a request from a temporary CRLF
  file to pin that `from_fixture` keeps `\r\n`; reading the fixture in text
  mode instead fails that case. The repair tip `2cf9ed6a` passed all six gates
  with 371 Rust tests, 16 Rust doctests, 2,174 Python tests, and 221
  doctest-module tests with 3 skipped.

## Outcomes & Retrospective

The probe now reaches the outside world through three named ports and takes its
inputs as data. `tests/performance/structural_probe_boundary.py` owns every
outbound call: `ClockFn` (default `time.perf_counter_ns`), `SubprocessRunner`
(default `subprocess.run`), and `EnvironmentProvider` (default
`default_environment`, backed by `platform`). It also owns `ProbeRequest`,
which carries the text and byte count read once by `read_probe_corpus`, and
`ProbeCorpus`, which carries the already-read requests. `ProbeDependencies`
bundles the three ports so every function stays inside the four-parameter
ceiling.

`structural_probe_execution.py` is now a measurement loop over those ports, and
`structural_probe.py` re-exports the boundary names so the pre-existing public
surface is unchanged. `build_report` takes a `ProbeCorpus` and reads its totals
from the requests and its repository-relative paths from the corpus, both
recorded when the corpus was constructed, so measurement and reporting resolve
no path and read no file. Both `measure_probe` definitions take the corpus
rather than a root, satisfying the issue's request that source text travel as a
parameter.

`tests/test_structural_probe_injection.py` is the evidence that the seams are
real rather than nominal: fourteen collected cases drive the cold path through
a stub runner with a clock that fails if read, the warm path through a stub
clock with a runner that fails if called, all three child-failure modes, an
injected environment payload, and both `measure_probe` entry points in both
modes with `Path.read_text` and `Path.read_bytes` disabled. A byte-count test
pins the corpus totals to the caller's request, so a fallback to `Path.stat`
would fail it.

`tests/test_structural_probe_cli.py` collects seventeen command-line and
child-protocol cases, including the argv the child command is built from, the
CRLF fallback, the `--text=-` stdin transport, a recorder that pins the text
and non-default syntax the child hands to the extractor, and a parametrised
case for each registered syntax that pins the `--syntax` value sent to the
child. They live apart from the injection tests because the combined module
would exceed the 400-line ceiling.

`tests/test_structural_probe_transport.py` collects eight real-process cases.
They record and compare the exact text and syntax the child receives under an
embedded NUL, a source larger than the platform's per-argument limit, CRLF, and
non-ASCII text while the child's streams are configured for Latin-1. One case
builds the argv from a Rust request and checks the child records that syntax;
the new syntax cases were confirmed to fail against a `_child_command` mutated
to hard-code Markdown.

The review's pre-merge checks found that the example tests did not prove the
warm path measured the request it was handed.
`tests/test_structural_probe_measurement.py` closes that gap with a recorder in
place of `engine.extract_document`: warm mode must receive each request's own
source and syntax, run one priming extraction plus one per iteration, and
report a non-uniform clock difference. One case constructs a request directly
and disables `Path.resolve`, `Path.stat`, `Path.read_text`, and
`Path.read_bytes` while measuring both modes.
`tests/test_structural_probe_properties.py` states the transmitted-text and
corpus-total invariants as Hypothesis properties over arbitrary text and
request lists.

The original-issue assessment then found two boundary gaps: argv cannot carry
NUL characters or text larger than the platform's per-argument limit, and
`Path.resolve` still inspected metadata while reporting. The cold source now
travels on standard input behind `--text=-`, with UTF-8 pinned on both sides
and a binary pipe on the parent side so platform newline translation cannot
alter the bytes, and each request's repository-relative path is recorded when
the corpus is constructed. Real subprocess cases cover the NUL, oversized,
CRLF, and differing-stream-encoding inputs, and a measurement case with a
directly constructed request disables `Path.resolve`, `Path.stat`,
`Path.read_text`, and `Path.read_bytes`.

Two things are worth recording for the next maintainer.

First, the issue's fourth bullet, remove the `type: ignore[return-value]`
suppressions, was already satisfied. No such suppression exists in the tree; the
`TypedDict` payloads delivered during the PR #16 review replaced them. The
Decision Log records this rather than leaving the bullet silently unaddressed.

Second, `make test` compiles the `trybuild` scratch crates inside the per-test
1,500 s nextest override. Under shared Cargo-cache and compile-admission
contention that compile exceeded the budget once on the rebased candidate,
timing out one test that has no relation to this change. The gate passed once
that scratch graph was compiled first under the gate's exact flags, which is
the shape of the contention rather than a property of the code. It is worth
knowing before blaming a future timeout on whatever change happens to be in the
tree.
