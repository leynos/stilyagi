# Extend mixed-source inspection, diagnostics and fixes (3.2.3)

Status: DRAFT. Explicit owner approval is required before implementation.

## Purpose / big picture

A maintainer investigating a suspicious punctuation warning should be able to
run `check`, inspect the same file with `dump-ir`, and locate the exact bytes
behind the warning. Previewing and applying fixes across that directory must
leave unrelated code untouched. The example below distinguishes a genuine
finding from a lookalike in code, including when a character takes two bytes.

## Conformance basis

The baseline is `main` at `7aeb6106b458f06bed8ca55dcd4dc3071ea8511a`.
[Roadmap 3.2.3](../roadmap.md) is open. Its prerequisites 3.1.3 (native
suppressions), 3.2.1 (mixed discovery) and 2.2.2 (safe planning and writes) are
checked. So are 2.2.3 (Markdown inspection and caching) and 3.2.2
(documentation rules). Consume those results. Recheck the target before
execution and stop if superseded. No separate terms of reference govern this
item.

- M1 implements [design](../stilyagi-design.md) §§3–4 and 7.1 using
  [ADR 0008](../adrs/adr-0008-adopt-v1-discovery-defaults.md) and
  [ADR 0014](../adrs/adr-0014-markdown-cli-inspection-and-cache.md).
- M2 connects §7.2 and [RFC 0002](../rfcs/rfc-0002-stilyagi-python-rule-api.md)
  to source locations under [ADR 0012][rules], [ADR 0007][rust] and
  [ADR 0006](../adrs/adr-0006-adopt-docstring-owner-metadata.md).
- M3 exercises §§7.3 and 13,
  [RFC 0003](../rfcs/rfc-0003-stilyagi-cli-contract.md) and
  [ADR 0009](../adrs/adr-0009-safe-fix-planning-and-conflict-resolution.md)
  through preview, mutation and rechecking. Accepted decisions govern where
  older examples describe future behaviour.

## Context and orientation

Start at [contents](../contents.md) and
[repository layout](../repository-layout.md). In
`python/stilyagi/cli_dump_ir.py`, `run_dump_ir` restricts discovery, explicit
files and standard input to Markdown. Even after lifting those checks,
`_extract_document` forces Markdown in the cache request. Compare
`python/stilyagi/check_execution.py`, which passes the selected syntax.
`python/stilyagi/cache/extraction.py` already routes other syntaxes straight to
fresh extraction. Preserve that division.

Rust owns the intermediate representation (IR), a description of the source and
its extracted prose. See `crates/stilyagi-ir/src/region.rs`,
`crates/stilyagi-tree-sitter/src/python/mod.rs` and its Rust sibling
`crates/stilyagi-tree-sitter/src/rust/mod.rs`. The bridge in
`crates/stilyagi-pyext/src/lib.rs` supplies canonical JSON and the data for
Python's typed document. Python owns orchestration and presentation. The
normative punctuation policy belongs to the builtin rule. Keep policy out of
discovery, rendering, fix execution and examples.

The [discovery plan](3-2-1-expand-discovery-defaults-to-md-py-and-rs.md)
deferred this output work. Its initial 24-file estimate missed documentation
and became 18 code files with 550 net lines and eight documentation files. The
[fix plan](2-2-2-safe-fix-planning-conflict-resolution.md) allowed 30 files and
1,800 net non-test lines for a whole planner. The
[rule plan](3-2-2-add-builtin-docstring-rules.md) left broader output here.
These historical limits do not transfer. The present survey spans one command,
its argument and output helpers, four dump test modules, renderer and planner
tests, command examples and packaging checks.

## Constraints

Keep one extractor dispatch, existing configuration precedence, suppression and
severity policy, wire shapes, exit codes, streams and downstream workflow pins.
Preserve Markdown-only scripts given the same explicit Markdown inputs. A
directory may now yield more documents and change from object to array.
Document how to select only the previous inputs.

Exclude new rules or automatic documentation corrections, rule discovery,
ordinary comments as prose, new extensions, plugins, grammar enrichment
(4.3.2), reporting formats (5.3.1), discovery relocation and cache redesign
(3.3.1). Leave the full flattened-markup and conflict matrix to 3.3.2 and
performance and recovery measurement to 3.3.3. Keep representative refusal
tests here. Do not edit historical plans.

## Verification plan

### Abstract model and obligations

Fix the invocation directory, configuration, selected rules, tool versions,
reported identities and readable input bytes. Let each discovered identity
carry its syntax and original bytes. Remove one leading UTF-8 byte-order mark
for the offset view. A region is a sequence of text pieces, each either
source-backed by a half-open byte interval or synthetic, with no source
interval. A finding belongs to a file and may have a source span. Proposed
edits belong to the same file and original view.

1. **M1, identity and order.** Each selected file contributes exactly one
   canonical document in resolved POSIX path order. Equal resolved paths,
   reported spellings and syntaxes after deduplication must give identical
   output across operand permutations and cache states. Compare actual ordered
   paths and counts with a hand-written list and each payload with single-file
   Rust output for that path. An empty result, duplicate or wrong syntax must
   fail independently of repeatability.
2. **M2, projection.** For a source-backed finding, slicing the offset view at
   the reported span must yield the intended token. Its endpoints must be UTF-8
   boundaries. Derive line and byte column independently by counting line feeds
   and bytes since the last one, both positions one-based. A character index, a
   flattened-text offset or the first identical substring in another owner must
   fail. Preserve absent spans and existing location fallback where no mapping
   exists. Synthetic text cannot justify an edit.
3. **M3, conservation.** For eligible, validated disjoint edits, the result
   equals the concatenation of untouched original gaps and replacements,
   restoring the mark exactly once. Identical edits contribute once. Rejection
   leaves that file unchanged. Test against a forward byte-slice oracle,
   including adjacent edits and a length change before another edit. A splice
   using shifted coordinates, a lost carriage return or a partial application
   after one rejection must fail.

These are provisional intermediate claims. Identity preservation followed by
canonical framing explains M1. Segment fidelity plus line starts connects M1 to
M2. Ordering disjoint bounds partitions the original bytes into unchanged gaps
and replaced intervals for M3. Treat the Rust producer, configured parser,
UTF-8 decoder, standard sort and filesystem replacement semantics as external
premises at the Python boundary. Exercise them through actual fixtures. No
guarantee covers concurrent changes after the writer's check.

Use pytest examples for partitions, pytest-bdd for behaviour and Hypothesis for
sampled invariants. Generate valid inputs by construction, including
[permutations][perm], multibyte prefixes, repeated text, line endings and valid
disjoint edits. Use explicit examples for every class above and record coverage
and shrunk failures. Empty selection or excessive filtering is incomplete
evidence.

No new arithmetic, ordering algorithm or mapping kernel is proposed. Verus
would be warranted for a new unbounded Rust projection or splice contract. Kani
would suit a finite state or bounded arithmetic question. Neither proves Python
coordination, foreign calls or filesystem effects. No proof milestone or
host-only prover run is selected. If such a kernel becomes necessary, stop for
a revised model, production refinement argument, witnesses, negative controls
and pinned verification command before coding. Never admit a lemma or add a
trusted body to get a pass. Property tests remain sampled evidence.

### Shared fixture and behaviour

Create a temporary project per test. Write `stilyagi.toml` with `[rule.DOC002]`
followed by `enabled = true`. Use these files in lexical order. Use CRLF in the
code files and repeat with LF and a leading byte-order mark.

- `a.md` contains `the the` and a final newline.
- `b.py` starts with `# Résumé café`, then defines `def read():` with
  an indented `"""Résumé café"""` and `return "Résumé café"` on the next line.
- `c.rs` starts with `// Résumé café`, then `/// Résumé café` above
  `pub fn read() {}`.

Bind `tests/features/mixed_source_output.feature` via pytest-bdd in the proposed
`tests/test_mixed_source_output.py`. Use the real installed command in a
subprocess with an explicit child environment. Keep captured streams separate.
The first pair covers M1, the third M2 and the last M3.

```gherkin
Feature: Trace mixed-source findings to original bytes
  Scenario: Inspect a directory
    Given the three-file project
    When dump-ir inspects the directory twice
    Then each document appears once in path order with identical bytes
  Scenario: Fail before publication
    Given a valid Markdown file followed by an invalid UTF-8 Python file
    When dump-ir inspects both files
    Then it exits 2 with the failing path on stderr and empty stdout
  Scenario: Investigate punctuation
    Given the three-file project with DOC002 enabled
    When check reports findings and dump-ir inspects their files
    Then only the two documentation summaries earn DOC002 on their final é
  Scenario: Repair only eligible prose
    Given the same project with a repeated Markdown word
    When unsafe fixes are explicitly applied
    Then only the repeated suffix disappears and both documentation warnings remain
```

## Plan of work and acceptance

After approval, record the starting commit with `base=$(git rev-parse HEAD)`
and confirm a clean worktree. Run the gate sequence below on the baseline. From
the repository root use `make build` for the development install and smoke
test. Before changing production behaviour run each focused command on the
existing coverage, then add the smallest regression and observe the intended
failure. For temporary strict pytest expected failures use `--runxfail` to see
the assertion. Remove the marker, make the smallest correction and repeat after
cleanup. If a promise already holds, record a passing characterization and
demonstrate the negative control on a disposable copy. Never force a production
change to manufacture a failure.

### M1. Inspect every selected syntax

```bash
.venv/bin/python -m pytest -q tests/test_dump_ir*.py tests/test_extraction_cache.py
.venv/bin/python -m pytest -q tests/test_mixed_source_output.py
```

Add the first two scenarios. In `tests/test_dump_ir.py` and
`tests/test_dump_ir_in_process.py` replace obsolete Python rejection cases with
successful inspection and retain explicit rejection using `notes.py.txt`. Extend
`tests/test_dump_ir_extraction_faults.py` to catch the hard-coded syntax even
independently of discovery. Expect the old command to reject `b.py` or return
only Markdown for the directory.

Generalize the private Markdown helpers and their callers together. Use
`python/stilyagi/discovery_targets.py`'s `syntax_for_path` for explicit
validation and named stdin, and keep the syntax selected by
`discover_files_with_summary` through `CheckInput`, `read_source` and
`CacheExtractionInput`. Keep discovery notices, per-file configuration,
isolated mode, error translation and bounded spooling in
`python/stilyagi/cli_dump_ir_output.py`. Update stale help and error text.
Retain existing stream and spool fault tests. A late output failure must exit 2
and release resources even if the sink already took some bytes.

From the temporary project, with the development environment on PATH, run the
following commands. Each exits 0. Expect one object, then three documents in an
array, the same array, then one Rust object with the supplied identity.

```bash
stilyagi dump-ir b.py
stilyagi dump-ir c.rs a.md b.py
stilyagi dump-ir --no-cache --output-format json .
stilyagi dump-ir - --stdin-filename c.rs < c.rs
```

Compare single-file stdout byte-for-byte with `engine.extract_document_result`
using the expected syntax, decoded text and `source_path`, then compare framed
members without sorting the result. Check `document.path`, syntax, hash, line
index, segments, owners and recoverable errors. Require `b"[]\n"` for zero
files and for multiple files require
`b"[" + b",".join(single_outputs) + b"]\n"`, keeping each terminal LF. Preserve
`.mdc` and `.markdown` support, case handling and ignored paths. Exercise
overlapping operands, cold and warm Markdown cache, fresh code, corrupt
entries, and zero persistent I/O with `--no-cache`. Verify counters only on
verbose stderr. Unnamed, repeated, unsupported or mixed stdin, missing files,
bad configuration, bridge failure and missing canonical data must exit 2
without JSON. Distinguish recoverable parser anomalies retained in successful
IR. Run all gates and commit the inspection change with its guide migration
note. M2 still needs to connect that output to reports.

### M2. Locate a false positive

```bash
.venv/bin/python -m pytest -q tests/test_renderers.py tests/test_diagnostics_location.py
.venv/bin/python -m pytest -q tests/test_mixed_source_output.py tests/test_docstring_target_projection.py
```

Add scenario three. Run `stilyagi check .`,
`stilyagi check --output-format json .` and `stilyagi dump-ir b.py c.rs` in the
fixture. Expect exit 0, three checked files, three warnings and no errors from
each check. Join findings to IR by path and interval. Confirm the summary
belongs to function `read`, the span covers both bytes of the final character,
and the quoted return value and ordinary comments are absent from documentation
findings. Check text against JSON locations and codes. Repeat with punctuation
added, an inline-code summary, the rule disabled and a native suppression using
the existing suppression fixtures. Prove the same unsuppressed summary triggers
first. Check that a malformed enabled value gives exit 2 and an authored
directive error still fails check with exit 1.

Retain `python/stilyagi/engine/renderers.py` ordering by path, line, column and
code. Preserve stable producer order for ties and test co-located DOC002 and
DOC003 with both enabled and a summary of `read`. Preserve multiplicity,
nullable spans, fix fields, summary and severity. Use
`python/stilyagi/diagnostics_location.py` for byte positions. Correct only a
demonstrated projection or adapter defect at its owner. Use focused syrupy
snapshots for text, JSON and the matching IR fragment alongside semantic
assertions. Normalize temporary roots only. Run all gates and commit this
diagnostic evidence and any necessary repair. Edit conservation remains M3.

### M3. Preserve source through preview and application

```bash
.venv/bin/python -m pytest -q tests/test_fix_planner*.py tests/test_fix_write.py tests/test_frontmatter_cli.py
.venv/bin/python -m pytest -q tests/test_mixed_source_output.py tests/test_users_guide_examples.py
.venv/bin/python -m pytest -q tests/test_ci_workflow_units.py tests/test_makeutil_ci_contract.py
```

Add the final scenario. In a fresh copy run the following in sequence.

```bash
stilyagi check --diff .
stilyagi check --fix .
stilyagi check --fix --unsafe-fixes .
stilyagi check --fix --unsafe-fixes .
```

Expect four zero exits. Preview is safe-only with empty patch stdout and
diagnostics on stderr. Safe application changes nothing. Only the first
opted-in run changes `a.md` to `the` plus newline. Expect the two DOC002
warnings after verification, no stale STY001 and no second write. Compare whole
file bytes. Repeat with protected Markdown frontmatter. Feed named stdin
different bytes from the file and verify rewritten stdout and an untouched disk
file. A separate MD001 error must survive fixes with exit 1.

For positive safe edits use test-only diagnostics on real extracted Python and
Rust documents, never a shipped rule change. Exercise `preview_safe_fixes` and
`plan_file_fixes` in `python/stilyagi/engine/fix_pipeline.py` with the same
safe replacement of `café` by `tea` inside the documented segment. Require
matching replacement bytes and a patch that applies to a disposable copy with
`git apply --check` then `git apply`. Re-extract and verify unchanged owners,
delimiters, indentation and neighbouring code. This tests that edit, without
promising syntax safety for arbitrary replacement text.

Extend `tests/test_fix_planner_properties.py` against
`python/stilyagi/engine/fix_planning/plan.py` and its sibling
`admissibility.py`. Preserve the existing touching-segment rule, source-text
match and Markdown-only frontmatter guard. Try a split UTF-8 character, a
synthetic gap, a comment marker, mismatched source, conflicting edits and
distinct insertions at one offset beside an eligible valid edit. Include a
valid sibling plan through `apply_planned_fixes` and verify that only the
sibling changes. Require the corresponding named refusal and no bytes to write.
Exercise a stale target and a later write failure through
`python/stilyagi/fix_execution.py`. Assert exit 2 for execution failure,
accurate per-file reports, no leaked temporary files and fresh rechecking only
of successful writes. Keep the existing single pass and per-file atomicity.
Repair only demonstrated mixed-source defects.

Finish the worked example in [users' guide](../users-guide.md) with its
tested-example marker. Update [developers' guide](../developers-guide.md) with
fixture reuse, byte conventions and internal practices. Record internal
interfaces, assumptions and decisions in [design](../stilyagi-design.md)
§§7.1–7.3. Follow the [style guide](../documentation-style-guide.md) for a
linked architectural decision record (ADR) if a substantive decision arises.
Keep accepted ADRs intact. Check pinned workflow invocation shape and the real
JSON consumer above without changing workflow refs. Run all gates. Only once
all acceptance evidence is complete mark 3.2.3 done, update the living record
and rerun gates on the final candidate before committing.

## Validation and acceptance

For every milestone require `make check-fmt`, `make typecheck`, `make lint` and
`make test` in that order. Delegate to scrutineer. Use Bash, one candidate at a
time, and a fresh log directory per attempt. Use the same logger for focused
commands, passing a unique label first.

```bash
set -eo pipefail
logs=$(mktemp -d /tmp/stilyagi-323.XXXXXXXX)
record_gate() {
    local label=$1
    shift
    local -a result
    if "$@" 2>&1 | tee "$logs/$label.log"; then
        result=("${PIPESTATUS[@]}")
    else
        result=("${PIPESTATUS[@]}")
    fi
    printf '%s command=%s tee=%s\n' "$label" "${result[@]}" >> "$logs/status"
    (( result[0] == 0 && result[1] == 0 ))
}
for gate in fmt check-fmt typecheck lint test markdownlint nixie; do
    record_gate "$gate" make "$gate"
done
git diff --check
```

Inspect formatter changes before proceeding. Require zero for each command and
logger, actual selected tests and reviewed snapshots. Record revision,
candidate diff, logs, counts, failures and negative controls per milestone. An
interrupted run, skipped assertion or stale result is incomplete.

The Makefile checks Ruff, rustfmt and Markdown tables. Type checking builds the
extension and runs Cargo check and ty. Lint includes Skylos, duplication, Ruff,
Interrogate, Pylint and its project checks, ambrleaks, Rustdoc, Clippy,
Whitaker, YAML and workflow linting. Test builds and smokes the extension,
checks formatting and Clippy, runs nextest or Cargo tests, Rust doctests,
parallel pytest and Python doctests. Markdown lint includes spelling. Nixie
validates Mermaid. Use the shared toolchain and compiler admission. No release,
hosted workflow dispatch or manual host test is required.

For Rust boundary coverage retain the existing `rstest` source oracles,
`rstest-bdd` extraction cases under `crates/stilyagi-extract/tests/extract/`
and reviewed `insta` payload snapshots through `make test`. Run the following
for the typed consumer in M1.

```bash
.venv/bin/python -m pytest -q tests/test_python_docstring_extraction.py tests/test_rust_doc_comment_extraction.py
```

If a Rust change is approved, add corresponding `rstest` and `rstest-bdd`
cases, use `googletest` matchers and `pretty_assertions` for structural
differences, `insta` for changed variants and `proptest` for generated source
reconstruction. No new Rust surface is needed for Python-only framing.

## Interfaces and references

Use CodeGraph MCP exclusively for exploration, hexagonal-architecture for
ownership, python-router and rust-router for testing, kani and verus for proof
selection, and execplans for updates. Consult [complexity and refactoring][cc]
before extracting helpers. Reuse existing command collaborators, cache, fixture
and subprocess helpers. Document ownership and permitted callers before adding
any shared helper. For Rust fixture and adapter work consult
[dependency injection][di], [behaviour tests][bdd], [doctest reuse][dry] and
[rstest fixtures](../rust-testing-with-rstest-fixtures.md).

[rules]: ../adrs/adr-0012-adopt-the-source-backed-builtin-rule-contract.md
[rust]: ../adrs/adr-0007-adopt-rust-documentation-comment-owner-metadata.md
[di]: ../reliable-testing-in-rust-via-dependency-injection.md
[bdd]: ../rstest-bdd-users-guide.md
[dry]: ../rust-doctest-dry-guide.md
[cc]: ../complexity-antipatterns-and-refactoring-strategies.md
[perm]: https://hypothesis.readthedocs.io/en/latest/reference/strategies.html#hypothesis.strategies.permutations

## Tolerances (exception triggers)

Measure cumulative additions plus deletions from the recorded implementation
base with `git diff --numstat "$base"` after staging new files. Review
`git status --short` for omissions. Count each file once by primary purpose.
Exclude all ExecPlans from every size limit. Count generated snapshots as test
code. No other generated exclusions apply.

- Code including tests, examples used as fixtures and snapshots has a ceiling
  of 22 files and 1,400 changed lines. Allow six command and adapter files,
  twelve test and fixture files and four for snapshot or packaging fallout.
- Configuration has a ceiling of zero files and zero lines. Existing tools
  suffice. Keep manifests, lockfiles, workflows and pins untouched.
- Documentation has a ceiling of six files and 300 changed lines for design,
  both guides, roadmap, index and one contingency reference.

Do not trade budgets. Before exceeding one, changing Rust production logic,
expanding admissibility, altering schemas or introducing dependencies, set
status to BLOCKED. Log evidence, options, impacts and the proposed decision.
Only the owner can approve scope changes or resolve a conflict with accepted
policy. The initial owner action is to reply “Approve the 3.2.3 ExecPlan” to
authorize M1–M3. Draft publication alone grants no implementation approval.

## Risks

A cached Markdown result could mask wrong dispatch. Assert the requested syntax
independently and compare cold, warm and bypass paths. Stable but wrong spans
can survive snapshots. Require the byte oracle before accepting snapshot
changes. The design describes merging touching source ranges, but
`python/stilyagi/engine/ir_view.py` also looks for an actual containing segment
via `segment_for_span`. Characterize a crossing with no single witness as
refused. Escalate any need to change that decision.

## Idempotence and recovery

Use a fresh disposable project per run and keep before-images for each file.
After partial application inspect the reported successes and failures, restore
only fixture-owned files from those copies and replan from current bytes. Never
retry a stale plan. Stop on disk exhaustion. At each milestone compare the
complete diff against the assigned contracts, record unresolved gaps and gate
one coherent commit before pushing. Use separate gated commits for subsequent
refactoring. Revert a failed milestone by commit in reverse dependency order
and revalidate the previous state. Never rewrite shared history. The planning
commit can be reverted independently.

## Progress

- [x] 2026-12-16 16:52 UTC. Confirmed baseline and selected open item.
- [x] 2026-12-16 16:59 UTC. Reconciled Wyvern findings and expert review.
- [ ] Owner approval.
- [ ] M1 mixed inspection and migration.
- [ ] M2 diagnostic correspondence.
- [ ] M3 edit conservation, guidance and final evidence.

## Surprises & discoveries

The current roadmap checks 3.2.2 despite a conflicting reconnaissance summary.
The live guide and builtin tests confirm opt-in warnings without edits. The
older discovery plan's four extensions also predate .mdc support.

## Decision log

On 16 December 2026, retain the shared dispatcher and serializer. A second JSON
implementation would risk byte drift. Use controlled planner inputs for
positive code edits because enabling corrections would change normative policy.
Retain the single-pass writer and the Markdown-only cache boundary.

## Outcomes & retrospective

Planning only. No implementation, proof or runtime acceptance result is
claimed. Update this record at each milestone with the actual candidate, test
results and remaining risks. Reconcile all upstream decisions before declaring
completion.

## Revision note

The first review strengthened the fixture to distinguish byte columns and
earlier identical text, specified exact framing and separated file refusal from
successful sibling writes. All implementation remains pending.
