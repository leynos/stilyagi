# Architectural decision record (ADR) 0017: Generalize the IR envelope

## Status

Accepted. The IR envelope's invariants live in `stilyagi-ir` and are enforced
by every producer; the source format and the extractor identity are separate
vocabularies; and canonical-JSON hydration follows RFC 0001 §9's major-only
compatibility rule.

Amended on 2026-12-17: the `ir-segment-source-mismatch` reason reports a byte
length instead of the segment text, and the validator now rejects an unknown
document format while the version comparison reads semantic versions. See
[Amendments](#amendments).

## Date

2026-12-16.

## Context and problem statement

PR [#15](https://github.com/leynos/stilyagi/pull/15) shipped a Markdown-first
IR slice: the envelope, its canonical JSON, and its region/segment invariants
were all exercised by exactly one producer. Three producers now attach IR
payloads — Markdown, Python docstrings, and Rust documentation comments — but
the envelope's guarantees are still unevenly enforced and two of them are wrong.

Three defects were reachable through the public Python API before this decision:

- `stilyagi-extract`'s `hydrate_ir_json` read `document.syntax` (the source
  *format*, such as `python`) back as an *extractor identity* (`ExtractSyntax`,
  spelled `python_docstring`). Canonical IR from the Python and Rust producers
  could not be hydrated. The extraction cache's Markdown-only guard made the
  fault latent there, but `engine.hydrate_ir_json` is a documented public entry
  point, and roadmap 3.3.1 extends the cache to every syntax.
- The schema-version check demanded exact equality with `SCHEMA_VERSION`, so a
  same-major document was rejected. RFC 0001 §9 requires rejecting an unknown
  *major* and accepting same-major differences.
- `cache/ir.py`'s identity check compared the envelope's format against the
  request's extractor identity and would discard every non-Markdown cache hit.

Separately, only `stilyagi-markdown` performed thorough envelope validation.
The Python and Rust producers each carried a `debug_assert!` subset that
release builds drop, so a corrupt envelope from those producers passed silently.

The question is where the envelope's invariants belong, and how to separate the
two vocabularies the codebase conflates without breaking the public values that
already depend on both.

## Decision drivers

- The envelope is `stilyagi-ir`'s contract, so its invariants belong with its
  types; adapters own only producer-specific checks.
- `stilyagi-ir` sits below the producers and cannot depend on them, so a
  validator there cannot create a cycle.
- The eleven existing Markdown diagnostic rule ids and their message fragments
  are user-visible and snapshot-pinned; they must not move. They are
  `ir-content-hash-mismatch`, `ir-duplicate-node-id`, `ir-duplicate-region-id`,
  `ir-line-index-mismatch`, `ir-origin-nodes-invalid`,
  `ir-parent-region-unresolved`, `ir-region-text-mismatch`,
  `ir-segment-origin-invalid`, `ir-segment-source-mismatch`,
  `ir-suppression-origin-unresolved`, and `ir-suppression-source-mismatch`.
- Two public spellings already coexist for one Python document
  (`Document.syntax == "python_docstring"`, IR `document.syntax == "python"`),
  and `RegionTarget(syntaxes=("python",))` matches on the format.
- The IR crate's dependency set is deliberately small: `serde`, `serde_json`,
  and `sha2`.

## Options considered

- Keep validation in each adapter and duplicate the checks.
- Move validation into `stilyagi-extract`, above the producers.
- Move validation into `stilyagi-ir` as a syntax-neutral module with a
  structured finding type that each adapter renders.
- Unify the format and extractor vocabularies into one.
- Add a `document.extractor` field alongside `document.syntax`.
- Require exact schema-version equality, or compare only the major component.

## Decision outcome

Envelope validation lives in `crates/stilyagi-ir/src/validation/` and returns a
structured `EnvelopeFinding` rather than a rendered string. Each adapter
renders its own message: the Markdown adapter maps findings onto the eleven
frozen `ir-*` rule ids listed above and reason fragments, and the tree-sitter
producers record findings as recoverable `IrError`s. This keeps the domain free
of any one adapter's vocabulary while removing the asymmetry that let release
builds skip validation. The change adds thirteen further `ir-*` ids for the
findings the shared validator can now report (`ir-document-syntax-unknown`,
`ir-duplicate-tree-id`, `ir-node-link-asymmetry`, `ir-node-span-invalid`,
`ir-node-tree-mismatch`, `ir-node-tree-unresolved`, `ir-node-unreachable`,
`ir-region-syntax-mismatch`, `ir-root-node-has-parent`,
`ir-segment-node-unresolved`, `ir-tree-root-unresolved`,
`ir-tree-syntax-mismatch`, and the `ir-envelope-invalid` fallback); the
original eleven are unchanged.

`document.syntax` remains the source *format* (`markdown`, `python`, `rust`),
as RFC 0001 §4 defines it. Extractor identity stays in `ExtractSyntax` and
Python's `model.Syntax`. Hydration maps format to extractor with an explicit
total function that returns a documented error for a format with no single
extractor, instead of overloading the extractor's own string table. A separate
`SourceFormat` value object names the format set and its spellings, and the
shared validator rejects a document whose declared format is outside that
vocabulary, so a producer cannot label an envelope with a format no consumer
recognizes.

The schema-version check reads `schema_version` as the semantic version string
RFC 0001 §4 declares it to be and compares the major component only, so a
pre-release or build suffix does not affect compatibility. `SCHEMA_VERSION`
advances to `1.2.0` in the same change so the new producer-visible guarantee is
signalled in the version most consumers read. The compatibility guarantee is
scoped to readers that compare the major component: such a reader accepts any
same-major document, including the new `1.2.0`. Every reader in this repository
compares the major component after this change, so no supported in-tree
consumer rejects `1.2.0`.

A consumer outside this repository that still compares the full version string
would reject `1.2.0`. Upgrading is reader-first: such a consumer must adopt the
major-scoped comparison before a producer it reads emits `1.2.0`. The ordering
matters because the reverse — emitting `1.2.0` first — makes a full-string
reader reject a document it could otherwise handle safely, and the version has
no field changes to justify that rejection.

The extraction cache key keeps hashing the extractor identity, so a future
non-docstring Python extractor cannot collide with the docstring one, while the
cache's identity check compares the envelope's format against the format
projection of that same request.

`SyntheticReason::SoftbreakSpace` keeps its spelling even though the Rust
producer also uses it for line joining. The spelling is persisted contract,
compared literally in `python/stilyagi/rules/builtin/line_split.py`, and
appears in committed golden snapshots; the reason denotes "a synthetic
separator standing in for a line break" across every syntax, and that meaning
is documented rather than renamed.

## Known risks and limitations

- A format with more than one extractor (for example, Python non-doc comments)
  would make the format-to-extractor mapping ambiguous. The mapping returns an
  explicit error for that case, and such a producer must extend the mapping
  deliberately rather than inherit a guess.
- The Markdown adapter's rendering layer is now the only place the frozen rule
  ids exist; a future change must keep its contract test green.
- Validation strengthens for the Python and Rust producers, so a producer that
  was emitting a subtly malformed envelope will now report it. That is the
  intended effect and must be fixed in the producer, never by weakening the
  shared check.
- `SyntheticReason` remains a closed vocabulary with a Markdown-flavoured
  spelling for a cross-syntax concept; a future reader should follow the
  documented meaning rather than the name.

## Amendments

### 2026-12-17: the `ir-segment-source-mismatch` reason is redacted

The [decision drivers](#decision-drivers) record that the frozen rule ids and
their message fragments must not move. This amendment keeps one rule id and
deliberately redacts one of its fragments, so the claim is narrowed: the rule
id and the fragments the Markdown suite asserts are stable, except where a
fragment would echo document content.

The Markdown-only validator rendered the mismatch as:

```plaintext
source segment mismatch region id=r0 segment text=Body span=... actual=...
```

The shared validator renders it as:

```plaintext
source segment mismatch region id=r0 segment_text_bytes=4 span=...
```

The redaction is deliberate. A segment's text is user prose, and this finding
fires exactly when the document and the source disagree, so the old reason
copied rejected content — and the source slice it was compared against — into
logs, snapshots, and error reports. The byte length and span locate the fault
without reproducing it. The shared IR renderer redacts the same field, so the
tree-sitter `*-envelope-invalid` reasons omit segment prose too.

The `ir-segment-source-mismatch` rule id, the `source segment mismatch`
fragment, and the `region id=` fragment are unchanged; a consumer that keys on
the rule id is unaffected. A consumer that parsed the removed `segment text=` or
`actual=` fragments must read the span instead.

### 2026-12-17: the document format is validated, and versions are semantic

Two review assessments found that the accepted decision under-delivered its own
`INV-format` and `INV-version` obligations. Both gaps are closed here.

`validate_envelope` checked that every tree and region syntax matched the
document's, but never that the document's own `syntax` was a known format, so a
consistent envelope labelled `scratch` validated cleanly. The shared validator
now rejects an unknown format before any other metadata check, reporting
`EnvelopeFinding::DocumentSyntaxUnknown` (kind `document-syntax-unknown`, and
`ir-document-syntax-unknown` in the Markdown adapter). This is the thirteenth
new `ir-*` id.

The version comparison required exactly three numeric components, which rejected
`1.2.0+build.1` despite its major being 1. RFC 0001 §4 declares
`schema_version` a semantic version string, so the comparison now parses SemVer
2.0.0: the core is three numeric components with no leading zeroes, an optional
pre-release and build suffix is a non-empty dot-separated identifier sequence,
and a numeric pre-release identifier carries no leading zero while build
metadata may. Only the major decides compatibility; the minor and patch are
validated for shape rather than converted, because SemVer sets no upper bound
on a numeric component. An empty or malformed suffix still rejects the whole
string. This restores the compatibility the decision already promised rather
than widening it.
