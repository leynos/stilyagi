# 2.3.3 Document the Markdown slice in both guides

Status: DRAFT

## Purpose and scope

Give a writer one path from a Markdown file to an explained finding, a reviewed
correction and a clean rerun. Give a maintainer the same file and enough
evidence to locate a discrepancy in extraction, policy or reporting. Both
guides should describe what the installed command supports today.

Only this plan changes during planning. The owner must explicitly approve this
revision before implementation. Approval permits guide edits and the completion
record below. No owner-only host command, deployment, release, downstream
upgrade or credential change is needed.

## Context and orientation

At `7aeb6106` on `main`, [roadmap](../roadmap.md) 2.3.3 is open. Both
prerequisites are checked. Item 2.2.3 delivered inspection and cache controls.
Item 2.3.2 delivered discovery on top of the completed 2.3.1 pack. Safe fix
planning shipped in 2.2.2. Recheck these states and the two guide sections
before starting. If superseded, already satisfied or missing a prerequisite,
stop and record the evidence. Never reopen completed work by implication.

The [user's guide](../users-guide.md) already lists supported surfaces in
section 3, then explains mixed discovery, configuration, rules, fixes,
inspection and exit codes separately. Its preview discussion says only clean
runs exit zero despite also allowing warnings. The
[developer's guide](../developers-guide.md) section 3 describes phase order.
Its rule execution, catalogue and fix planning sections already map individual
components. Connect those accounts through a worked example. Preserve the wider
support matrix, including Python and Rust. The first slice is a useful starting
point within that matrix.

The [inspection plan](2-2-3-cli-sub-commands-for-markdown.md) allowed up to 20
production files per milestone for new commands. No comparable repeated budget
increases for guide-only work were established. Existing examples and test
helpers make a much smaller change feasible here.

## Conformance basis

Start with the [documentation index](../contents.md) and consult the
[repository layout](../repository-layout.md) for ownership. Follow the
[style guide](../documentation-style-guide.md) when editing. Read the
[design](../stilyagi-design.md) sections 3 to 5, 7.2 and 7.3. No separate terms
of reference are needed. The design discusses future directions.
[RFC 0002](../rfcs/rfc-0002-stilyagi-python-rule-api.md) informs the rule
boundary. Follow
[ADR 0012](../adrs/adr-0012-adopt-the-source-backed-builtin-rule-contract.md)
for the private builtin contract and
[ADR 0009](../adrs/adr-0009-safe-fix-planning-and-conflict-resolution.md) for
edit eligibility and conflicts.

Roadmap 2.3.3 maps to M1's reproducible user journey and M2's maintainer trace.
The same observable case must pass both. Use `execplans` to maintain this
record and `codegraph-mcp` alone for repository exploration. Use
`hexagonal-architecture`, `python-router` and `rust-router` to check ownership,
and `kani` and `verus` for verification selection. All six requested subject
skills were available. CodeGraph searches in the primary session resolved the
agents' documentation lock failures. Use `firecrawl-mcp` for external tool or
format gaps. None was needed to establish local product behaviour.

## Constraints

Keep normative decisions in the builtin rules and policy engine. Preserve
source byte positions, inspectable intermediate representation (IR),
conservative fixes and the existing command and machine output contracts. Leave
pinned downstream invocations, versions, workflow files and snapshots
untouched. Preserve existing example markers, anchors and transcript tests.

Exclude changes to extraction, rule discovery, configuration, cache behaviour,
docstrings, plugins, heavier language processing and Markdown with JSX.
Independent analysis caching remains open under 3.3.1. Do not promise it, a
public authoring interface, new formats or a safe builtin rewrite. No new
shared helper, design decision or architectural decision record (ADR) is
proposed. A substantive change requires separate owner agreement and a design
update with a linked ADR where appropriate.

## Tolerances (exception triggers)

Record the approved starting commit with `base=$(git rev-parse HEAD)`. Against
that commit, count additions plus deletions by whole file using
`git diff --numstat "$base" -- . ':(exclude)docs/execplans/**'` and check
`git status --short` for new paths. Exclude ExecPlans from every size limit. No
generated files are exempt.

- Code, tests and automation have a budget of zero files and zero lines.
- Configuration, manifests, locks and pins have a separate zero budget.
- Documentation allows the two guides and the roadmap only. Allow 80 lines
  of churn per walkthrough, two for the checkbox and 38 shared for links,
  wrapping and corrections, totalling 200 lines across three files.

Stop before exceeding a limit, changing behaviour or weakening a check. After
three unsuccessful targeted repairs to one gate, or on conflicting contract
evidence, record the affected milestone, evidence, options and design impact.
Set status to BLOCKED and seek the owner's explicit decision. Queueing and
interrupted checks provide no acceptance evidence.

## Risks

Examples can silently exercise a local policy, a skipped file or a different
installation. Use the candidate environment, isolated configuration and
checked-file counts. A zero status or empty patch alone can hide a warning.
Inspect streams and bytes separately. Keep every mutation in scratch space. An
injected safe rule in a test demonstrates planner behaviour only.

## Verification plan

### Model and obligations

For fixed input bytes and effective policy, compare the documented observation
with the actual status, output streams, source ranges and resulting bytes.
Require a real, discovered file. A half-open byte range includes its start and
excludes its end. The source slice for a reported word must recover that word.
An edit may also consume its separator. Synthetic text cannot authorize a
rewrite. Conflicting non-identical overlapping edits cannot both be applied.

The shipped extractor and rules are the reference for this documentation
change. It introduces no axiom, algorithm, transition or new invariant over
arbitrary inputs. There is no lemma, Rust extension, Verus proof or bounded
Kani harness to add. The checks below are sampled executable evidence. If a new
semantic contract proves necessary, stop for separate design and proof
selection before implementation.

### Existing evidence

Use the existing pytest and pytest-bdd cases, Rust tests and reviewed snapshots
through the gates. The focused run below covers marked examples, discovery
transcripts, builtin behaviour, preview, IR failure, and the Python comparison
with a Rust snapshot. Keep the existing Syrupy and `insta` baselines. No output
variant, type, macro, property or executable path changes, so no new
assertions, dependencies, fixtures, snapshots, `rstest`, `rstest-bdd`,
`googletest`, `pretty_assertions`, `proptest`, Hypothesis or CrossHair work is
justified. The real command run below covers the consumer boundary that example
parsing alone cannot establish.

Consult the following references if an evidence gap needs escalation.

- [Refactoring](../complexity-antipatterns-and-refactoring-strategies.md)
  for avoiding duplicate helpers.
- [Injected inputs](../reliable-testing-in-rust-via-dependency-injection.md)
  and [fixtures](../rust-testing-with-rstest-fixtures.md) for isolated inputs.
- [Behavioural tests](../rstest-bdd-users-guide.md) and
  [doctests](../rust-doctest-dry-guide.md) for executable examples.

## Plan of work

### M1. Follow one Markdown file from check to correction

Under supported surfaces in `docs/users-guide.md`, add a short present-tense
walkthrough before the mixed repository detail. Start from the documented
installation and name the Markdown extensions `.md`, `.markdown` and `.mdc`.
Use the repeat fixture below. Explain the text summary, JSON consumer, warning
status, empty preview, manual correction and recheck. Correct the contradictory
preview sentence and check nearby fix status claims against severity. Keep
unsafe application an explicit, reviewed choice on a copy.

Link existing sections for configuration precedence, suppression, stdin,
`--no-cache`, `clean`, `dump-ir` and discovery. Explain why `MD001` is manual
and why `TERM001` needs selection and configured terms and offers no fix. Use
inline steps and existing tested blocks. Every new fenced example in the user's
guide needs a unique `tested-example` marker and execution by the existing
loader. Stop if that requires changing the harness.

Run the shared acceptance procedure before and after M1. A reader must be able
to reproduce every observation without opening source. Commit the validated
guide and progress record as one rollback point.

### M2. Trace the same finding through the developer boundaries

Connect section 3 of `docs/developers-guide.md` to the rule execution section
and the M1 example. Trace Rust extraction through the in-process PyO3 bridge to
canonical IR, source bytes, line index, segments and extraction errors. Explain
why decoded synthetic text cannot supply an edit position. Show how to compare
the original bytes with the diagnostic and edit separately.

Under `python/stilyagi/`, distinguish `engine/rule_projection.py` checking
source fidelity from policy selection and suppression, the private
`RuleRunRequest` from the narrower `RuleContext` in `rules/base.py`, and
`rules/builtin/repeated_word.py` from rendering and file mutation. Explain that
static catalogue metadata cannot establish effective enablement. Trace refusal,
preview and the recheck of written files. Link the existing fix and cache
sections. Cross-link both guides and verify rendered anchors.

Repeat the shared procedure. Require the maintainer to distinguish extraction
errors, an excluded rule and an unsafe edit withheld by policy. Record evidence
for both guides before marking only 2.3.3 complete. Repeat the gates on the
final checkbox and guide candidate. Commit M2 and its completion record
together. Keep the roadmap open if any required evidence is missing.

## Concrete steps and acceptance

Run in Bash from the repository root at each milestone. Before editing, use
`make build` and run the focused and consumer checks on the baseline. After
editing, have the exclusive gate runner execute the following in order. Inspect
formatting changes before continuing. Use fresh logs each time.

```bash
set -euo pipefail
logs=$(mktemp -d /tmp/stilyagi-233.XXXXXXXX)
git rev-parse HEAD | tee "$logs/base"
for gate in fmt check-fmt typecheck lint test markdownlint nixie; do
    make "$gate" 2>&1 | tee "$logs/$gate.log"
done
git diff --check
git status --short
```

All commands must succeed. `make fmt` may rewrite files. Review any drift
outside scope before proceeding. `make check-fmt` checks Ruff, Rust and
Markdown tables. `make typecheck` builds and runs ty against the environment.
`make lint` covers Python including Skylos and duplication, Rust documentation,
Clippy, Whitaker, YAML and Actions. `make test` covers the build and smoke
check, Rust tests and doctests, pytest and Python doctests. `make markdownlint`
includes spelling and `make nixie` validates Mermaid. A passing subset or a
stale log cannot close a milestone.

For the baseline, initialize `logs` and shell options as above before running
`make build 2>&1 | tee "$logs/build.log"`. Run this focused suite before and
after each edit, expecting all cases to pass with no snapshot updates.

```bash
.venv/bin/python -m pytest -q tests/test_users_guide_examples.py \
    tests/test_rule_commands_documented_examples.py tests/test_builtin_markdown_rules.py \
    tests/test_check_diff.py tests/test_dump_ir.py tests/test_round_trip_helpers.py \
    tests/test_package_skeleton_extraction.py 2>&1 | tee "$logs/focused.log"
```

### Installed command and consumer checks

Use a fresh scratch directory per run. Capture both streams and each actual
status, including expected failures. Retain the directory path with the logs.

```bash
cli="$PWD/.venv/bin/stilyagi"
(
    cd "$logs"
    printf 'the the.\n' > repeat.md
    printf 'The the.\n' > control.md
    printf '# First\n\n### Jump\n' > depth.md
    cp repeat.md original
    cp repeat.md copy.md
    run_case() {
        local label=$1 expected=$2 actual=0
        shift 2
        "$cli" "$@" >"$label.out" 2>"$label.err" || actual=$?
        printf '%s %s\n' "$label" "$actual" | tee -a statuses
        test "$actual" -eq "$expected"
    }
    run_case policy 0 config --isolated --target repeat.md
    run_case detail 0 rule STY001
    run_case ir 0 dump-ir --isolated --no-cache repeat.md
    run_case absent 2 dump-ir --isolated --no-cache missing.md
    check=(check --isolated --no-cache)
    run_case text 0 "${check[@]}" repeat.md
    run_case report 0 "${check[@]}" --output-format json repeat.md
    run_case control 0 "${check[@]}" --output-format json control.md
    run_case ignored 0 "${check[@]}" --ignore STY001 repeat.md
    run_case depth 1 "${check[@]}" depth.md
    run_case preview 0 "${check[@]}" --diff repeat.md
    cmp original repeat.md
    run_case safe 0 "${check[@]}" --fix repeat.md
    cmp original repeat.md
    run_case opted 0 "${check[@]}" --fix --unsafe-fixes copy.md
    printf 'the.\n' | cmp - copy.md
    run_case again 0 "${check[@]}" --output-format json copy.md
)
```

Inspect the saved outputs with these commands and compare the results below.

```bash
for report in ir report control again; do
    .venv/bin/python -m json.tool "$logs/$report.out"
done
cat "$logs"/{policy,detail,text,ignored,depth}.out "$logs"/{preview,absent}.err
test ! -s "$logs/preview.out"
test ! -s "$logs/absent.out"
```

- Require one checked file in each check JSON summary. Text and JSON agree
  on one `STY001` warning, no errors, second word at bytes `[4, 7)` and unsafe
  deletion `[3, 7)` in JSON. Control and rerun have no diagnostics. Ignoring
  the code removes the finding on unchanged input. The heading jump reports
  `MD001`. Preview stderr names `STY001`.
- Compare static rule detail with target configuration. IR is one document
  with source-backed prose covering the repeated text. Check the original range
  against those bytes. The missing input names `missing.md` on stderr and emits
  no partial IR. Keep diagnostic JSON separate from extraction.
- Human review follows both guides from a clean starting point and checks
  cross-links, commands, terminology and limits. Record discrepancies even when
  exit codes match. No external service or proof run substitutes for it.

## Idempotence and recovery

For each milestone retain the starting revision, final diff, commands, logs,
statuses, review findings and resulting commit in the execution record or pull
request. Push each gated milestone. Repeat with fresh fixtures after a
correction. Revert published milestone commits newest first with
`git revert <commit>`, rerun the gates and restore open status if evidence no
longer holds. Never rewrite shared history or reset unrelated work.

## Progress

- [x] 2026-12-16 16:48 UTC. Confirmed base and prerequisites.
- [x] 2026-12-16 16:52 UTC. Reconciled Wyvern and expert review findings.
- [ ] Owner approves the draft.
- [ ] M1 user journey accepted.
- [ ] M2 maintainer trace and final evidence accepted.

## Surprises & discoveries

A warning can yield status zero and an empty patch. A missing check target can
be skipped. The explicit missing IR input tests a real failure, and checked
counts distinguish a clean control from skipped input.

## Decision log

On 2026-12-16, product and verification review selected a single repeated word
example with separate reporting and deletion ranges. Reusing the existing
reference sections avoids a second inventory that can drift.

## Outcomes & retrospective

Planning only. Approval, guide edits, executable evidence and roadmap closure
remain pending. Update this record at each milestone and on any deviation.

## Revision note

The initial draft incorporates the reviewed warning, missing-input and
false-positive controls. Implementation awaits explicit owner approval.
