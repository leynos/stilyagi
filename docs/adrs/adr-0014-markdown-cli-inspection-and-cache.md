# Architectural decision record (ADR) 0014: Markdown CLI inspection and cache

## Status

Accepted on 2026-10-25. The approved implementation and its acceptance evidence
are recorded in the associated ExecPlan.

Amended by ADR-0014 (2026-12-16): cache-entry and ownership-marker reads are
bounded, and a decoder refusal is a cache miss. See [Amendments](#amendments).

Amended by ADR-0014 (2026-12-18): cached IR revalidates `content_hash` and
`line_index` against the request source on hydration. See
[Amendments](#amendments).

## Date

2026-10-24.

## Context and problem statement

Roadmap 2.2.3 requires effective configuration inspection, canonical
intermediate representation (IR) output, cache cleanup and a working
`--no-cache` flag. Configuration resolution and canonical Rust extraction
already exist, but the CLI exposes only `check`. Persistent extraction caching
does not yet exist. RFC 0003 leaves multi-file output framing and cache
ownership unspecified.

## Decision drivers

- Preserve source-faithful Rust IR and existing check/fix behaviour.
- Make configuration provenance explain the same values that check uses.
- Provide meaningful cache controls without implementing analysis caching.
- Keep cleanup safe even when `cache-dir` names a source directory.

## Options considered

A no-op bypass and cleanup of a hypothetical cache would minimize
implementation but fail the practical maintenance goal. Full extraction and
analysis caching would pull roadmap 3.3.1 into this slice. A Markdown
extraction cache provides a bounded intermediate result while analysis and fix
planning remain fresh.

Concatenated pretty JSON documents are not one valid JSON value. A new stream
protocol or mandatory wrapper would introduce another format. A single
canonical object for one input and an array for multiple inputs retains each IR
envelope and supports the RFC's plural file operands.

Deleting a configured cache root by name risks removing source data when its
value is `.` or `docs`. A dedicated owned namespace permits custom cache
parents without granting cleanup authority over those parents.

## Decision outcome

Adopt the detailed command contracts in the
[2.2.3 ExecPlan](../execplans/2-2-3-cli-sub-commands-for-markdown.md):

- Treat `.md`, `.markdown` and `.mdc` as Markdown throughout discovery, stdin,
  inspection and repair. Preserve YAML frontmatter bytes, including fences and
  their closing line ending, during body fixes. Frontmatter edits remain out of
  scope even when unsafe fixes are requested.
- Reuse ADR 005's existing whole-block frontmatter nodes and regions;
  field-level YAML parsing and parser robustness are deferred. Include that
  representation in the stored canonical IR checksum and retain full-source
  lookup hashing. Frontmatter-only edits invalidate extraction so body offsets
  remain current. Future configurable exclusion needs a versioned policy and
  reconstruction of current source coordinates; no exclusion switch is
  introduced here.
- Resolve effective configuration and per-leaf origins through one precedence
  path. `config` exposes text and JSON, plus `--target PATH`.
- Retain Rust's canonical JSON and carry source identity through the existing
  Rust identity entrypoint. Emit one object for one input, an array for
  multiple inputs, and `[]` for empty discovery. Prepare complete output before
  writing stdout so input failures cannot leave partial JSON.
- Persist only Markdown extraction results in a marked `stilyagi-v1` namespace
  inside the configured cache directory. Keep all RFC cache-key dimensions,
  including explicit inactive signatures. Validate cached IR with existing Rust
  serde types and reuse the bridge conversion, without recording an extraction
  attempt for hydration.
- Treat `--no-cache` as zero persistent-cache I/O, including directory creation
  and fingerprint reads. Retain per-run config and bridge-vocabulary
  memoization. Stdin and post-fix verification use fresh extraction.
- Let `dump-ir` raise its log level with `--verbose` so the cache counters it
  already computes reach a human. Counters stay on standard error and never
  enter the JSON document, which must remain parseable on its own.
- Anchor descriptor-relative cache operations at the caller-selected invocation
  cwd: open it once per chain walk, then refuse symlinks in cache-root
  descendants. Walk absolute roots outside cwd strictly from the filesystem
  root without following links. Cleanup likewise opens its selected cwd once
  and safely traverses below it.
- Memoize cache-store construction failures for the invocation. Warn once per
  normalized cache root and count later requests as uncached bypasses. Discard
  stores after read or write failures so later requests may retry.
- Discover owned namespaces beneath cwd without following symlinks or loading
  configuration. Remove only recognized disposable contents; preserve unknown
  files, arbitrary parent directories and outside targets. Concurrent writers
  may repopulate the cache after cleanup.

Python owns command coordination, configuration and cache adapters. Rust
retains source identity, extraction and canonical serialization. Cache
coordination is injected at the application boundary; the pure extractor
remains directly usable.

## Known risks and limitations

Safe deletion and publication depend on descriptor-relative platform
primitives; unsupported safety facilities require refusal or uncached fallback,
not a weaker path check. Cache integrity checks and atomic publication protect
against stale or interrupted ordinary cache operations; the cache is not an
authenticated boundary against an attacker who can rewrite the user's files.

Cache entries have no automatic eviction in this slice; `clean` reclaims them.
Disk-full writes fall back to uncached operation. Output spooling uses a 1 MiB
memory threshold. A symlink used to select the invocation cwd is resolved once
per directory-chain walk when opening the trusted base descriptor. Symlinks
below that base are refused. An absolute cache root outside cwd must have a
symlink-free component chain. Cleanup never follows symlinks beneath its
selected cwd.

The binary digest used in cache identity adds one native-extension read per
cached invocation. Measure this overhead; do not claim a speedup from timing
alone. Independent analysis-cache invalidation remains roadmap 3.3.1 work.

## Outstanding decisions

None. Independent analysis caching remains intentionally deferred to roadmap
3.3.1.

## Architectural rationale

Reuse the existing resolver, byte-preserving input readers, Rust source
identity and canonical serializer. Add only the application boundary and
filesystem adapter needed to reuse extraction. Keep output inspection
independent of rule activation, and keep cache cleanup independent of valid
project configuration.

## Amendments

### 2026-12-16: bounded reads and decoder refusals

The original decision required a cache miss to be recoverable, and the
implementation delivered that for the malformations it anticipated: a malformed
document and an unsupported format were both classified as
`InvalidCacheEntryError`, which the extraction service turns into a fresh
extraction. Two classes of refusals fell outside that set, and both were
reachable from an entry any process able to write the cache directory could
plant.

The first is a refusal made by the JSON decoder rather than by the document.
CPython 3.14 caps integer string conversion at 4,300 digits and raises a plain
`ValueError` past it; a deeply nested document exhausts the decoder's recursion
budget with `RecursionError`. Neither is the `JSONDecodeError` the original
handler caught, so both escaped the recovery path and failed the whole command
instead of missing. `cache/ir.py` now classifies the decoder's `ValueError`
family and `RecursionError` as `InvalidCacheEntryError`.

The second is the size of a read. `_READ_SIZE` bounded one `os.read` and
nothing bounded the total, so an oversized entry was accumulated in full and
duplicated by the join, on the deletion path as well as the read path. Reads of
cache-owned files are now bounded by a total, checked against `fstat` before
the first read and enforced again on the accumulated total, because the
metadata is a snapshot of a file other processes may write. The bounds live in
`cache/model.py` as `MAX_CACHE_ENTRY_BYTES` (64 MiB) and
`MAX_OWNER_MARKER_BYTES` (4 KiB).

The entry bound is not a round number chosen for comfort. A canonical IR is
around twenty times the size of the Markdown it describes: this repository's
own 288 KiB developer's guide produces a 6.4 MiB IR. A bound set from the
source size rather than the IR size would have refused the entries a healthy
run of this very repository produces, and turned every cache write into a
silent miss. 64 MiB leaves room for that expansion — about ten times the
largest measured IR — while still refusing a planted file before it can exhaust
the process.

The failure class stays the caller's. An oversized entry is `ENTRY_INVALID`,
which the extraction service already handles as a miss; an oversized marker is
`MARKER_UNTRUSTED`, which cleanup already records while keeping the namespace.
No cache format version changes and no new failure category is introduced: both
bounds produce outcomes the surrounding recovery paths already define.

_Table 1: The recovery each bounded-read fault keeps._

| Fault                    | Category           | Outcome                                   |
| ------------------------ | ------------------ | ----------------------------------------- |
| Entry above its bound    | `ENTRY_INVALID`    | Store discarded; fresh extraction         |
| Marker above its bound   | `MARKER_UNTRUSTED` | Namespace kept; fault reported            |
| Decoder refusal of entry | `ENTRY_INVALID`    | Recorded as an invalid miss; re-extracted |

### 2026-12-18: source-identity revalidation on cache hydration

The original decision validated cached IR with existing Rust serde types and
left source identity and canonical serialization to Rust. Deserialization
checks structure, not agreement with the source bytes named by the cache key.
`python/stilyagi/cache/ir.py` already checked the hydrated `content_hash`,
syntax, and path against the request; it now also recomputes the byte-offset
`line_index` from the request source and requires an exact integer sequence,
rejecting booleans and every other near match.

A mismatch raises `InvalidCacheEntryError`, which the existing invalid-miss
path treats as a cache miss and repairs by fresh extraction. This Python-side
check sits beside the Rust serde validation because the cache adapter owns the
request source and the invalid-miss route; the producer-side
`validate_ir_consistency` gate for fresh extraction is unchanged. The consumer
rule is recorded in
[`docs/developers-guide.md` section 4.5](../developers-guide.md#45-markdown-extraction-observability-and-ir-consistency)
and decision D8 of the #24 ExecPlan. No cache format version changes.
