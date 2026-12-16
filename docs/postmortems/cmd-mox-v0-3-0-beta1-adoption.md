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
in the ExecPlan at `docs/execplans/issue-339-adopt-cmdmox-v0-3-0-beta1.md`. In
summary, one section applied and blocked the upgrade (section 12, the unexported
`CommandRunner`); eight needed review and turned out to need no change;
fifteen did not apply at all, because the constructs they cover do not appear
in this repository.

## Documentation

To be completed.

## API flexibility

To be completed.

## API ergonomics

To be completed.

## Engineering outcomes

To be completed.

## Performance

To be completed.

## Upstream recommendations

To be completed.
