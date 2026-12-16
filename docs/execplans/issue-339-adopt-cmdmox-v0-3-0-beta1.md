# Adopt CmdMox v0.3.0-beta1

This ExecPlan is a living document. The sections `Progress`,
`Surprises & Discoveries`, `Decision Log`, and `Outcomes & Retrospective` must
be kept up to date as work proceeds.

This document must be maintained in accordance with `AGENTS.md` and the
[ExecPlan conventions](https://github.com/leynos/stilyagi/blob/main/docs/contents.md).
It is named for the branch `issue-339-adopt-cmdmox-v0-3-0-beta1`.

## Purpose / big picture

This repository mocks external commands in its test suite with CmdMox, pinned at
`cmd-mox==0.2.0`. CmdMox 0.3.0-beta1 is published. This plan upgrades the pin,
migrates every test that the
[v0.3.0 migration guide](../cmd-mox-v0-3-0-migration-guide.md) affects, vendors
both upstream guides into `docs/`, and produces an evidence-led postmortem
about adopting the library. The postmortem is a deliverable in its own right:
it tells the CmdMox maintainers what a real suite found hard, ambiguous, or
missing.

After this work a contributor can run `make test` on a clean checkout, and the
222 CmdMox-driven expectations in `tests/` still fail when the code under test
changes in a way they were written to catch. Nothing in `tests/` imports a
module outside the documented `cmd_mox` public surface. Both upstream guides
live in `docs/` with a provenance note, and
`docs/postmortems/cmd-mox-v0-3-0-beta1-adoption.md` records what adoption cost
and what it revealed.

## Conformance basis

- Issue: <https://github.com/leynos/stilyagi/issues/339>, which carries the
  objective, the repository-specific scope survey, the acceptance criteria, and
  the scope-control clause.
- Upstream release: CmdMox `v0.3.0-beta1`, tag commit
  `8eca9687054742ea6f33c22a45b05e8d8ad578cd` (verified independently with
  `git rev-parse 'v0.3.0-beta1^{commit}'`), published on PyPI as `0.3.0b1`.
- Upstream guides: `docs/users-guide.md` and `docs/v0-3-0-migration-guide.md`
  at that commit, vendored respectively to `docs/cmd-mox-users-guide.md` and
  `docs/cmd-mox-v0-3-0-migration-guide.md`.
- Repository guidance: `AGENTS.md`, `docs/developers-guide.md` (sections on the
  Python test suite and on `cmd-mox`), and `docs/scripting-standards.md`
  (section "Mocking external executables with cmd-mox").
- No Terms of Reference or technical-design identifiers exist for this work.
  The binding requirements are the issue's acceptance criteria, reproduced in
  the milestone acceptance items below.

Trace: `ISSUE-339-AC-{1..13}` → `EP-M{1..6}` → acceptance evidence in
`Acceptance evidence` of each milestone.

## Context and orientation

### What the repository is

Stilyagi is a prose linter: a Python package under `python/stilyagi` that calls
a Rust extension, built through PyO3 and maturin, with the workspace manifest at
`Cargo.toml` and the extension crate under `crates/stilyagi-pyext`. The Python
tests live in `tests/` with shared helpers under `tests/support/`. The Makefile
is the single entry point for every gate (`make check-fmt`, `make lint`,
`make typecheck`, `make test`, `make markdownlint`, `make nixie`), and
`make all` composes them.

### The command-mocking surface

Seven modules use CmdMox, through the `cmd_mox` pytest fixture registered by
`pytest_plugins = ("cmd_mox.pytest_plugin",)`:

| Module                                  | Doubles                  | What the test proves                     |
| --------------------------------------- | ------------------------ | ---------------------------------------- |
| `tests/support/build_tools_harness.py`  | 2 stubs                  | Shared stand-ins for `mold` and `rustup` |
| `tests/test_build_tools_check.py`       | 12 stubs                 | `scripts/build_tools.py check` preflight |
| `tests/test_build_tools_install.py`     | 11 stubs                 | `scripts/build_tools.py install`         |
| `tests/test_makefile_recipes.py`        | 1 parametrized spy block | `make lint` stage order                  |
| `tests/test_makefile_ruff_commands.py`  | 1 parametrized spy block | Ruff pin honoured by every target        |
| `tests/test_make_test_execution.py`     | 4 spy blocks             | `make test` phase order and preflight    |
| `tests/test_make_test_doc_execution.py` | 5 spy blocks             | `make test-doc` phase order              |

Two mechanisms appear:

1. **Cross-process shims.** `tests/support/build_tools_harness.py:run_script`
   runs `scripts/build_tools.py` as a subprocess whose `PATH` holds only
   CmdMox's shim directory plus a directory holding a `python3` symlink. The
   test then reads `cmd_mox.journal` to prove what did and did not run. This is
   the mechanism the user's guide documents under
   [Point a tool at a shim by absolute path](../cmd-mox-users-guide.md#point-a-tool-at-a-shim-by-absolute-path)
   and [The journal](../cmd-mox-users-guide.md#the-journal).
2. **`CommandRunner`.** The four Makefile modules construct
   `CommandRunner(cmd_mox.environment).run(Invocation(...), env)` to run `make`
   itself, so that every tool `make` shells out to lands on a shim. This is the
   subject of migration-guide section 12: `CommandRunner` is importable but
   undocumented.

### Why section 12 blocks the upgrade

`cmd_mox.command_runner.CommandRunner` is not in `cmd_mox.__all__`, has no
entry in the user's guide's API reference, and upstream issue
<https://github.com/leynos/cmd-mox/issues/419> proposes replacing it, noting
that `CommandRunner.run` "has no production caller; only
`cmd_mox/unittests/test_command_runner.py` calls it". The four Makefile modules
are therefore depending on a documented-nowhere surface that upstream has
already scheduled to change. The upgrade must replace it with a documented
route.

### Survey of migration-guide sections against this repository

The table records the finding for each section; details appear in the milestone
that discharges it. "N/A" means the affected construct does not appear anywhere
in `tests/`, `python/`, or `scripts/`, confirmed by grep.

| Guide section                                               | Applies? | Finding                                                                 |
| ----------------------------------------------------------- | -------- | ----------------------------------------------------------------------- |
| 1. Python 3.12+                                             | No       | `requires-python = ">=3.14"`; venv on CPython 3.14.7                    |
| 2. One argument expectation per double                      | No       | No `with_args()`/`with_matching_args()` at all                          |
| 3. Literal strings or comparators in `with_matching_args()` | No       | Not used                                                                |
| 4. Valid counts, spy counts verified                        | No       | No `times()` or `times_called()`                                        |
| 5. Ordering toggles                                         | No       | No `in_order()` or `any_order()`                                        |
| 6. `CommandDouble` as a plain class                         | Review   | No ad hoc attributes, no weakrefs, no caught spy misuse                 |
| 7. `with_env()` values from the invocation                  | No       | No `with_env()`; handlers read no `os.environ`                          |
| 8. Close standard input                                     | Review   | `Invocation(..., stdin="")` is passed; shims inherit the caller's stdin |
| 9. `cmd_mox.ipc.wire` payloads                              | No       | No hand-built IPC payloads                                              |
| 10. Passthrough handler failures                            | No       | No custom `passthrough_handler`                                         |
| 11. Diagnostic text                                         | Review   | No test asserts on CmdMox error text                                    |
| 12. Stop importing moved internal names                     | **Yes**  | Four modules import `cmd_mox.command_runner.CommandRunner`              |
| 13. IPC limits and observability                            | No       | Messages are small; at most a handful of shims at once                  |
| 14. `create_shims` rename                                   | No       | Not called                                                              |
| 15. Platform override                                       | No       | Neither `CMD_MOX_PLATFORM_OVERRIDE` nor `platform=`                     |
| 16–20. Record/replay fixtures                               | No       | Record and replay are unused                                            |

The guide has twenty numbered sections, not the twenty-three the issue's survey
described. Sections 21 to 23 do not exist at the `v0.3.0-beta1` tag: the double
aliases are still documented in that tag's user's guide, and neither
`response_policy` nor `InvocationMatcher` is covered by a numbered section.
Those rows are therefore removed rather than recorded as inapplicable.

### External commands the code under test runs

`scripts/build_tools.py` runs `curl`, `tar`, `rustup` and `mold`; all four are
covered by stubs. `make` shells out to `uv`, `cargo`, `rustfmt`, `whitaker`,
`mdtablefix`, `markdownlint-cli2`, `python`, `pylint`, `ambrleaks`, `nixie` and
`cygpath`; the Makefile test modules cover the subset whose order or argument
vector is a contract, through spies. `tests/support/build_tools_harness.py`
also imports `cuprum` directly for `CommandResult`, in the in-process tests
that replace the catalogue runner. Those in-process tests deliberately do not
use CmdMox: they call the orchestration with a fake runner object, which is a
different seam and is out of scope.

## Constraints

- Only `cmd-mox==0.3.0b1` from PyPI. No unreleased checkout, no Git-pinned
  revision, no vendored patch of the library.
- Every CmdMox import comes from `cmd_mox` or another documented module named
  in the user's guide. No `cmd_mox.controller`, `cmd_mox.command_runner`,
  `cmd_mox.expectations`, or `cmd_mox.ipc.server`.
- The vendored guides are generated output. They are never hand-edited; a
  refresh is a re-run of the vendoring tool against a new tag.
- `cmd-mox` is a development dependency only. It must not enter the runtime
  dependency set or the wheel.
- The existing behavioural contracts are preserved. Every test that fails today
  when its subject is broken must still fail when that subject is broken.
- No speculative abstraction. Where CmdMox lacks a capability, the gap is
  documented and raised upstream, not papered over with a local wrapper.
- `AGENTS.md` file-size rule: no code file over 400 lines.
- Python style: en-GB-oxendict spelling, NumPy docstrings, `pathlib` over
  `os.path`, no bare `except`, no `Any` without a comment.

## Tolerances (exception triggers)

- Scope: if the migration requires changes outside `tests/`, `docs/`,
  `pyproject.toml`, `uv.lock`, `AGENTS.md` and `Makefile`, stop and escalate.
- Test deletions: if any existing CmdMox-driven test cannot be expressed on
  the public API, stop and escalate rather than deleting or weakening it.
- Dependency: if `cmd-mox==0.3.0b1` cannot resolve against the existing
  `cuprum==0.1.0` pin, stop and escalate. (Upstream added the Cuprum dependency
  after beta1, so this is not expected to trigger.)
- Gate health: if a gate fails on a file this branch does not touch, compare
  the blob identity against `main` before treating it as this branch's
  regression.
- Upstream blocker: if the upgrade cannot complete without an unlanded
  upstream fix, record the evidence, stop, and escalate. A partial upgrade is
  never presented as complete adoption.

## Risks

- **`CommandRunner` has no documented replacement.** If the Makefile tests
  cannot be rebuilt on a documented route, they may need to use a plain
  `subprocess.run` with the shim directory on `PATH`, which changes what the
  test exercises (it no longer applies CmdMox's environment-merge semantics).
  Mitigation: prototype both routes in `EP-M3` and pick the one that keeps the
  test's contract.
- **Timing.** These tests run `make` under shims, so they are already the
  slowest Python tests. A regression in shim startup would be attributed to the
  upgrade unless measured before and after. Mitigation: `EP-M1` records a
  baseline.
- **Flakiness under `pytest-xdist`.** The suite runs `-n auto`. CmdMox scopes
  its shim directory by worker and PID; the measurement must confirm that still
  holds.
- **Compile admission.** Rust gates queue behind a shared compiler pool, so
  wall-clock comparisons of `make test` include queue time. Mitigation: the
  benchmark measures the Python suite alone, with the extension already built.

## Milestones

Each milestone leaves the repository in a state that can be committed and, if
later work is postponed, continued from.

### EP-M1 — Baseline and prerequisites

Record what the repository looks like before the upgrade, so every later claim
is comparative rather than absolute.

Work:

1. Verify the pin: `cmd-mox==0.2.0` in `pyproject.toml`, resolved in
   `uv.lock`.
2. Confirm `cmd-mox==0.3.0b1` is on PyPI and that the sdist's `cmd_mox`
   package is byte-identical to the tagged source tree.
3. Record the baseline: Python test-suite wall clock (serial and `-n auto`),
   the count of CmdMox references, and the count of test-support lines in the
   seven modules.
4. Confirm `cuprum==0.1.0` still resolves alongside `cmd-mox==0.3.0b1`.

Acceptance evidence: a `Baseline` section appended to
`docs/postmortems/cmd-mox-v0-3-0-beta1-adoption.md` with the commands and their
recorded output.

### EP-M2 — Vendor the upstream guides

Work:

1. Check out the upstream repository at the verified tag commit, independently
   of the vendoring tool.
2. Run `scripts/vendor_tagged_guides_cli.py` from `agent-helper-scripts` with
   the two `--map` pairs named in the issue.
3. Verify reproducibility by re-running into a clean `docs/` and diffing.
4. Run `make fmt`, `make markdownlint`, and `make spelling`.
5. Index both guides in `docs/contents.md` and reference them from the
   developer's guide's test guidance.

Acceptance evidence: the two files exist with the generated provenance note;
`podman`-free re-run is byte-identical; `make markdownlint` and `make spelling`
pass.

### EP-M3 — Replace the `CommandRunner` route

This is the blocking migration. It is a prototyping milestone: two candidate
routes are built and measured, one is kept, and the other is deleted before the
milestone closes.

Work:

1. Prototype route A: run `make` through `subprocess.run`, with the shim
   directory on `PATH` and `CMOX_IPC_SOCKET` inherited, mirroring the user's
   guide's absolute-path recipe.
2. Prototype route B: register a `spy("make").passthrough()` and invoke `make`
   as an ordinary shimmed command.
3. Keep the route that preserves the existing contract: the same stage
   ordering assertions, the same argument-vector assertions, and the same
   failure-propagation assertions, all still able to fail.
4. Delete the other prototype and remove `cmd_mox.command_runner` from every
   import.

Acceptance evidence: `grep -rn "command_runner" tests/` returns nothing; the
four Makefile modules' tests pass; breaking each assertion's subject makes the
corresponding test fail.

### EP-M4 — Pin, migrate, and verify

Work:

1. Pin `cmd-mox==0.3.0b1` in `pyproject.toml` and regenerate `uv.lock`.
2. Apply every "Review" finding from the survey table that turns out to
   require a change, and record the "No" findings with their evidence.
3. Close standard input in `run_script`, the one other place the suite spawns
   a process that reaches a shim, so section 8's obligation holds irrespective
   of `-s`.
4. Run the full gate: `make fmt`, `make check-fmt`, `make typecheck`,
   `make lint`, `make test`, `make markdownlint`, `make nixie`.
5. Show the suite still detects failures: break the code under test for a
   representative sample and confirm the expected verification failure.
6. Confirm the wheel carries no `cmd-mox` requirement (INV-4).

Acceptance evidence: every gate green; the mutation evidence table appended to
the postmortem.

### EP-M5 — Measure performance

Work:

1. Re-run the `EP-M1` measurements under equivalent conditions.
2. Report suite wall clock, serial and under `-n auto`; per-test time for the
   four Makefile modules; and any change in shim start-up cost.
3. Separate CmdMox overhead from queue time and from the code under test.

Acceptance evidence: a `Performance` section with methodology, repetitions,
variability, and raw results.

### EP-M6 — Postmortem and delivery

Work:

1. Complete `docs/postmortems/cmd-mox-v0-3-0-beta1-adoption.md`: documentation,
   API flexibility, API ergonomics, engineering outcomes, and upstream
   recommendations.
2. Search upstream for existing issues before raising any; link each finding
   to an existing issue or a newly raised one.
3. Open the pull request, link the postmortem from issue 339, and shepherd the
   PR to a merge.

Acceptance evidence: the postmortem exists and is linked from both the issue
and the PR; every actionable finding carries an issue link.

## Verification plan

### Obligations

- **INV-1 — No undocumented API.** No file under `tests/` imports a CmdMox
  module other than `cmd_mox` itself. *Method:* `ruff` `TID` plus an explicit
  grep gate in the migration test. *Artefact:* a test asserting the import
  surface. *Discharge:* the test fails if any test module imports
  `cmd_mox.command_runner`.
- **INV-2 — Contract preservation.** Each of the four Makefile modules still
  fails when the ordering or argument-vector contract it asserts is broken.
  *Method:* seeded mutation, one per module, each rejected for the intended
  reason. *Discharge:* the expected failure appears in each mutant run.
- **INV-3 — Provenance.** Both vendored guides are reproducible from the tag.
  *Method:* re-run and byte-compare. *Discharge:* `diff` reports no difference.
- **INV-4 — Dependency placement.** `cmd-mox` stays a development dependency.
  *Method:* inspect the built wheel's metadata. *Discharge:* no `cmd-mox` line
  in the wheel's `Requires-Dist`.

### Non-vacuity

Each invariant is paired with a seeded or structural fault that it rejects:
INV-1 with a deliberate `from cmd_mox.command_runner import CommandRunner`
line; INV-2 with the three mutations already named in the developer's guide
(deleting the doctest phase, dropping one of its paths, joining the phases with
`;`); INV-3 with a one-character edit to a vendored file; INV-4 with the
wheel-metadata probe. A passing run in which every one of those faults also
passed would be reported as a failed verification, not a success.

### Axioms

- CmdMox's documented behaviour, as vendored, is taken as given. The plan does
  not verify CmdMox internals.
- The host provides `make`, `bash`, and a POSIX process model. Windows is
  outside this plan's evidence; the tests that matter here are not
  Windows-gated today.
- Compiler-queue time is environmental and is excluded from the Python-only
  benchmark.

## Progress

- [x] EP-M1 Baseline recorded (2026-12-16): pin 0.2.0, 157 `cmd_mox`
  references, 29 stubs, 14 spies, 17 handlers, 1,542 lines, median 40.20s for
  the six test modules.
- [x] EP-M2 Guides vendored and gates green (2026-12-16): both files
  reproducible byte-for-byte, `make check-fmt`, `make markdownlint` and
  `make spelling` pass.
- [x] EP-M3 `CommandRunner` replaced (2026-12-16): route A (plain subprocess
  under the fixture's shim `PATH`) kept; route B (a `passthrough()` spy on
  `make`) rejected because it replaces the subject of the test.
- [x] EP-M4 Pinned, migrated, all gates green (2026-12-16): CI `lint-test`
  passed in 6m23s, covering formatting, Markdown, spelling, Mermaid, typecheck,
  the full lint stage (Ruff, Interrogate, Pylint, the df12 Pylint messages,
  ambrleaks, `cargo doc`, Clippy, Whitaker), dead code, duplication, docstring
  examples and coverage. The Linux and Windows release builds also pass; the
  two macOS release builds were still queued for hosted runners.
- [~] EP-M5 Performance measured in part (2026-12-16): the baseline is exact;
  the post-upgrade comparison is not, because the host was saturated. The
  limitation and the one isolating measurement (`test_maturin_build.py` at 948
  s with no CmdMox involved) are recorded in the postmortem.
- [~] EP-M6 Postmortem complete and draft PR open
  (<https://github.com/leynos/stilyagi/pull/356>). Three CodeRabbit passes
  raised 11 findings; the nine that were valid are fixed and the two that
  quoted the generated guide are recorded upstream as #536. Awaiting the two
  macOS release builds, which are required checks and were queued for hosted
  runners.

## Surprises & Discoveries

- The tagged `v0.3.0-beta1` migration guide has no Cuprum dependency;
  upstream added `cuprum==0.2.0b3` after the tag. This repository pins
  `cuprum==0.1.0`, so the two do not collide. Recording the tag-time fact
  prevents a later reader from "fixing" a conflict that does not exist.
- The tag's migration guide carries `<!-- markdownlint-disable MD024 -->`, and
  the vendored copy keeps it verbatim, which is why two "Before"/"After"
  heading pairs coexist under this repository's Markdown gate without a local
  exemption.
- Ruff 0.16 formats Python fenced blocks inside Markdown, so a guide formatted
  only by `mdtablefix` fails `make check-fmt`. The vendoring tool accepts one
  formatter command, so the composition lives in
  `scripts/vendor-guide-formatter.sh`. This is the one place the issue's
  documented invocation had to be extended, and the extension is a repository
  script rather than a hand edit of the generated file.
- CmdMox 0.3.0's shims read standard input through to EOF before reporting a
  call, so a child process whose input pipe stays open hangs until
  `CMOX_IPC_TIMEOUT`. The old `CommandRunner` passed `stdin=""`, which closed
  the pipe. The replacement helper must pass `stdin=subprocess.DEVNULL`, and a
  test that omits it fails by timeout rather than by assertion. This is
  migration-guide section 8, which the survey classed "Review"; the review
  found a real obligation.
- The same obligation was latent in `run_script` in
  `tests/support/build_tools_harness.py`, which spawns `build_tools.py` with no
  `stdin` argument. Under pytest's default capture the inherited descriptor is
  `/dev/null`, so the nested shims see EOF and nothing hangs. With capture
  disabled the inherited descriptor is whatever launched the suite, and when
  that is an open, non-terminal stream the shims read it to EOF and block; a
  probe reproduced exactly that, and its absence under default capture, on the
  0.2.0 pin. When the inherited stream is a terminal the shim does not read it
  at all, so the hazard is conditional rather than universal. It is still worth
  removing, because a test whose outcome depends on how the suite was launched
  is a flake waiting for the wrong terminal. `run_script` now passes
  `stdin=subprocess.DEVNULL` explicitly, which makes the test independent of
  how the suite is invoked.

- **The 0.3.0 shim imports `uuid` at module scope, and that exposes a
  `cmd_mox/platform.py` collision.** A shim is `#!/usr/bin/env python3`, so its
  interpreter is whatever `python3` the caller's `PATH` resolves. When the shim
  is a symbolic link, at least CPython 3.12 puts the *resolved* directory — the
  `cmd_mox` package directory — on `sys.path`, so the new top-level
  `import uuid` reaches `platform` and finds `cmd_mox/platform.py` instead of
  the standard library module. That module has no `system()`, and the shim dies
  with `AttributeError: module 'platform' has no attribute 'system'` before it
  reports anything. The 0.2.0 shim imports no module that reaches `platform`,
  so it ran under the same interpreter. Upstream tracks the collision, and this
  consequence, as <https://github.com/leynos/cmd-mox/issues/425>.
- The Makefile test modules hit this and the build-tools modules did not,
  which located the cause: `tests/support/build_tools_harness.py` already puts a
  `python3` symlink to `sys.executable` on the child's `PATH`, because its
  shims need one. The Makefile modules passed the inherited `PATH`, which on
  this host resolves `python3` to `/usr/bin/python3.12`. The fix is the same
  move in `tests/support/make_under_shims.py`, and it is worth having
  independently: the shims and the test then share one interpreter rather than
  whatever the host offers.

## Decision Log

- Decision: vendor both guides rather than linking to GitHub. Rationale: the
  repository's own documentation is the reference contributors read, and a
  pinned copy keeps working offline and after upstream edits its `main`. Date:
  2026-12-16.
- Decision: replace `CommandRunner` with a plain `subprocess.run` helper
  (`tests/support/make_under_shims.py`) rather than a `passthrough()` spy on
  `make`. Rationale: the subject of these tests is the real `make` process and
  its recipe graph. A passthrough spy still runs real `make`, but it would also
  journal `make` into the CmdMox journal that the ordering assertions index
  into, and it routes the call through the shim's own `PATH` rewriting rather
  than leaving the fixture's `PATH` alone. The plain-subprocess route keeps
  every existing assertion's meaning and uses only the documented
  `cmd_mox.environment.shim_dir` and `cmd_mox.journal`. Date: 2026-12-16.
- Decision: keep `uv.lock`'s `revision = 3` rather than accepting the
  `revision = 5` this host's newer uv writes. Rationale: the revision bump is
  uv-version churn unrelated to the upgrade, and `uv lock --check` accepts
  revision 3. Keeping it makes the lock diff the dependency change alone. Date:
  2026-12-16.
- Decision: pin the shim's interpreter in `make_under_shims.py` rather than
  work around the `platform` collision some other way. Rationale: it is the
  technique the build-tools harness already used, it removes the dependency on
  the host's `python3` for any reason, and it leaves the upstream defect to
  upstream. A local `sys.path` hack would have papered over a bug that is
  upstream's to fix, which the issue's scope control forbids. Date: 2026-12-16.

## Outcomes & Retrospective

What was delivered:

- The pin moved to `cmd-mox==0.3.0b1`, with `uv.lock` changed only for that
  package.
- The blocking migration is done: four Makefile test modules no longer import
  `cmd_mox.command_runner.CommandRunner`. They use
  `tests/support/make_under_shims.py`, which runs the real `make` under the
  fixture's shim `PATH` and reads the journal for its evidence.
- Both upstream guides are vendored from `v0.3.0-beta1` and reproduce
  byte-for-byte. `scripts/vendor-guide-formatter.sh` composes the two
  formatters this repository's format gate needs.
- `tests/test_cmd_mox_import_surface.py` guards the documented import surface,
  with cases proving it rejects the removed import, a comma-separated variant,
  and ignores import-shaped text in strings.
- Five seeded faults each produce the expected failure; a sixth passed for a
  reason that is recorded.
- The postmortem covers documentation, API flexibility, API ergonomics,
  engineering outcomes, performance and seven upstream findings, three of which
  are filed as cmd-mox issues 425, 535 and 536.
- Every deterministic gate passes in CI, including the Rust gates this host's
  compile queue never freed.

What was learned, in the order it mattered:

1. The issue's own survey was slightly wrong, and copying it into the record
   propagated the error. The migration guide has twenty sections, not
   twenty-three, and section 12 does not name `CommandRunner`. Two review
   passes caught this; the lesson is to check a supplied inventory against the
   source before restating it as fact.
2. A dependency bump can turn a latent host assumption into a hard failure.
   The 0.3.0 shim's new `import uuid` exposes the `cmd_mox/platform.py`
   collision only under the host interpreter, not the project's. Pinning the
   shim to `sys.executable` was already the pattern in one harness, which is
   why the other harness's omission stood out.
3. The local gate could not be run on this host, and the temptation was to
   keep retrying. The right move was to confirm the diff was Rust-neutral, run
   what could run, and let CI do the rest on a machine with a free compiler.
   The CI run passed in 6m23s.
4. A gate that scans only tracked files will pass locally on work in progress.
   The spelling failure that reached CI was one such case; running the gate on
   the exact tree that would be pushed is what the repository's instructions
   already ask for.

## Revision note

Initial draft, 2026-12-16: captures the survey, the six milestones, and the
verification obligations. No revisions yet.
