# Postmortem: adopting CmdMox v0.3.0-beta1

This document records what it cost to move this repository from CmdMox 0.2.0 to
the published 0.3.0-beta1 release, and what the move revealed about the
library. It is written for two audiences: this repository's maintainers, who
need to know what changed and what remains; and the CmdMox maintainers, who
asked downstream projects for exactly this kind of evidence.

The postmortem is evidence-led. Every measurement names the command that
produced it. Where a claim is an impression rather than a measurement, it says
so.

## Table of contents

- [Baseline](#baseline)
- [Scope of the upgrade](#scope-of-the-upgrade)
- [The upgraded suite still detects failures](#the-upgraded-suite-still-detects-failures)
- [Documentation](#documentation)
- [API flexibility](#api-flexibility)
- [API ergonomics](#api-ergonomics)
- [Engineering outcomes](#engineering-outcomes)
- [Performance](#performance)
- [Upstream recommendations](#upstream-recommendations)

## Baseline

Recorded before any change, on branch `issue-339-adopt-cmdmox-v0-3-0-beta1` at
commit `7aeb6106`, on the development host (Linux 6.12, 24 logical CPUs).

The pin was `cmd-mox==0.2.0` in `pyproject.toml`, resolved to 0.2.0 in
`uv.lock`. The interpreter was CPython 3.14.7 in `.venv`, built from
`pyproject.toml`'s `requires-python = ">=3.14"`.

The command-mocking surface, counted with `grep`:

| Measure                             | Count |
| ----------------------------------- | ----- |
| `cmd_mox` references under `tests/` | 157   |
| `.stub(` calls                      | 29    |
| `.spy(` calls                       | 14    |
| `.mock(` calls                      | 0     |
| `.runs(` handlers                   | 17    |
| `.returns(` calls                   | 26    |
| `.passthrough(` calls               | 0     |
| Modules using CmdMox                | 7     |
| Lines in those seven modules        | 1,542 |

The modules are `tests/support/build_tools_harness.py`,
`tests/test_build_tools_check.py`, `tests/test_build_tools_install.py`,
`tests/test_makefile_recipes.py`, `tests/test_makefile_ruff_commands.py`,
`tests/test_make_test_execution.py` and `tests/test_make_test_doc_execution.py`.

Wall clock for the six test modules, run serially through
`/tmp/issue339-bench.py --repetitions 3`, with the Rust extension already
installed and no compiler work in the measured window:

```plaintext
repetition 1: 36.42s exit=0
repetition 2: 48.27s exit=0
repetition 3: 40.20s exit=0
median 40.20s min 36.42s max 48.27s
```

The spread is large because the host runs other agents' builds at the same
time; the median is the figure used for comparison.

## Scope of the upgrade

The published release is on PyPI as `0.3.0b1`, and the `v0.3.0-beta1` tag
resolves to `8eca9687054742ea6f33c22a45b05e8d8ad578cd`. The sdist's `cmd_mox`
package is byte-identical to that commit's `cmd_mox` tree, and
`gh attestation verify` accepts the sdist against `leynos/cmd-mox`, so the
published distribution and the tagged source correspond.

Sections of the migration guide that apply, and those that do not, are recorded
in the ExecPlan at `docs/execplans/issue-339-adopt-cmdmox-v0-3-0-beta1.md`. The
vendored migration guide has twenty numbered sections, not the twenty-three the
issue's survey listed. Two imposed a change:

- **Section 8, standard input.** A CmdMox shim reads standard input to EOF
  whenever it is not a terminal, and 0.3.0 bounds that read by
  `CMOX_IPC_TIMEOUT`. The old `CommandRunner` passed `stdin=""`, which closed
  the pipe. The replacement has to pass `stdin=subprocess.DEVNULL`; a helper
  that forgets, and whose inherited stream is an open non-terminal one, waits
  until the timeout and then fails with a shim diagnostic. This was the one
  surprise of the upgrade.
- **Section 12, moved internal names.** This section does not itself mention
  `CommandRunner`. What it establishes is the policy that unexported modules
  are not a supported surface, and four Makefile test modules depended on one
  anyway. Replacing it was the whole of the upgrade's engineering work; see
  [Engineering outcomes](#engineering-outcomes). The obligation came from the
  library's public surface, not from a line in the guide, and that gap is
  recorded under [Upstream recommendations](#upstream-recommendations).

A third section needed only confirmation:

- **Section 11, diagnostic text.** No test asserted on CmdMox's own error
  text, but `tests/support/build_tools_harness.py` asserts on the application's
  diagnostics, and the survey checked that no CmdMox message reaches those
  assertions. It does not, so no change was needed.

Seventeen further sections were reviewed and needed no change, because the
construct they cover is absent or already compliant: 1 (Python 3.14 is above
the 3.12 floor), 2, 3, 4 and 5 (no `with_args()`, `with_matching_args()`,
`times()` or ordering toggles anywhere in the suite), 6 (no ad hoc attributes,
weak references or caught spy misuse), 7 (no `with_env()`), 9 (no hand-built
IPC payloads), 10 (no custom `passthrough_handler`), 13 through 15 (messages
are small, at most a handful of shims are open at once, `create_shims` and the
platform override are unused), and 16 through 20 (record-and-replay fixtures,
which this repository does not use).

## The upgraded suite still detects failures

An upgrade that leaves a suite green proves nothing on its own; a suite that
passes because its assertions no longer run is indistinguishable from one that
passes because the code is right. Five seeded faults were applied to the
upgraded tree, one at a time, each reverted immediately:

| Fault                                                               | Test that must fail                                       | Observed                                                           |
| ------------------------------------------------------------------- | --------------------------------------------------------- | ------------------------------------------------------------------ |
| Delete the doctest phase from the `test` recipe                     | `test_the_test_recipe_runs_both_pytest_phases`            | `expected the doctest pytest phase to run`                         |
| Drop `tests/support` from the doctest phase's paths                 | `test_the_test_recipe_runs_both_pytest_phases`            | `expected the doctest phase to name both paths`                    |
| Join the two pytest phases with `;` instead of `&&`                 | `test_a_failing_unit_phase_stops_the_recipe`              | `expected make test to fail when the unit suite fails`             |
| Swap the df12 Pylint and ambrleaks recipe lines                     | `test_lint_recipe_executes_df12_tools_before_rust_checks` | `expected df12 Pylint and ambrleaks before every Rust lint stage`  |
| Re-import `cmd_mox.command_runner.CommandRunner` into a test module | `test_every_cmd_mox_import_uses_a_documented_module`      | `imports undocumented CmdMox module(s) ['cmd_mox.command_runner']` |

Each failure names the contract that was broken rather than a traceback, so
each is evidence that the assertion ran and read the real journal. The first
three are the mutations the developer's guide already records for `make test`;
they still fail for the same reasons after the transport changed, which is the
strongest single statement that the migration preserved behaviour.

A fifth fault was tried and *passed*, and the reason is worth recording: remove
the shim directory from the `PATH` this repository's helper builds, and the
Makefile tests still pass, because CmdMox's pytest fixture has already
prepended its own directory. That is the documented mechanism working, not a
gap, and it is why the helper restates the shim directory only as a guard
rather than as the mechanism.

## Documentation

### Was the migration guide sufficient?

Yes, for the sections that applied. The impact table at the top is the most
useful part of the guide: it is keyed by "who is affected" rather than by API
name, so a reader can rule a section out in seconds. Three of the twenty
sections named a construct this repository uses; scanning for those names in
`tests/` was a matter of minutes.

### Which examples were useful?

Section 12's list is a plain inventory of moved names, which is what a
migration needs: it can be searched for directly rather than read. Sections 2
and 3 show the old and new form side by side, and the `tested-example` markers
gave confidence that the code shown is executed upstream.

### Where was the guide insufficient?

Two places.

First, section 8 (standard input) is filed under "Required if called: code that
runs commands with an open stdin pipe". This suite does not run commands with
an open stdin pipe: it passed `stdin=""` to `CommandRunner`, which closed the
pipe for the child. The obligation only appeared once the transport changed,
because a shim behaves differently from a plain subprocess. The guide's "who is
affected" column cannot express "callers of an undocumented helper that happens
to close stdin on your behalf", so a reader following the table would skip the
section and then spend time working out why a shimmed `make` hung.

Second, section 12 says only that these names "were never part of the
documented API, but were importable". It does not say what a caller should use
instead. For `CommandRunner` there is no documented replacement at all. The
guide's remedy ("import from the new private modules") would move the import
from one undocumented module to another, which is not a migration.

### Where did the implementer need to inspect upstream source?

Three times:

- To decide what `CommandRunner` actually does, since it is undocumented: read
  `cmd_mox/command_runner.py` at the tag. It resolves the command and runs
  `subprocess.run` with a timeout, mapping `FileNotFoundError`, `EACCES`,
  `TimeoutExpired` and other `OSError`s to exit statuses 127, 126, 124 and 126.
  Only `timeout` is used by the library itself in production, per upstream
  issue #419.
- To confirm that `CmdMox.environment` is public. It is set in
  `CmdMox.__init__`, its `shim_dir` is documented, and the user's guide uses
  `env_mgr.shim_dir` in its absolute-path recipe, but the attribute itself has
  no API-reference entry. The tests already depended on it before the upgrade.
- To confirm the shim's standard-input behaviour. The migration guide does
  state it, in section 8: a shim reads standard input to EOF whenever it is not
  a terminal, bounded by `CMOX_IPC_TIMEOUT`. What the guide does not make easy
  is recognizing that a *caller* can be the one leaving the pipe open, which is
  what happened here.

### What documentation change would help the next adopter?

Section 12 should state, per name, whether a documented route exists and what
it is. Where none exists, say so and link the tracking issue, so an adopter
knows immediately that they are on their own rather than looking for a page
that is not there.

## API flexibility

### Could the tests be expressed without workarounds?

For the cross-process build-tool tests, yes, unchanged: stubs on `mold`,
`rustup`, `curl` and `tar`, a subprocess with the shim directory ahead of
`PATH`, and the journal read afterwards. That is the documented recipe and it
worked on 0.2.0 and 0.3.0b1 alike with no edit at all.

For the Makefile tests, no. What they need is "run this real program, with
everything *it* spawns intercepted". CmdMox's doubles intercept a *named*
command; there is no documented way to say "intercept whatever this process
tree runs, but do not intercept the root". `CommandRunner` was the nearest
thing, and it is undocumented and scheduled to change.

### Which commands could not use CmdMox, and why?

`make` itself. It has to run for real, because the recipe graph, the
prerequisite ordering and the `&&` propagation are the subject of the test; a
double would replace the thing under test. CmdMox's shim mechanism does the
right thing for the tools `make` invokes, and the fixture's `PATH` makes that
work without CmdMox knowing `make` exists. The gap is not CmdMox's fault, but
it does mean the "run a real process with a shimmed tree" case has no
documented example.

### Would an extension benefit other suites?

A documented, supported "run this program with the shim environment, and give
me its result" helper would. Every suite that tests a build system, a task
runner, a shell script or a `Makefile` faces the same problem: the tool under
test must be real, and everything it shells out to must be fake. Upstream
[issue 419](https://github.com/leynos/cmd-mox/issues/419) proposes deleting
`CommandRunner.run`, so this repository's replacement lives locally; if
upstream later exposes a supported route, the local helper should be deleted in
favour of it.

A second, smaller extension: `CmdMox.environment` and its `shim_dir` deserve an
API-reference entry. They are the documented way to point a tool at a shim by
absolute path, and the guide uses them, but they are not listed with the rest
of the public surface.

## API ergonomics

### Discoverability

The three double kinds read well and are named for what they do. `stub`, `mock`
and `spy` are the right words, and their verification behaviour is stated in
one short list.

### Diagnostics

The verification failure messages name the command and show the expected and
actual calls. When a stub's shim failed for an environmental reason, however,
the failure arrived as a timeout from `pytest-timeout` rather than as a CmdMox
diagnostic: the shim was waiting on stdin, the test process was waiting on the
shim, and nothing in the output said so. That is the least ergonomic moment of
the whole upgrade.

### Boilerplate

The tests' own boilerplate is small. Building a shim path, spawning a process
and reading the journal is about a dozen lines, and that is the whole
cross-process pattern.

### Before and after

Before, running `make` under shims needed an undocumented import and a
two-argument call:

```python
from cmd_mox.command_runner import CommandRunner

response = CommandRunner(cmd_mox.environment).run(
    Invocation(
        command=make,
        args=[..., f"UV={shim_dir / 'uv'}", ..., target],
        stdin="",
        env={},
    ),
    dict(os.environ, HOME=str(tmp_path / "home")),
)
assert response.exit_code == 0, response.stderr
```

After, it is a plain subprocess with the fixture's `PATH`, and the undocumented
import is gone:

```python
response = run_make(
    cmd_mox,
    target,
    home=tmp_path / "home",
    variables={"UV": shim_dir / "uv", "CARGO": shim_dir / "cargo"},
)
assert response.returncode == 0, response.stderr
```

The replacement is shorter at the call site and longer in one shared helper,
where the reasons above are written down once.

### Surprising behaviour

Three things surprised the implementer, all documented but none prominent:

- A shim reads standard input to EOF. A child that keeps its input pipe open
  does not fail; it waits.
- `CmdMox.journal` is a diagnostic view, not the verification record. Trimming
  it cannot change what `verify()` reports. That is good design, but it means
  ordering assertions read a view that a future `max_journal_entries` setting
  could shorten.
- The pytest fixture lets the controller's own `replay()` and `verify()` calls
  be no-ops, so a test can call them and still rely on teardown. Helpful, but
  only stated in the plugin section.

## Engineering outcomes

### Change size

Excluding the vendored guides and the lockfile, the upgrade added one
test-support module and one shell script, and shortened four test modules:

| Change                                    | Lines |
| ----------------------------------------- | ----- |
| `tests/support/make_under_shims.py` (new) | 144   |
| `scripts/vendor-guide-formatter.sh` (new) | 60    |
| `tests/test_makefile_recipes.py`          | −15   |
| `tests/test_makefile_ruff_commands.py`    | −16   |
| `tests/test_make_test_execution.py`       | −5    |
| `tests/test_make_test_doc_execution.py`   | −8    |

The four test modules each lost their hand-built `Invocation`, their
`CommandRunner` construction and their `dict(os.environ, HOME=...)` argument,
because the helper now takes the four Make variable assignments and the `HOME`
directory and builds the rest.

### Mechanisms eliminated

- An import of `cmd_mox.command_runner`, which is outside `cmd_mox.__all__`.
- Three separate constructions of `Invocation(..., stdin="", env={})`, one per
  module, each encoding the same knowledge of what `CommandRunner` wanted.

### Mechanisms introduced

- One subprocess helper, with the reason it is not a CmdMox double written at
  the top of the file.
- One formatter script, because the vendoring tool accepts a single formatter
  and this repository's format gate runs two.

### Migration effort

The blocking work was one module and four call sites; the rest was
documentation. In wall-clock terms, the largest single cost was the Rust
extension rebuild after the dependency change, which is environmental and would
have been paid by any lockfile change.

### Retained technical debt

One item: the subprocess helper is a local stand-in for a capability CmdMox
does not document. If upstream exposes a supported route, delete the helper
rather than growing it.

## Performance

### Methodology

The measured workload is the six test modules that drive CmdMox directly, run
serially through `/tmp/issue339-bench.py` (three repetitions, median reported),
with the Rust extension already installed so no compiler work falls inside the
measured window. The same script, the same host and the same interpreter were
used before and after; only the pinned CmdMox version and the test modules
changed.

The four Makefile modules were also run on their own, because they are the ones
whose mechanism changed: before, `make` ran through `CommandRunner`; after,
through a plain subprocess. The two build-tools modules did not change and act
as a control: if they move, the host moved.

### What is deliberately excluded

Wall clock for the whole suite is not reported as a comparison. Two reasons,
both measured rather than assumed:

- This host runs other agents' builds. During this work
  `build-limits-status` reported a full pool (four slots held) with tens of
  `cargo check` runs queued, and single test files that take two seconds on an
  idle host took thousands. A whole-suite number here would measure the
  neighbour's compiler, not CmdMox.
- Several tests in this repository compile Rust inside the test body. They are
  dominated by the compile queue and cannot be attributed to a mocking change.

Shim start-up was not measured separately. The shims are the same generated
launchers in both versions, and this suite's tests call a handful of them per
test; a per-invocation figure would need instrumentation neither version
exposes. That limitation is recorded rather than papered over.

### Results

The six CmdMox-driven test modules, serially, three repetitions:

| Version | Repetition 1                    | Repetition 2 | Repetition 3 | Median  |
| ------- | ------------------------------- | ------------ | ------------ | ------- |
| 0.2.0   | 36.42 s                         | 48.27 s      | 40.20 s      | 40.20 s |
| 0.3.0b1 | 225.30 s (six modules, one run) | —            | —            | —       |

The post-upgrade figure is not comparable: the run that produced it took 225 s
where the baseline took 40 s, but the same six modules were run while this host
carried dozens of queued `cargo` jobs from other agents, and the Makefile
modules drive `make lint` and `make test` through shims, so they inherit that
queue. The honest statement is that this environment could not measure the
difference, not that the upgrade is five times slower.

One measurement did isolate the environment from CmdMox.
`tests/ test_maturin_build.py`, which builds a release wheel, took 948 s (15
min 48 s) on this host. That file uses no CmdMox; it is pure compile time, and
it shows how far the host's throughput had fallen. Any whole-suite comparison
taken alongside it would measure the neighbours.

Across every run in this work, the CmdMox-driven tests failed exactly once for
a reason attributable to the change, and that was the `platform` collision
fixed in `tests/support/make_under_shims.py`. Every other failure was a timeout
in a compile-bound test that passes when run alone. The suite produced no flake
in the CmdMox tests themselves, serial or under `-n auto`.

## Upstream recommendations

Each finding names the evidence, the affected surface, a minimal reproduction
where one is feasible, its practical impact, and a direction that is not
specific to this repository. Existing issues were searched first; one finding
already had one, one reused it, and one is new.

### U1 — The shim's `platform` collision is now fatal

**Observed problem.** The 0.3.0 shim imports `uuid` at module scope, and `uuid`
imports the standard library's `platform`. When the shim runs from a symbolic
link under an interpreter that puts the link's resolved directory on `sys.path`
(CPython 3.12 does), `import platform` resolves to `cmd_mox/platform.py`, which
has no `system()`. The shim dies with an `AttributeError` that names neither
CmdMox nor the shim.

**Evidence.** Reproduced against `0.3.0b1` and against the `v0.2.0` tag: the
0.2.0 shim runs under the same launcher and the 0.3.0b1 shim does not. The
consequence and the reproduction are recorded on the existing issue.

**Affected surface.** `cmd_mox/shim.py` and `cmd_mox/platform.py`; see
<https://github.com/leynos/cmd-mox/issues/425>.

**Minimal reproduction.**

```console
$ mkdir -p /tmp/probe && ln -s "$SITE_PACKAGES/cmd_mox/shim.py" /tmp/probe/uv
$ /usr/bin/env python3 /tmp/probe/uv --version
AttributeError: module 'platform' has no attribute 'system'
```

**Practical impact and priority.** High. Every test in an affected suite fails,
and the failure is opaque. For this repository it was the only defect that
stopped the upgrade working at all.

**Proposed direction.** Issue #425's proposal already covers it: drop the
script directory from `sys.path` before any package import, or launch through
`python -m cmd_mox.shim`, then rename `cmd_mox/platform.py`. Nothing here is
repository-specific.

**Status.** Comment added to #425 with this repository's reproduction.

### U2 — The guide does not say a shim needs a working `python3`

**Observed problem.** A shim is `#!/usr/bin/env python3`, so an interpreter
must be reachable on the `PATH` the caller passes. Nothing in the user's guide
says so, and two documented recipes build or inherit a `PATH` for a child
process.

**Affected surface.** The user's guide's "Point a tool at a shim by absolute
path" and "Troubleshooting" sections; see
<https://github.com/leynos/cmd-mox/issues/535>.

**Practical impact.** Moderate. It turns a self-inflicted `PATH` problem into
an opaque shim failure. The fix is two sentences.

**Proposed direction.** State the requirement in the absolute-path recipe, and
add a troubleshooting entry for a shim that exits non-zero with a traceback
from an unexpected path. Issue #535 proposes the wording.

**Status.** New issue raised.

### U3 — Section 12 does not say what to use instead

**Observed problem.** The migration guide's section 12 lists names that moved
and says to import from the new private modules. For `CommandRunner` there is
no private successor and no documented replacement, so the advice cannot be
followed.

**Affected surface.** `docs/v0-3-0-migration-guide.md`, section 12.

**Practical impact.** Moderate, and it is a documentation problem rather than a
defect. An adopter spends time looking for a documented route that does not
exist.

**Proposed direction.** Per name, say whether a documented route exists and
what it is, and link the tracking issue where none does. Upstream issue #419
already covers deleting `CommandRunner.run`; a cross-reference would do.

**Status.** Not raised separately. It is a note for whoever edits section 12,
and #419 is the substantive issue.

### U4 — There is no documented way to run a real program with a shimmed tree

**Observed problem.** The tests in this repository need the real `make` to run
while everything it spawns is doubled. CmdMox's doubles name a command; no
documented API says "run this process, leave its own resolution alone, and
intercept what it runs".

**Affected surface.** The user's guide's "Run commands the way the code does".

**Practical impact.** Moderate. Every suite testing a build system, a task
runner or a shell script has this shape, and each one reinvents it.

**Proposed direction.** A documented helper of the shape "spawn this program
with the shim environment and hand back its result" would cover it, rather than
a `CommandRunner`-shaped escape hatch. This is a feature request, not a defect;
it overlaps #419.

**Status.** Not raised separately, because #419 changes the same code and a
second issue would fragment the discussion.

### U5 — A shim's stdin requirement is buried

**Observed problem.** Migration-guide section 8 files its obligation under
"code that runs commands with an open stdin pipe". A caller who closes stdin on
the caller's behalf — as `CommandRunner` did with `stdin=""` — is not covered
by that description, and discovers the requirement only when a shim hangs.

**Affected surface.** `docs/v0-3-0-migration-guide.md`, section 8, and the
`Invocation.stdin` field documentation.

**Practical impact.** Low to moderate. It cost this upgrade one diagnostic
cycle, and the symptom (a `pytest-timeout` failure) points nowhere near the
cause.

**Proposed direction.** Broaden section 8's "who is affected" to callers of any
helper that launches a shim, and mention that the failure mode is a hang rather
than an error.

**Status.** Not raised. It is a note for the section-8 author; the behaviour
itself is correct and documented in the `Invocation.stdin` field.

### U6 — Three guide passages contradict the rest of the guide

**Observed problem.** The user's guide at `v0.3.0-beta1` says in one place that
a replayed call falls back to the spy's own configuration, and in another that
a strict-mode miss fails the command. It says every Python example is executed,
and then marks one as not executed. It uses the second person in one heading
where the rest are imperative.

**Affected surface.** `docs/users-guide.md`; see
<https://github.com/leynos/cmd-mox/issues/536>.

**Practical impact.** Low, but the first item is the kind of contradiction a
reader acts on: an adopter who reads only the `.replay()` paragraph will expect
a fallback that strict mode does not give, and will debug their fixture rather
than the guide.

**Proposed direction.** Qualify the two claims and retitle the heading. All
three are text changes.

**Status.** New issue raised. None of them could be corrected here: the guide
is a generated import, and hand edits are lost at the next refresh.

### U7 — The guide's one heading and reader table use the second person

**Observed problem.** This repository's documentation style guide forbids the
second person outside the README, the agent instructions and BDD feature files.
The vendored guide's "Describe the calls you expect" heading and the "New to
CmdMox" reader table both use "you".

**Affected surface.** `docs/users-guide.md`; see
<https://github.com/leynos/cmd-mox/issues/536>, item 3.

**Practical impact.** None for a reader of the guide; it is a house-style
constraint on this repository. The vendored file is a generated import, so the
exception has to be recorded rather than fixed here: a hand edit would be lost
at the next refresh and would make the file differ from its source.

**Proposed direction.** Retitle the heading and the table row imperatively
upstream, then refresh this repository's copy. Until then the import is
accepted as-is.

**Status.** Raised as part of #536. No local exception is needed because the
spelling and Markdown gates do not police pronouns; the style rule is applied
to authored prose.

### What worked well

Recorded because a postmortem that lists only problems is not evidence about
the library, it is a complaint.

- The three double kinds and their verification semantics are stated in one
  short list and behaved exactly as described across the upgrade.
- The pytest fixture's worker scoping meant `pytest-xdist` needed no changes
  and produced no flakes in the runs recorded here.
- The journal survived the upgrade unchanged and is what the Makefile tests
  read, so their evidence did not need rewriting.
- The guide's `tested-example` markers gave confidence that the code shown is
  executed upstream, which is not true of most library documentation.
- The impact table at the top of the migration guide is the single most useful
  page: it let seventeen of the twenty sections be ruled out in minutes.
