# Separate extraction and analysis cache keys (3.3.1)

Status: DRAFT. Owner approval is required before implementation.

## Purpose / big picture

A change to which rules run should not require parsing a source tree again. On
a second ordinary `stilyagi check` of unchanged files, both extraction and
built-in rule evaluation should hit persistent entries. After a policy change,
extraction should hit and analysis should miss. In both cases the diagnostics,
source positions and exit status must match a fresh run. The matrix below lets
a maintainer explain each decision without logging prose.

## Conformance basis

The baseline is `main` at `7aeb6106`, also the starting point of branch
`3-3-1-separate-extraction-and-analysis-cache-keys`. Read
[contents](../contents.md) and [repository layout](../repository-layout.md)
first. No separate terms of reference govern this increment.

- [Roadmap](../roadmap.md) 3.3.1 is open. Both 2.2.3 (inspection and
  Markdown caching) and 3.2.1 (discovery) are complete. Reuse 3.2.2's shipped
  rules. Open 3.2.3 does not block this work or authorize extending command
  coverage. Leave 3.3.2's broader fix tests to that task.
- [Design](../stilyagi-design.md) sections 5, 7.1, 8 and 11 govern the mixed
  source loop. Section 7.1 describes the intermediate representation (IR). The
  versioned cache requirement also covers source content, effective
  configuration, pack versions and relevant model signatures. M1 covers
  extraction identity, M2 analysis identity and M3 observable equivalence.
- [ADR 0014](../adrs/adr-0014-markdown-cli-inspection-and-cache.md)
  deliberately deferred analysis caching here. Its Markdown-only decision
  explains today's combined key. Preserve its storage and cleanup rules. Follow
  the [documentation style guide](../documentation-style-guide.md) for a linked
  amending architectural decision record (ADR) in M1. Preserve the accepted
  text and record the amendment on acceptance.

## Constraints

Only this plan changes now. The owner must explicitly approve implementation
and the proposed persistent analysis scope. The owner alone accepts the ADR and
any exceptions below. No separate production command, model download, host
provisioning, release, downstream pin change or workflow dispatch is required.
Do not equate approval of one decision with approval of the plan.

Keep rule meaning, selection, suppression, fixes, source spans, IR schema, CLI
flags, output formats, discovery and configuration precedence unchanged.
Exclude new extractors, rule discovery, plugins, natural language processing
(NLP) execution, cache expiry, shared remote storage and general performance
work. Preserve pinned consumer workflows. Do not edit historical plans.

## Context and orientation

Under `python/stilyagi/`, `check_execution.check_one_file` reads and resolves
each target before `_extract_document` and `_run_rules_and_plan`. The latter
maps IR errors, invokes the runner and optionally plans repairs. The per-run
`ConfigResolver` has separate discovery and table caches.

In `cache/extraction.py`, `CacheExtractionService.lookup` currently takes the
fresh path for both code syntaxes. Markdown uses `cache/model.py`'s
`ExtractionRequest` and `cache_key`. These hash the decoded text, syntax,
reported path, package, native extension, frontmatter policy, configuration,
built-in signature and NLP signature together. Lookup returns a possible
publication. Only `publish` writes. `engine/api.py` already exposes Rust
canonical JSON and hydration. `crates/stilyagi-extract/src/lib.rs` handles all
three syntaxes. Keep the existing Python extension (PyO3) boundary.

The [2.2.3 plan](2-2-3-cli-sub-commands-for-markdown.md) limited a milestone to
20 production files and escalated after three targeted repairs. Its later test
timeout revisions concern slow compilation and suite budgets. No comparable
repeated cache size increase was identified. This change spans key
construction, envelope validation, service and command wiring, the rule runner,
paired test suites and guides. It needs no new storage backend.

## Verification plan

### Abstract model and preconditions

For a readable target with resolved settings, define extraction as the function
producing a positioned document from the exact text given to Rust, its declared
syntax, reported identity and extractor semantics. Analysis computes ordered
rule findings from that document, the original source bytes, path context,
policy, pack and profile. Assume deterministic built-ins and fixed code during
an invocation. A hit means a validated result was used. A miss means an
eligible lookup needed computation. A bypass performs fresh work without
consulting or populating that stage.

Let E denote equality of extraction inputs and A equality of analysis inputs,
including E and the actual document. For two requests in the same store with a
valid first result, require the following observations.

| Change from warm request                                               | Extraction    | Analysis        |
| ---------------------------------------------------------------------- | ------------- | --------------- |
| None, reordered mapping, text to JSON presentation                     | Hit           | Hit             |
| Decoded text, frontmatter, reported path, syntax or extractor revision | Miss          | Miss            |
| Applicable extraction policy or extraction format revision             | Miss          | Miss            |
| Same decoded text with different original bytes                        | Hit           | Miss            |
| Lint options, selection, per-file context or rule configuration        | Hit           | Miss            |
| Pack fingerprint, analysis revision, model or sentence provider        | Hit           | Miss            |
| Missing or corrupt analysis entry only                                 | Hit           | Recompute       |
| Standard input, `--no-cache` or post-fix verification                  | Bypass        | Bypass          |
| Eligible `dump-ir` request                                             | Normal lookup | Never consulted |

Changing the storage root selects another store. A missing extraction entry may
be rebuilt before reusing a matching analysis entry. A failed identity check
must never authorize reuse on its own.

### Invariants and provisional lemmas

1. Equal E inputs yield equal canonical IR, including path, hash, byte
   offsets and synthetic segments. A change to an extraction coordinate
   separates both identities because A includes E. Witness identical ASCII text
   dispatched under each syntax with the same reported name.
2. Holding E fixed, changes confined to analysis leave E unchanged. Equal
   A inputs imply the same ordered findings, including the empty sequence.
   Neither mapping insertion order nor presentation affects either function.
   Ordered lists retain order. Witness a per-file ignore that changes the
   result without changing the document.
3. Starting empty, publication adds only a successful result for its
   inputs. A validated read preserves the fresh result, a rejected read
   recomputes, and a bypass leaves storage untouched. Induction over these
   transitions predicts fresh-equivalent output after edits and reversions.
   Exercise cold, warm, changed, reverted, corrupt and repaired histories.

The representation maps each tuple to typed canonical data and then a
domain-tagged SHA-256 digest. Rely on collision resistance, honest local
writers and the existing Rust parser and serializer contracts. A checksum
detects damage and cannot authenticate a malicious writer. Never infer semantic
equality from a filename alone.

### Choice of evidence

Use independent pytest tables and Hypothesis histories for these claims.
Compare against tuples of fixture inputs and actual fresh outputs. Replace the
production-key oracle in `tests/test_cache_properties.py`. Record generated
transition counts with `--hypothesis-show-statistics` and named witnesses for
every row. Reject missing classes or excessive filtering. Temporarily omit
syntax from E and then pack version from A. Require the corresponding tests to
fail on stale reuse, restore each change and rerun.

The new decisions are Python projections, standard hashing, validation and I/O.
There is no new Rust algorithm requiring unbounded proof or bounded state
exploration. Verus cannot establish digest injectivity or Python adapter
fidelity here. Kani cannot model this interpreter and filesystem boundary. No
proof milestone or proof command applies. Reassess with the owner before
introducing a pure algorithm that needs exhaustive proof. Keep the semantic
sketch above provisional. Never substitute assumptions, admissions or trusted
bodies for evidence.

## Interfaces and dependencies

Keep immutable stage inputs and pure digest builders in the Python cache
package. Use the existing canonical JSON and signature helpers. No new public
API, generic cache framework or dependency is proposed. The command owns
storage lifetime. Pass an optional narrow cache operation into the built-in
runner at composition time. Rule hooks remain unaware of storage. Only the
existing extraction service and ordinary built-in checks may use these entries.
Document that reuse boundary in the developer's guide.

- E uses a new extraction tag and schema revision, SHA-256 of exact UTF-8
  encoded extractor text, `Syntax.value`, reported identity, package version,
  native extension digest and extraction policy revision. Include the
  frontmatter policy and resolved Markdown `gfm`, `frontmatter` and `mdx` only
  for Markdown as conservative invalidators. Do not enable dormant options. A
  package upgrade can conservatively invalidate both. Compute no pack or NLP
  signature for E.
- A uses a distinct tag and revision, E, canonical IR checksum, original
  byte digest, config path and config-relative path from `RuleRunRequest`,
  resolved `line_length`, plugins, lint settings including overrides and
  per-file ignores, rule tables and preserved semantic options. Omit discovery
  controls, store location, redundant raw settings and unrelated provenance.
  Classify each schema field in a test. Keep the existing
  `builtin_pack_signature` over ordered rule sources or its disabled marker.
  Version the analysis engine separately for changes outside `rules/`. Include
  an inactive NLP marker and the resolved model, sentence provider and reserved
  profile. Future active providers need actual versioned model identities
  before reuse.
- Sort mapping keys, retain sequence order and distinguish absent, null,
  Boolean, numeric and string values. Bypass the affected stage on
  unrepresentable values, including non-finite numbers and unsupported TOML
  temporal values. Never stringify them into aliases. Memoize stable signatures
  within one invocation only. A missing native identity or canonical document
  prevents A reuse. A failed pack read leaves E usable.

## Plan of work

### M1. Cache extraction independently across syntaxes

First capture baseline behaviour. Write failing key and hydration tests before
replacing the combined request and updating all callers together. Remove the
Markdown-only lookup guard for eligible files. Return E and the canonical
digest alongside the document on valid hits and fresh cacheable misses, even
before publication. Leave uncacheable results explicit. Retain Rust hydration
and check content hash, syntax, reported path, schema and checksum before
returning IR. Keep `dump-ir` on its existing command scope. Leave analysis
fresh throughout M1.

Reuse `CacheStore`, its marked `stilyagi-v1` namespace, exact lowercase digest
filenames, descriptor-relative no-follow checks and atomic writes. Distinct
tags force cold misses for legacy keys. No migration, deletion on lookup or
wider ownership pattern is needed. Keep lookup free of writes, release
descriptors at invocation end and allow `clean` to remove recognized old and
new entries only. Record the ADR proposal and E matrix in the design and
correct the guides for this intermediate behaviour.

Run these focused checks from the repository root with the logging helper
below, followed by the full milestone gates.

```bash
record hydration cargo test --workspace --all-features --lib hydration
record extraction .venv/bin/python -m pytest -q tests/test_cache_model.py tests/test_extraction_cache.py \
  tests/test_cache_entry_validation.py tests/test_ir_hydration_adapter.py tests/test_cache_query_and_publication.py
```

Extend `crates/stilyagi-pyext/src/tests/hydration.rs` with `rstest` cases using
`googletest` matchers and `pretty_assertions` for structured comparisons.
Verify dependency availability before adding test-only caret requirements.
Compare live and hydrated payloads for Markdown with YAML, a Python docstring
and a Rust doc comment with Unicode and CRLF. Exercise unknown syntax, wrong
path, stale schema and truncated entries. Reuse existing `rstest-bdd`
extraction behaviours through `make test`. There is no new Rust command or
payload format to snapshot with `insta`. Require non-zero matching tests, exact
IR equivalence, no second native extraction on a hit, and zero publications on
bypass. Commit M1 once green.

### M2. Reuse validated built-in analysis

Start with failing tests for the A matrix and an injected runner that must
still execute after warming the built-in cache. In `rules/registry.py`, retain
projection, anomaly reporting, policy resolution and validation of every
recognized rule table, even when disabled. Separate preparation from expensive
evaluation in `rules/builtin.py` as needed so a hit skips tokenization and
hooks without duplicating parsing or moving normative rules into the adapter.
Keep suppression filtering consistent. Cache only successful ordered rule
findings after filtering. Map IR errors separately on every run. Never cache
exceptions, operational failures, renderings, exit codes or fix plans.

Use a strict, versioned JSON envelope with stage, key, payload checksum and
typed findings. Reconstruct the complete `Diagnostic` including optional fix
metadata for rendering. Check path, code, severity, locations and span bounds
against the current request. Reject foreign tags, duplicate keys, malformed
nesting, extra fields and non-finite numbers. The
[Python JSON decoder](https://docs.python.org/3/library/json.html) accepts
duplicate names by default, so reject them during decoding. Cap A reads before
allocation at 8 MiB plus one overflow byte and decline oversized publications.
Use the same safe file operations as M1.

For `--fix` and `--diff` always run fresh rules and planning, preserving
existing extraction safeguards. Never apply serialized edits. Bypass both
stages for stdin, forced verification and invocation-scoped `--no-cache`,
including injected services. Unversioned custom runners bypass A. Retain one
warning per unusable root, retryable read and write failures and bounded
storage categories. On invalid data recompute and replace only after success.
Failed A writes cannot discard E or change check results. Keep existing
extraction counters separate. Emit bounded debug events for stage and outcome,
without paths, keys, settings or source data.

```bash
record analysis .venv/bin/python -m pytest -q tests/test_analysis_cache.py tests/test_cache_properties.py \
  tests/test_rule_projection_observability.py tests/test_extraction_cache_storage_failures.py \
  tests/test_extraction_cache_bypass.py --hypothesis-show-statistics
```

Create `tests/test_analysis_cache.py`. Observe actual work and compare returned
findings with uncached results. Cover identical decoded text with and without a
byte-order mark, string versus date, `"nan"` versus a non-finite float, real
resolved line length, changed pack with constant package version, disabled
pack, unknown model and invalid disabled options. Inject open, read, publish
and identity failures independently. Test the size boundary, copied E as A,
damaged checksum and an empty valid result. Require one anomaly report per
affected document even on hits. Pass all gates and commit M2 with updated
internal contracts and user guidance.

### M3. Demonstrate the mixed-source workflow

Add `tests/test_mixed_cache_bdd.py` and a pytest-bdd feature for cold, warm,
policy-only and source changes. Reuse the mixed tree from
`tests/test_builtin_docstring_cli.py` via a shared fixture. Run installed
`.venv/bin/stilyagi check .` in that temporary tree as separate processes with
explicit child environments. Repeat with `--output-format json` and
`--no-cache`. Confirm stage events in companion instrumented runs and actual
warm reuse across processes. Compare diagnostics and status with the bypassed
run, allowing only operational counter differences.

- With DOC rules opted in, expect `lib.rs` then `pkg.py`, DOC003 on
  line 2 and DOC001 on line 6 for the fixture cases. No DOC finding may leak to
  `notes.md`. Warnings alone exit zero. Disable the opt-ins and require all
  three files checked with no DOC findings and E still warm.
- Edit one file. Only that file should miss both stages. Check an existing
  error-level Markdown fixture exits 1 and unreadable input exits 2. Use
  focused Syrupy snapshots of stable text and JSON findings alongside semantic
  assertions. Normalize only transient paths and timings.
- Reuse the repaired-byte prewarm case to prove fresh verification. Assert
  unchanged dry-run bytes and identical safe repairs. Run
  `.venv/bin/stilyagi clean` twice in the fixture and require successful
  removal of owned entries, intact unrelated files and a cold next check. A
  linked or unmarked store must not redirect deletion.

```bash
record consumer .venv/bin/python -m pytest -q tests/test_mixed_cache_bdd.py tests/test_builtin_docstring_cli.py \
  tests/test_cache_cli.py tests/test_check_post_fix_cache.py tests/test_cache_clean.py tests/test_cache_clean_failures.py
```

Reconcile the design and ADR, [user's guide](../users-guide.md) (cold upgrade,
privacy, bypass, fixes and cleanup) and
[developer's guide](../developers-guide.md) (matrix, version bump rules, reuse
and failure handling). After acceptance evidence is complete, mark only 3.3.1
done and rerun the gates on the final candidate before committing M3. Leave the
item open on failure.

## Concrete steps and acceptance

Use Bash from the root. Start a fresh log directory per run. Set `base` once to
the approved planning commit before implementation. Run the baseline and each
milestone sequentially through Scrutineer, including the focused commands above
before the milestone gates. For a fresh tree the baseline build supplies the
installed extension and console script.

```bash
set -euo pipefail
base=$(git rev-parse HEAD)
logs=$(mktemp -d /tmp/stilyagi-331.XXXXXXXX)
record() {
  local label=$1
  shift
  "$@" 2>&1 | tee "$logs/$label.log"
}
record baseline-build make build
record baseline-tests .venv/bin/python -m pytest -q tests/test_cache_cli.py tests/test_builtin_docstring_cli.py
```

For each of M1, M2 and M3 run the following block with a new log directory.
Apply `make fmt` before checking and inspect every resulting change.

```bash
logs=$(mktemp -d /tmp/stilyagi-331.XXXXXXXX)
record fmt make fmt
record check-fmt make check-fmt
record typecheck make typecheck
record lint make lint
record test make test
record markdownlint make markdownlint
record nixie make nixie
git diff --check "$base"
git diff --numstat "$base"
```

Require zero exits. Formatting covers Ruff, Cargo and Markdown tables. Type
checking builds the package and runs Cargo check and ty. Lint includes Skylos,
duplication, Python checks, Rustdoc, Clippy, Whitaker, YAML and workflow
linters. Tests include build and smoke, workspace tests via Nextest or Cargo,
Rust doctests, pytest and Python doctests. Markdown lint includes spelling.
Nixie checks diagrams. Preserve the shared Cargo cache and compiler admission.
No host-only verification is scheduled.

Record candidate revision or staged tree, commands, logs, exit codes, test
counts, matrix outcomes, negative controls and unresolved gaps in this plan or
the implementation pull request. Stage intended files before counting. Inspect
the complete diff against the design at each milestone. A timeout, missing
suite, empty selection or inconclusive result remains incomplete. Push each
gated milestone without a CI skip marker.

## Tolerances (exception triggers)

Measure cumulative churn (additions plus deletions) from `base` with the
numstat command above. Exclude all ExecPlans. Count whole files once by
purpose, including generated changes. Budget 30 code files and 2,400 lines for
service, runner, bridge tests, fixtures and consumer coverage, including six
files and 500 lines for separating validation. Allow four configuration files
and 240 lines for test dependencies and locks only. Allow six documentation
files and 600 lines for both guides, design, ADR history and roadmap. No
category offsets another. Keep code files within 400 lines. These are proposed
limits for owner approval.

Stop before exceeding a limit, after three targeted repairs of the same
failure, or if work requires runtime dependencies, wider command support,
weaker cache ownership, changed rule semantics or new public contracts. Set
status to BLOCKED, log options, evidence and consequences, and obtain explicit
owner direction. Stop and report full disks immediately.

## Risks

A stale signature can silently replay a finding. Require the matrix test for
each newly consumed input and bump the owning revision when semantics change.
Entries may contain sensitive prose. Preserve restrictive permissions and avoid
payload logs.

## Idempotence and recovery

Test in disposable roots. Retry a failed check with `--no-cache` to isolate
storage. Preserve unrelated files and avoid manual tree deletion. Revert gated
milestones newest first with `git revert` on the implementation branch and
rerun gates. Older readers ignore new keys. If a bad writer shipped, advance
the affected revision before reuse.

## Artefacts and notes

Use `codegraph-mcp` for exploration, `hexagonal-architecture` for the adapter
boundary, `python-router` and `rust-router` for test selection, and
`rust-verification`, `kani` and `verus` to reconsider proof scope. Use
`execplans` to maintain this record and `firecrawl-mcp` for external gaps. All
requested skills were available during planning.

Consult [complexity guidance][complexity] when separating preparation,
[dependency injection][injection] for test seams,
[rstest fixtures](../rust-testing-with-rstest-fixtures.md) and the
[rstest-bdd guide](../rstest-bdd-users-guide.md) for native coverage, and
[doctest guidance](../rust-doctest-dry-guide.md) for examples.

[complexity]: ../complexity-antipatterns-and-refactoring-strategies.md
[injection]: ../reliable-testing-in-rust-via-dependency-injection.md

## Progress

- [x] 2026-12-16 16:56 UTC. Confirmed prerequisites and surveyed the cache.
- [x] 2026-12-16 17:00 UTC. Reviewed the design with architecture and
  verification reviewers and revised the plan.
- [ ] Obtain explicit owner approval.
- [ ] Complete M1 and record hydration evidence.
- [ ] Complete M2 and record the invalidation matrix.
- [ ] Complete M3 and record consumer and gate evidence.

## Surprises & discoveries

The combined key already fingerprints rule sources while non-Markdown requests
bypass storage. The runner also reports anomalies and validates disabled
tables. Skipping the entire runner would hide these behaviours.

## Decision log

On 16 December 2026, review narrowed reuse to successful built-in findings and
retained fresh validation. Original bytes distinguish A even where decoded text
agrees. A separate analysis revision covers changes outside the rule source
tree. No duplicate pack registry is needed.

## Outcomes & retrospective

The planning deliverable defines the two identities and their acceptance tests.
Implementation, runtime evidence and roadmap completion remain open.

## Revision note

The first review added original-byte and disabled-option cases and replaced a
proposed whole-runner hit with a narrower evaluation boundary. M2 must preserve
validation and observable anomaly reporting.
