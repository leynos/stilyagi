# Harden cache entry and ownership-marker reads

This ExecPlan (execution plan) is a living document. The sections `Constraints`,
`Tolerances`, `Risks`, `Progress`, `Surprises & discoveries`, `Decision log`,
`Outcomes & retrospective`, `Conformance basis`, and `Verification plan` must
be kept up to date as work proceeds.

Status: COMPLETE

Branch: `issue-295-harden-cache-entry-and-ownership-marker-reads`

Issue: <https://github.com/leynos/stilyagi/issues/295>

## Purpose / big picture

The persistent Markdown extraction cache stores disposable artefacts beneath a
marked `stilyagi-v1` namespace. Two classes of failure could turn a disposable
artefact into a failed command or an unbounded read, and this plan closes both.

The first is a refusal made by the JSON decoder rather than by the document.
CPython 3.14 caps integer string conversion at 4,300 digits and raises a plain
`ValueError` past it; a deeply nested document exhausts the decoder's recursion
budget with `RecursionError`. Neither was caught by `cache/ir.py`, so a hostile
entry escaped the `InvalidCacheEntryError` recovery path and failed the whole
command instead of missing.

The second is the size of a read. `_READ_SIZE` bounded one `os.read`; nothing
bounded the total, so an oversized entry — or an oversized `owner.json` — was
accumulated in full and duplicated by the join. The deletion path reaches the
same helper, so the file could exhaust memory instead of being refused.

After this change, a maintainer running `stilyagi check` or `stilyagi dump-ir`
against a cache directory containing a decoder-refused entry gets a normal run:
the entry is discarded and the source is extracted afresh. `stilyagi clean`
against an oversized `owner.json` reports a bounded marker fault and leaves the
namespace it sits in untouched. Neither outcome is visible to a user whose
cache is healthy, and no cache format version or failure category changes.

## Constraints

- Reuse the existing recovery paths. An oversized entry is `ENTRY_INVALID`,
  which `CacheExtractionService` already treats as a miss; an oversized marker
  is `MARKER_UNTRUSTED`, which cleanup already records while keeping the
  namespace. Do not add a failure category.
- Do not bump `CACHE_FORMAT_VERSION`. Both bounds refuse an entry the format
  already treats as spoilt.
- Keep the reads as queries where they were queries. Bounding a read must not
  turn a lookup into a write, and must not create or remove anything.
- `cache/storage_primitives.py` stays free of request policy. The bound and the
  failure category are both caller-supplied, because the same primitive serves
  an entry and a marker whose faults are classified differently.
- Follow AGENTS.md file limits, en-GB-oxendict spelling, and the 80-column
  Markdown prose limit.

## Tolerances (exception triggers)

- Files: if the change reaches more than eight non-ExecPlan files, stop and
  escalate.
- Code: if the change exceeds 250 net lines of production code, stop and
  escalate.
- Tests: if the change exceeds 400 net lines of test code, stop and escalate.
- Documentation: if the change exceeds 150 net lines of documentation excluding
  ExecPlan files, stop and escalate.
- Interface: if a public API change beyond the two `cache/model.py` constants is
  needed, stop and escalate.
- Iterations: if the focused suite still fails after four attempts, stop and
  escalate.

ExecPlan files are excluded from all size counts.

## Risks

- Risk: the entry bound refuses a legitimately large IR.
  Severity: high. Likelihood: medium — realized in the first draft, which set 4
  MiB from source size while the IR is about twenty times larger. Mitigation:
  the bound is 64 MiB, derived from the measured 6.4 MiB IR of this
  repository's own largest document, and
  `test_the_entry_bound_admits_a_large_document` fails if a retune stops
  admitting a large real document.
- Risk: `fstat` is a snapshot and a racing writer defeats it.
  Severity: medium. Likelihood: low. Mitigation: the bound is also enforced on
  the accumulated total, so a file that grows after the check is still bounded.
- Risk: catching `ValueError` masks a programming error inside the decoder.
  Severity: low. Likelihood: low. Mitigation: the catch is scoped to the single
  `json.loads` call and converted to `InvalidCacheEntryError` with the original
  exception as its cause, so the diagnostic is preserved.

## Progress

- [x] Reproduce both defects against current `main`.
- [x] Record the baseline: 13 new or adjusted test nodes fail on `main`,
      including both behavioural cases.
- [x] Translate the decoder refusals into `InvalidCacheEntryError`.
- [x] Add `MAX_CACHE_ENTRY_BYTES` and `MAX_OWNER_MARKER_BYTES`; bound the reads.
- [x] Thread the caller's failure category through the read primitives.
- [x] Cover the behaviour with unit, primitive, and end-to-end tests.
- [x] Update the developer's guide, users' guide, cache notes, and ADR 0014.
- [x] `make check-fmt`: PASSED.
- [x] `make typecheck`: PASSED (`All checks passed!`).
- [x] `make markdownlint` (including the spelling gate): PASSED.
- [x] `make nixie`: PASSED.
- [x] Doctest lane (`--doctest-modules python/stilyagi tests/support`): 221
      passed, 3 skipped.
- [x] `make lint`: one real finding, now fixed. df12-pylint rejected
      `reads == []` as `use-implicit-booleaness-not-comparison`; the assertion
      is now `assert not reads`.
- [x] CodeRabbit review (8 findings) adjudicated. Two were real defects, both
      fixed with a failing case first; six were repository conventions, adopted.
- [x] Second CodeRabbit review (1 finding) adjudicated: the growth bound is now
      exercised through `_read_regular_file`, proved by deleting the
      accumulating check and watching both cases fail. Third review: 0
      findings.
- [x] `make lint` sub-gates run directly on the final tip, because the
      orchestrated run was repeatedly killed waiting for a compiler slot:
      ruff, both Pylint stages (10.00/10), Interrogate (100%), Skylos, and the
      duplication gate all pass.
- [x] `cargo doc` gate (`--cfg docsrs -D warnings --no-deps --all-features`):
      PASSED with no warnings. This branch changes no Rust or configuration
      file, so the Rust lint surface is byte-identical to `main`.
- [x] Whitaker Dylint gate (`whitaker --all`): PASSED, exit 0. The single
      warning in its log is the pre-existing `unstable.embed-metadata` cargo
      config note, which is present on `main`.
- [x] Full Python suite: 2501 passed. The 10 failures and 2 errors are all
      timeouts or Hypothesis deadlines under host load, in modules this change
      does not touch; the two Hypothesis ones were re-run in isolation and
      passed, and every `test_lint_policy_behaviour` failure carries a
      `returncode=-1` "timed out after 240 s" diagnostic rather than a wrong
      lint result.
- [x] Milestone commit `8199ca36` pushed without the `[skip ci]` marker so
      pull-request CI ran on it, and PR #350 was marked ready.
- [x] CI then found two defects of this branch's own, both fixed in `6727cbf5`.
- [x] `origin/main` merged at `dfe735c5` after CI reported the pull request
      unmergeable; the only conflict was an additive `docs/contents.md` entry.
- [x] Pull-request CI on `2215640c`: every required check green — `lint-test`,
      both Linux builds, both macOS builds, Windows, and
      `verify-wheel-install`. The pull request merged as `00ec4836` and issue
      295 closed as completed.

## Surprises & discoveries

The `RecursionError` escape was not in the issue report. It was found while
writing the negative case for the integer limit, and it is the same defect: a
decoder refusal that is not a `JSONDecodeError`. Catching the decoder's whole
`ValueError` family plus `RecursionError` covers both, and the nesting-depth
case now pins it.

The `fstat` check belongs in `_read_regular_file`, not `_read_all`: the former
is where the descriptor is already inspected for its type, and checking there
refuses an oversized file before any buffer exists. `_read_all` keeps the
accumulating check for a file that grows after that snapshot. Splitting the
tests to match made the two obligations separately observable.

CI found two more defects of this branch's own, which the local gates could not
see. The first was a test that assumed 100,000 nested arrays exhaust the
decoder's recursion budget; on the CI interpreter they decoded cleanly, so the
case failed for a reason it was not written to test. How deep is deep enough
depends on the interpreter's stack budget, so the case was incidental. It now
injects `RecursionError` at the decoder, which tests the handler without
depending on a particular stack size.

The second was the wheel snapshot: it records the package file list, and the new
`storage_reads.py` had to appear in it. The local run passed because it read a
wheel built before that module existed — the local artefact was stale, so the
local gate was answering a question about an older tree. A green result is only
meaningful for the exact artefact it measured.

The first review round's own two defects are equally worth recording. A wrapped
test assertion exposed a genuinely leaked file descriptor, and the read-fault
case had no `finally` to close the descriptor it opened. The second review
round then reported two findings that contradicted the repository's own
practice: `monkeypatch.setattr` is used in 57 test modules and appears on
`main` in the very files it flagged, and the "avoid monkey-patching" rule it
cited does not exist in `AGENTS.md`, `docs/`, or `.rules/`. Those were
adjudicated on that evidence rather than applied.

Review found two defects the change itself introduced, both worth recording
because each was invisible to the tests as first written.

`_read_chunk` classified a failed `os.read` as `ENTRY_INVALID` whatever the
caller asked for, so an unreadable ownership marker was reported as a spoiled
entry — a class cleanup's recovery path does not know how to act on. The size
fault already carried the caller's category; the read fault did not. Splitting
the two into separate cases is what exposed it, and each now has its own test.

The integer-limit fixtures read `sys.get_int_max_str_digits()` and used
`digits + 1`, which is correct only while the limit is non-zero. Python
documents `0` as "disabled", so the fixture built a two-digit integer that
parsed, and in `test_cache_entry_validation` the failed `pytest.raises` ran
during parameter construction and aborted collection of the whole module. Both
fixtures now skip only their own case, and the entry-validation fixture runs
from the test body so a skip cannot stop collection.

The first entry bound was wrong, and measurement caught it. It was set to 4 MiB
by reasoning from *source* size; a canonical IR is around twenty times the
Markdown it describes. This repository's own 288 KiB `developers-guide.md`
produces a 6.4 MiB IR, so a 4 MiB bound would have refused the entries a
healthy run of this repository produces and turned every one of them into a
silent miss — exactly the wrong-answer-that-looks-like-a-cache-miss this work
exists to prevent. The bound is now 64 MiB (about ten times the largest
measured IR), and `test_the_entry_bound_admits_a_large_document` pins the
admission side so a future retune cannot repeat the mistake silently.

`clean` reports a storage fault by stringifying the error, so the failure
category reaches the user only if the message carries it. The size fault now
names `storage_outcome("read", category)`, which is the same bounded, path-free
form the extraction service already logs.

## Decision log

- Decision: catch `(RecursionError, ValueError)` rather than enumerating the two
  observed refusals. Rationale: `JSONDecodeError` and `UnicodeDecodeError` are
  both `ValueError` subclasses, so the pair subsumes the original handler and
  covers a future decoder refusal. The block is one `json.loads` call and the
  original exception is retained as the cause.
- Decision: make `category` a caller-supplied parameter of the read primitives.
  Rationale: the primitives are shared by storage and cleanup, and the two
  callers act on different failure classes. A default would have silently
  mislabelled one of them.
- Decision: record the amendment in ADR 0014 rather than writing a new ADR.
  Rationale: this corrects a limitation of an accepted decision (recoverable
  misses; bounded storage) and does not reverse it. The style guide's amendment
  process is the intended route.
- Decision: set the entry bound to 64 MiB, from the measured IR, not from a
  round source-size figure. Rationale: the first draft's 4 MiB would have
  refused this repository's own developer's guide. A bound is a refusal
  threshold, and a refusal threshold below the sizes real inputs reach is a
  correctness defect wearing a safety label.

## Verification plan

Obligation 1: a decoder refusal of an envelope is a cache miss, not a failed
command. Verified by
`test_decode_cache_entry_rejects_envelopes_json_refuses_to_decode` for both
refusals at the unit level, and by
`test_a_hostile_entry_the_json_decoder_refuses_is_a_miss` at the `cli.main`
boundary for both `check` and `dump-ir`. Non-vacuity: the fixture asserts that
`json.loads` refuses the payload before the command is run, so a raised default
limit fails the test rather than passing it vacuously.

Obligation 2: a read of a cache-owned file never accumulates more than its
bound. Verified by
`test_read_regular_file_refuses_an_oversized_file_before_reading` (no `os.read`
reaches an oversized file),
`test_read_regular_file_accepts_a_file_at_the_limit`, and
`test_read_all_refuses_a_file_that_grows_past_the_limit` (the accumulating
check, isolated by lying only about the reported size).

Obligation 3: an oversized entry degrades to fresh extraction, and an oversized
marker is a marker fault. Verified by
`test_an_oversized_entry_degrades_to_a_fresh_extraction` and
`test_clean_refuses_an_oversized_marker_and_keeps_the_namespace`. Non-vacuity:
both assert the counterfactual observable — one fresh extraction, zero removed
files — rather than only that an error was raised.

Negative control: every test above was run against `main`'s production code
with only the tests applied. All 13 nodes failed, and the two behavioural cases
failed for the reported reason: the oversized entry was served as a hit, and
the oversized marker produced an empty error list.

## Outcomes & retrospective

Both defects are fixed with the recovery paths the cache already had. The fix
needed no new category, no format bump, and no change to a caller outside the
cache package. The most useful part of the work was the negative control: the
`RecursionError` escape and the "served as a hit" counterfactual were both
discovered by insisting the tests fail first.

## Conformance basis

- Issue 295, which found both defects reviewing PR 294.
- ADR 0014, amended on 2026-12-16 for bounded reads and decoder refusals.
- AGENTS.md, "Architecture and operational boundaries": a timeout does not
  bound accumulated bytes, and size limits must be defined for caches.
- `docs/developers-guide.md`, the extraction-cache section.
