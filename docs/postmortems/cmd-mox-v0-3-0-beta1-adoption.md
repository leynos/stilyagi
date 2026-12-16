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
in the ExecPlan at `docs/execplans/issue-339-adopt-cmdmox-v0-3-0-beta1.md`. Of
the guide's 23 numbered sections, three imposed a change:

- **Section 12, moved internal names.** Four Makefile test modules imported
  `cmd_mox.command_runner.CommandRunner`, which is not in `cmd_mox.__all__`.
  Replacing it was the whole of the upgrade's engineering work; see
  [Engineering outcomes](#engineering-outcomes).
- **Section 8, standard input.** A CmdMox shim reads standard input through to
  EOF before it reports a call. The old `CommandRunner` passed `stdin=""`,
  which closed the pipe. The replacement has to pass
  `stdin=subprocess.DEVNULL`, and a helper that forgets does not fail an
  assertion; it hangs until `CMOX_IPC_TIMEOUT` and then fails with a shim
  diagnostic. This was the one surprise of the upgrade.
- **Section 11, diagnostic text.** No test asserted on CmdMox's own error
  text, but `tests/support/build_tools_harness.py` asserts on the
  application's diagnostics, and the survey checked that no CmdMox message
  reaches those assertions. It does not, so no change was needed beyond
  confirming it.

Ten further sections were reviewed and needed no change, because the construct
they cover is absent or already compliant: 1 (Python 3.14 is above the 3.12
floor), 2, 3, 4 and 5 (no `with_args()`, `with_matching_args()`, `times()` or
ordering toggles anywhere in the suite), 6 (no ad hoc attributes, weak
references or caught spy misuse), 7 (no `with_env()`), 9 (no hand-built IPC
payloads), 10 (no custom `passthrough_handler`) and 13 through 15 (messages are
small, at most a handful of shims are open at once, `create_shims` and the
platform override are unused). Sections 16 to 23 cover record and replay, the
removed double aliases, `response_policy` and `InvocationMatcher`, none of
which this repository uses.

## Documentation

### Was the migration guide sufficient?

Yes, for the sections that applied. The impact table at the top is the most
useful part of the guide: it is keyed by "who is affected" rather than by API
name, so a reader can rule a section out in seconds. Four of the 23 sections
named a construct this repository uses; scanning for those names in `tests/`
was a matter of minutes.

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
because a shim behaves differently from a plain subprocess. The guide's
"who is affected" column cannot express "callers of an undocumented helper
that happens to close stdin on your behalf", so a reader following the table
would skip the section and then spend time working out why a shimmed `make`
hung.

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
- To confirm the shim's standard-input behaviour, which the guide states in
  the `Invocation.stdin` field documentation rather than in the migration
  guide.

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
test must be real, and everything it shells out to must be fake. Upstream issue
#419 proposes deleting `CommandRunner.run`, so this repository's replacement
lives locally; if upstream later exposes a supported route, the local helper
should be deleted in favour of it.

A second, smaller extension: `CmdMox.environment` and its `shim_dir` deserve an
API-reference entry. They are the documented way to point a tool at a shim by
absolute path, and the guide uses them, but they are not listed with the rest
of the public surface.

## API ergonomics

### Discoverability

The three double kinds read well and are named for what they do. `stub`,
`mock` and `spy` are the right words, and their verification behaviour is
stated in one short list.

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

| Change | Lines |
| ------ | ----- |
| `tests/support/make_under_shims.py` (new) | 144 |
| `scripts/vendor-guide-formatter.sh` (new) | 60 |
| `tests/test_makefile_recipes.py` | −15 |
| `tests/test_makefile_ruff_commands.py` | −16 |
| `tests/test_make_test_execution.py` | −5 |
| `tests/test_make_test_doc_execution.py` | −8 |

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

To be completed.

## Upstream recommendations

To be completed.
