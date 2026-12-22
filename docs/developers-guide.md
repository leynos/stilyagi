# Developer's guide

This guide is for maintainers working on Stilyagi itself. It documents the
current development environment, the Rust and Python split, the build and
verification workflow, and the boundaries that keep the implementation aligned
with the normative design.

The primary design reference is [Stilyagi design](stilyagi-design.md). The
narrower contracts live in:

- [ADR 0002](adrs/adr-0002-ratify-the-packaging-boundary.md) for the accepted
  build and runtime boundary between the Python package and the embedded Rust
  engine
- [ADR 0003](adrs/adr-0003-ratify-the-v1-contract-scope.md) for the accepted v1
  syntax scope, IR transport policy, and locale support boundary
- [ADR 0006](adrs/adr-0006-adopt-docstring-owner-metadata.md) for the accepted
  docstring owner metadata shape, Python qualified-name policy, and bounded
  Python node-store contract
- [RFC 0001](rfcs/rfc-0001-stilyagi-intermediate-representation.md) for the
  intermediate representation (IR)
- [RFC 0002](rfcs/rfc-0002-stilyagi-python-rule-api.md) for the Python rule API
- [RFC 0003](rfcs/rfc-0003-stilyagi-cli-contract.md) for the command-line
  interface (CLI)
- [RFC 0004](rfcs/rfc-0004-stilyagi-rule-testing-framework.md) for the
  rule-testing framework
- [RFC 0005](rfcs/rfc-0005-grammar-capability-and-syntactic-api-extensions.md)
  for the grammar layer, grammar-node model, and syntax-aware rule extensions
- [Roadmap](roadmap.md) for the ordered implementation sequence across the six
  phases, including which architectural questions should be settled before
  later slices are expanded

Documentation changes in this repository must also follow the
[documentation style guide](documentation-style-guide.md).

## 1. Environment setup

The repository targets Python 3.14 and Rust 2024. The development toolchain is
centred on `uv` for Python environments and dependency management, `maturin`
for building the PyO3 extension, and Cargo for Rust formatting, linting, and
tests.

The minimum local setup is:

- Python 3.14 available to `uv`
- `rustup`, which selects the dated nightly pinned in `rust-toolchain.toml`
  and installs its components (`clippy`, `rustfmt`, `rust-analyzer`,
  `llvm-tools-preview`, and `rustc-codegen-cranelift-preview`)
- the pinned `mold` linker on Linux, installed by `make install-build-tools`
- `uv`
- `pyproject.toml` hard-pins maturin as
  `build-system.requires = ["maturin==1.14.1"]`
- `whitaker`, installed with `whitaker-installer --cranelift` (see section
  6f-bis for why the flag is there)
- `markdownlint-cli2`
- `nixie` 1.1.0 and `merman-cli` 0.7.0 on `PATH`; `make nixie` uses the
  Merman renderer, so no browser is needed and a missing `merman-cli` fails the
  target. CI installs both through the shared `install-nixie` action; locally,
  run `uv tool install nixie-cli==1.1.0` and `cargo binstall merman-cli@0.7.0`
  (or `cargo install merman-cli --version 0.7.0 --locked`)

On a new machine run the build-tools installer once, before the first build:

```bash
make install-build-tools
```

It downloads the `mold` release pinned in `tools/mold/VERSION`, verifies it
against `tools/mold/SHA256SUMS`, unpacks it under `$(BUILD_TOOLS_PREFIX)`
(default `~/.local`), and runs `rustup toolchain install` for the pinned
nightly with its components. `make check-build-tools` verifies the result and
is the preflight every compiling route runs first (section 5a).

The repository-local virtual environment and dev dependencies are created by
the standard build target:

```bash
make build
```

That target performs four steps:

1. Recreate `.venv`
2. Sync the `dev` dependency group with `uv`
3. Run `maturin develop` against `crates/stilyagi-pyext/Cargo.toml`
4. Run the installed-package smoke check through `python -m stilyagi.smoke`

Developers should prefer the Makefile targets over ad hoc command sequences so
the PyO3 build flags and tool invocation paths stay consistent across local
development and continuous integration (CI).

## 2. Repository responsibilities and boundaries

Stilyagi is a mixed Rust and Python codebase with a strict boundary between
extraction and analysis.

The accepted packaging boundary is a Python-distributed application with an
embedded PyO3 extension built through `maturin`. Stilyagi does not use a
separate helper binary for normal v1 execution; the Rust extractor lives inside
the Python runtime as `stilyagi._stilyagi_rs`.[^1]

The accepted v1 contract scope is narrower than the architecture's long-term
extension points. Current implemented extraction support covers Markdown and
Python docstrings. Rust documentation comments are implemented in the stable v1
syntax vocabulary through `rust_doc_comment` regions with owner metadata.
Markdown with JSX (MDX) remains preview-only, canonical JSON remains required
for the IR bridge, `dump-ir`, fixtures, and compatibility review, and English
is the only formally supported v1 locale.[^2]

- Rust owns source-oriented work:
  - file-format-aware parsing
  - Markdown and host-language extraction
  - byte spans, line mapping, and source fidelity
  - construction of the IR passed into Python
  - the PyO3 bridge surface exported to Python
- Python owns analysis-oriented work:
  - configuration discovery and override handling
  - rule registration and plugin loading
  - capability planning
  - optional spaCy-backed enrichment
  - diagnostics, fixes, and output rendering

This boundary is deliberate. Rules should never parse source files for
themselves, and the Rust layer should not absorb policy decisions that belong
in the rule engine.

## 2a. Shared validation corpus

Shared source fixtures live under `tests/fixtures/corpus/`. The corpus is the
common input set for Rust and Python tests, so new extractor, rule, and bridge
tests should prefer these files over inline source strings when the same shape
is useful across languages.

The corpus is grouped by syntax and validity:

```plaintext
tests/fixtures/corpus/
├── markdown/
│   ├── valid/
│   └── malformed/
├── python/
│   ├── valid/
│   └── malformed/
└── rust/
    ├── valid/
    └── malformed/
```

Fixture names should describe the source shape, not the current implementation
limitation. For example, use names like `heading-table-link-suppression.md`,
`module-class-function-docstrings.py`, or `item-doc-comments.rs`. Invalid
Python syntax that repository formatters must not parse can use a `.py.txt`
suffix under `python/malformed/`. Malformed Markdown fixtures under
`markdown/malformed/` use a `.md.fixture` suffix for the same reason: the
suffix prevents repository-wide Markdown formatting and lint sweeps from
processing them. Each malformed fixture must remain readable UTF-8 source text
and must not need to be imported, compiled, or executed by tests.

Python tests should load corpus files through focused `pathlib.Path` helpers
like the ones in `tests/test_corpus.py`. Rust tests should load shared corpus
files through the dev-only `stilyagi-test-support` crate instead of duplicating
repository-root discovery in each crate. Python docstring tests should assert
real extraction behaviour. Rust documentation-comment tests should assert real
extraction behaviour, including owner metadata and recoverable parse errors.

Multi-line Python assertions whose diagnostic must wrap should use
`tests.support.assertions.assert_with_context`. The helper evaluates the
diagnostic on every run, so failure-only message lines do not dilute measured
test coverage. Keep ordinary assertions when the complete condition and message
fit on one line, particularly where the assertion narrows a type. The helper is
test-only and should not be used for application validation or control flow.

### The `.md.fixture` corpus convention

Because discovery matches the final suffix, `.md.fixture` remains undiscovered
even though `stilyagi check` now discovers `.md`, `.markdown`, `.mdc`, `.py`,
and `.rs` files. Any test that exercises discovery must strip the trailing
`.fixture` suffix when materializing fixtures into a temporary tree; otherwise
the fixtures are invisible to discovery and the test passes vacuously.

The shared helper `tests/support/malformed_corpus.py` centralizes this:
`materialize_malformed_corpus(destination)` copies each fixture from
`tests/fixtures/corpus/markdown/malformed/` into `destination` under its
discoverable name (suffix stripped), and returns the sorted tuple of
discoverable filenames written. Discovery-facing tests should assert the
discovered file set against that return value so the whole corpus is genuinely
exercised.

This convention exists because a single `.md`-suffixed fixture previously
slipped through the sweep and was the only malformed case reaching discovery.
The `.md.fixture` suffix closes that gap permanently.

<!-- markdownlint-disable MD001 -->

#### RegionKind and typed ExtractRegion API

`RegionKind` is the `#[non_exhaustive]` enum in `crates/stilyagi-extract` that
names the stable discriminators surfaced through that boundary:

```rust
#[non_exhaustive]
pub enum RegionKind {
    Document,  // whole-document prose from Markdown extraction
    PythonDocstring,  // docstring prose from Python extraction
    RustDocComment,  // doc-comment prose from Rust extraction
}
```

`RegionKind::as_str(self) -> &'static str` returns the stable Python-facing
spelling, for example `"document"`, `"python_docstring"`, or
`"rust_doc_comment"`. `impl fmt::Display for RegionKind` delegates to `as_str`.
`TryFrom<&str> for RegionKind` is the canonical string-to-kind conversion; call
sites that receive a kind string from an external boundary should use that
implementation rather than a local match.

`ExtractRegion` exposes two typed entry points:

- `ExtractRegion::new_typed(kind: RegionKind, text: impl Into<String>) -> Self`
  is the preferred constructor; it accepts a typed kind and avoids freeform
  strings at the call site.
- `ExtractRegion::region_kind(&self) -> Option<RegionKind>` returns the typed
  kind when it falls within the built-in vocabulary; it returns `None` for
  region kinds introduced at an external boundary that are not yet part of the
  enum.

Prefer `new_typed` and `region_kind` in Rust code that works with
`stilyagi-extract` types. Reserve the string-typed `kind()` accessor for the
PyO3 serialization boundary, where `RegionKind::as_str` or the `Display`
implementation should be called explicitly.

#### Canonical IR region vocabulary

The canonical IR region vocabulary lives in `crates/stilyagi-ir` as
`stilyagi_ir::RegionKind`. The bridge enum described above keeps a separate
`#[non_exhaustive]` `stilyagi-extract::RegionKind` surface for Python-facing
extraction, while `stilyagi_ir::RegionKind` remains the canonical IR vocabulary.

`RegionKind::ALL` is the bridge enum's exhaustive helper slice for those three
variants only. It is distinct from `stilyagi_ir::RegionKind::ALL`, which is the
canonical IR vocabulary. Use `RegionKind::ir_region_kind()` when code needs to
map bridge variants into the IR vocabulary:

- `RegionKind::Document` maps to `None`, because it is a bridge-only coarse
  region with no IR equivalent.
- `RegionKind::PythonDocstring` maps to
  `Some(stilyagi_ir::RegionKind::PythonDocstring)`.
- `RegionKind::RustDocComment` maps to
  `Some(stilyagi_ir::RegionKind::RustDocComment)`.

Use `stilyagi_ir::RegionKind::ALL` and call `RegionKind::as_str()` on each
`stilyagi_ir::RegionKind` value when code needs the stable IR spellings; the
`supported_region_kinds()` PyO3 export is built from that same source of truth.

Markdown region emission follows ADR 0005:

- `list_item` and `blockquote` are thin structural regions. They carry empty
  `text` and `segments`; child paragraph, table, and other prose regions keep
  the structure context through `parent_region`, `scope`, and the structural
  region's `attrs` together.
- `frontmatter` is source-backed over the whole fenced YAML or TOML block.
  `frontmatter_field` is reserved and not emitted until field-level spans can
  be proven without guessing.
- `image_alt` and `link_title` are synthetic `decoded_text` regions with
  `attrs.source_backed = false`.
- Source-backed segments must re-slice exactly to `segment.text`; the Markdown
  IR validator rejects span drift, unresolved `parent_region` links, and
  missing or invalid `origin_nodes`.

#### Rust test helper boundaries

Keep setup and lookup helpers fallible, including BDD state lookups and PyO3
payload extraction. Plain test bodies extract successful values with contextual
`expect` messages; BDD setup and action steps propagate errors. Assertions stay
in test bodies, `then` steps, or thin assertion wrappers with
`#[track_caller]`. A wrapper may assert the result of a separate pure query,
but a setup helper must not replace error propagation with a panic.

Share helpers within the feature that owns their contracts. The private
`stilyagi-tree-sitter::test_support` module owns parser, node, owner, and
segment queries used by that crate's tests. The private PyO3 test payload
module owns Python dictionary and sequence lookups. Keep these helpers inside
their crates; repository-wide fixture reading and golden IR support remain in
the existing `stilyagi-test-fixtures` and `stilyagi-test-support` crates. The
IR tests share a caller-tracked JSON round-trip assertion, and byte-span
assertions used in parameterized cases remain macros so failures identify the
calling test.

Repository-root resolution is confined to the test-fixture crates. It returns
`Result<PathBuf, FixturePathError>` and reports the `RepositoryLayout` kind
when the crate manifest directory is outside the expected `crates/<package>`
layout. Fixture readers propagate this error through
`FixtureReadError::InvalidPath`; they do not panic on malformed setup paths.

Suppression generators construct token and whitespace strategies directly from
character ranges and bounded vectors. This preserves their accepted alphabets
and lengths without a fallible regex-construction helper inside strategy setup.

#### Workspace formatter profile

`.rustfmt.toml` at the repository root is the canonical workspace formatter
profile. It enables unstable options (`unstable_features`, `wrap_comments`,
`format_strings`, `fn_single_line`, `imports_granularity`, and
`format_code_in_doc_comments` among others), so it only takes effect under the
dated nightly pinned in `rust-toolchain.toml`. Stable rustfmt silently ignores
those options and reports a tree formatted by this profile as already
formatted. Format with `make fmt`, and verify with `make check-fmt` or the
equivalent `cargo fmt --all -- --check` on the pinned toolchain, which is what
the commit gate runs.

#### rstest fixtures and the formatter

The workspace formatter profile enables `fn_single_line`, which collapses a
single-expression function body onto one line. `rstest`'s `#[fixture]`
attribute re-emits the fixture body inside an extra block, so a collapsed body
becomes a one-line braced tail expression and rustc reports `unused_braces` in
the expansion. Keep a fixture body multi-line when it holds a single
expression; an explanatory comment inside the body is enough, because the
formatter does not collapse a body that contains a comment. The three BDD state
fixtures in `stilyagi-extract` carry that comment and the reason.

#### stilyagi-test-support API reference

The `stilyagi-test-support` crate (at `crates/stilyagi-test-support/`) provides
test-only helpers for fixtures, golden IR snapshots, and edit round-trip checks
that need access to repository-local files:

Table: Repository fixture utilities and signatures.

<!-- markdownlint-disable MD060 -->
| Symbol                          | Signature                                                            | Description                                                                                                                        |
| ------------------------------- | -------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| `SHARED_MARKDOWN_FIXTURE_PATH`  | `&str`                                                               | Repository-relative path to the shared valid Markdown corpus fixture.                                                              |
| `SHARED_PYTHON_FIXTURE_PATH`    | `&str`                                                               | Repository-relative path to the shared valid Python docstring corpus fixture.                                                      |
| `SHARED_RUST_FIXTURE_PATH`      | `&str`                                                               | Repository-relative path to the shared valid Rust doc-comment corpus fixture.                                                      |
| `MALFORMED_PYTHON_FIXTURE_PATH` | `&str`                                                               | Repository-relative path to the malformed Python fixture used for recovery tests.                                                  |
| `MALFORMED_RUST_FIXTURE_PATH`   | `&str`                                                               | Repository-relative path to the malformed Rust fixture used for recovery tests.                                                    |
| `NESTED_RUST_FIXTURE_PATH`      | `&str`                                                               | Repository-relative path to the nested Rust doc-comment corpus fixture.                                                            |
| `MULTILINE_RUST_FIXTURE_PATH`   | `&str`                                                               | Repository-relative path to the multiline Rust doc-comment corpus fixture.                                                         |
| `repository_root`               | `() -> Result<PathBuf, FixturePathError>`                            | Returns the workspace root resolved from `CARGO_MANIFEST_DIR`; reports `RepositoryLayout` when the crate layout assumption breaks. |
| `corpus_fixture_path`           | `(impl AsRef<Path>) -> Result<PathBuf, FixturePathError>`            | Resolves a repository-relative path against the workspace root.                                                                    |
| `read_corpus_fixture`           | `(impl AsRef<Path>) -> Result<String, FixtureReadError>`             | Reads a repository-relative corpus fixture as UTF-8 text.                                                                          |
| `read_corpus_fixture_bytes`     | `(impl AsRef<Path>) -> Result<Vec<u8>, FixtureReadError>`            | Reads a repository-relative corpus fixture as raw bytes for byte-level tests.                                                      |
| `fixture_paths_in`              | `(impl AsRef<Path>) -> Result<Vec<String>, FixtureReadError>`        | Lists repository-relative fixture entries in deterministic sorted order.                                                           |
| `golden_markdown_ir_fixture`    | `(impl AsRef<Path>) -> Result<GoldenDocument, io::Error>`            | Builds the private Markdown golden IR shape used by Rust snapshot tests.                                                           |
| `golden_python_ir_fixture`      | `(impl AsRef<Path>) -> Result<IrDocument, GoldenPythonFixtureError>` | Builds the canonical Python docstring IR used by Rust snapshot tests.                                                              |
| `golden_rust_ir_fixture`        | `(impl AsRef<Path>) -> Result<IrDocument, GoldenRustFixtureError>`   | Builds the canonical Rust doc-comment IR used by Rust snapshot tests.                                                              |
| `normalize_repository_path`     | `(impl AsRef<Path>) -> Result<String, FixturePathError>`             | Converts repository-relative paths to `/`-separated snapshot text.                                                                 |
| `apply_round_trip_edits`        | `(&str, &[RoundTripEdit]) -> Result<RoundTripEditResult, Error>`     | Applies source-backed test edits while rejecting synthetic, invalid, or overlapping ranges.                                        |
<!-- markdownlint-enable MD060 -->

Add `stilyagi-test-support` as a dev-dependency in any crate whose tests
require repository-relative fixture access. Do not copy the `repository_root`
resolution pattern into individual crates. Bridge and API contract tests should
use these helpers when asserting canonical IR region kinds, raw source bytes,
or directory-wide fixture coverage so the test corpus is read through one
capability-oriented path.

#### Snapshot and round-trip helper workflow

Golden IR scaffolding is intentionally internal while the public pytest plugin
from RFC 0004 remains future work. Rust snapshot tests use `insta` and write
snapshot files next to the owning test module, for example under
`crates/stilyagi-extract/tests/extract/snapshots/` or
`crates/stilyagi-test-support/tests/snapshots/`; inline module tests write to
`src/snapshots/` beside the module. Python snapshot tests use `syrupy` and
write JSON snapshots under `tests/__snapshots__/`. Markdown, Python docstring,
and Rust doc-comment golden helpers all follow the same canonical IR contract.

Three contracts are pinned by `insta` snapshots:

- **`Display` output** for the extraction vocabulary. The spelling a Python
  caller receives from the bridge is the contract, so
  `crates/stilyagi-extract/tests/extract/spelling_display.rs` snapshots each
  `ExtractSyntax` and `RegionKind` spelling. A semantic `assert_eq!` with a
  diagnostic message stays beside each snapshot: the snapshot pins the text,
  and the assertion keeps the round-trip and agreement contracts readable when
  one fails.
- **`PyO3` payload shape**. The bridge returns `PyDict` values, whose `repr()`
  is interpreter-dependent and can embed addresses. Tests therefore project the
  payload into a canonical `serde_json::Value` (`document_payload` and
  `document_payload_with_ir` in `crates/stilyagi-pyext/src/tests/mod.rs`) and
  snapshot that with `assert_json_snapshot!`. The projection drops the
  canonical IR JSON unless the test is specifically pinning the whole bridge
  document; the golden IR snapshots already cover its contents. The
  whole-document snapshot redacts the document content hash and the producer
  version, which belong to the IR contract and would otherwise churn the bridge
  snapshot on a dependency bump.
- **Primitive typing**. The same projection keeps each value's JSON type and
  panics on a type it does not model, so a bridge field that changes from an
  integer to a string cannot pass its snapshot unnoticed. A `proptest` in
  `crates/stilyagi-pyext/src/tests/projection.rs` generates nested payloads
  from strings, booleans, `i64` integers, and lists of dictionaries and asserts
  that `dictionary_json` returns the value it was given, which covers type
  preservation beyond the literals the named tests happen to use. A companion
  `#[should_panic]` case pins that an unsupported type, such as a float, fails
  the projection instead of being stringified.

Update snapshots only when the reviewed contract changes. The `make` target
runs the same two crates as a single step:

```bash
make update-snapshots
# equivalent to:
INSTA_UPDATE=always cargo test -p stilyagi-extract -p stilyagi-pyext
```

The recipe is deliberately not run by the test suite. An end-to-end test that
drove it through real nested Cargo builds took about 141 s of every pull
request's coverage run, so it was removed (ruling DF12-109: no tests that spend
real builds on testing a Makefile target). `snapshot_workflow.rs` covers the
behaviour that matters without a nested Cargo build, by running a probe in a
child process of the test binary: an ordinary run fails on a stale snapshot
without rewriting it, update mode regenerates it, and the next ordinary run
passes. It owns a scratch directory named from its process id and a nanosecond
timestamp, keeps it alive across all three child runs, releases the directory
handle before deleting the tree so Windows can remove it, and reports a removal
failure after the final probe. `Drop` keeps a best-effort cleanup for a failed
assertion.

Python snapshots are regenerated separately:

```bash
.venv/bin/python -m pytest tests/test_round_trip_helpers.py --snapshot-update
```

CI sets no `INSTA_UPDATE`, so a mismatch fails the run. Locally, insta's default
`auto` mode writes a `.snap.new` file beside the committed snapshot when a
value changes, and that file is the diff to review. Under CI, insta detects the
`CI` environment variable and resolves `auto` to no-update: the run still
fails, but no `.snap.new` file is written, so read the assertion diff from the
test log. Accepting a snapshot is always a local, reviewed act: inspect the
diff, then commit the regenerated `.snap`. Never set `INSTA_UPDATE=always` in
CI — that would let a changed contract pass unnoticed.

##### Redacting nondeterministic fields

A snapshot of an object carrying an address, a temporary path, a timestamp, or
another environment-dependent value churns on every run. Redact such fields
rather than deleting the surrounding assertion. Redaction is implemented by
`insta`'s `redactions` feature and applies to the serialization-based macros
(`assert_json_snapshot!`, `assert_yaml_snapshot!`, and the other serde formats);
`assert_snapshot!` and `assert_debug_snapshot!` render a value directly and
cannot redact, so project the value first when redaction is required.

```rust
insta::assert_json_snapshot!(
    "bridge_payload",
    payload,
    { ".address" => "[REDACTED]", ".path" => "[REDACTED]" }
);
```

Selectors are dotted paths into the serialized value. A `.key` segment names a
field, `.*` matches every child at one level, and `**` matches recursively.
Subscripts address array items: `[0]` matches one index, `[1:3]` a half-open
range, and `[]` matches every item in the array rather than the array itself,
so the array keeps its shape and length in the snapshot. Prefer a stable
projection (the `document_payload` helpers above) over redaction where the
field is not part of the contract, and use redaction when the field must stay
visible in the snapshot's shape.

##### Adding a display variant

1. Add the variant to `ExtractSyntax` or `RegionKind`.
2. Add a case to the relevant `#[rstest]` table in
   `crates/stilyagi-extract/tests/extract/spelling_display.rs`. Each case is a
   `SpellingContract` carrying the variant, its `as_str` snapshot name, its
   `Display` snapshot name, and the expected spelling, so one case pins both
   contracts for that variant. Keep the spelling itself as the value under
   test. Do not derive either name from `as_str()`: two variants that collided
   would then read one snapshot and both pass.
3. Run `make update-snapshots`; a new `.snap` file appears beside the test
   module.
4. Inspect the generated file, confirm the spelling is what the bridge should
   expose, and commit it with the code change.

The golden IR helper scope currently covers Markdown and Python docstrings.
Markdown helper output records the repository-relative fixture path, syntax,
byte-oriented `line_index`, one whole-document `source` segment for non-blank
Markdown, and an empty diagnostics list. Python helper output delegates to the
tree-sitter-backed extractor and returns the canonical `IrDocument` envelope
with owner metadata, bounded tree nodes, source-backed docstring segments, and
recoverable parse errors where applicable. These helpers are scaffolding for
regression tests, not the final public pytest plugin.

#### Structural performance probe workflow

The cold and warm structural baseline probe is maintainer-facing test
scaffolding. It records the pre-NLP structural fast path through
`stilyagi.engine.extract_document` and the embedded Rust extractor. It does not
exercise `stilyagi check`, and it does not set a universal wall-clock budget
for every workstation.

Run the probe after `make build` so the editable Python environment points at
the current PyO3 extension:

```bash
.venv/bin/python -m tests.performance.structural_probe \
  --mode both \
  --output build/performance/structural-baseline.json
```

The generated report is ignored under `build/performance/`. It contains
repository-relative fixture paths, environment metadata, and per-iteration
nanosecond timings. The committed test snapshot redacts volatile durations and
environment values; update it only when the JSON contract changes:

```bash
.venv/bin/python -m pytest tests/test_structural_performance_probe.py --snapshot-update
```

In this repository, a cold structural run means the measured extraction happens
inside a fresh Python interpreter launched with
`sys.executable -m tests.performance.structural_probe --child-run`. It
deliberately does not flush operating-system page caches or require elevated
host privileges. A warm structural run means one extraction primes the current
interpreter before the measured iterations run in that same interpreter.

##### Probe ports and adapters

The probe reaches the clock, the process table, and the platform through three
ports, so the measurement path can be tested without a real subprocess. The
ports live in `tests/performance/structural_probe_boundary.py` beside the
production adapters that stand in for them:

| Port                 | Type alias            | Production adapter     |
| -------------------- | --------------------- | ---------------------- |
| Monotonic clock      | `ClockFn`             | `time.perf_counter_ns` |
| Child-process runner | `SubprocessRunner`    | `run_child_process`    |
| Platform metadata    | `EnvironmentProvider` | `default_environment`  |

_Table 1: Structural probe ports and their production adapters._

`run_child_process` lives in `tests/performance/structural_probe_process.py`
and wraps `subprocess.run`. It encodes standard input as UTF-8 bytes on a
binary pipe and decodes the captured streams back to text, so platform newline
translation cannot alter the measured source. Its `check` behaviour matches
`subprocess.run`: a non-zero child raises `subprocess.CalledProcessError` with
the decoded standard error attached.

The probe modules divide as follows:

- `structural_probe_boundary.py` declares the ports and their production
  defaults, bundles them in `ProbeDependencies`, and owns the corpus data.
  `read_probe_corpus(root)` discovers the three representative fixtures, raises
  `FileNotFoundError` when one is missing, and returns a `ProbeCorpus` whose
  requests were read once and whose repository-relative paths were recorded
  when the corpus was built.
- `structural_probe_process.py` provides the child-process adapter above.
- `structural_probe_execution.py` owns measurement. Its `measure_probe(...)`
  takes `mode`, `iterations`, and a `corpus`, and returns one run per request
  and requested mode; it reads no fixture of its own.
- `structural_probe_reporting.py` owns the JSON payload types and the path and
  duration helpers shared by reporting and measurement.
- `structural_probe.py` is the command-line facade. It re-exports the boundary
  names, so its `measure_probe(...)` and `build_report(corpus=..., runs=...)`
  take the already-read corpus rather than a root.

All three are bundled in the frozen `ProbeDependencies` dataclass, whose single
`DEFAULT_DEPENDENCIES` instance is the default for every injectable probe
parameter. Fixtures travel the same way: `ProbeRequest.source` carries text and
size that were read once, up front, so no measurement reads a file and a test
can measure text that was never written to disk. `ProbeCorpus` carries the
already-read requests and the root their report paths are recorded against.

Source text crosses the child-process boundary too. A cold iteration sends the
request's text in addition to its path, so the child measures what the request
carries rather than reopening a file that might have changed since. `--source`
still names the fixture, both for error messages and for reproducing a run by
hand; a manual invocation without the text argument reads that file.

Bundling is deliberate rather than incidental: the repository caps functions at
four parameters, and that cap counts keyword-only and defaulted parameters, so
the ports travel together. `tests/test_structural_probe_injection.py` is the
evidence that each port is genuinely substitutable; a test there fails if a
measurement reaches the outside world directly again.

Use the probe output as review evidence when changing the structural extractor,
Python adapter, or build spine. Compare cold with cold and warm with warm, and
look for large regressions in context rather than treating one noisy local
sample as a hard threshold. The Markdown inspection commands and the persistent
extraction cache are described in the command-boundary section below; later
changes to those surfaces should update the relevant tests and documentation
together.

The probe modules log through module-level loggers that are silent by default.
Pass `--log-level` to configure the root logger and emit diagnostics on
standard error:

```bash
.venv/bin/python -m tests.performance.structural_probe \
  --mode both \
  --output build/performance/structural-baseline.json \
  --log-level DEBUG
```

At `DEBUG` level the probe records fixture discovery, measurement-run entry and
exit, and every cold subprocess command with its mode and iteration index. The
report-writing step records the resolved absolute output path, so a relative
`--output` value can still be located from the log. When a cold subprocess
exits non-zero, the probe logs its captured standard error at `ERROR` level
before re-raising the failure. Without `--log-level`, no records are emitted
and the command's normal output is unchanged.

The report helpers carry invariants that fixed inputs do not exercise, so
Hypothesis properties state them: duration summaries stay within their own
extremes and keep an exact integer median, repository paths normalize to
relative POSIX text or raise, and generated reports keep their schema identity
while redaction replaces only timing and environment values. Report and summary
properties live in `tests/test_structural_performance_probe_properties.py`;
path-normalization properties live in
`tests/test_structural_performance_probe_path_properties.py` so neither module
outgrows the size limit. Shared strategies and the temporary-corpus report
builder live in `tests/support/structural_probe_strategies.py`. Add new
strategies to that module rather than restating them in a test file, and keep
generated fixtures tiny because each example builds its own temporary root and
corpus.

Round-trip edit helpers exist to test fix safety before the full rule engine
lands. They must preserve source text outside edited ranges, accept adjacent
source-backed edits, reject synthetic spans, and reject overlapping source
edits. Add property tests for range invariants when examples are too narrow;
the first Rust helper property verifies that a single replacement preserves the
generated prefix and suffix.

<!-- markdownlint-enable MD001 -->

## 2b. The `stilyagi check` pipeline

The `check` command is the first end-to-end pipeline that crosses the
Rust–Python boundary for a user-facing operation. Understanding its seams helps
maintainers add steps, insert new collaborators, and write tests at the right
level.

### Entry point

`cli.py` `main()` builds the argument parser via `cli_args.build_parser()`,
parses the arguments into an immutable `CheckOptions` via
`cli_args.options_from_args()`, and then calls
`run_check(options, *, collaborators=None)`.

Not every command reaches `CheckOptions`. `main()` routes `config`, `dump-ir`,
`clean`, `rule`, and `rules` through `_dispatch_command` before it builds
`CheckOptions`; only `check`, the default command, falls through to the check
pipeline. Parser construction is split by command: `cli_args.build_parser()`
assembles the top-level parser and the `check` options, `cli_dump_ir_args.py`
owns `dump-ir`, `cli_config_command.py` owns `config`, `cli_clean.py` owns
`clean`, and `cli_rule_args.py` owns `rule` and `rules`.

`cli_shared_args.py` is the home of the shared argparse builders:
`flatten_rule_codes`, `add_rule_code_argument`, `add_output_format_argument`,
`add_isolated_argument`, and `add_config_argument`. A new command reuses those
builders rather than copying an argument shape, because a copied shape drifts
from the validation and help text the rest of the CLI already applies.

`cli_config_command.py`, `cli_dump_ir.py`, `cli_clean.py`, and
`rule_commands.py` own the command-specific coordination for configuration
inspection, canonical IR output, owned-cache cleanup, and rule discovery.
`cli_command_shell.py` holds the failure contract they share: one
`stilyagi <command>: <reason>` line on the error stream, then status two.

The command module keeps four responsibilities: target discovery, rendering,
handling and printing to the correct streams, and computing the exit status.
The per-file workflow lives in `check_execution.py`, the run-level sweep and
aggregation in `cli_run.py`, and the option-to-config translation in
`cli_config.py`. All three are imported by `cli.py`, and none imports it back,
so the dependency direction stays inward. This split is what lets either half
of the check pipeline be tested without constructing a command line, and it is
why the command module no longer carries the aggregation and per-file loops
that used to inflate it.

### Collaborator injection

`CheckCollaborators` is the frozen bundle of the injectable pipeline boundaries:
`resolver`, `renderer`, `rule_runner`, `output`, and `reporter`.

There is deliberately no `writer` field. One was considered while the check
pipeline was being split, and dropped: `--diff` is the preview-only path, and
`fix_execution.apply_planned_fixes` owns writing outright rather than through
an injected boundary. Retaining an ineffective collaborator in anticipation of
`--fix` would have advertised an injection point that did nothing, and a test
injecting it would have proven only that an unused collaborator is unused.
Mutation is tested instead by running the real executor over a temporary tree.

Each field carries its production default directly, declared with
`dataclasses.field(default_factory=...)`: a fresh `config.ConfigResolver`, a
fresh `engine.RendererRegistry`, `rules_registry.run_rules`, `sys.stdout`, and
`report_check_error`. Because the factories run once per instance, no
configuration cache or output stream is shared between separate `run_check`
invocations. `run_check` uses the supplied bundle as-is, so a constructed
`CheckCollaborators` is already fully populated and no separate resolution pass
exists. `check_one_file` receives the resolved `rule_runner` as an argument, so
tests can inject a runner and replace the rule stage without coupling to the
rest of the command pipeline.

Each factory resolves its target through the module at call time rather than
capturing the object at import time. That keeps a module-level default
substitutable: a test that monkeypatches `rules_registry.run_rules` still
influences the default, exactly as the previous call-time lookup did.

### Cache collaborator injection

The extraction cache is injectable at both command boundaries.
`CheckCollaborators.extraction_cache` and `DumpIrCollaborators.cache` both
default to `None`, and `None` means "build the production service". When the
boundary builds one, it constructs a `CacheExtractionService` for that
invocation alone, anchored at the invocation cwd with the installed package
version. Either way it closes the selected service in a `finally` once the
command finishes. The service owns descriptors, so its lifetime is the
command's: nothing outlives the invocation that opened it.

An injected service supplies its own identity and extractor. The bypass is not
part of that identity, because it is a request rather than a capability: when
`--no-cache` is given, the boundary calls `without_persistent_cache()` on
whichever service it selected. The flag then means the same thing whether the
service was built here or injected, and a caller cannot accidentally re-enable
storage by supplying its own. A service that had already opened storage keeps
those descriptors until `close` and simply performs no further operations
through them.

Tests that inject a service to observe cache traffic still see the reads and
publishes they inject it for; they opt into the bypass by passing `--no-cache`,
which is the same switch a user has.

The invocation directory is injectable for the same reason.
`CheckCollaborators.invocation_cwd` and `DumpIrCollaborators.invocation_cwd`
both default to `None`, and `None` means "read the process working directory".
Only `cli_extraction_cache._ambient_directory` reads it, so the ambient
dependency has exactly one call site and a test can exercise both commands
against a temporary tree without changing process-global state. Pass the
directory, not the cache, when the point of the test is where the command
anchors a cache it builds itself.

### Cache lookup is a query; publication is a command

`CacheExtractionService.lookup` answers "what should this request return?" and
`publish` stores it. The split exists because the read path used to persist as
a side effect of a query-named call: opening the root with `create=True`,
writing `owner.json`, and publishing the miss entry were all reachable from
`extract`.

`lookup` returns a `CacheLookup`: the extraction result, plus a `Publication`
describing the bytes to store when the request was a miss worth caching. It
opens the configured parent and namespace only when they already exist and
brings nothing into being when they do not, so a cold lookup leaves the
filesystem exactly as it found it. `publish` is the only route by which a store
creates storage; `CacheStore.create_namespace` creates the parent, the
namespace and the marker, and a store that never had one reports `read` as
`None` and refuses `write`.

Both command boundaries call the pair, in order, at the point where a document
is extracted. A cache hit carries no publication, so the second call is a
no-op. A miss carries the key and bytes derived from the same reading of the
request, which is what keeps the stored key and the stored payload from
diverging. Callers must not treat `lookup` as if it returned something already
stored: a result the command returns may never have reached the cache, and a
`publish` failure is a counted `write_failure` that leaves the run's output
intact.

### Configuration resolution

`ConfigResolver.resolve_with_provenance` is the one place a target's
configuration and its provenance are resolved, and it resolves them in a single
pass. It returns a frozen `config.ResolvedTargetConfig`, pairing the effective
`StilyagiConfig` with the config file that governs the target, or `None` when
only inline configuration and built-in defaults apply. Discovery, explicit-file
layering, override merging, and parsing each happen once, and the provenance
travels back with the configuration. There is deliberately no separate
provenance query: a second walk could record cache statistics and log from a
method whose name promises a query, and it would let the file a diagnostic
names drift from the configuration the diagnostic was produced under.
`cli_config.resolve_target_config` validates the returned configuration at this
boundary, and `check_execution._rule_request` consumes the record as given. The
per-file pipeline keeps `resolve_discovery_config` for the run-level sweep,
which discards the file and returns the configuration alone because discovery
is not attributed to a file.

Configuration is validated at two distinct points, and which one owns a defect
decides what the user sees.

- **At configuration resolution.** This is where a malformed builtin rule table
  is reported, before any rule runs. `config/rules.py` owns the parsers for
  `[tool.stilyagi.rule.<CODE>]` tables and `validate_builtin_tables` walks
  every recognized builtin table, selected or not. A malformed option is
  therefore reported whether or not its rule is enabled, and
  `InvalidConfigError` names the governing config file when there is one and
  the target path otherwise. Tables belonging to other rule families are
  preserved untouched for future slices; the module never rejects configuration
  it does not yet understand.
- **During rule execution.** `rules/builtin/pack.run_selected` parses each
  registered rule's builtin table again, before it checks whether that rule is
  enabled, so the runner itself never relies on selection to notice a malformed
  table. On the command path resolution has already validated those tables, so
  this re-read is defensive: the error the user sees is still the one raised at
  resolution. The runner then passes the parsed frozen record to the hook as
  `RuleContext.rule_config`, so the hook reads typed values rather than
  re-reading options itself. What execution validates beyond parsing is
  structural, and a structural defect in the extracted IR is recovered from
  rather than raised: `engine.ir_mapping.source_span` returns `None` when it is
  handed anything but a pair of non-negative, ordered integer offsets, so a
  corrupt span is absent rather than fatal. How the projection treats that
  absence depends on what carried it. A node entry counts under
  `invalid_node_span` and is dropped. A segment whose `source` is missing or
  `null` is retained as synthetic with no anomaly, and only an advertised
  segment `source` that cannot be read as a span counts under
  `invalid_segment_span` and is dropped. `SourceSpan` still rejects a negative
  or inverted range at construction, so a span that reaches a finding is well
  ordered. The projection also keeps an advertised segment span only when the
  source slice decodes to exactly the segment text, and demotes a mismatch to a
  synthetic segment counted under `source_mismatch`. None of these conditions
  is a finding: they reach a human only through the `--verbose` anomaly record.

Path expansion inside resolution follows the same rule. `Path.expanduser` raises
`RuntimeError` when it cannot determine the home directory, so every expansion
site goes through `config.path_resolution.expand_user`/`expand_and_resolve`,
which convert that one failure into `PathResolutionError`. `check_execution`
absorbs exactly that type, alongside `OSError` and the configuration errors,
and lets every other `RuntimeError` propagate: a deleted working directory or
unreadable parent is this file's operational failure, while an unexpected
runtime error is a defect that must not be reported as an ordinary file failure.

### Discovery

`run_check` delegates target collection to `check_targets.discover_targets`.
That function first calls `parse_targets`, which splits the requested targets
and reports whether one of them is the `-` stdin sentinel; the sentinel is
matched against the normalized path, so `./-` names standard input just as `-`
does. Home expansion deliberately happens in discovery rather than here, where a
`RuntimeError` from an unresolvable home directory would escape the command's
error channel. Combining `-` with any file target is rejected with a
`ValueError`, because one stream cannot also be walked. When stdin was
requested, `discover_targets` returns the single `stdin_check_input` and never
touches the filesystem. Otherwise it resolves the discovery configuration and
calls:

```python
discovery.discover_files_with_summary(targets, config) -> DiscoveryResult
```

`stilyagi.discovery_targets` owns filesystem classification, directory walking,
and the fixed extension-to-syntax table. `stilyagi.discovery` is the facade and
query: it delegates target inspection and aggregates structured results across
the requested targets.

`DiscoveryResult` is a frozen dataclass with five fields:

- `files` — the registered source files as a tuple of `DiscoveredFile`, sorted
  by resolved path with duplicate resolved paths collapsed to one entry
- `skipped_files` — the count of distinct source candidates without a
  registered extractor or with an unsupported filesystem type, plus declined
  symlinked directory targets; a candidate appearing under several overlapping
  targets is counted once
- `skipped_by_reason` — `SkippedCandidateCount` records for the bounded reasons
  `unregistered_candidate`, `symlinked_directory_target`, and
  `unsupported_candidate_type`, with distinct candidate totals for each reason
- `notices` — bounded, structured informational or warning events, each with a
  fixed reason and optional target path
- `failures` — structured path-expansion, metadata-lookup, path-resolution, or
  directory-walk failures (`OSError | RuntimeError`), with their path, retained
  alongside any files successfully discovered before or after the failure.
  Runtime errors include unresolved home directories during expansion.
  Resolution is non-strict, so a symlink loop yields a path rather than an
  error.

`DiscoveredFile` is a frozen dataclass with three fields:

- `reported_path` — the command-line-relative POSIX path used for
  user-facing output
- `resolved_path` — the fully resolved filesystem path used for
  de-duplication and stable ordering
- `syntax` — the registered `model.Syntax` selected from the final file suffix

Discovery is a single deterministic pass, sorted by resolved path, that skips
known build-noise directories and does not follow symlinked directories. The
registered suffixes are `.md`, `.markdown`, `.mdc`, `.py`, and `.rs`;
unregistered source candidates are counted as skipped. `check_execution` defines
`_resolve_discovery_config`, which resolves configuration for the current
working directory rather than per individual file.
`check_targets.discover_targets` may call this helper during command
orchestration. This keeps `--isolated`, explicit `--config` values, and CLI
rule overrides in force during discovery. Discovery reads the filesystem
without logging or command-output side effects: it returns notices and
structured discovery failures for its caller to handle.

`DiscoveryResult.files` is a tuple. The convenience wrapper
`discover_files(targets, config)` returns only that collection for callers that
do not need the skip count. Because the wrapper cannot represent a partial
result together with a filesystem failure, it raises the first retained
path-expansion, metadata-lookup, path-resolution, or traversal error
(`OSError | RuntimeError`) when `DiscoveryResult.failures` is non-empty.

Each discovered file becomes a `check_inputs.CheckInput` through
`CheckInput.from_discovered`, which carries the `reported_path`,
`resolved_path`, and selected `syntax`. Standard-input runs build their
`CheckInput` directly: `--stdin-filename` selects the syntax by final suffix
(including `.mdc`, and defaulting to Markdown when omitted), and an
unregistered stdin filename is logged and counted as skipped rather than
checked. Per-file dispatch then goes through `check_execution.check_one_file`,
which reads Python source using its declared encoding and other source as
UTF-8, stripping a leading byte-order mark. It resolves the per-file config
first, so the cache key carries the same effective values as the rule run, and
then extracts through the bridge. It reports operational failures with exit code
`2`.

For filesystem targets, `check_targets.discover_targets` carries the result's
notices and failures in `DiscoveryInputs`. After the query returns,
`report_discovery_outcomes` logs notices and reports discovery failures through
the command's WARNING-level stderr handler. The command logger does not
propagate warnings to root handlers, so warnings appear once while rendered
check output stays on stdout. A discovery failure marks the run as an
operational error: Stilyagi still checks files discovered successfully, prints
their run summary, and exits `2`.

### Check inputs and outcomes

`python/stilyagi/check_inputs.py` owns the records shared between discovery,
per-file checking, and run aggregation:

- `CheckInput` is an immutable description of one file-backed or standard-input
  input. `from_discovered` transfers a discovery result's reported path,
  resolved path, and syntax into a file-backed input.
- `DiscoveryInputs` groups the ordered input tuple and skipped-candidate count
  with per-reason `SkippedCandidateCount` records, structured discovery
  notices, and filesystem discovery failures.
- `FileCheckResult` carries one input's diagnostics, whether it produced an
  error, and whether it was unreadable.
- `DiscoveryOutcome` accumulates diagnostics, the error state, and unreadable
  file count across the run.
- `report_file_error` and `report_check_error` emit one warning for a file read
  failure or an extraction/configuration failure, respectively. Both return
  `None`; the caller uses the corresponding result record to aggregate the
  operational outcome.
- `report_discovery_outcomes` renders structured notices and filesystem-failure
  warnings after discovery. It returns `True` when any discovery failure was
  retained so the command can select exit code `2` while retaining partial
  discoveries.

### Per-file execution and metrics

`python/stilyagi/check_execution.py` owns the per-file execution stage:
`_read_source` reads or decodes one input, and `check_one_file` runs
configuration resolution, extraction, and rules for it. The module records
phase timings around read, config, extract, and rules; `cli.py` owns the
discovery and render phases around its command orchestration.

`python/stilyagi/check_paths.py` resolves the glob anchor for the file being
checked and spells the target relative to it. The work has two steps with
different boundaries:

- **Resolution** reads the filesystem. The anchor is the directory that holds
  the governing config file as it was named, resolved on its own, or the
  invocation working directory when no config file governs the target.
  Resolving the config file before taking its parent would follow a symlink and
  move the anchor to the link target's directory, where a per-file ignore such
  as `docs/a.md` no longer matches. A deleted working directory or an
  unreadable parent raises `OSError`; an unresolved home directory raises
  `PathResolutionError`, the named failure `config.path_resolution` raises in
  place of pathlib's bare `RuntimeError`. Resolution runs inside the recorded
  `config` phase, so a failure is reported against the file being checked and
  the rest of the run continues.
- **Spelling** decides only how an already-resolved target is written relative
  to an already-resolved anchor. It lives in `python/stilyagi/config/paths.py`,
  reads nothing, and is therefore testable without a filesystem.

`tests/test_check_path_failures.py` exercises both boundaries with five cases.
Three drive one file through `check_one_file` and assert the per-file
operational-failure record and whether any rule ran: a missing working
directory raises `FileNotFoundError`, an unresolved home directory raises
`PathResolutionError`, and an injected unexpected `RuntimeError` must propagate
without being recorded. A fourth checks that a later file is still checked
after an earlier failure, asserting the reported failures and the surviving
diagnostic. The fifth runs the same scenario through `cli.main`, asserting the
exit code and the rendered output. `tests/test_check_path_anchor.py` pins the
anchor itself: a plain config file anchors globs at its own directory, and a
symlinked config file keeps the anchor in the project that names it.

The run-level sweep deliberately does not live here.
`cli_run.collect_checked_files` drives `check_one_file` once per input and
keeps the per-file results, which a mutating run needs for its planning and
re-lint, and `cli_run.aggregate_checked_files` folds them into one render-ready
bundle. That split keeps this module's job to exactly one file, so a second
implementation of "check one file" cannot appear beside it and disagree about
the metric recording, the span boundaries, or the failure classification.

`python/stilyagi/check_metrics.py` bridges Python execution to the PyO3 metrics
functions. `crates/stilyagi-pyext/src/check_metrics/mod.rs` owns the bounded,
check-local snapshot in Stilyagi-owned atomics; it never installs or claims a
process-global `metrics::Recorder`. `check_metrics/recording_bindings.rs`
exposes the recording functions, and `check_metrics/snapshot.rs` serializes the
local snapshot. Each check resets these snapshot values. Existing
metrics-facade calls still reach a recorder installed by an embedding host,
without changing its ownership or lifetime. The standalone `--verbose` JSON
snapshot is independent of that recorder and is written to stderr.

The setter helpers in `check_metrics/snapshot.rs` (`set_categories`,
`set_run_counters`, `set_failure_counters`, `set_extraction_totals`,
`set_extraction_fatal_errors` and `set_markdown_fatal_errors`) are private to
that file. `set_check_counters` calls `set_run_counters` and
`set_failure_counters`, and `set_extraction_counters` calls
`set_extraction_totals`, `set_extraction_fatal_errors` and
`set_markdown_fatal_errors`; the three groups that record categories
(`set_run_counters`, `set_failure_counters` and `set_extraction_fatal_errors`)
call `set_categories`. They exist to keep each function's branching low, so a
new counter joins the group it belongs to rather than growing one long setter.
Likewise `list_child_node_ids` and `table_child_node_ids` in
`crates/stilyagi-markdown/src/builder.rs` are private to `child_node_ids`,
which dispatches to them by node kind.

#### Serializing metrics-sensitive tests

`check_metrics/mod.rs` also owns the test-only `CHECK_METRICS_TEST_LOCK` mutex
and the `with_metrics_test_lock` helper. Extraction records into process-global
atomic counters, and a metrics snapshot test resets those counters and then
reads them back. An extraction that ran inside that window would be counted by
the snapshot test, so every test that extracts a document through the `PyO3`
bridge takes the lock around the extraction call itself, and the metrics
snapshot tests take the same lock across their reset-seed-read window. The
extraction side holds the lock no longer than that call: the returned document
is inert data, so asserting over it or snapshotting it records no further
metric, and serializing those reads would slow the suite without protecting
anything. A test that needs Python again after the call re-attaches; a
`Py<PyDict>` can outlive the attachment that created it. Both sides share one
lock because they share the counters: a lock per test module, or per crate,
would leave the interleaving it exists to prevent.

The lock is acquired **before** Python is attached, never inside an active
`Python::attach` closure. Every extraction helper already holds the lock and
then waits for the interpreter, so a test that attached first and then waited
for the lock would invert that order: two tests then hold one resource each and
wait for the other for ever. A test that only re-reads the returned payload
after the call attaches Python without the lock, which cannot invert anything.

The rule is uniform across every syntax: Markdown extraction records extraction
metrics at the same PyO3 boundary, so the lock covers it exactly as it covers
Python and Rust. A test does not have to know which syntaxes currently record,
and one lock acquisition per extraction is cheap next to the risk of a syntax
gaining a counter later.

The helper recovers a poisoned lock with `PoisonError::into_inner` rather than
propagating the poison. A panicking test therefore fails only itself; later
tests that need the lock still run, and the next metrics snapshot test resets
the counters it is about to read. Every lock user goes through the helper,
including `check_metrics/recorder_tests.rs`, so the poison policy stays in one
place.

`check_execution.py` records per-file `read`, `extract`, `config`, and `rules`
durations; `cli.py` records the `discovery` and `render` phases. These are the
six fixed-bucket phase labels in `stilyagi_check_phase_duration_seconds`, which
also has the bounded `total` label. `total` measures one complete `run_check`
invocation with the monotonic `time.perf_counter_ns()` clock. It is recorded
once before the verbose snapshot on normal returns, handled operational
returns, and propagated exceptions. Counters use only bounded run-outcome,
syntax, skip-reason, failure-kind, diagnostic-severity (`error`/`warning`), and
projection-anomaly labels. Python and Rust extraction counters are recorded at
the PyO3 boundary. No paths or raw error strings become labels, keeping metric
cardinality independent of repository contents and failure text.

`python/stilyagi/engine/rule_projection.py` is the rules boundary that converts
the extractor's untyped IR into the typed facts rules consume. It recovers from
malformed IR by dropping the offending entry or demoting a mismatched segment
to synthetic, and it reports that recovery rather than hiding it:
`stilyagi_check_projection_anomalies_total` counts each fixed category
(`malformed_node`, `invalid_node_span`, `malformed_region`, `malformed_segment`,
`invalid_segment_span`, `source_mismatch`), and one aggregated `INFO` line per
document carries the counts. The vocabulary and that reporting live in
`python/stilyagi/engine/projection_anomalies.py`, so a new recovery path adds a
label to one list rather than inventing a metric name at its drop site.

Projecting is read-only. `project()` returns the document's counts as an
immutable `anomaly_counts` snapshot on `DocumentRegionView` and records
nothing, and every `rule_view` helper is a query over that view. The single
reporting boundary is `rules/registry.run_rules`: it is the one layer that
holds both the snapshot and the document's reported path, and it records the
metric and emits the log line once per document. A document projected twice
therefore cannot count its recoveries twice. The metric labels stay fixed and
path-free; the log line names the document by the path the user supplied and
quotes neither its IR nor its text. Metrics-facade observations continue to
reach a host-installed recorder; Stilyagi does not install or replace it.

### Configuration loading and resolution

- `config/load.py` loads and validates individual config files
  (`load_config_file`, `discover_same_directory_config`) through a shared
  `_read_config_document` helper that maps missing, unreadable, or malformed
  files to a typed `InvalidConfigError`. `load_config_table(path)` reads one
  supported TOML file and returns the selected Stilyagi mapping; for
  `pyproject.toml` it selects `[tool.stilyagi]`, while a missing namespace
  selects an empty mapping. Read and TOML parsing failures are reported as
  `InvalidConfigError`.
- `config/load.py` `_pyproject_stilyagi_table(raw_document)` returns the
  `[tool.stilyagi]` mapping, or `None` when the document has no such mapping.
  Discovery must decide "is this a Stilyagi config?" before paying for a parse,
  and the parse then needs the same table, so `_has_supported_content` and
  `_select_config_table` share this one walk of `tool` → `stilyagi` rather than
  repeating it.
- `config/parse.py` `parse_config_table(table, path=path)` converts the
  selected mapping into a `StilyagiConfig`, preserving the raw reserved values.
  Unsupported keys and invalid field or section values raise
  `InvalidConfigError` with the source path and offending key.
- `config/tables.py` holds the raw-table primitives the resolver composes:
  recursive table merging, inline `--config` parsing, `extend` reference
  resolution, the discovery start directory, and the split of `--config` values
  into file paths and fragments. Keeping them separate leaves
  `config/resolve.py` to state the order in which those steps apply.
- `config/resolve.py` defines `ConfigResolver`, which owns the per-run
  discovery and resolved-table caches so one `run_check` invocation reuses
  parsed config across many targets while leaking no state between runs. The
  module-level `resolve_config_for_path` wraps a fresh single-use resolver for
  callers that resolve only one target. The cache contract is deliberate and
  narrow:
  - Caches belong to the instance; separate resolvers never share state, so the
    former process-wide caches cannot leak a stale table into an unrelated run.
  - Nearest-config discovery hands its raw table to the resolver, so a config
    file found while walking ancestors is not read again when it is resolved.
  - Within a run, config files are treated as stable: a file is read and parsed
    once and reused for every target, so an on-disk edit made mid-run is not
    observed. There is no in-run invalidation hook because a single
    `stilyagi check` invocation reads each config once; observing an edit
    requires constructing a new resolver.
  - A single `ConfigResolver` is not safe to share across threads (its caches
    are unsynchronized dicts). The supported model is one resolver per run, so
    concurrent work should give each thread its own resolver.
  - The resolver records discovery and resolved-table cache hit/miss counts,
    queryable through the `cache_stats` property. Each pipeline stage
    (discovery, config load/resolve, extraction, diagnostics mapping,
    rendering, and exit-code computation) emits log records through a
    per-module `logging` logger, so runs can be traced without changing any
    user-facing output.
- `config/provenance.py` owns the recursive config-table merge and the
  per-leaf source ledger used by `stilyagi config`. Its scope is config values
  and their source layers; it is not a reusable provenance framework and does
  not perform discovery or filesystem writes. `config/inspection.py` projects
  validated schema values, defaults and preserved settings into the command's
  output shape. Inspection reuses the resolver's discovery and raw-table caches.
- `cli_config._build_rule_selection_overrides` is the one translation for
  `--select`, `--ignore` and `--extend-select`, shared by `check` and `config`.
  Keep those flag semantics here; unrelated override sources use their own
  explicit layer handling.
- `config/schema.py` holds the frozen config dataclasses (`StilyagiConfig`,
  `LintConfig`, `MarkdownExtractConfig`, `NlpConfig`) and the shared
  `ConfigError` base class, with `InvalidCacheDirError` and
  `InvalidConfigError` as typed subclasses.
- `config/schema.py` `normalize_path_value(value)` normalizes a cache-directory
  value to a `pathlib.Path`: it returns a `pathlib.Path` argument unchanged and
  wraps a `str` argument, raising `TypeError` for any other type. The message
  names no field, so each caller adds the context its own contract requires:
  `schema._coerce_path` prefixes a dataclass field name, while
  `parse._parse_cache_dir` reports the offending file and `cache-dir` key as
  `InvalidConfigError`.
- `config/validate.py` holds the boundary type validators. In particular,
  `ensure_mapping` requires string keys as well as a mapping value and raises
  `InvalidConfigError` for either violation.

### Diagnostics

`check_execution.check_one_file` owns the per-file path. For each discovered
file it resolves the per-file config before requesting Markdown extraction, so
the cache key uses the same effective values as the rule run. It then collects
diagnostics from two sources:

- `engine/checker.py` `map_ir_errors(document, reported_path)` maps the
  canonical IR error envelope on `Document.ir` into `diagnostics.Diagnostic`
  objects, propagating each IR-provided error code and falling back to a generic
  `IR000` placeholder only when the IR omits one.
- Severity classification is deliberate: an IR error whose code is in the
  Rust-owned authored-directive vocabulary (`AUTHORED_DIRECTIVE_ERROR_CODES`,
  exposed to Python through the cached
  `stilyagi.engine.extraction.authored_directive_error_codes()` bridge) is an
  authored suppression mistake and keeps error severity; every other code,
  including extractor recovery notices and any future unclassified code, fails
  safe to warning severity and does not gate the exit code.
- the injected `rule_runner` — `rules_registry.run_rules` unless a
  `CheckCollaborators.rule_runner` was supplied — receives one
  `rules_registry.RuleRunRequest`. `_rule_request` builds it from the values
  the pipeline already holds: the extractor's `Document`, the original source
  bytes, the reported path, the config-relative path, and the resolved
  configuration. The default runner executes the builtin pack described below.

`diagnostics_location.py` converts IR byte offsets into 1-based line and column
positions. `diagnostics.py` defines the `Diagnostic` dataclass and the
`Severity` enum.

### Rule execution and the builtin pack

[ADR 0012](adrs/adr-0012-adopt-the-source-backed-builtin-rule-contract.md)
records the contract; this section is the maintainer's map of where it lives.

`rules/base.py` defines the typed boundary. A `RuleMetadata` declares a code,
name, severity, `RegionTarget`, owning pack, and an immutable
`RuleDescription`. The target selects by region kinds, source syntaxes,
required scope entries, and owner kinds. `syntaxes` is a tuple, so a rule may
read more than one language; `owner_kinds=()` places no requirement on owner
metadata, while a nonempty tuple requires a present owner whose kind is listed.
`RegionView.owner` carries the extractor's `IrOwner` as the typed
`RegionOwner`; a present-but-unusable owner is counted as `malformed_region`
and projected as absent rather than as half-validated metadata.

`RuleRunRequest` is the application-level packet the check pipeline constructs.
It carries the extracted document, the original source bytes, the reported
path, the configuration-relative path used for per-file globs, and the
effective configuration. The runner reads it to resolve policy and to parse
each rule's own options, and does not hand it to a rule.

`RuleContext` is what a rule hook actually receives, and it is deliberately
narrower: the rule's own validated configuration, the document, the source
bytes, the reported path, the line starts, the inline-code index, the matched
`RegionView` objects, and — for rules that declare `textual = True` — the
document's tokenized segments. It carries neither the effective global
configuration nor the configuration-relative path, so a rule cannot read policy
it does not own.

`engine/rule_projection.py` performs the one per-document pass:

- `_node_facts` walks `ir["nodes"]` once, producing the node-id-to-span index
  and the inline-code spans;
- `region_views.region_view` projects each canonical region into a
  `RegionView`, including its typed owner;
- `region_views._segment_view` keeps an advertised span only when the source
  slice decodes to exactly the segment text, otherwise demoting it to synthetic
  with `synthetic_reason="source_mismatch"`;
- `prose_units` records the heading, paragraph, and table-cell spans that
  `ignore-next` may consume;
- `anomaly_counts` carries an immutable snapshot of every recovery the pass
  made. Projecting records no metric and emits no log. `run_rules` is the
  single reporting boundary: it turns the snapshot into one metric increment
  and one `INFO` record naming the document's reported path, so repeating a
  query cannot count the same document twice.

`engine/region_views.py` owns the single-region conversion, so the collection
loop in `rule_projection.py` stays legible and both modules stay under the
file-size ceiling. A new recovery path adds a drop site there and a label to
`projection_anomalies.ANOMALY_KINDS`; it never invents a metric name inline.

`engine/rule_view.py` is the façade other modules import, and every helper it
exposes is a read-only query. `rules/tokens.py` holds the shared `Token` and
`TokenizedSegment` records; `rules/builtin/text.py` tokenizes every
source-backed segment outside inline code once per document, so a second text
rule reuses the tokens rather than rescanning the prose. The runner tokenizes
only when a selected, enabled textual rule will read the tokens, so a
structural-only selection pays nothing for prose tokenization.

`rules/policy.py` and `rules/suppression.py` decide which findings survive.
`resolve_policy` expands `select` and `ignore` prefixes against the enabled
builtin inventory, applies per-file globs to the config-relative path, and
passes the projection's prose units into suppression resolution.
`filter_diagnostics` drops findings whose primary span start falls in a
suppressed interval; the runner filters only after every rule has reported, so
stateful rules such as `MD001` still see the headings they suppress.
`SuppressionPlan` indexes the intervals and inline units per code in
`rules/suppression_index.py`, so a lookup is one bisection rather than a scan
over every directive. The `RuleInterval` record it consumes lives in
`rules/suppression_records.py`; `rules/suppression.py` re-exports it alongside
`InlineSuppression`, so existing import sites are unchanged. `config/paths.py`
owns the config-relative spelling those globs match: it walks up from the
anchor with `Path.relative_to(..., walk_up=True)` and falls back to the
absolute POSIX path when no relative spelling exists, as on a different Windows
drive.

The pack itself is
`rules/builtin/{heading_depth,repeated_word,banned_term,documentation}.py` with
shared text helpers in `rules/builtin/text.py`. `MD001` is manual-only,
`STY001` proposes an unsafe suffix edit, and `TERM001` never fixes. No builtin
imports an NLP library; `tests/test_builtin_rules_no_nlp.py` runs a full pass
in a fresh interpreter with spaCy blocked at the import system.

#### Builtin rule catalogue and discovery commands

`rules/description.py` holds the immutable documentation records a rule
publishes: prose, capability names, fix mode, default enablement, preview
status, typed options, examples, limitations, and references. Fixability is
derived from the stored fix mode, so a record cannot claim `fixable = true`
while declaring a mode that applies no edits. The record carries no check
policy: an example stores only the codes it expects, and the presenting adapter
derives the documented exit status from those codes and the catalogue's
declared severities through `check_outcome.compute_exit_code`.
`rules/builtin/descriptions.py` authors the `MD001`, `STY001`, and `TERM001`
records, and `rules/builtin/doc_descriptions.py` authors `DOC001`-`DOC003`
alongside the shared citations in `rules/builtin/shared_text.py`;
`descriptions.py` re-exports the documentation records so the pack still reads
one module. The pack binds each record to its existing `RuleMetadata`.

`rules/catalogue.py` is a pure query over `registry.builtin_metadata()`. It
never resolves configuration, extracts a document, runs a rule, discovers a
plugin, or writes cache state. `list_rules` filters the complete inventory and
sorts by code; `get_rule` requires an exact, case-sensitive code and raises
`RuleNotFoundError`, which keeps the requested code verbatim. Escaping that
value for a one-line failure belongs to the command adapter, which owns the
standard-error contract.

The command side is an adapter and must stay outside the domain:
`cli_rule_args.py` parses the two commands, and `rule_commands.py` orchestrates
them. `rule_rendering.py` owns the text columns and the public
`render_rule_list` and `render_rule_detail` entry points.
`rule_rendering_json.py` owns the schema-version-1 encoding through
`SCHEMA_VERSION`, `envelope`, `descriptors`, and `descriptor`. `stilyagi.cli`
dispatches `rule` and `rules` before it builds `CheckOptions`; `check` remains
the fallthrough command.

Four test-support modules carry the suite's shared behaviour.
`tests/support/import_probe.py` provides `run_import_probe`, which imports the
command line in a fresh interpreter and fails on any file, configuration,
extraction, rule, plugin, or cache side effect. `tests/support/guide_shell.py`
provides `check_shell` and `apply_effect`, which run a documented shell example
with its pipelines, redirection, and standard input and check the files it
promises to write. `tests/support/rule_command_support.py` provides in-memory
helpers that invoke the discovery commands and capture their streams.
`tests/support/rule_contract_support.py` provides the contract-test helpers
that lint a source with a selected rule and read its first reporting example.

Re-use policy: do not add a second list of rule codes or a second option
parser. Extend the description record and the existing typed parser together,
and let the catalogue read the inventory. The contract tests in
`tests/test_rule_catalogue_contracts.py` and
`tests/test_rule_catalogue_fix_contracts.py` parse every documented TOML
example through the production configuration pipeline and run every documented
source example through the production rule engine; a prose claim that drifts
from behaviour fails there. `tests/test_rule_commands_isolation.py` installs
sentinels on configuration loading, discovery, extraction, rule running, plugin
entry points, and cache access, so a future command change that starts reading
project state fails immediately. Presentation snapshots live in
`tests/test_rule_rendering_snapshots.py`, and each is paired with a semantic
assertion so an approved snapshot cannot hide a contradictory value.

#### Documentation rule authoring

`DOC001`, `DOC002`, and `DOC003` read docstring regions, so they demonstrate
the parts of the boundary Markdown rules never touch.

- Per-rule opt-in lives in the rule hook, not in the registry. The default
  `lint.select` already includes `DOC`, so a hook returns `()` unless
  `context.rule_config.enabled` is true. The flag is validated by
  `config.rules.parse_documentation` even when policy ignores the rule, so a
  misspelled or mistyped option fails instead of leaving the rule inert.
- `rules/builtin/summary.py` is the only summary-analysis helper. It rebuilds a
  region's text from its segments, splits physical lines at LF and at the
  extractor's synthetic `softbreak_space`, selects the first line or first
  paragraph, applies the conservative Markdown exclusions, and maps one chosen
  character to its half-open source byte span through
  `rules/builtin/text.utf8_offsets`. It never decodes Python string escapes,
  strips block-comment asterisks, or parses Markdown; a candidate it cannot
  vouch for is skipped rather than guessed at.
- Anchors are character-precise. `SummarySource.anchor` converts a character
  index into source bytes through the owning segment's UTF-8 prefix table, so a
  multibyte character is reported as one complete character, never as one byte
  and never at a synthetic separator. If the anchor cannot be mapped, the
  finding is omitted rather than relocated.
- `rules/builtin/line_split.py` owns the physical-line walk: it splits at LF
  and at the extractor's recorded line break, keeps the CR of a CR-LF pair out
  of the line range, and treats a lone CR as ordinary text.
- `rules/builtin/markup.py` owns the conservative Markdown exclusions the
  punctuation rule applies: the character set a candidate may not contain and
  the structural line starts that make a line non-prose. It is a predicate
  module, not a parser, and no rule outside the documentation family reads it.
- Rust documentation comments are flattened: consecutive `///` lines are joined
  with synthetic spaces, so region offsets are not source offsets. Reuse the
  segment mapping rather than assuming otherwise.

Sweep `rules/builtin/text.py`, `summary.py`, `line_split.py`, and `markup.py`
before adding another helper; the shared UTF-8 offset table, the source segment
iterator, and the location mapper already exist for both families.

### Fix planning

Fix planning turns diagnostics into byte edits, and then either previews them
or applies them. `python/stilyagi/engine/fix_planning/` holds the planner as a
small package, one module per concern:

- `ir_view.py` provides a read-only, typed view over the extractor's IR mapping,
  so fix planning reads provenance through one interpreter rather than
  re-deriving it from raw payloads. `SourceSpan` is a frozen, ordered dataclass
  holding a half-open UTF-8 byte range (`byte_start`, `byte_end`) in the
  original source. `iter_segments(document)` yields one `SegmentView` per
  well-formed IR segment in document order; a `SegmentView` carries `text`, a
  `span` when the segment is source-backed, and a `synthetic_reason` when it is
  not. `source_backed_spans(document)` returns sorted, merged, disjoint spans,
  and `segment_for_span(document, span)` returns the source-backed segment that
  wholly contains a span, or `None`.
- `offset_view.py` `OffsetView.of(source_bytes)` splits a leading UTF-8
  byte-order mark from the bytes IR offsets address, and `restore` puts it
  back. It exists because the reader decodes Markdown with `utf-8-sig`: every
  IR offset counts from the byte after the mark, while the source bytes still
  carry it, so validating one view against the other refuses every edit in a
  buffer-marked file. Keeping it separate from `plan.py` gives the planner one
  view to work in without re-deriving the mark width at each call site.
- `frontmatter.py` keeps `_source_segments(region)` local to YAML-frontmatter
  provenance. It shares segment/source mapping checks between span selection
  and source-text matching; those callers retain their distinct validation
  rules. Do not generalize it into a replacement for document-wide segment
  iteration.
- `admissibility.py` `classify_edit(edit, source_bytes, document, rule_code)`
  returns an `EditRejection` or `None`. A span is admissible when it is bounded
  by the source, aligned to UTF-8 boundaries, wholly inside one source-backed
  segment, and when that segment's text equals the bytes the span covers. The
  last check cross-examines the extractor against the planner: a rule computing
  an offset in region-text coordinates produces a span whose containing segment
  does not match, which turns a silent corruption into a named refusal.
- `selection.py` `partition_candidates(diagnostics_list, level, lint_config)`
  splits one file's diagnostics into a `CandidatePartition` of `eligible`,
  `unfixable`, `manual`, and `withheld_unsafe`. One classification pass
  produces every count the fix summary logs, so the counters cannot drift from
  the decision they describe. `unfixable` and `withheld_unsafe` are kept apart
  because they call for opposite advice: one says the configuration refuses to
  fix this code, the other says `--unsafe-fixes` would allow it.
- `plan.py` merges touching source-backed spans, orders candidate edits by
  byte position, refuses overlaps that are not exact duplicates, and produces a
  `PlannedFile`. A plan that loses any edit carries no replacement bytes at
  all, so a conflict leaves the file with nothing to write rather than a
  partial result. Its frontmatter guard reaches an extractor only through
  `FixPlanRequest.verify_markdown`: re-extracting the repaired text is what
  proves the metadata prefix survived. That field defaults to
  `markdown_verifier()`, the production adapter over `_re_extract_markdown` in
  `verification.py` -- not in `plan.py`, which imports it. It is a request
  field rather than a module-level import so the guard can be exercised with a
  fake and an embedding caller can supply the extractor it already owns. A
  verifier signals an unreadable document by raising `FixVerificationError`;
  the planner treats that as "the prefix cannot be vouched for" and refuses the
  whole plan rather than writing bytes it never verified.
- `splice.py` `apply_edits(source_bytes, edits)` is the normative kernel for
  splice semantics. It is deliberately narrow: it assumes its input is already
  validated and does nothing but give admitted edits deterministic byte
  semantics. Every other module in the package decides _whether_ an edit may be
  applied; this one decides only what applying it means.
- `diff.py` `unified_diff(before, after, reported_path)` renders a
  Git-applicable unified patch, with `a/<path>` and `b/<path>` headers and
  three lines of context. It splits on LF alone, as Git does, so a Markdown
  line holding another separator character cannot corrupt a hunk, and it
  appends Git's missing-final-newline marker where a line lacks a terminator.
  Identical input texts produce an empty string.
- `write.py` `write_source(path, content, *, original_bytes=None)` replaces a
  file atomically: it resolves the target, stages the bytes in the same
  directory on the same filesystem, copies the target's metadata, and swaps with
  `os.replace`. Passing `original_bytes` makes the write conditional — a
  target that no longer holds the bytes the plan was derived from raises
  `SourceChangedOnDiskError` instead of being overwritten.

`engine/fix_pipeline.py` sits above the package and exposes one request type
and one result type for both modes. `FixRequest` is the frozen bundle of inputs
one checked file hands to the planner: `source_bytes`, `source_text`,
`reported_path`, `resolved_path`, the extracted `document`, the file's
`diagnostics`, its `lint_config`, and the `level` ceiling the run may apply,
plus `from_stdin`. Because `source_bytes` is the exact sequence the IR offsets
were derived from, a plan made from a request is applicable to the file on disk
and to nothing else — which is what makes the conditional write in phase two
meaningful.

`plan_file_fixes(request)` is the general entry point, and
`preview_safe_fixes(request)` is the `--diff` entry point, which plans at
`FixLevel.SAFE` regardless of `--unsafe-fixes` — a preview of an edit nobody
has agreed to apply would be a patch that cannot be used. Both return a
`PlannedFile`: the same shape a mutation produces, carrying `fixed_bytes` and
`fix_errors`. `patch_for(plan)` renders it as a unified diff, and returns the
empty string when there is no replacement, because a header with no hunks is
not a patch.

Planning is all-or-nothing per file, so one rejected edit leaves the file with
no accepted edits at all: the plan yields no fixed bytes, the patch is empty,
and each rejection is translated by `as_fix_errors` into a
`diagnostics.FixError` whose message records that the file was not modified.

`cli_io.py` owns the byte-faithful input boundary and the command-line error
channel. `CheckInput` is a frozen description of one resolved input —
`reported_path`, `resolved_path`, and optional pre-supplied `source_text` and
`source_bytes` — which keeps standard input and on-disk files on one path.
`read_source(check_input)` returns a `SourcedInput` — the same input with
`source_bytes` and `source_text` both non-optional, so a value that passed the
read cannot still be missing the text later stages need. It neither logs nor
prints: a missing, unreadable, or undecodable file raises `SourceReadError`,
which carries the offending `path` and the underlying OS or decoding `error` so
a caller can attribute the failure by type rather than by message text.
`report_check_error(path, error)` is the command boundary's default channel for
expected failures; it logs the message and prints a `stilyagi check:` line to
standard error, distinguishing a `SourceReadError` from an extraction or
configuration failure, and accepting `None` for a failure that has no single
path.

`cli_command_shell.py` states the failure shape the read-only commands share.
`command_streams(output, error)` resolves the optional result and failure
streams every command accepts, replacing each ``None`` with the process's own
stream, and returns them as a `CommandStreams` pair so a command names its two
parameters and nothing else.
`write_command_failure(error, command=…, failure=…)` renders the one
`stilyagi <command>: <reason>` sentence and returns status two, tying the
sentence to the status so a new command cannot pick a different prefix or a
different code. The `command` argument is the subcommand the user typed, and
the reason is the typed error's own message, so no message table is duplicated.
`config`, `dump-ir`, and `clean` all report through these helpers; a new
command should import this module rather than render its own prefix. This is
policy rather than byte handling, which is why it is not part of `cli_io.py`,
and it holds the shared shape only — each command still decides which of its
own typed errors are expected failures.

`check_execution.check_one_file` builds a `FixRequest` for a file from its
already-read bytes and text, the extracted document, the diagnostics collected
for it, and the resolved `lint_config`. It does so only when a mutating or
preview mode is set, so the ordinary check path plans nothing. It returns a
`FileCheckResult` — a named result carrying the file's diagnostics, whether the
file failed, and its plan when one was made — rather than an anonymous tuple,
so a file that could not be read, extracted, or configured reports
`had_error=True` with no plan.

**Under `--diff`, the machine artefact owns the output stream alone.** The
rendered diagnostics and the summary line go to standard error, while the
concatenated patches go to the resolved `output` stream — standard output
unless a collaborator substitutes another stream. Because that stream then
carries patch text and nothing else, `stilyagi check --diff | git apply`
receives a usable patch, and a clean repository is not turned into a spurious
failure. Without `--diff`, the rendered diagnostics go to the output stream as
usual.

The split is non-mutating: `--diff` is the preview-only path, and this section
describes rendering alone. The `CheckCollaborators` bundle carries no writer,
so neither `check_execution` nor `cli_run` writes, and the `--diff` render path
does not either — the only mutation in the whole command reaches the filesystem
through `fix_execution`, as the next section describes. A writer collaborator
was considered and dropped: it was unused by every caller, and retaining an
ineffective boundary would have advertised an injection point that did nothing.
Dropping it cost nothing when `--fix` landed, because `fix_execution` owns the
write and takes its target from the plan rather than from an injected
collaborator.

#### The `--fix` execution path

`fix_execution.py` owns the mutating half, and it is deliberately separate from
`check_execution` and `cli_run`: neither half of the check pipeline writes, and
the executor never re-derives a plan it was handed.
`apply_planned_fixes(plans)` runs two phases.

Phase one wraps every plan with `deferred_plans`, so no write can be attempted
before every file has been planned and so a plan that must not be written is
carried as an explicit refusal rather than dropped. Two plans become refusals
here, each with its own identifier: one with no replacement bytes, because
nothing survived planning, and one whose input came from a stream, because
writing it back would replace a file the command never read. Phase two writes
what remains, each write conditional on the target still holding the bytes its
plan was derived from, and reports every refusal it produced.

`FixOutcome` carries what the run did and declined to do, and its
`files_aborted_on_conflict` counter is the one that matters most: without it, a
run that refused every edit looks identical to one that found nothing to do.
`summarize_fix_errors` collapses refusals to one report per file per
identifier, unioning the codes and recording a count in the message. One line
saying "3 refused edits, file left unmodified" is auditable where one line per
paragraph is not.

The Oxford rename changed a name `fix_execution.__all__` declares as a public
export, so the pre-Oxford `summarise_fix_errors` remains importable as a
deprecated alias until the next minor release. No other renamed name was a
declared export: the `config.schema` helpers are internal to their package, and
the performance-probe helpers belong to the test tree rather than the installed
package.

`cli_fix.py` owns the reporting half and computes no exit status and touches no
file: a reporter that could write would be a second mutation path beside the
executor, and an exit code decided there would be a second answer to a question
the command boundary already answers. `print_mutation_report` sends the re-run
note and the re-lint's diagnostics to standard error, taking the refusals from
the planning pass instead, because the re-lint plans nothing and would
otherwise report an empty refusal channel for a run that refused edits.
`emit_fixed_document` prints a stream input's replacement and nothing else, with
`end=""` so no byte the user did not pipe in is added.

Both reporters append the run-level summary through `summarizes_on_the_report`,
which is where the format rule lives: the sentence belongs on the stream for
text and must not be for JSON, because a trailing sentence makes `json.loads`
raise on the document. The reference to the rule sits at both call sites rather
than being duplicated as a condition, so a third reporter cannot reintroduce
the trailing sentence by copying one of them. Nothing is lost by suppressing
the copy: `log_fix_summary` emits the same sentence at INFO.

The document is not the whole stream for a mutating run.
`print_mutation_report` writes to standard error, which it shares with the
rerun hint and with console log records, so a consumer of that run extracts the
document rather than parsing the stream whole. Only the reporter for a run that
changes nothing owns its stream outright, and only there is the stream itself
the document.

### Rendering

`engine/renderers.py` defines `RunSummary`, the five-field record (checked,
skipped, unreadable, errors, warnings) that the CLI fills from the check loop;
`RunSummary.from_diagnostics` derives the severity counts from the diagnostics
list and is also the zero-file fallback when a direct renderer caller omits the
summary.

The text formats themselves live in `engine/text_renderer.py` as `render_text`,
which is handed the already-ordered diagnostics and fix errors and returns the
newline-terminated text document. `engine/renderers.py` keeps the summary
model, the format dispatch, and the JSON payload shapes, so a change to the
human-readable line format does not have to be read past the JSON contract.

`RendererRegistry.render` accepts the diagnostics to render, an optional output
format, an optional `summary`, and a keyword-only
`fix_errors: cabc.Iterable[diagnostics.FixError]` that defaults to an empty
tuple. Diagnostics are sorted by path, location, and code, and fix errors are
sorted separately by path, identifier, and rule codes, so the input order is
not significant for either. The renderer then produces one of:

- deterministic text: one line per diagnostic formatted as
  `path:line:column: severity code message`, then one line per fix error in the
  distinct non-rule shape `identifier: path: rule_codes: message`, joining
  several rule codes with commas. A summary line follows, counting the files
  checked, skipped, and unreadable, then the error and warning totals, so a
  clean run ends with
  `checked 0 files (0 skipped, 0 unreadable); 0 errors, 0 warnings`. When a fix
  was handled, the line gains a trailing `; S safe fix(es), U unsafe fix(es)`
  clause; a run that handled no fix omits it rather than reporting zeroes
- a stable JSON document, an object carrying a `schema_version` field
  (currently `"1.0.0"`), a `diagnostics` array, a separate `fix_errors` array,
  and an additive `summary` object carrying checked, skipped, unreadable,
  error, and warning totals.

Unknown format strings raise `ValueError`.

### Exit codes

`cli.compute_exit_code` returns:

- `0` — no error diagnostics found; warning-only diagnostics do not gate
- `1` — one or more error diagnostics found
- `2` — error (failed file read, invalid config, extractor failure, or usage
  error)

`run_check` adds one usage error of its own before any work begins: `--fix`
combined with `--diff` is reported through the injected `reporter` with no path
and returns `2`. Silent precedence between a mutating and a non-mutating flag
is the surprise the CLI contract exists to prevent, and rejection is the
relaxable direction — a rejected pair can be given meaning later, where an
accepted one with an implicit winner cannot be withdrawn. There is no explicit
log at that site, because the reporter already logs every expected failure at
warning level and echoes it to standard error; logging first would show the
user the same sentence twice.

Under `--fix`, the status is derived rather than assumed (D-13). `run_check`
dispatches to `cli_apply.apply_fixes`, which plans every file, writes the
planned ones, and then re-lints only the files it actually mutated through
`cli_run.relint_written_files`. The re-lint's diagnostics and errors decide the
code, and `had_error` is the union of the planning pass's error state and the
re-lint's, so a file that failed to read or extract still exits `2` whether or
not other files were written. `cli_run.reconcile_written_files` is what pairs
each re-linted file back to its plan. A run that wrote nothing skips the
re-lint entirely and reports the planning pass's own diagnostics, which is what
keeps `--fix` on a clean tree byte-identical and exit-identical to a plain
check.

This is not a fixpoint loop. RFC 0003 §12's "0 when all found violations were
fixed" is not computable in a single pass without _assuming_ that applying a
fix removes its diagnostic — an assumption nothing tests and which a partial
fix falsifies. If the re-lint surfaces new fixable diagnostics they are
reported, not applied, and the mutation report says so.

## 3. Roadmap-aligned implementation boundaries

The [roadmap](roadmap.md) is the maintainer view of build order. It is not just
a delivery checklist. It records the architectural questions that each phase is
supposed to settle before the later ones rely on them.

The six phases currently break down into:

- Phase 1: ratify v1 contracts, packaging, repository layout, and shared test
  scaffolding
- Phase 2: deliver the first Markdown slice with real spans, suppression
  handling, and conservative fixes
- Phase 3: extend the same loop into Python docstrings and Rust documentation
  comments
- Phase 4: add capability-planned language-aware enrichment without breaking
  the structural fast path
- Phase 5: stabilize extension, testing, CI, and release-facing surfaces for
  team adoption
- Phase 6: evaluate Markdown with JSX (MDX), semantic, and editor-facing
  extensions only after the core v1 promise is already stable

For the near-term phases, developers should preserve four boundaries in
particular.

- Syntax and locale scope
  - Current implemented extraction support covers Markdown, Python
    docstrings, and Rust documentation comments.
  - Default command discovery covers `.md`, `.markdown`, `.mdc`, `.py`, and
    `.rs`.
    Keep the fixed extension-to-syntax table in `stilyagi.discovery_targets`;
    `stilyagi.discovery` remains the facade/query until a deliberate Rust
    discovery migration replaces it. Do not add configuration or flags for
    inclusion and exclusion opportunistically.
  - MDX remains preview-only until later evidence upgrades it into the stable
    support matrix.
  - English is the only formally supported locale in v1. Architecture may stay
    locale-aware, but maintainers must not imply broader support before the
    product earns it through later slices and tests.

- IR structure
  - The near-term extractor contract is a stable, region-oriented IR with
    canonical JSON debug output, `line_index`, `content_hash`, `segments`,
    owner metadata, and explicit extraction errors or suppressions where they
    exist.
  - The current RFC 0001 field names are `document.syntax`, `tree.syntax`, and
    `region.syntax`. `region.host_language` is gone, `region.natural_language`
    is now optional, and `region.owner` is now required even when its value is
    `null`.
  - Region kinds `comment_block` and `jsdoc_block` are no longer part of the
    stable extractor vocabulary, and `summary_line` is now a derived
    analysis-layer view rather than an extractor-level region kind.
  - Markdown `list_item` and `blockquote` IR regions are thin containers.
    `frontmatter_field` is reserved but not yet emitted, and Markdown
    `image_alt` / `link_title` regions are synthetic decoded-text surfaces
    until byte-accurate source spans are implemented.[^5]
  - When maintainers update fixtures, adapters, or runtime wrappers, they
    should treat the field migration explicitly. The minimal before or after
    mapping is:

    ```python
    # Before RFC 0001 alignment
    document.language
    tree.language
    region.language
    region.host_language

    # After RFC 0001 alignment
    document.syntax
    tree.syntax
    region.syntax
    region.natural_language  # optional
    region.owner  # required, may be None
    ```

  - The in-process Rust to Python boundary may become more efficient than JSON,
    but JSON remains the canonical debug and test form for `dump-ir`, golden
    fixtures, and contract review.
  - `RegionTarget` is the primary stable v1 rule-targeting surface. Markdown
    node traversal remains supported, but non-Markdown `NodeRef` and
    `NodeTarget` usage should stay narrow and debug-oriented until later slices
    prove a broader node contract.
  - Python docstring owner metadata follows
    [ADR 0006](adrs/adr-0006-adopt-docstring-owner-metadata.md). Module
    docstrings use `owner.kind == "module"` with `name` and `qualname`
    serialized as `null`.
    Class and function docstrings use Python `__qualname__` semantics; a
    definition nested inside a function receives `<locals>` after the function
    frame, for example `outer.<locals>.inner`.
  - Python docstring region text is the verbatim tree-sitter `string_content`
    source slice. Extraction does not decode escapes, dedent, or apply PEP 257
    cleaning; that normalization belongs to later rule layers.
  - The Python tree-sitter producer records `node_store: "bounded"` and
    `owner_qualname: "python"` in producer metadata. V1 rules should depend on
    regions, source-backed `segments`, and `owner` metadata rather than a full
    Python concrete syntax tree. Future work that needs decorators,
    signatures, bases, or package-qualified module names must explicitly widen
    the extractor contract.
- Rule API surface
  - RFC 0002 now treats `syntaxes` as the rule-metadata field for source
    formats. `locales` is the new optional companion field for prose-locale
    constraints.
  - `RegionTarget` now accepts `kind`, `scope_has`, `syntax`,
    `natural_language`, and `owner_kind`. `RuleContext.regions(...)` should use
    the same filter names: `kind`, `syntax`, `natural_language`, and
    `owner_kind`.
  - `Region` runtime objects must carry at minimum `syntax`,
    `natural_language`, and `owner`, plus the convenience accessors
    `owner_kind` and `owner_name`.
  - Stable v1 `NodeRef` and `NodeTarget` usage is Markdown-only. Non-Markdown
    node traversal remains a debug or preview surface and should not be the
    basis of shipped rule-pack contracts.
  - Maintainers updating rules or examples should use the post-alignment
    surface directly. The minimal before or after migration looks like:

    ```python
    # Before RFC 0002 alignment
    class ExampleRule(Rule):
        languages = {"markdown"}
        targets = [RegionTarget(kind={"heading"}, language={"markdown"})]


    ctx.regions(kind={"heading"}, language={"markdown"})


    # After RFC 0002 alignment
    class ExampleRule(Rule):
        syntaxes = {"markdown"}
        locales = {"en"}
        targets = [
            RegionTarget(
                kind={"heading"},
                syntax={"markdown"},
                natural_language={"en"},
                owner_kind=None,
            )
        ]


    ctx.regions(
        kind={"heading"},
        syntax={"markdown"},
        natural_language={"en"},
        owner_kind=None,
    )
    ```

- Suppression semantics
  - Suppression state is extracted once and carried in the IR rather than
    inferred ad hoc by individual rules.
  - V1 suppression remains syntax-native and deliberately narrow: configuration
    ignores, file-level directives, and named inline or range directives in
    host-language comments. Blanket inline suppression remains out of scope.
  - `range_role` records `disable` as `open` and `enable` as `close`, so rule
    authors and downstream stages can rely on the IR instead of re-parsing
    comment bytes.
- Safe-fix planning
  - Fix planning stays source-faithful and conservative. Safe fixes may target
    only source-backed spans, must reject overlapping non-identical edits, and
    must not mutate synthetic spans introduced during flattening.
  - The CLI surfaces for this work are `check --fix`, `check --diff`, and
    `dump-ir`, because maintainers need both mutation and inspection paths
    while the core slices are still settling.
- Capability planning
  - Language-aware rules declare capabilities up front, and the runtime plans
    the cheapest provider set that satisfies the active rules.
  - Structural-only runs must continue to avoid natural language processing
    (NLP) startup entirely. Sentence and token enrichment should land before
    heavier part-of-speech, lemma, or dependency features, and backend escape
    hatches remain explicitly unstable.

When implementation work crosses one of those boundaries, update the design,
the relevant RFC, and the roadmap together. The roadmap is part of the current
maintainer contract, not a disposable planning artefact.

### Roadmap structure the parser accepts

The roadmap is consumed structurally as well as read as prose, so it must parse
with `mapsplice export`. That grammar is stricter than Markdown's, and the
difference bites on addendum sub-tasks: a four-level number such as `2.1.3.1`
is a sub-task, and a sub-task must sit one list level in from the task it
extends, with a number whose parent matches that task. Written flat at task
level it reads as a sub-task list with no parent task, and `mapsplice` refuses
the whole document. Structured readers then fall back to a plain outline.

The failure is invisible to the Markdown gates, because the document itself is
well formed; only the roadmap grammar rejects it. A sub-task therefore nests at
two spaces beneath its task, and its detail bullets indent a further two spaces.
`tests/test_roadmap_structure_contract.py` expresses the parser's rules over
the document text, since `mapsplice` is not installed in continuous
integration, and drives them on constructed documents as well as the roadmap
itself.

## 4. Rust and PyO3 integration

The Rust code now lives in a root Cargo workspace declared by `Cargo.toml`,
with the PyO3 bridge in `crates/stilyagi-pyext/` and the first shared library
boundary in `crates/stilyagi-core/`. The Python package source root lives under
`python/stilyagi/`.

The bridge crate builds as the package-scoped `stilyagi._stilyagi_rs` extension
module. PyO3 provides the binding layer, while `maturin` handles development
installs and wheel builds.

The current integration contract is intentionally small:

- Rust exports Python-callable functions through the `stilyagi._stilyagi_rs`
  module.
- Python package code imports and orchestrates the extension rather than
  duplicating Rust-owned logic.
- Rust tests cover Rust-only behaviour, while Python tests cover package-level
  integration and user-facing behaviour.

The first real extraction path is now:

```plaintext
python/stilyagi/engine/extraction.py
  -> stilyagi._stilyagi_rs.extract_document_with_source_identity(
         source, syntax, path, uri)
  -> crates/stilyagi-pyext/src/lib.rs
  -> crates/stilyagi-extract/src/lib.rs
```

That split is deliberate. Rust owns extraction mechanics, source-fidelity
metadata, IR construction, and FFI adapter mechanics for exposing stable engine
building blocks. Python owns the public model, package-level orchestration, and
policy layer. The public Python surface adapts Rust bridge output into
`stilyagi.model.Document`, `stilyagi.model.Region`, and the optional
`Document.ir` mapping without moving user-facing policy into the extension
crate.

Source identity is caller-owned. Extraction begins from text, which has no
inherent identity, so string-only extraction records anonymous IR metadata:
`document.path` and `document.uri` are serialized as `null` instead of
synthetic memory paths or URIs. A caller that knows where the text came from
passes keyword-only `path` and `uri` to `engine.extract_document` or
`engine.extract_document_result`. Both are recorded verbatim: the extractor
does not normalize, validate, or synthesize them, and `uri` accepts any stable
identity such as a `file:` URL, a `urn:`, or a package resource name. Identity
never participates in `content_hash`, never changes extracted regions, and
never authorizes a write. `extract_document_result` additionally returns the
`ExtractionResult` containing both the typed `document` and Rust's original
`canonical_json`; use it when framing debug output without re-serializing the
IR.

The bridge exposes both shapes.
`extract_document(source, syntax[, source_path])` keeps its original positional
contract for path-only callers, while
`extract_document_with_source_identity(source, syntax, path, uri)` takes all
four positions and is what the Python package always calls, so one code path
records both identity components.

The extension's `hydrate_ir_json` entrypoint restores canonical IR through the
same Rust schema and region conversion used by extraction. Cache callers must
validate the cache key and canonical-byte checksum before hydration; hydration
does not represent a new extraction and does not increment extraction metrics.

`cli_io.SourcedInput.ir_source_path` maps a command-line input to the identity
canonical IR should record. A discovered file records its reported POSIX path;
a stream named by `--stdin-filename` records that name; an unnamed stream
records `None` rather than the `<stdin>` diagnostic label, which is exported as
`cli_io.STDIN_PLACEHOLDER`. The decision reads `CheckInput.stream_has_name`,
which records whether a name was supplied, rather than comparing the reported
spelling against the placeholder: a supplied name may itself be spelled
`<stdin>`, and a comparison would then treat it as unnamed. The CLI currently
skips or rejects a suffix-less `--stdin-filename` before extraction, so the two
spellings only coincide in a unit test of this mapping. The resolved absolute
path is never used, and no URI is generated. `CacheExtractionInput` carries the
value in its own `ir_source_path` field, separate from the `reported_identity`
that keys the cache, so an unnamed stream can key a request while recording no
source identity. This mapping is reporting metadata only: write authority stays
in `fix_execution`, which decides from `resolved_path`, `from_stdin`, and the
original bytes, never from IR identity.

`cache/extraction.py` owns invocation-scoped cache selection. It receives the
already-resolved per-file configuration, source text, syntax and reported
identity; it does not discover targets or load configuration. Its complete
identity includes the normalized effective values, the loaded extension digest,
package version, enabled built-in rule signature and explicit inactive NLP
signature. It validates the canonical JSON envelope before asking Rust to
hydrate it. Check and dump share this service; check still runs current rules
and fix planning after a hit, and written files are re-extracted during
post-fix verification.

`cache/storage_primitives.py` owns descriptor-relative no-follow operations and
normalizes filesystem faults as `CacheStorageError`. Its scope is limited to
operations shared by cache storage and cleanup; request policy belongs in the
adapters. `cache/storage.py` owns reads and atomic writes beneath a marked
`stilyagi-v1` namespace. `cache/model.py` owns the exact filename classifier
shared with `cache/clean.py`.

`cache/storage_reads.py` owns reading a file behind a descriptor: the
regular-file check, the two size checks, and the marker read that applies them.
It is separate from the descriptor walk because the bound belongs to reading,
not to traversal.

Every read of a cache-owned file is bounded, because a timeout or a per-read
size does not bound the bytes accumulated. `cache/model.py` owns the two bounds:
`MAX_CACHE_ENTRY_BYTES` (64 MiB) for an entry envelope and
`MAX_OWNER_MARKER_BYTES` (4 KiB) for an ownership marker. `_read_all` checks
the accumulated total and `_read_regular_file` checks `fstat` before the first
read, so an oversized file is refused without allocating a buffer sized by its
own length, and a file that grows after the check is still bounded. The
category is the caller's: an oversized entry is `ENTRY_INVALID` and an
oversized marker is `MARKER_UNTRUSTED`, so cleanup and extraction each report
the fault class their recovery path acts on. A decoder refusal is bounded too:
`cache/ir.py` classifies the `ValueError` CPython's integer-limit check raises
and the `RecursionError` a deeply nested document raises as
`InvalidCacheEntryError`, so a hostile envelope is a cache miss rather than a
failed command.

Cleanup traverses from the invocation directory, prunes `.git`, skips directory
symlinks, and removes only marked namespaces and recognized disposable files.
It never owns the configured parent directory. Unknown entries keep their
namespace in place. If a platform lacks the no-follow or non-blocking
descriptor operations, cleanup refuses the operation rather than falling back
to resolved-path checks. Regular-file candidates are opened non-blocking before
their type is checked, so a FIFO cannot stall a cache read. If a concurrent
writer repopulates a namespace after its marker is removed, cleanup restores
the exact marker only while the same namespace identity remains.

Extraction-cache tests use `tests/support/cache_extraction.py` for independent
parser-call counters and forbidden cache callbacks. Keep fault adapters,
assertions and expected outcomes in each test so shared helpers do not hide the
contract being checked.

`--no-cache` and stdin reach the extraction service's direct path before it
constructs a storage adapter or hashes the extension. The post-fix check also
sets `force_fresh`. These paths perform no persistent-cache reads, writes,
directory creation, or cache-path stats. The fixed cache counters are logged
without file paths; keep their names in `cli_log.STRUCTURED_FIELDS` so verbose
output exposes them.

Each storage operation is timed as a completed span at INFO: one
`extraction_cache_storage` record carrying a fixed `outcome` (open, read or
write) and an `elapsed_ms`. INFO rather than DEBUG is deliberate, because
`--verbose` raises the root to INFO and no higher, so a DEBUG record would be
computed and discarded. The record's attribute set is exactly those fields plus
the counters above: no path, no key, and no error text, so the timing can be
logged on every invocation without leaking user input into a log. A storage
failure is reported separately as a bounded category from
`StorageFailureCategory`; parent-directory open and creation failures are
`LEASE_UNAVAILABLE` rather than `ENTRY_INVALID`, because no entry was reached
and the caller should remember the root as unusable rather than retry it.

`cli_clean.py` invokes cleanup from the current working directory without
loading project configuration. Cleanup owns only marked cache namespaces and
recognized disposable entries; a configured cache parent, unknown files and
symlink targets remain outside its deletion boundary.

The `cli_dump_ir` coordinator reuses `check_targets.parse_target_operands`,
shared configuration resolution, discovery and source reading. It filters the
discovered set to Markdown, carries each reported path into Rust source
identity, and builds the complete canonical output in a 1 MiB spooled stream
before writing stdout. Check-only rule and fix options do not belong on the
command, but it is not read-only with respect to its own extraction cache: it
publishes a miss exactly as `check` does, so a second run reuses the entry.

The private `_write_chunk` lives in `cli_dump_ir_output`, beside the framing
and spool helpers it belongs with, and `cli_dump_ir` imports it: its callers
write canonical JSON framing or stdout chunks. Its error-code argument shares
the complete-write check while keeping spool and stdout failures distinct. Do
not promote it to a general stream API.

Table: Current Markdown, Python, and Rust extraction differences.

<!-- markdownlint-disable MD060 -->
| Topic          | Markdown extraction                                                                           | Python docstring extraction                                                                                          | Rust doc-comment extraction                                                                                         |
| -------------- | --------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| Parse entry    | Markdown parser over the full source document.                                                | `tree-sitter-python` parser over the full source file.                                                               | `tree-sitter-rust` parser over the full source file.                                                                |
| Traversal      | Markdown flattener walks Markdown structure and emits rendered prose regions.                 | Depth-first tree-sitter walk inspects module, class, and function first statements.                                  | Depth-first tree-sitter walk inspects modules, owner-bearing items, and item bodies for doc comments.               |
| Error recovery | Markdown parser recovery is represented through Markdown IR behaviour and malformed fixtures. | tree-sitter recovery emits partial docstring regions plus `python-parse-recovery` errors.                            | tree-sitter recovery emits partial doc-comment regions plus `rust-parse-recovery` errors.                           |
| Owner metadata | `owner` remains `null`; section context must not overload the owner field.                    | `owner` identifies module, class, or function using Python `__qualname__` semantics.                                 | `owner` identifies module, struct, enum, trait, function, impl, or item using `::` semantics and inner/outer rules. |
| Node store     | Markdown currently exposes the structural nodes needed by Markdown region mapping.            | Python exposes a bounded store: synthetic module root, docstring-owning definitions, and docstring string nodes.     | Rust exposes a bounded store: synthetic crate root, owning items, and doc-comment nodes.                            |
| Text surface   | Markup is flattened and may use synthetic segments for rendered prose.                        | Region text is verbatim `string_content`; no escape decoding, dedent, or PEP 257 cleaning happens during extraction. | Region text is verbatim marker-stripped prose with synthetic separators for merged line runs.                       |
<!-- markdownlint-enable MD060 -->

The `crates/stilyagi-ir` crate owns the syntax-neutral IR vocabulary and
document envelope. The `crates/stilyagi-markdown` crate owns Markdown-specific
IR production, while the `crates/stilyagi-tree-sitter` crate owns Python
docstring and Rust doc-comment IR production. All three producers emit the same
`IrDocument` shape, and unsupported syntaxes must not receive placeholder IR
payloads.

`stilyagi_ir::content_hash_for` computes the stable Secure Hash Algorithm
(SHA-256) content hash that IR documents persist as `document.content_hash`.
The digest suffix is rendered by the crate-internal `to_lower_hex` helper in
`canonical_json.rs` rather than with the `{:x}` format specifier because `sha2`
0.11 changed `digest()` to return `hybrid_array::Array<u8, _>`, which does not
implement `LowerHex`. The rendering stays lowercase and zero-padded so
persisted IR hashes remain byte-identical.

The `crates/stilyagi-ir/tests/ui.rs` test runs a `trybuild` compile-fail
fixture that verifies direct `format!("{digest:x}")` formatting does not
compile for the `sha2` 0.11 digest output. The
`crates/stilyagi-ir/tests/ui/sha2_digest_lower_hex.stderr` file records the
expected compiler diagnostic snapshot. If an intentional compiler diagnostic
change occurs, refresh the snapshot with:

```bash
TRYBUILD=overwrite cargo test -p stilyagi-ir --test ui
```

Changes to the FFI boundary should stay narrow. A good boundary exports
source-fidelity primitives, extraction results, and other stable engine
building blocks. A bad boundary exports policy-heavy convenience wrappers that
would force rule-engine churn into the extension crate.

The repository should also resist any drift toward a subprocess helper model
unless a later ADR explicitly reopens that question. The accepted v1 boundary
is in-process, and later roadmap steps may assume that constraint.[^1]

For local testing, the workspace intentionally no longer enables
`pyo3/extension-module` through the shared dependency declaration. Current PyO3
guidance for modern `maturin` releases is to let the build backend manage the
extension-module build mode so `cargo test` can still link and execute the Rust
test binaries.[^3] Because this now relies on the packaging backend exporting
`PYO3_BUILD_EXTENSION_MODULE`, the repository pins maturin in both the
build-system and dev-tooling dependencies.

`pyo3/auto-initialize` is scoped the same way, and for the same reason: a
feature the wheel build does not need is a liability inside the manylinux
container. The workspace dependency declares PyO3 without it, and
`crates/stilyagi-pyext` re-enables it on its **dev**-dependency. Cargo unifies
a dev-dependency's features only into builds that include dev-dependencies, so
`cargo test` still gets an initialized interpreter for the unit and BDD tests
that call `Python::attach`, while a release `--lib` build in the manylinux
image does not. That matters because `auto-initialize` makes PyO3's build
script require a Python with a shared library, and the manylinux container's
interpreter has none; leaving the feature in the shared declaration failed the
wheel build before any Rust was compiled.

### 4.1 Maturin and PyO3 compatibility tests

The repository pins maturin in both `pyproject.toml` `[dependency-groups].dev`
and `[build-system].requires`. Keep those pins in sync when updating maturin.
The Python tests in `tests/test_maturin_build.py` validate that contract,
assert that the installed maturin module matches the pin, and build a native
wheel whose normalized metadata and layout are compared with a syrupy snapshot.
The shared wheel fixture allows 1,200 seconds for that release build because
compiler admission can add substantial wall time on a busy host.

To refresh the native wheel snapshot after a maturin or PyO3 update, run:

```bash
uv run --group dev pytest tests/test_maturin_build.py \
    --snapshot-update -k test_maturin_wheel_build_snapshot
```

The PyO3 bridge crate also uses [trybuild](https://github.com/dtolnay/trybuild)
to validate representative macro patterns at compile time. The UI fixtures live
under `crates/stilyagi-pyext/tests/ui/`:

- `pass/` contains Rust files that must compile.
- `fail/` contains Rust files that must fail with diagnostics matching the
  corresponding `.stderr` file.

Run the compile-time UI tests with:

```bash
cargo test --manifest-path Cargo.toml -p stilyagi-pyext compile_time_ui
```

If a PyO3 or compiler upgrade intentionally changes compile-fail diagnostics,
refresh the expectation files with:

```bash
TRYBUILD=overwrite cargo test --manifest-path Cargo.toml \
    -p stilyagi-pyext compile_time_ui
```

Inspect the updated `.stderr` files before committing to confirm that the fail
test still represents a genuine PyO3 contract violation.

The `.stderr` files record rustc's exact wording, so they are tied to the
compiler that produced them. `rust-toolchain.toml` pins a dated nightly
(`nightly-2026-10-18` at the time of writing, rustc 1.101), so local builds and
CI use the compiler the snapshots were recorded with, and any other compiler
(`cargo +<toolchain>` run by hand) can fail `compile_time_ui` although the code
compiles. The repository declares no minimum supported Rust version, so no
older compiler is expected to pass.

Dependabot's `rust-toolchain` entry proposes each newer nightly as a pull
request on its daily run, with no cooldown (matching concordat), so wording can
change as often as daily. Re-record the snapshots in the bump pull request with
the `TRYBUILD=overwrite` command above, inspect the diff to confirm each fail
test still represents a genuine PyO3 contract violation, and fix any new Clippy
lint the strict workspace lint set raises in the same pull request. The
exception in "Why Cranelift is not part of the standard" (section 5a) names the
pinned channel and is re-evaluated on the same occasion.

The workspace declares a `1.0.122` caret minimum for `trybuild`. Earlier
releases copy every root workspace dependency into the generated UI-test
workspace, although that synthetic workspace inherits only some of them, so the
nightly compiler's unused-dependency lint reports the rest. `1.0.122` contains
the upstream fix and leaves the expected `.stderr` output unchanged.

### 4.2 Current mixed-package skeleton

The general architecture above now maps to concrete repository modules and
crates. Maintainers should use [repository layout](repository-layout.md) as the
authoritative directory ownership and responsibility map when discussing or
extending the current skeleton.

Those boundaries deliberately mirror the ownership split in section 2. When a
change belongs to extraction fidelity, syntax parsing, or source mapping, it
should usually start in one of the Rust crates. When a change belongs to
configuration discovery, diagnostics, plugin registration, capability planning,
or rule orchestration, it should usually start in one of the Python modules
listed in the repository layout.

There are also three concrete cross-boundary rules worth preserving:

- Python package code should import the embedded extension through
  `stilyagi._stilyagi_rs` and then expose user-facing orchestration from the
  `stilyagi` package surface, rather than letting callers bind to a second
  top-level module.
- The Python extraction adapter lazily caches bridge vocabularies at process
  scope. Syntax-vocabulary validation is protected by a module lock so
  concurrent callers share one validated state, and bridge-patching tests must
  reset that state through the dedicated test helper before observing patched
  vocabularies. Its `extract_document(source, syntax, *, path=None, uri=None)`
  adapter validates the bridge vocabulary, converts the Rust payload into a
  `model.Document`, and preserves the optional IR mapping on that document.
  Both keywords are recorded verbatim and default to anonymous identity.
  `extract_document_result` additionally retains Rust's canonical JSON string
  for callers such as `dump-ir`.
- The Rust workspace should not depend on Python package modules for policy or
  plugin decisions. Python owns orchestration and registration; Rust owns
  extraction and source fidelity.

The extraction adapter exposes three vocabulary helpers at the Python/Rust
boundary:

- `supported_region_kinds() -> tuple[str, ...]` returns the canonical
  region-kind names supplied by the Rust bridge. The result is cached and is
  the source used to identify region kinds recognized by Python.
- `warn_unknown_ir_region_kinds` emits one warning for each canonical IR
  region kind returned by the Rust bridge that Python does not recognize. Each
  warning includes the operation, region index, and unknown kind. The helper
  does not alter the IR payload or abort extraction. Signature:

  ```python
  warn_unknown_ir_region_kinds(
      ir_payload: collections.abc.Mapping[str, object] | None,
      *,
      operation: str,
  ) -> None
  ```

- `reset_extraction_state_for_tests() -> None` is test-only. It resets the
  process-wide syntax-vocabulary validation state and clears the cached
  `supported_region_kinds` result and known-kind lookup data. Tests that patch
  bridge vocabulary functions must call it before and after the patched state;
  production code must not call it.

### 4.3 Adding a language extractor

Adding a syntax today is intentionally a coordinated change. Before starting,
confirm that the supported surface is a product decision and update
[ADR 0008](adrs/adr-0008-adopt-v1-discovery-defaults.md) rather than silently
broadening the default walker. The current implementation needs all of the
following edits:

1. Add the `ExtractSyntax` variant.
2. Add it to `ExtractSyntax::ALL`.
3. Add its `ExtractSyntax::as_str` match arm.
4. Add its `TryFrom<&str>` match arm.
5. Add its dispatch arm in `extract_document_with_source_identity`.
6. Add the registered extension to `_EXTENSION_SYNTAXES`.
7. Add the tree-sitter grammar dependency and its module tree under
   `crates/stilyagi-tree-sitter/src/`.
8. Add per-language metrics counter names in `<lang>/observe.rs`.
9. Classify any new IR error codes.
10. Add the matching `model.Syntax` member.
11. Add valid and malformed fixtures under
    `tests/fixtures/corpus/<lang>/{valid,malformed}/`.
12. Extend the structural performance probe.
13. Extend the per-language comparison table in this section.
14. Update the users' guide extension list.
15. Update RFC 0003 §7.
16. Update ADR 0008's candidate table.

This is a visible shotgun-surgery boundary. Do not paper over it with an
unreviewed shortcut: the list makes each ownership boundary explicit until a
future extractor-registration design can reduce the coordination cost.

### 4.4 Private builder modules and test-module layout

The Rust builders may keep a cohesive traversal or emission implementation in a
private child module while the builder's state fields stay in the parent
module. The children share the existing builder contract; they are not reusable
extraction interfaces. Give a method the narrowest visibility the parent needs
and keep node allocation, ordering and error semantics unchanged. Wiring a
child through an explicit path keeps it from becoming a self-named module pair
that the structural lint rejects.

The Markdown crate's root tests live in
`crates/stilyagi-markdown/src/tests/mod.rs`. Their snapshot assertions resolve
`../snapshots` explicitly, so moving the test module under `tests/` keeps the
existing `src/snapshots` goldens in place instead of regenerating them.

### 4.5 Markdown extraction observability and IR consistency

Markdown extraction reports failures and outcomes through `tracing` and
`metrics`. The emission code lives in
`crates/stilyagi-markdown/src/observe.rs`; the rule identifiers it classifies
live in `crates/stilyagi-markdown/src/rule_ids.rs`. The library only emits
events and increments counters. It never installs a global subscriber or
metrics recorder, so the host application owns both, as it does for the
tree-sitter extractors.

The application's collection path is the bounded check metrics snapshot in
`crates/stilyagi-pyext/src/check_metrics/`. The shared PyO3 extraction boundary
in `extract_with_identity` records Markdown document attempts, recovery errors,
and fatal failures beside the Python and Rust counters, and
`stilyagi check --verbose` emits that snapshot to standard error. The `metrics`
facade counters still reach any recorder an embedding host installs, and the
`tracing` events reach any host subscriber, without the library claiming either
global facility. The snapshot exposes
`stilyagi_markdown_extraction_documents_total`,
`stilyagi_markdown_extraction_recovery_errors_total`, and
`stilyagi_markdown_extraction_fatal_errors_total`, the last keyed by phase and
then by bounded category.

The counters are:

- `stilyagi_markdown_extraction_documents_total`, incremented once per
  `markdown_ir_document` call.
- `stilyagi_markdown_extraction_fatal_errors_total`, incremented once per
  fatal extraction failure in any phase, with `phase` and `category` labels.
- `stilyagi_markdown_extraction_recovery_errors_total`, incremented by the
  number of recovery errors in `document.errors`, excluding the authored
  directive error codes in `AUTHORED_DIRECTIVE_ERROR_CODES`.

Both labels are bounded. `phase` is one of `parse`, `build`, `validate`, or
`other`, and `category` is a catalogue rule identifier or `other`. Source
paths, URIs, and diagnostic reason text are never metric labels; only `phase`
and `category` appear on the counter.

The public `markdown_ir_document` function carries a `markdown_extraction` span
with the fields `syntax = "markdown"` and `source_len`. The span skips the
`source` and `identity` arguments so that document text and source identity do
not enter span data. A fatal failure emits one `tracing::error!` event carrying
only the bounded `phase` and `category` classifications. Source paths, URIs,
and diagnostic reason text can contain sensitive or source-derived data, so
they stay out of events, spans, and metric labels; the returned `Message` keeps
the full diagnostic reason unchanged. Parse, build, and validation failures all
report through the single point in `markdown_ir_document_with_parser`. A
successful extraction emits one `tracing::debug!` event with `node_count`,
`region_count`, `suppression_count`, and `directive_error_count`; a non-zero
recovery count also emits a `tracing::warn!` event with `recovery_error_count`.

Optional-emission helpers emit `tracing::debug!` events for spans they cannot
use, and these skips add no metric and no IR error. The frontmatter helper
reports `node_kind` (`yaml` or `toml`) with a node without a position, an
inverted span with both offsets, and a span outside the source with its byte
bounds; the HTML helper reports `node_kind = "html"` and an out-of-source span
with its byte bounds before skipping the suppression scan. Along the normal
traversal the missing-position and inverted-span cases are defensive:
`MarkdownIrBuilder::push_node` validates every required node span first and
aborts extraction with the fatal `missing-node-span` or `invalid-node-span`
build diagnostic instead of reaching optional emission. The out-of-source
checks happen only after a node passes that required-span validation, so
extraction still returns `Ok` with no IR error.

`MarkdownIrPhase` classifies a rule identifier as `Parse`, `Build`, `Validate`,
or `Other`, and `MarkdownIrFailure::phase()` and
`MarkdownIrFailure::category()` delegate to that catalogue. The builder's
reason text for a node-span failure still contains `phase=parse`, because that
text is part of the existing diagnostic contract. The structured phase for the
same failure is `Build`, so consumers should read the phase from
`MarkdownIrPhase` rather than parse the reason string.

`validate_ir_consistency` in `crates/stilyagi-markdown/src/validation.rs`
remains the single producer-side gate for canonical metadata.
`stilyagi-extract`, `stilyagi-pyext`, and
`python/stilyagi/engine/extraction.py` do not re-validate IR at runtime. The
Markdown extraction cache re-checks a hydrated document's `content_hash` and
`line_index` against the request's source in `python/stilyagi/cache/ir.py`
before returning a cache hit. Any future cache, loader, or persistence path
that reads stored IR must likewise re-validate it against the source bytes
before use, rather than trusting the stored `content_hash` and `line_index`.

## 5. Build workflow

The standard development and release workflows are:

```bash
make build
make release
```

`make build` is the development path. It runs the build-tools preflight,
recreates the virtual environment, installs the editable Python package plus
the compiled extension, and leaves the repository ready for local linting and
tests. It finishes by running `make smoke`, which calls
`python -m stilyagi.smoke` through `.venv/bin/python` and verifies that the
public Python engine API crosses into the embedded Rust extension. Section 5a
explains which compiler flags each step takes.

`make release` is the release artefact path. The artefact build takes none of
the development flags and does not run the build-tools preflight; the smoke
step that follows does, through `.venv` (section 5a). It first runs:

```bash
RUSTFLAGS="${RUSTFLAGS-}" uv run --group dev maturin build --release \
  --manifest-path crates/stilyagi-pyext/Cargo.toml --out dist
```

That command produces Python wheel artefacts in `dist/`, which is the expected
distribution surface for the mixed package. The target then runs
`make smoke-release`, installs the built wheel into `.venv-release-smoke`, and
executes `python -m stilyagi.smoke` from `/tmp` so the proof uses the wheel
artefact rather than the repository source tree.

The `build-release` target exists as a compatibility alias and should remain
behaviourally identical to `release`.

The `.github/workflows/smoke.yml` workflow is the bounded CI smoke path for
this repository. Its `lint-test` job (on an Ubicloud runner, with a hosted
fallback for a fork's or Dependabot's pull request) installs Python, Rust,
`uv`, the pinned build tools (`make install-build-tools`), and the support
tools required by the checked targets, then runs `make check-fmt`,
`make markdownlint`, `make nixie`, `make typecheck`, `make lint`, and
`make test-doc`. Its `release-smoke` job delegates to
`.github/workflows/build-wheels.yml`, the same reusable workflow a tag's
release builds with, so the smoke path and the release path cannot diverge. The
workflow is not release publishing automation; it proves that local development
installs and release wheels exercise the same PyO3 boundary.

CI runs `make test-doc` rather than `make test` because every other part of
`make test` already runs once per event. The coverage step in `smoke.yml` on a
pull request, and `coverage-main.yml` on a push, run nextest over the workspace
and the whole pytest suite. `make check-fmt` and `make lint`, earlier in the
same job, run the format check and Clippy. No crate declares features, so
`make test`'s `--all-features` selects the same tests as coverage's default.
`make test-doc` runs what is left: the Rust doctests and the Python
`--doctest-modules` pass. `tests/test_suite_runs_once.py` holds these premises,
including the absence of features, whether declared in a `[features]` table or
implied by an optional dependency. A crate that gains a feature fails it,
because `--all-features` would then select tests that coverage does not run. It
also requires the build-tools preflight and `build` to be `test-doc`'s only
prerequisites, since any other would run before the recipe.
`tests/test_make_test_doc_execution.py` runs the target against command shims
and checks the journal. Both doctest passes run, neither unit suite does, and a
failing Rust doctest ends the target before the Python pass.

## 5a. Development build standard

`rust-toolchain.toml` pins a dated nightly, and `.cargo/config.toml` applies
the development build standard to it.
[ADR 0011](adrs/adr-0011-pinned-nightly-and-build-standard.md) records the
decision; this section explains how it works and where it does not apply. Bare
Cargo behaviour, Make's restatement of the flags, the installed components, and
the explicit non-development routes are separate facts, and the sections below
keep them apart.

### What a bare `cargo` run does

Any `cargo build`, `test`, `check`, or `clippy` run from inside the repository
tree discovers `.cargo/config.toml` and gets:

- `-Zthreads=8`, the parallel `rustc` frontend, on every platform; and
- `-Clink-arg=-fuse-ld=mold`, the `mold` linker, on Linux only
  (`[target.'cfg(target_os = "linux")']`). No flag is named for macOS or
  Windows.

Cargo selects exactly one `rustflags` source and never merges them, so the
Linux table repeats `-Zthreads=8` instead of inheriting it from `[build]`.
Every Make recipe and every `trybuild` scratch crate under `target/` runs
inside the tree, so the file is discoverable from each of them, including
invocations that pass `--manifest-path`.

### What Make restates

Any `RUSTFLAGS` in the environment displaces the configuration's `rustflags`
outright. CI exports `RUSTFLAGS=-D warnings`, and the gate recipes assign their
own, so each restates the standard rather than relying on the file:

| Variable             | Value                                     | Used by                                                    |
| -------------------- | ----------------------------------------- | ---------------------------------------------------------- |
| `STANDARD_RUSTFLAGS` | `-Zthreads=8`, plus `mold` on Linux hosts | The two below                                              |
| `RUST_FLAGS`         | `-D warnings $(STANDARD_RUSTFLAGS)`       | `typecheck`, `lint` (rustdoc, Clippy), `test*`, `test-doc` |
| `DEBUG_RUST_FLAGS`   | `$(STANDARD_RUSTFLAGS)`                   | `build` (`maturin develop`), `.venv` (`uv sync`)           |

_Table 3: The development flags Make restates._

Extend the gate flags with `RUST_FLAGS_EXTRA` or `RUSTDOC_FLAGS_EXTRA`;
overriding `RUST_FLAGS` itself replaces the whole set, standard included. Every
Cargo invocation goes through `$(CARGO)`, so tests can inject a probe.
`tests/test_build_standard_config.py` holds `STANDARD_RUSTFLAGS` equal to the
configuration, `tests/test_build_standard_make_routes.py` evaluates every Cargo
and maturin line separately, including both branches of the nextest fallback,
and `tests/test_build_standard_recorded_routes.py` runs those routes against
recording probes to read the flags each tool actually receives.

### Running a target against recording probes

`tests/support/build_standard_probes.py` runs a real Make target in a copy of
the tree, with every tool the recipes name replaced by an executable that
appends one JSON line to `$PROBE_LOG`. The harness has four parts.

`stage_makefile_tree(destination)` copies the files a Make run reads into a
scratch directory, so recipes that create or delete paths such as `dist` stay
off the checkout. `make_recording_tools(directory)` writes the probes: each
records `program`, `args`, `phase` and the `RUSTFLAGS` and `RUSTDOCFLAGS` it
received, then exits 0. Two environment selectors change that: `PROBE_FAIL`
makes a probe whose `<name> <args>` contains the value exit 1, which is how a
test takes the nextest fallback or proves a failing preflight stops the target;
`PROBE_BLOCK` makes a matching probe wait for the file named by
`PROBE_RELEASE`, which is how a test holds one stage open.

`RunOptions` is the whole of a run's control surface: `ambient_rustflags` for
the `RUSTFLAGS` the caller exports, `block` and `fail` for the two selectors,
`make_arguments` for extra Make arguments placed before the target (such as
`("-j4",)` or a `NAME=value` override), and `trace_completion` for the second,
`done` entry a probe writes as it exits. That last option exists because a
`start` record only proves a stage began; an ordering claim such as "Whitaker
cannot start until Clippy finishes" has to be read from Clippy's `done` entry
and Whitaker's `start` entry, which is what
`test_parallel_lint_cannot_start_whitaker_until_clippy_completes` asserts.

`run_recorded(target, tree, options)` runs a target to completion and returns
the `RecordedRun` — exit status, stderr and every record in order. A test that
must observe Make _while_ it runs uses `start_recorded(target, tree, options)`
instead, which returns a `StartedRun` and does not wait:

- `records()` returns the log as it stands. It skips one torn trailing line,
  because a probe may be mid-write.
- `wait_for_block()` polls until the probe selected by `block` has recorded
  its start, and raises `TimeoutError` if Make exits or the deadline passes
  first.
- `release()` creates the release marker, letting that probe continue.
- `finish()` waits for Make to exit and returns the `RecordedRun`. It reads
  the log strictly, since no probe can still be writing, so a line that does
  not parse is reported rather than dropped.

`StartedRun` is a context manager that releases and reaps the process even when
an assertion fails, so a broken test cannot leave a blocked probe behind.
`tests/support/probe_log.py` owns the parsing for both modes: it validates each
line's shape and raises `ReadingError` naming the log, so a malformed record
surfaces as a reading finding rather than a `KeyError` from whichever assertion
happened to touch it first. `start_make` in `tests/support/build_standard.py`
is the underlying non-waiting `make` invocation; `run_make` is the waiting one.

The Makefile target tables shared by the recipe contracts live in
`tests/support/makefile_target_cases.py`, which exports
`MAKEFILE_TARGET_CASES`. Each `MakefileTargetCase` names a target, the header
and recipe fragments it must keep, and whether it should reach pytest. The
table is data, not logic, so a new target is one entry rather than a new test
function; the module that consumes it decides how each case is checked.

### Installed components are not active everywhere

`rust-toolchain.toml` installs `clippy`, `rustfmt`, `rust-analyzer`,
`llvm-tools-preview` (coverage), and `rustc-codegen-cranelift-preview`. Having
a component installed does not mean a route uses it: the Cranelift component is
installed, but no route selects the backend (see below), and `mold` is
installed in every job that reaches the preflight although the coverage job
excludes it from its compiler flags.

### Routes that exclude the standard

| Route                   | How it excludes the standard                                                                   |
| ----------------------- | ---------------------------------------------------------------------------------------------- |
| `make release-artefact` | `RUSTFLAGS="${RUSTFLAGS-}"` assigns the caller's flags alone; it skips the preflight.          |
| Wheel in pytest         | `tests/test_maturin_build.py` assigns `RUSTFLAGS` to its `maturin build --release` subprocess. |
| Wheel workflow          | Every `maturin-action` step in `build-wheels.yml` assigns `RUSTFLAGS: ""`.                     |
| Coverage                | The coverage step assigns `RUSTFLAGS: -D warnings`; instrumentation stays.                     |
| Whitaker                | `RUSTFLAGS="$(WHITAKER_RUST_FLAGS)"` is `-D warnings` alone.                                   |
| Mutation testing        | The shared workflow's setup-rust exports `-D warnings`; no Make goal is reached.               |

_Table 4: Routes that do not take the development standard._

`tests/test_build_standard_exclusions.py` holds the workflow half, and the
Make-route contracts hold the release and Whitaker halves, each with a negative
control so a change that lets a route inherit the flags fails. The wheel
workflow is the one lane held only by contract: its Linux legs fail visibly
without the assignment because the manylinux image has no mold, while its macOS
and Windows legs link fine and would quietly publish a wheel carrying
`-Zthreads=8`.

### Build tools: install and check

`scripts/build_tools.py` is a Cyclopts CLI (with `cuprum` running the four
catalogued programs `curl`, `tar`, `rustup`, and `mold`) behind two targets:

The CLI keeps verified installation orchestration in `build_tools.py`.
`build_tools_environment.py` owns its layout, catalogued command execution, and
host capability checks; `build_tools_pins.py` owns pure pin and checksum
readers. These internal siblings serve this entrypoint, rather than a general
command-runner abstraction.

- `make install-build-tools` downloads the pinned `mold`, verifies it against
  exactly one row of `tools/mold/SHA256SUMS`, unpacks it under
  `$(BUILD_TOOLS_PREFIX)`, and runs `rustup toolchain install` for the pinned
  nightly with its components. Off Linux, the `mold` half is a no-op.
- `make check-build-tools` verifies the `mold` version against the pin and
  that the toolchain and every pinned component are installed, reporting every
  problem in one pass with `build-tools:` messages and an install hint.

Both are overridable (`INSTALL_BUILD_TOOLS`, `CHECK_BUILD_TOOLS`) so tests can
shim them. `$(BUILD_TOOLS_PREFIX)/bin` leads `PATH` inside Make, so the pinned
`mold` is the one `-fuse-ld=mold` resolves.

`check-build-tools` is the first prerequisite of `build`, `typecheck`, `lint`,
`test`, `test-doc`, `test-ci`, and `test-quick`, and an order-only prerequisite
of `.venv`. `uv sync` installs the project through maturin's editable build,
which is a compile under the release profile (verified with
`cargo rustc --profile release`) but takes the development flags like any other
environment step, because `build` replaces it with a dev-profile
`maturin develop` straight afterwards. `release-artefact` does not reach the
preflight.

### CI wiring

Every Linux job that reaches the suite or the preflight installs the pinned
tools in its own unconditional step, ahead of the first step that reaches them:
the `lint-test` job in `smoke.yml` and the `coverage-upload` job in
`coverage-main.yml`. The coverage publisher excludes `mold` from its compiler
flags, but the suite it runs still drives Make targets that run the preflight,
so it installs the tools itself. `release-smoke` installs nothing: it delegates
to `build-wheels.yml`, and that file's jobs run `maturin` and `uv build`
directly, reaching neither the suite nor a Make goal. Only the mutation
workflow reaches none as well, and it installs nothing either.

`tests/test_build_tools_wiring.py` derives the job set from reachability: a
step reaches the suite through the coverage action, a direct
`cargo nextest run` or `pytest`, or a Make goal whose evaluated recipe reaches
either or the preflight. It reads `runs-on` in scalar, list, `{labels:}`,
expression, and matrix forms, refuses a runner it cannot place, fails when it
finds no suite job, and requires each reusable-workflow call to be classified
by a person.

### Verifying empirically

Make text does not prove compiler behaviour. To see the flags, touch a source
file and read the verbose rustc line:

```bash
touch crates/stilyagi-core/src/lib.rs
cargo build -p stilyagi-core -v 2>&1 | grep -o -e '-Zthreads=8' -e 'link-arg=-fuse-ld=mold'
```

It prints both flags. Run it again with `RUSTFLAGS="-D warnings"` (CI's export)
or `RUSTFLAGS=""` (the release recipes' no-caller case) and it prints neither:
an assigned `RUSTFLAGS`, even an empty one, displaces the configuration. To see
the linker, build the development extension and read the `.comment` section of
the `cdylib`, which lists `mold`, and then the release wheel's, which does not:

```bash
make build
readelf -p .comment python/stilyagi/_stilyagi_rs*.so
make release-artefact
unzip -o -j -d /tmp/wheel-check dist/*.whl 'stilyagi/*.so'
readelf -p .comment /tmp/wheel-check/_stilyagi_rs*.so
```

The wheel's section names rustc's default LLD linker instead. To check the
coverage route, run
`RUSTFLAGS="-D warnings" CARGO_TERM_VERBOSE=true cargo
llvm-cov nextest -p stilyagi-ir --lib`
with the `cargo-llvm-cov` the shared action installs (0.9.0 at the pinned
action revision; older releases cannot read this nightly's build layout) and
confirm `-C instrument-coverage` appears without `-Zthreads=8`, `mold`, or a
`codegen-backend` argument.

### Why Cranelift is not part of the standard

LLVM is the default codegen backend for every profile in this repository.
Cranelift is disabled here and is opt-in only. On 14 November 2026 the estate
decided that Cranelift is not part of the Rust build standard for now
([concordat decision record](https://github.com/leynos/concordat/blob/main/docs/adrs/adr-0004-cranelift-is-not-part-of-the-rust-build-standard.md)).
That decision is scheduled for review on 14 May 2027. Cranelift is disabled,
not removed: the toolchain component stays installed for requalification.

This repository selects no codegen backend. `.cargo/config.toml` carries no
`codegen-backend` key and no `[unstable] codegen-backend` switch, so the dev
profile keeps the default LLVM backend. The pinned channel,
`nightly-2026-10-18`, also reproduces an incompatibility with Cranelift, which
is recorded below.

The unwind probe described below (`unwind_probe.rs`) was removed when the
estate abandoned Cranelift; the reproduction is kept as history.

The reproduction, on the pinned channel with the two backend keys added:

- `cargo nextest run -p stilyagi-pyext --test unwind_probe`
  (`crates/stilyagi-pyext/tests/unwind_probe.rs`) fails four of five cases.
  `catch_unwind` does not catch; a `#[pyfunction]` panic escapes PyO3's wrapper
  instead of becoming `PanicException`; and the two spawned-thread cases abort
  the process with
  `fatal runtime error: failed to initiate panic, error 5, aborting`. Only
  `#[should_panic]` passes.
- The full workspace also fails three existing tests that rely on contained
  panics: `stilyagi-markdown`
  `tests::parser::markdown_parser_panics_are_contained_as_messages`, and
  `stilyagi-test-fixtures`
  `expect_valid::tests::option_failure_reports_the_fixture_call_site` and
  `expect_valid::tests::shared_helper_attributes_the_panic_to_the_calling_test`.
- With the default LLVM backend, all of them pass.

In a Cranelift-built development extension a panic would abort the Python
interpreter, or escape PyO3's wrapper, instead of raising `PanicException`.

The exception is scoped to `nightly-2026-10-18`, to `x86_64-unknown-linux-gnu`
(the only platform measured), and to the dev and test profiles. It goes stale
on every pin move: a bump that wants to retire it restores the probe from git
history
(`git restore --source=509d7d0^ -- crates/stilyagi-pyext/tests/unwind_probe.rs`,
because PR #285 removed it in `509d7d0`), adds
`[unstable] codegen-backend = true` and
`[profile.dev] codegen-backend = "cranelift"` to `.cargo/config.toml`, runs
`cargo nextest run -p stilyagi-pyext --test unwind_probe` (each case runs in
its own process, so an abort fails one case), runs the full suite, and replaces
this section if everything passes. `tests/test_build_standard_config.py`
requires this section to name the pinned channel, so a bump that does not
re-evaluate it fails.

## 5b. Release pipeline

[ADR 0015](adrs/adr-0015-release-pipeline.md) records the decisions; this
section is the maintainer's view of what runs.

`.github/workflows/build-wheels.yml` is a `workflow_call` workflow. It builds
`x86_64` and `aarch64` Linux wheels (the `aarch64` leg cross-compiled), macOS
`arm64` and `x86_64` wheels, and a Windows wheel, all with maturin 1.14.1. The
`x86_64` Linux leg also builds the one source distribution with
`uv build --sdist`; `verify-wheel-install` asserts that exactly one sdist
exists, that each Linux wheel imports on the architecture it names (the
cross-built `aarch64` wheel under QEMU), and that a wheel can be rebuilt from
the sdist. The sdist is platform-independent, so building it on one leg is what
keeps a run to one sdist.

`.github/workflows/release.yml` runs on `v*.*.*` tags with
`cancel-in-progress: false`, so a re-pushed tag queues rather than interrupting
an upload. GitHub replaces a pending run when a further push arrives; the
replacement repeats the same idempotent reconciliation, so the tag converges
either way. `check-version` compares the tag against
`crates/stilyagi-pyext/Cargo.toml` and `pyproject.toml` and derives the
pre-release flag from the PEP 440 label; `attest` signs exactly the run's
artefacts with `actions/attest-build-provenance` and stages the bundle under a
run-unique name; `draft-release` creates or reuses the tag's draft and, on the
first run, attaches the verified bundle and then the complete build before
anything is published; it then requires this run's distributions to equal the
retained set and the Release to hold a bundle attesting those bytes.
`publish-pypi` stages the retained build's bytes with the `stage-pypi` command
(ADR 0015 records when it refuses) and uploads them under Trusted Publishing
with `skip-existing: true`; `publish-release` fills any remaining release gap
from PyPI's bytes, verifies both destinations hold identical digests, re-reads
the release's own bundle to confirm it covers every asset there, and only then
un-drafts the release.

The reconciliation logic lives in `scripts/`. `release_assets.py` holds the
pure plan (`plan`, `canonical_source`, `mismatches`) and the two destinations'
readings; `release_version.py` is the tag and manifest check `check-version`
runs as `python3 -m scripts.release_version`. `release_staging.py` holds the
`stage-pypi` command `publish-pypi` runs; it refuses a local rebuild when
either destination evidences an earlier run, and a PyPI digest that is not the
retained build's, before it changes a file. `draft-release` runs
`release_github_upload.py`'s carryover command, `release_retained.py`'s
retained-set check, and `release_bundles.py`'s coverage check on the Release's
own bundle; `publish-release` repeats that coverage check and the digest
comparison. The evidence itself is read by `release_provenance.py`, which
answers for the records `gh attestation verify` prints, and by
`release_sigstore.py`, which decodes a Sigstore bundle's DSSE payload into that
same record shape. `release_assets_cli.py` wraps them all for the workflow; it
is the only module that reads the environment, and the commands it calls return
their notices as data. Their decisions are recorded in
[ADR 0015](adrs/adr-0015-release-pipeline.md). They resolve no third-party
code, because they run in the job that holds the PyPI token, and they make no
network call: the steps' `curl` and `gh` invocations do that.

The release tests are `tests/test_release_assets.py` (the pure plan),
`tests/test_release_assets_staging.py` (the staging commands),
`tests/test_release_staging_refusals.py` (their refusals),
`tests/test_release_github_upload.py` (the Release's upload set),
`tests/test_release_bundles.py`, `tests/test_release_bundle_attaching.py`, and
`tests/test_release_bundle_steps.py` (bundle coverage, attachment, and their
steps), `tests/test_release_provenance.py` and `tests/test_release_sigstore.py`
(record and DSSE reading), `tests/test_release_retained.py` (the retained-set
rule), `tests/test_release_version.py` (the version check), and
`tests/test_release_reading_refusals.py` (the readers' refusals). The steps'
own behaviour is specified by `tests/test_release_publish_steps.py`,
`tests/test_release_github_steps.py`, `tests/test_release_tag_to_release.py`,
and `tests/test_release_workflow_contract.py`, which execute the checked-in
scripts against a scripted PyPI and GitHub Release;
`tests/test_release_clients.py` holds the stand-ins' own contracts, and
`tests/test_ci_build_wheels_smoke.py` holds the Linux wheel runtime proofs.

The harness those step tests share is `tests/support/release_steps.py`, which
runs a job's checked-in scripts in order and honours their `if:` gates;
`tests/support/release_workflow.py` reads the workflow document and its steps;
`tests/support/release_workspace.py` lays out a publishing job's workspace and
the step sequences; `tests/support/release_tag_to_release.py` runs all three
jobs of one tag in order; `tests/support/release_publish_pypi.py` runs
`draft-release` and `publish-pypi`; and
`tests/support/release_publish_release.py` runs `publish-release`. The scripted
destinations are `tests/support/release_clients.py` for `gh release` and `curl`,
`tests/support/release_attestations.py` for `gh attestation verify`, and the
entry point `tests/support/release_fake.py` that dispatches between them; the
workspace a `publish-release` test runs against is laid out by
`tests/support/release_github_workspace.py`.

A release is repaired by re-running the same tag, never by cutting a new
version. The first run retains its complete build and the bundle that attests
it on the draft Release before PyPI is touched, and verifies that bundle
against the retained bytes, so every later run publishes those bytes rather
than its own rebuild, even when PyPI's index is stale or absent. A re-run must
build the same distribution set as the retained one, and a partial retention
fails before PyPI: the retained set must hold every distribution and a covering
bundle. Before staging, `stage_pypi` refuses any PyPI-listed tag name whose
digest differs from the retained build's, because a published filename can
never be replaced. Each filename's canonical bytes are PyPI's if it holds the
name, the release's if it does not, and this run's rebuild only when neither
destination holds anything at all — the genuine first release. Each destination
receives only the names it lacks, and nothing is overwritten. A re-run of a
healthy tag therefore uploads nothing at all — to PyPI or to the release. The
run's own attestation still reaches the repository's attestation store, which
is where the original bundle of any carried file is found by digest, so a
bundle already on the release is never duplicated.

Provenance gates both destinations. An asset carried from the release to PyPI
is verified first, pinned to this repository, the `release.yml` signer, and the
tag's ref; an asset the release is about to receive is verified too, and its
record must name the commit it was built from. Those checks are what keep a
re-pushed tag's earlier bytes attributable to a revision of this repository
rather than merely signed by something.

A staged bundle is verified _before_ it is uploaded, not only after. The
post-upload check would catch a bundle whose signature does not hold, but it
would catch it too late: a release asset cannot be replaced,
`gh release upload` has no `--clobber`, and once the release holds a bundle the
staged one is no longer offered, so a bad signature reaching the draft would
wedge that tag permanently rather than fail once. The step therefore asks
`gh attestation verify --bundle` about the staged bundle first. The verifier
hashes the file it is handed and cannot be asked about a name, so the assets
the release already holds are downloaded beside the staged files and both are
asked of every staged bundle: the union is what the release holds once the
upload lands, which is what the bundle's statement names.

The bundle beside the release's assets is checked as a consumer would check it:
`bundles` lists the `.sigstore.json` assets the release holds, the step
downloads and verifies them, and `check-bundle` decodes each DSSE payload and
requires one verified statement to name every asset's name and digest. Coverage
means every asset, not any one of them, so a bundle attached for a different
run's bytes — or a file added to the release by hand — leaves it unattested and
it stays a draft. A release the check refuses is repaired by attaching the
attestation for those exact bytes from the repository's attestation store, not
by re-running: the re-run's own bundle attests its rebuild, which is not what
the release holds.

Coverage is a single statement's claim. Reading a union of statements, whether
across bundles or across the JSON lines one file can hold, would accept a
release whose assets were each covered by a different signature while no signer
named the release: the step therefore verifies each bundle against every asset
it must cover, copies only the bundles that pass into the directory
`check-bundle` reads, and asks coverage of one statement at a time.

### Recovering a bundle from the attestation store

The refusal above names the repair, and the store is the only place it can come
from. `gh attestation download` takes a file rather than a Release asset, so
start from an asset the Release already holds: one download reaches every
bundle the store keeps for that digest, including the run whose statement names
the others. The listing below is filtered to the assets that are artefacts
rather than evidence, which is the same rule `artefact_digests` applies.

```shell
set -euo pipefail
tag=v0.2.0
repo=leynos/stilyagi
work="$(mktemp -d)"
cd "${work}"

gh release view "${tag}" --repo "${repo}" --json assets \
  --jq '.assets[].name | select(endswith(".sigstore.json") | not)' \
  > names.txt

while IFS= read -r name; do
  gh release download "${tag}" --repo "${repo}" --pattern "${name}" --dir "${work}"
done < names.txt

gh attestation download "${work}/$(head -n 1 names.txt)" --repo "${repo}"
```

Every artefact is downloaded, not only the one whose digest is asked about. The
download answers for one digest, but the candidate it yields has to be verified
against all of them, and that loop reads the files from this directory.

The downloader writes `<digest>.jsonl` into the working directory, one bundle
per line, and `--limit` must be raised when the store holds more than its
default of 30. Each line is a candidate on its own, and the name a candidate is
attached under must end in `.sigstore.json`: the check below looks for bundles
by that suffix. The suffix is not cosmetic — it selects the parser, since
`gh attestation verify --bundle` reads a `.jsonl` file one line at a time and a
`.sigstore.json` file as a single JSON document. That is why the download is
split first: a multi-line file renamed whole to `.sigstore.json` is refused as
unparsable rather than read line by line.

```shell
n=0
cat sha256*.jsonl | while IFS= read -r line; do
  n=$((n + 1))
  printf '%s\n' "${line}" > "candidate-${n}.sigstore.json"
done
```

Each candidate is then asked the question the check asks.
`gh attestation verify` answers for one artefact and one bundle, so the
candidate to attach is the one that answers for every asset. Asking the
verifier rather than the store is also what keeps a statement edited by hand
out: only a line whose signature still covers its payload verifies at all.

A rejection does not always mean the candidate misses an asset. The verifier
enforces `https://slsa.dev/provenance/v1` unless told otherwise, and the store
answers with every predicate it holds for that digest, so a release-predicate
line downloaded beside a build-provenance one is refused with
`no attestations found with predicate type: …`. Read that as "not this
candidate" rather than "these bytes are unattested", and let the loop carry on:
the build-provenance line that follows is the one that verifies. Filtering the
download with
`gh attestation download --predicate-type https://slsa.dev/provenance/v1`
avoids the mixed file altogether when only one kind is wanted, though the loop
does not need it.

```shell
for candidate in candidate-*.sigstore.json; do
  covers=yes
  while IFS= read -r name; do
    gh attestation verify "${work}/${name}" \
      --bundle "${candidate}" --repo "${repo}" \
      --signer-workflow "${repo}/.github/workflows/release.yml" \
      --source-ref "refs/tags/${tag}" --deny-self-hosted-runners \
      || { covers=; break; }
  done < names.txt
  if [ -n "${covers}" ]; then
    gh release upload "${tag}" "${candidate}" --repo "${repo}"
    break
  fi
done
```

The next run of the tag downloads that asset again and verifies it before
`check-bundle` reads it, so a line that misses an asset leaves the release a
draft with the check's refusal rather than a published release. When no
candidate verifies against every asset, the store holds no covering statement
for those bytes and the release cannot be published as it stands: re-pushing
the tag produces a statement about the rebuild, which is not a statement about
the bytes the release holds.

### Publishing a release

1. Raise the version in `pyproject.toml` and the workspace `Cargo.toml`, and
   the literal `stilyagi-test-fixtures` requirements in the `stilyagi-ir` and
   `stilyagi-markdown` manifests, to the version being released. Regenerate
   `Cargo.lock`, `uv.lock`, and the maturin wheel-metadata snapshot.
   `tests/test_version_sync.py` fails if any of these disagree.
2. Confirm `make check-fmt`, `make lint`, and `make test` pass on the commit
   that will be tagged. `check-version` refuses a tag whose manifests disagree,
   but it cannot see a broken test suite, and a tag that fails after PyPI has
   taken the artefacts still has to be repaired by re-running it.
3. Create and push the tag. Both the annotation and the push go over SSH:

   ```shell
   git tag -a v0.2.0 -m "Release 0.2.0"
   git push git@github.com:leynos/stilyagi.git v0.2.0
   ```

   A pre-release label such as `v0.2.0-beta1` is a valid tag; the release is
   flagged as a pre-release from the PEP 440 label, and PyPI files the upload
   under that version.
4. Watch the run. It creates the GitHub Release as a draft, publishes to PyPI,
   then verifies both destinations hold identical digests before the release
   becomes public. A run that stops before that leaves a draft, which is
   visible only to a token allowed to write contents.
5. If the run fails, read the failing job and fix the workflow or the scripts
   on `main`. Re-running the _failed run_ does not pick the fix up: GitHub
   re-runs a workflow at the commit and ref it originally ran at, so a fix on
   `main` is invisible to it. Re-push the same tag instead, which starts a new
   run at `main`'s tip:

   ```shell
   git fetch git@github.com:leynos/stilyagi.git main
   git tag -f -a v0.2.0 -m "Release 0.2.0" FETCH_HEAD
   git push --force git@github.com:leynos/stilyagi.git v0.2.0
   ```

   The tag is given `FETCH_HEAD` explicitly because `git tag -f -a NAME`
   without a target tags the current checkout. A maintainer on a stale or
   feature branch would otherwise re-tag the wrong commit, and `check-version`
   does not catch that when the manifests happen to agree.

   Re-pushing is safe precisely because the reconciliation treats whatever is
   already published as canonical; it is also the only route that runs code
   newer than the tag. Do not delete the tag and re-create it under a new
   version unless the published bytes are genuinely wrong: the existing ones
   are canonical, and a new version leaves them on PyPI forever.

The PyPI project page for a version may lag the workflow by a minute or two
after the release job succeeds; that is the index cache, not a failed upload.
`curl https://pypi.org/pypi/stilyagi/json` reports what the index actually
holds.

That cache is also why `publish-release` refuses a name PyPI's index does not
list. The job runs only after `publish-pypi` completed, so every artefact the
run staged has been accepted by PyPI: the upload sent it, or `skip-existing`
skipped it because PyPI already held the name. A name the later index omits is
therefore a cached read that predates those writes, not a new file — on a first
release the pre-upload index was empty and proves nothing. Staging refuses it
rather than filling the gap with the run's rebuild: the rebuild's bytes need
not equal the ones PyPI accepted, and a Release asset cannot be overwritten, so
the mistake would be permanent. The refusal is independent of whether this run
uploaded anything — a run that skipped the upload because the index already
listed everything is precisely the run in which a later stale read has no
upload of its own to explain it. Re-run the tag once the index lists every
distribution.

The rule is asked of every name the release must carry, not only of the names
the Release still lacks. A stale read can omit a name the Release already
holds, and a guard asked about the gap alone stays silent then: the other
artefacts are staged and uploaded, the two destinations fail to agree at the
final comparison, and the upload has already been spent on a Release whose
assets cannot be replaced. Asking about the whole release refuses before
anything is attached, which is the only point at which the run can still be
retried cleanly.

### Settings this pipeline requires

These are one-off repository and PyPI settings. They are not expressed in the
workflow files, so a from-scratch fork must set them up before its first tag.

- **PyPI Trusted Publisher.** On the `stilyagi` project at
  <https://pypi.org/manage/project/stilyagi/settings/publishing/>, add a GitHub
  publisher with owner `leynos`, repository `stilyagi`, workflow `release.yml`,
  and environment `pypi`. The environment name must match the workflow's; a
  mismatch fails the upload with a Trusted Publishing error rather than a
  permission error.
- **GitHub `pypi` environment.** Under repository settings → Environments,
  create `pypi`. Restrict it to the `v*.*.*` tag pattern so an arbitrary branch
  cannot reach the publisher, and add required reviewers if a human gate before
  publishing is wanted. The `publish-pypi` job declares the environment;
  without it, Trusted Publishing rejects the OIDC exchange.
- **Workflow permissions.** The repository must allow GitHub Actions to create
  a token with `id-token: write`, which it does by default unless the
  organization has disabled OIDC. Two jobs ask for it: `attest`, which signs
  the build provenance through the run's OIDC token, and `publish-pypi`, which
  exchanges it for Trusted Publishing credentials.
- **Attestations.** `attest` uses `actions/attest-build-provenance`, which
  needs no secret: it signs through the run's OIDC token and writes a Sigstore
  bundle. That bundle travels inside `release-dist`, and the first run of a tag
  attaches it to the release as an asset, so the proof of which commit and run
  produced a file survives even if the repository's attestation store is pruned.
  `draft-release` and `publish-release` then read the store back with
  `gh attestation verify`, so both declare `attestations: read` beside their
  `contents: write`.

This repository does not adopt cuprum's `release-telemetry` action. Stilyagi
has no telemetry sink of its own, so the release run reports through the
workflow run and its logs, and the provenance bundle is the durable record of
what was published.

## 6. Lint, typecheck, and test workflow

CI runs `make test-doc` rather than `make test` because every other part of
`make test` already runs once per event. The coverage step in `smoke.yml` on a
pull request, and `coverage-main.yml` on a push, run nextest over the workspace
and the whole pytest suite. `make check-fmt` and `make lint`, earlier in the
same job, run the format check and Clippy. No crate declares features, so
`make test`'s `--all-features` selects the same tests as coverage's default.
`make test-doc` runs what is left: the Rust doctests and the Python
`--doctest-modules` pass. `tests/test_suite_runs_once.py` holds these premises,
including the absence of features, whether declared in a `[features]` table or
implied by an optional dependency. A crate that gains a feature fails it,
because `--all-features` would then select tests that coverage does not run. It
also requires the build-tools preflight and `build` to be `test-doc`'s only
prerequisites, since any other would run before the recipe.
`tests/test_make_test_doc_execution.py` runs the target against command shims
and checks the journal. Both doctest passes run, neither unit suite does, and a
failing Rust doctest ends the target before the Python pass.

The Makefile is the canonical workflow entrypoint. `make all` runs the local
commit gates in sequence and is the default target. The current checks are:

- `make all`
- `make fmt`
- `make check-fmt`
- `make markdownlint`
- `make nixie`
- `make lint`
- `make typecheck`
- `make test`
- `make test-doc`

Their responsibilities are:

- `make all`
  - run `make check-fmt`
  - run `make typecheck`
  - run `make lint`
  - run `make test`
  - run `make markdownlint`
  - run `make nixie`
- `make fmt`
  - format Python with Ruff
  - fix import ordering with Ruff
  - format Markdown with `mdformat-all`
  - format Rust with `cargo fmt`
- `make check-fmt`
  - verify Python formatting with Ruff
  - verify Rust formatting with `cargo fmt --check`
- `make markdownlint`
  - lint all Markdown files in the repository
  - enforce en-GB-oxendict (Oxford) spelling over the same files by depending
    on `make spelling`, which runs the gate pinned by the Makefile
    `TYPOS_CONFIG_BUILDER_VERSION` variable through `uv tool run`
- `make nixie`
  - validate Mermaid diagrams in Markdown files with `nixie --renderer merman`
- `make lint`
  - run Ruff 0.16.4 checks through the pinned `RUFF` Makefile command
  - run Interrogate docstring-coverage checks requiring 100% coverage over
    `python/stilyagi`, `tests`, and `scripts`
  - run focused Pylint checks with a pinned Pylint release under CPython 3.14
  - run every `df12-python-lints` v0.3.0 Pylint message under CPython 3.14
    from the `v0.3.0` tag, resolved in `uv.lock` to an immutable commit
  - scan syrupy snapshots under `tests` and `scripts` with `ambrleaks` from
    the same locked development environment and resolved commit under
    CPython 3.14
  - run `cargo doc` for all workspace crates and features with Rustdoc warnings
    denied
  - run `cargo clippy` for all workspace crates, targets, and features with
    warnings denied
  - run Whitaker for all workspace crates, targets, and features with warnings
    denied
  - run `make skylos`, the strict production dead-code check over
    `python/stilyagi`, excluding `tests`, through the installed `df12-skylos`
    command
  - run `make duplication`, which provisions the pinned `nose` detector and
    runs the blocking code-duplication gate over `python/stilyagi` through the
    installed `df12-duplication` command
- `make typecheck`
  - It rebuilds the editable environment when needed.
  - It runs `cargo check` for all workspace crates, targets, and features with
    warnings denied.
  - It runs the pinned `ty` 0.0.74 release through `uv tool run` with
    `--python .venv`, so third-party imports resolve against the project
    environment. It checks `python/stilyagi`, `tests`, `scripts`, and `.github`
    — the same roots
    `make lint` covers, plus the workflow and action YAML that drives them.
- `make test`
  - verify Rust formatting
  - rerun `cargo clippy`
  - run Rust tests with `cargo-nextest` when available, otherwise `cargo test`
  - run Rust doc tests explicitly with Rustdoc warnings denied
  - run Python tests through `.venv/bin/python -m pytest -v -n auto`, which
    spreads the suite over pytest-xdist workers (the coverage lanes in
    `smoke.yml` and `coverage-main.yml` use the same xdist default through
    `generate-coverage`)
  - run the Python docstring examples serially through
    `pytest --doctest-modules`, because they import a few modules and take
    seconds, so worker start-up would cost more than it saves
- `make test-doc`
  - run Rust doc tests with Rustdoc warnings denied
  - run the Python docstring examples through `pytest --doctest-modules`

- `make skylos`
  - run the strict production dead-code scan through `df12-skylos check`
- `make duplication`
  - install the pinned `nose` detector if needed (`df12-duplication install`)
  - run the blocking duplication gate over `python/stilyagi`
- `make duplication-allow`
  - record one reasoned duplication exception in `pyproject.toml`; requires
    `FIRST` and `REASON`, and accepts several `SECOND` keys in one quoted,
    whitespace-separated value
- `make smoke`
  - run `python -m stilyagi.smoke` against the development install
- `make smoke-release`
  - rebuild the release wheel if needed
  - install it into `.venv-release-smoke`
  - run `python -m stilyagi.smoke` from outside the repository tree

The project-backed Python tools run through the pinned Makefile commands so the
repository does not depend on whatever happens to be on the host `PATH`. Ruff
uses `RUFF`, which invokes `uv tool run ruff@$(RUFF_VERSION)` with the 0.16.4
pin. Interrogate and the CPython `df12-python-lints` Pylint pass use the locked
`dev` dependency group. The focused Pylint pass is the exception: it runs the
pinned `pylint==$(PYLINT_VERSION)` through
`uv tool run --managed-python --python 3.14`, outside the project environment.
Both `df12-python-lints` commands use the locked development environment under
CPython 3.14. The dependency is declared with the `v0.3.0` tag and `uv.lock`
resolves that tag to immutable commit
`4cf41736cce2f7ba2778882a5c629c044568a0e5`. These Python tiers run before the
Rust lint tiers, with Interrogate enforcing a 100% docstring-coverage
threshold. Skylos runs after the Rust lint tiers as the final lint step.

The rule-discovery modules hold the two gate exceptions this feature needed,
both recorded in `pyproject.toml`. Their validators `_require_capabilities`,
`_require_fix_mode`, and `_require_preview` are `[tool.skylos.dead_code]` entry
points, because each is called from a post-initialization hook that Skylos does
not follow. The `if TYPE_CHECKING:` prologue in `rule_rendering.py`,
`rule_rendering_json.py`, and the two authored catalogue modules joins the
`[[tool.duplication_gate.allow]]` family: the shared content is a
language-level conditional-import idiom, not behaviour to extract.

### Documentation examples

The documentation style guide requires every fenced example in a user-facing
document to carry a unique `<!-- tested-example: <identifier> -->` marker
immediately before the fence. Tests must load the example from the published
document through a shared loader, so they exercise the text readers receive.
The loader must reject unmarked or unterminated fences, missing identifiers,
and duplicate identifiers. The same loader is intended for integration tests
and behaviour-driven scenarios.

`tests/support/tested_examples.py` is the shared loader for this policy.
`load_tested_examples` reads a Markdown file, returns each marked block by
identifier with its fence language and lines. It rejects a fence with no
preceding marker, a marker that names no block, a marker that immediately
follows another, a duplicate identifier, and an unterminated fence. A fence may
use three or more backticks or tildes, as CommonMark allows. Only a line that
repeats the opening character at least as many times, with nothing else on it,
closes a block, so a nested language-tagged fence or a shorter fence of the
other character stays content. Reaching the end of the file without a closing
fence fails rather than returning truncated text. A block indented inside a
list item is dedented by its fence's indentation.
`tests/test_rule_commands_documented_examples.py` uses it: every
`stilyagi rules` and `stilyagi rule` transcript in the user's guide is parsed
by the real argument parser, and the published unknown-code transcript is
asserted against the command's real output and exit status. The rule-discovery
examples added by roadmap 2.3.2 are therefore executed from the published
document rather than from a copy.

Every fence in `docs/users-guide.md` carries a marker, so adding an unmarked
example there fails test collection rather than passing unexercised.
`tests/test_users_guide_examples.py` consumes every marker the loader returns,
dispatching on the fence language: Python blocks run in a fresh interpreter,
TOML and JSON blocks are parsed, Markdown blocks go through the extractor,
shell lines run as their real invocation with pipelines, redirection, and
standard input, and a recorded log line is compared with the record the tool
emits. Each shell block has a recorded exit-status expectation per command,
including one per pipeline segment, so a command that starts failing cannot
pass as a documented `1` or `2`. A block with no expectation, or a language
with no check, fails rather than passing silently. The two `git apply` lines
accept status `128` because no shipped rule proposes a safe fix, so `--diff`
previews an empty patch and git refuses it; that expectation is recorded with
its reason rather than left open. Because the Python blocks execute, they catch
drift in the API they demonstrate: the IR schema-version assertion in the guide
had gone stale and was corrected when this coverage was added.

The loader covers the documents that call it. A user-facing fence in another
document still needs a marker and a test that loads it before its coverage is
real, and `make test-doc` does not check Markdown fences.

Rust documentation examples should run as doctests whenever they can execute.
Use `no_run` only for examples that genuinely cannot execute, such as snippets
that require external resources, incomplete snippets, or environment-specific
setup. `make test-doc` currently runs the Rust doctests and Python docstring
examples; it does not change the Markdown-example gap above.

### Rust lint baseline

The root `Cargo.toml` workspace lint tables and `clippy.toml` are the
configuration sources of truth, and two different mechanisms consume them. All
eight members inherit the tables through `[lints] workspace = true` in their
own manifests, and every new member must do the same. Clippy reads
`clippy.toml` from the workspace root instead, so the environment-method
restrictions need no per-member stanza and Cargo's lint inheritance does not
carry them. The selected estate baseline is Concordat commit
`2a10f37dca005274c18bc5189a8af901ba09441b`, with explicit consumer additions
`missing_docs_in_private_items` and `missing_assert_message`. Consult the
configuration files for the full inventory.

Fix findings at source. Never add `#[allow]`; retain `#[expect]` only for a
verified macro-expansion artefact or genuinely floating-point arithmetic, with
a narrow scope and a reason. Recognized test bodies may use descriptive
`.expect()` calls. Setup and lookup helpers, including fixtures and BDD setup
steps, remain fallible. A test-related module alone does not establish that
recognition.

Whitaker's experimental `macro_aware_cognitive_complexity` gates cognitive
complexity at `max_complexity = 9`, CodeScene's ceiling; `dylint.toml` opts in
with `[whitaker] experimental = ["macro_aware_cognitive_complexity"]`. Clippy
no longer gates it, because its `cognitive_complexity` scores code after macro
expansion and counts branching a macro generated. Fix a finding by extracting
named helpers, never by raising the threshold. Clippy limits arguments to 4,
function lines to 70, and nesting to 4. The seven environment-method
restrictions in `clippy.toml` require injected readers, stub environments in
tests, and explicit base paths; child-process working directories use
`Command::current_dir`.

`rust-toolchain.toml` pins the nightly and its `clippy`, `rustfmt`,
`rust-analyzer`, `llvm-tools-preview`, and `rustc-codegen-cranelift-preview`
components. Section 5a documents the frontend and linker flags and the scoped
Cranelift exception. `RUSTDOC_FLAGS` defaults to `--cfg docsrs -D warnings`,
`RUSTDOC_FLAGS_EXTRA` is appended after that default, and an environment
`RUSTDOC_FLAGS` replaces the default outright because the Makefile assigns it
with `?=`; the existing documentation and doctest routes retain their workspace
and feature coverage.

### Lint-policy test architecture

`tests/support/lint_policy.py` and `tests/support/cargo_metadata.py` are the
read-only boundary for policy reads of `Cargo.toml`, `clippy.toml` and the
`Makefile`. The split keeps the one reader that leaves the filesystem apart
from the ones that only read files. Most readers take a path and default to the
repository's file: `workspace_lints`, `clippy_restrictions`,
`rustdoc_default_lines`, and `rustdoc_default` (the validated single
`RUSTDOC_FLAGS` assignment). Two do not fit that shape:
`member_inherits_workspace_lints` requires the member manifest path because no
single member is the obvious default, and `lint_level` takes one lint entry
rather than a path. All file access goes through `_read_text` and `_read_toml`,
so an unreadable, undecodable or malformed file, and a structural surprise such
as a non-table restriction, are `ReadingError`s naming the reader and path
rather than an `OSError` or parser traceback.

`tests/support/cargo_metadata.py` holds `member_manifests`, the resolved member
set, which is wider than the `members` patterns. It is the one reader that
leaves the filesystem: it asks Cargo for the set through `MetadataRunner`, a
narrow callable seam whose default runs
`cargo metadata --no-deps --locked --offline`, so discovery compiles nothing,
writes no lockfile and fetches nothing. Reader tests inject a fake outcome;
`test_cargo_resolves_the_workspace_members` and
`test_every_workspace_member_inherits_the_lint_tables` are the two contract
tests that cross the real boundary. A decoding failure at that seam is a
`ReadingError` naming the reader and path, so output that is not valid UTF-8 is
a policy finding rather than a `UnicodeDecodeError`. `workspace_table` is
public in `lint_policy` because member discovery validates the manifest's own
shape before asking Cargo. The selection itself is pure and lives in
`tests/support/cargo_metadata_document.py`, which keeps the command boundary
and the untrusted-document boundary apart. It validates the document before
trusting it: every member ID must be a string listed once, every package record
must be an object with string `id` and `manifest_path` fields, and every member
must name exactly one package record.

Five modules use those readers and prove different things.
`tests/test_lint_policy_contract.py` fails when an entry this repository relies
on is missing, weakened, or loses its reason, when a member stops inheriting
the tables, or when the `RUSTDOC_FLAGS` default stops being conditional,
docsrs-enabled, warning-denying and last-extended.
`tests/test_lint_policy_behaviour.py` compiles four Clippy fixtures in scratch
crates under `target/` — one each for `disallowed_methods`,
`missing_assert_message`, `missing_docs_in_private_items` and `unsafe_code` —
so a table naming a lint that does not exist cannot pass; separate cases cover
the rustc `missing_docs` denial and the rustdoc default and override routes.
The fixture sources and the manifests that copy the workspace tables live in
`tests/support/lint_policy_fixtures.py`; the test module supplies a scratch
base directory unique to the run and removes it afterwards, so two runs in the
same worktree never share a crate. The module reads the workspace tables once,
at `write_workspace_crates`, and passes them to the renderer, so rendering is a
pure function of the tables it is given: a case can inject tables the
repository does not declare today, and a read that fails raises before any
directory is created. `tests/test_lint_policy_make_routes.py` dry-runs
`make lint` against the recording probes and reads the `RUSTDOCFLAGS` the doc
recipe evaluates. `tests/test_lint_policy_readers.py` pins the failure modes of
the TOML and Makefile readers; its undecodable, missing and unreadable cases
run over every public reader, so a new reader without a case is visible in the
parameter list. `tests/test_lint_policy_metadata.py` pins the `cargo metadata`
boundary: the selection examples, every malformed document shape, the
undecodable-output case, and the property case over arbitrary metadata
documents.

The decisions behind this split — the shared readers, the `cargo metadata`
seam, the scratch crates and the unique run directory — are recorded in
[ADR 0013](adrs/adr-0013-prove-the-lint-policy-through-readers-and-fixtures.md).

The route tests pass environment overrides through
`tests.support.build_standard.dry_run(target, tools, *extra, env=...)`. The
helper starts from the inherited environment with the probe directory leading
`PATH`, sets each string value in `env`, and removes each variable whose value
is `None`. The `None` form is not decoration: it neutralizes an ambient
`RUSTDOC_FLAGS` a developer shell may export, so a case can assert the
Makefile's own `?=` default without depending on the shell it runs in.

### Shared workflow parser

Workflow contract tests use `tests/support/workflows.py::load_workflow` to
parse GitHub Actions YAML with PyYAML's `BaseLoader`. This preserves scalar
values as strings, including the `on` key, so tests can inspect workflow
structure without YAML type coercion. The helper accepts only a top-level
mapping and raises `TypeError` with the message
`A workflow must parse to a top-level mapping` for other document shapes.

Both `tests/test_ci_workflow_units.py` and `tests/test_makeutil_ci_contract.py`
reuse this helper instead of maintaining separate workflow parsers.

### 6a. Python linting architecture

ADR 0004 records the accepted Python linting architecture.[^4] The short
version is that Python linting has five tiers:

1. Ruff 0.16.4 runs first through the pinned `RUFF` Makefile command.
2. Interrogate runs second with `--fail-under 100` over `INTERROGATE_TARGETS`,
   which is `python/stilyagi tests scripts`.
3. Pylint runs third through `uv tool run --managed-python --python 3.14` and a
   pinned Pylint release. It runs on CPython rather than PyPy because the tests
   use Python 3.14 syntax that no managed PyPy parses, and a module Pylint
   cannot parse fails the lint.
4. The `df12-python-lints` plugin runs fourth through the locked development
   environment under CPython 3.14, with all v0.3.0 messages enabled from the
   `v0.3.0` tag, which `uv.lock` resolves to immutable commit
   `4cf41736cce2f7ba2778882a5c629c044568a0e5`.
5. `ambrleaks` runs fifth through that same locked CPython 3.14 environment
   and resolved commit, scanning `AMBRLEAKS_TARGETS` (`tests scripts`) for
   unredacted snapshot values.

Interrogate, Pylint, and df12 Pylint run over `PYLINT_TARGETS`
(`python/stilyagi tests scripts`), so they cover the package and its tests as
well as `scripts/`. AmbRleaks reads `AMBRLEAKS_TARGETS` (`tests scripts`) and
therefore covers only the test and script trees, not the shipped package. A
lint tier that skipped `scripts/` would leave the gate's own modules unchecked,
so the gateway covers every Python tree the repository runs rather than only
the shipped package. `ty` reads the same three trees plus `.github` (which
holds no Python files today); the overlap with lint is deliberate, so lint and
type checking read one scope.

`TY_EXTRA_PATHS` adds `scripts/` to the checker's search path. A third-party
package a script declares only in its PEP 723 `# /// script` block is not in
the project environment, so keep such a dependency out of `pyproject.toml` and
give the checker a staging path of its own if a new script needs one.

`make lint` composes two stages. `make lint-clippy` runs the Python tiers above
and then the Rust lint tiers owned by the repository:

1. `cargo doc --workspace --all-features --no-deps` with `RUSTDOCFLAGS` set
   from `RUSTDOC_FLAGS`. That variable defaults to `--cfg docsrs -D warnings`
   and appends `RUSTDOC_FLAGS_EXTRA`; an environment `RUSTDOC_FLAGS` replaces
   the default outright.
2. `cargo clippy --workspace --all-targets --all-features -- -D warnings`
3. `df12-skylos` through its CPython 3.14 tool environment, scanning production
   dead code strictly
4. the blocking `nose` duplication gate through `df12-duplication`

`make lint-whitaker` then runs
`whitaker $(WHITAKER_LIBRARIES) -- --workspace --all-targets --all-features`
with `RUSTFLAGS=-D warnings`.

`lint-whitaker: lint-clippy` is the sequencing guarantee. The prerequisite
makes Make build the Clippy stage before it schedules Whitaker, so even
`make -j lint` cannot start Whitaker while Clippy is still running; the order
does not rely on `.NOTPARALLEL` or on recipe line order. `WHITAKER_LIBRARIES`
defaults to `--all`, which loads all discovered Dylint libraries, while the
package and target scope is the `--workspace --all-targets --all-features`
passed after `--`.

The gate is binding. Whitaker's exit status is the recipe's exit status: there
is no `|| true`, no `-` error prefix, no existence guard, and no masking
pipeline. A Whitaker finding therefore fails `make lint-whitaker`, fails
`make lint`, and fails the CI step that runs `make lint`.
`tests/test_build_standard_recorded_routes.py` proves the propagation with a
controlled failing executable probe, which makes the target exit non-zero.
`WHITAKER_RUST_FLAGS` stays `-D warnings` alone, so the suite still takes none
of the development flags.

The repository root `clippy.toml` owns the Clippy thresholds used by the
workspace, including the four-argument maximum and the low complexity and
function-length ceilings. Those limits apply to production code, unit tests,
integration tests, and PyO3 bridge code because the Makefile runs all-targets,
all-features checks through `cargo clippy`.

Run the full lint gate with:

```bash
make lint
```

Run lint commands sequentially. The repository uses shared build and tool
caches, and the canonical command order is the one encoded in the Makefile.

The Makefile exposes the lint runner through these variables:

Table: Lint runner Makefile variables.

| Variable                       | Default                                                                                                                         | Purpose                                                                    |
| ------------------------------ | ------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------- |
| `UV`                           | first `uv` on `PATH`, falling back to `$(HOME)/.local/bin/uv`                                                                   | Selects the `uv` executable used by Makefile Python commands.              |
| `UV_ENV`                       | `UV_CACHE_DIR=.uv-cache UV_TOOL_DIR=.uv-tools`                                                                                  | Keeps `uv` cache and tool state inside the repository worktree.            |
| `UV_RUN`                       | `$(UV_ENV) $(UV) run --group dev`                                                                                               | Runs commands in the locked development dependency group.                  |
| `RUFF_VERSION`                 | `0.16.4`                                                                                                                        | Pins the Ruff version shared by the Makefile and CI.                       |
| `RUFF`                         | `env $(UV_ENV) $(UV) tool run ruff@$(RUFF_VERSION)`                                                                             | Builds the pinned Ruff command used by formatting and lint gates.          |
| `INTERROGATE`                  | `$(UV_RUN) interrogate`                                                                                                         | Selects the docstring-coverage command used by `make lint`.                |
| `INTERROGATE_TARGETS`          | `python/stilyagi tests scripts`                                                                                                 | Selects the directories checked by Interrogate.                            |
| `INTERROGATE_FLAGS`            | `--fail-under 100`                                                                                                              | Requires complete Python docstring coverage.                               |
| `PYLINT_PYTHON`                | `3.14`                                                                                                                          | Selects the interpreter passed to `uv tool run` for Pylint.                |
| `PYLINT_TARGETS`               | `python/stilyagi tests scripts`                                                                                                 | Selects the directories checked by the Pylint and df12 tiers.              |
| `PYLINT_VERSION`               | `4.0.9`                                                                                                                         | Pins the Pylint release used by the focused Pylint tier.                   |
| `PYLINT`                       | `$(UV_ENV) $(UV) tool run --managed-python --python $(PYLINT_PYTHON) --from 'pylint==$(PYLINT_VERSION)' pylint --load-plugins=` | Builds the focused Pylint command used by `make lint`.                     |
| `DF12_PYTHON`                  | `3.14`                                                                                                                          | Selects CPython for the df12 Pylint and scanner tiers.                     |
| `DF12_PYLINT_MESSAGES`         | all thirteen v0.3.0 message IDs                                                                                                 | Selects the df12 Pylint diagnostics.                                       |
| `DF12_PYLINT`                  | project-backed Pylint with `df12_python_lints` loaded                                                                           | Builds the CPython df12 Pylint command.                                    |
| `AMBRLEAKS`                    | locked `uv run --group dev --python 3.14` environment                                                                           | Builds the snapshot leak scanner command from the locked commit.           |
| `AMBRLEAKS_TARGETS`            | `tests scripts`                                                                                                                 | Selects the directories the snapshot leak scanner reads.                   |
| `DF12_GATES_SHA`               | `56ad71721c3f1f2164ec84b69150582488f1a927`                                                                                      | Pins the df12-python-lints commit that provides both gates.                |
| `SKYLOS`                       | `$(UV_ENV) $(UV) tool run --python 3.14 --from 'df12-python-lints[skylos] @ ...' df12-skylos`                                   | Runs the dead-code gate; the `skylos` extra carries the one Skylos pin.    |
| `DUPLICATION`                  | `$(UV_ENV) $(UV) tool run --from 'df12-python-lints[duplication] @ ...' df12-duplication`                                       | Runs the duplication gate; `[tool.nose] version` is the only detector pin. |
| `TY_VERSION`                   | `0.0.74`                                                                                                                        | Pins the `ty` version shared by the Makefile and CI.                       |
| `TY`                           | `env $(UV_ENV) $(UV) tool run ty@$(TY_VERSION)`                                                                                 | Builds the pinned type-checking command.                                   |
| `TY_EXTRA_PATHS`               | `--extra-search-path scripts`                                                                                                   | Adds the repository scripts to the checker path.                           |
| `TYPOS_CONFIG_BUILDER_VERSION` | `v0.1.3`                                                                                                                        | Pins the spelling gate, and the `typos` binary it runs.                    |
| `TYPOS_CONFIG_BUILDER`         | `$(UV_ENV) $(UV) tool run --python 3.14 --from 'git+...@$(TYPOS_CONFIG_BUILDER_VERSION)' typos-config-builder`                  | Builds the spelling gate command used by `make markdownlint`.              |

Override these variables only for local diagnosis unless the project-wide lint
policy is intentionally changing. For example:

```bash
make lint PYLINT_TARGETS=python/stilyagi
make lint PYLINT_PYTHON=3.14
make lint DF12_PYTHON=3.14
```

The lint policy imported from
[`leynos/episodic`](https://github.com/leynos/episodic) is a policy baseline,
not an automatic upstream subscription. Future Episodic rule changes should be
reviewed deliberately before they are copied into Stilyagi. This branch imports
the current Ruff selector set, deprecated `typing.*` banned API table, and
focused Pylint message allowlist because they match Stilyagi's maintenance
goals: fast first-pass feedback, explicit import discipline, predictable
docstring style, low complexity ceilings, lazy logging, safer subprocess and
file handling, and review pressure on branch-heavy or overgrown functions.

The Python lint configuration lives in `pyproject.toml`:

- `[tool.ruff]`
  - sets the line length, preview mode, and Python target version
- `[tool.ruff.lint]`
  - selects the active Ruff rule families and Ruff 0.16 named rules, including
    `ASYNC`, `D`, and `DOC`
  - ignores only the two pydocstyle conflicts that oppose the chosen style
- `[tool.ruff.lint.per-file-ignores]`
  - allows test-specific assertions and test helper signatures without
    weakening application-code linting
- `[tool.ruff.lint.flake8-import-conventions]`
  - bans broad `from` imports for modules whose aliases are standardized
- `[tool.ruff.lint.flake8-import-conventions.aliases]`
  - records the approved aliases, including `typing as typ`,
    `collections.abc as cabc`, and `datetime as dt`
- `[tool.ruff.lint.flake8-tidy-imports.banned-api]`
  - rejects deprecated `typing.*` generic aliases in favour of modern
    builtins, `collections.abc`, `contextlib`, `collections`, and `re`
- `[tool.ruff.lint.pydocstyle]`
  - keeps NumPy docstring style as the project convention
- `[tool.ruff.lint.pydoclint]`
  - treats concise one-line summaries as complete and requires explicit
    return, yield, and raise contracts for substantive docstrings
- `[tool.ruff.lint.mccabe]`
  - caps cyclomatic complexity at 8
- `[tool.ruff.lint.pylint]`
  - mirrors the strict Ruff-side Pylint compatibility thresholds for
    arguments, boolean expressions, and locals
- `[tool.pylint.main]`
  - sets the Python 3.14 policy baseline, enables recursive directory
    traversal, and caps module length
- `[tool.pylint.design]`
  - sets the focused Pylint design thresholds that complement Ruff
- `[tool.pylint."messages control"]`
  - disables all Pylint messages by default and enables only the explicitly
    selected focused-Pylint diagnostics; `syntax-error` stays enabled, so a
    module Pylint cannot parse fails the lint rather than being skipped

When adding or suppressing lint rules, keep the reason near the configuration
or suppression. The df12 plugin requires each lint or type-check suppression to
include an explanation. Ruff suppressions use named `# ruff: ignore[...]`
directives, while Pylint suppressions use `# pylint: disable=...`; do not use
one tool's suppression syntax to hide the other tool's finding.

### 6b. Skylos dead-code gate

`make lint` runs a blocking Skylos scan after the existing Python and Rust
linters. It analyses dead code only over `python/stilyagi`, excludes `tests`,
and uses the strict configuration in `pyproject.toml`. The `SKYLOS` macro runs
the installed `df12-skylos` command from df12-python-lints under CPython 3.14.
The production roots live in `[tool.df12_skylos]` and the exclusions in
`[tool.skylos]`; CI runs the shared-actions `df12-skylos` action.

Treat every Skylos finding as a candidate for removal until its caller is
verified. Prefer a typed `[tool.skylos.dead_code]` entry-point rule for an
implicit runtime caller. Only when that rule cannot model the boundary, use a
narrow named exception with its verified runtime caller:

```shell
make skylos-allow SYMBOL=registered_handler \
  REASON="Loaded by the plugin registry; verified in the registry contract test"
```

`df12-skylos allow` rejects empty `SYMBOL` or `REASON` values with status 2 and
records the explanation under `[tool.skylos.whitelist.documented]`, holding the
ignored `.pyproject.toml.df12.lock` while it does. `SYMBOL` is required
explicitly so WSL's injected `NAME` variable cannot satisfy the contract.

### 6c. Fallibility in Rust test helpers

Whitaker's `no_expect_outside_tests` and `no_unwrap_or_else_panic` encode a
policy that is easy to misread: **fixture and helper functions are not tests.**
A fixture arranges state, arrangement can fail, and a failure there is a broken
test rather than a test verdict. Clippy's `allow-expect-in-tests` covers a
`#[test]` or `#[rstest]` _body_; it does not cover the helper functions sitting
beside them, and attribute-driven functions (rstest `#[fixture]`, `#[serial]`
tests, and macro-generated step functions) are invisible to the lint because
their attributes are gone by the time it runs.

Resolve a finding in this order.

1. **Propagate.** Change the helper to return `Result` and let the test body
   unwrap. `crates/stilyagi-markdown/src/tests/malformed.rs` shows the shape:
   `document_for` returns `Result<IrDocument, Message>` and each test calls
   `.expect("expected Markdown IR document")` in its own body. Do not convert
   the _test_ to return `Result` — `clippy::panic_in_result_fn` is denied
   workspace-wide, so `assert!` and `assert_eq!` are unavailable there.
2. **Attribute the failure to the caller.** Where a helper legitimately
   asserts, mark it `#[track_caller]` so a failure names the calling test
   instead of the helper. This is what otherwise forces shared assertion shapes
   to become macros. `assert_canonical_json_round_trip` in
   `crates/stilyagi-markdown/src/tests.rs` is the reference: it is a plain
   function, marked `#[track_caller]`, that panics through `match` because the
   no-`expect`-outside-tests policy also applies to it.
3. **Funnel through the one documented boundary.** Some contexts genuinely
   cannot propagate: a `proptest` strategy combinator returns
   `impl Strategy<Value = T>` with nowhere to put an error, and `prop_map`
   closures cannot use `?`. Those use
   [`ExpectValid`](../crates/stilyagi-test-fixtures/src/expect_valid.rs), which
   lives in `stilyagi-test-fixtures` because that crate depends on nothing from
   the extraction crates and so can be consumed from any crate's tests without
   forming a cycle.

```rust,no_run
use proptest::prelude::*;
use stilyagi_test_fixtures::ExpectValid;

fn source_lengths() -> impl Strategy<Value = usize> {
    prop::collection::vec(any::<u8>(), 1..8).prop_map(|bytes| {
        String::from_utf8(bytes)
            .expect_valid("generated source bytes")
            .len()
    })
}
```

The workspace currently has no `ExpectValid` call site: the suppression
generators now build their strategies from character ranges and bounded
vectors, and the fixture readers return `Result`. The trait and this policy
remain in place for the next context that genuinely cannot propagate, because
deleting it would leave that site with only an anonymous panic, which Whitaker's
`no_expect_outside_tests` forbids. The example above shows the shape such a
site must take; it is illustrative and is not present in the tree.

**Scope and re-use policy for `ExpectValid`.** Use it only where an error
cannot be propagated — strategy constructors, `prop_map` closures, fixture
builders used by `proptest!` bodies (including helpers also exercised by
deterministic tests), and shared assertion helpers with no `Result`-compatible
contract. Mark the latter `#[track_caller]` so their failures name the calling
test. Do not reach for it to avoid threading a `Result` through an ordinary
fixture; step 1 governs there. Its methods are `#[track_caller]`, so failures
report the fixture that is wrong.

What not to do: do not scatter bespoke `match { Err(error) => panic!(…) }`
helpers or divergent `let`-`else` blocks through test modules. They satisfy the
lint while reproducing the problem it exists to surface — an unnamed panic
boundary per call site. One named, documented boundary is auditable; twenty
anonymous ones are not.

One crate additionally defines `must_ok!` and `must_some!` macros
(`crates/stilyagi-pyext/src/bridge_bdd.rs`). Those remain correct _inside_ a
test body, where a macro expands in place and the panic is the test verdict.
They are no longer duplicated: the Markdown copy went away when that module's
helpers became fallible and the canonical-JSON round trip became one shared
caller-tracked assertion.

### 6d. Spelling gate

Run `make spelling` to enforce en-GB-oxendict (Oxford) spelling over every
tracked file: source, configuration, workflows and Markdown prose alike, as
required by the [documentation style guide](documentation-style-guide.md). The
gate uses `--scope all` rather than the builder's Markdown-only default, so
identifiers, comments and code documentation are checked together with prose; a
Markdown-only scope would leave the code symbols this repository's style
requires unchecked. `make markdownlint` depends on the target, and CI runs
`make spelling` directly. The single gate command regenerates `typos.toml`,
runs the pinned [`typos`](https://github.com/crate-ci/typos) binary, and
enforces the shared phrase corrections that `typos` cannot express.

The generated configuration lives in the repository-root `typos.toml` and works
in three layers:

1. The `en-gb` locale corrects American spellings of common words, preferring
   British forms such as _colour_ and _behaviour_.
2. The estate-wide shared dictionary published by
   `leynos/typos-config-builder` restores Oxford spelling, which the locale
   alone would not enforce. Identity entries accept `-ize` inflections that the
   locale would otherwise "correct" to `-ise`, while `-ise` entries are
   corrected to `-ize`. Stems taking `-yse` (`analyse`, `paralyse`) remain with
   the locale, which already enforces them.
3. `typos.local.toml` adds only Stilyagi-specific accepted words and narrow
   exemptions. External names keep their upstream spelling (`mold`, the pinned
   linker; `CARGO_TERM_COLOR`; a GitHub event name inside a workflow's `types`
   list), a workflow comment quotes a commit SHA, and a test fixture contains
   Latin-1 bytes rather than prose. `tests/fixtures` holds deliberately
   malformed input, and `docs/execplans` holds dated records that quote the
   misspellings, identifiers and commit SHAs under discussion; both are
   excluded rather than rewritten.

Because `typos.toml` is rewritten from the live shared dictionary and the local
overlay on every run, never edit its entries by hand and never check it for
drift in continuous integration. The gate conditionally refreshes
`.typos-oxendict-base.toml` before rendering. The cached dictionary and its
`.typos-oxendict-base.json` freshness metadata are untracked. A newer valid
local cache is not overwritten by an older source, and a populated cache
supports offline runs.

### Markdown lint scope and the `.git` exclusion

`make markdownlint` and CI lint the same set of files by different routes, so
both exclude version-control metadata explicitly. CI runs
`DavidAnson/markdownlint-cli2-action` with `globs: '**/*.md'` from the
repository root; `make markdownlint` builds its file list with `find` into
`MD_FILES_FIND`. A checkout has a real `.git` directory for either to descend
into, and GitHub materializes every remote branch as
`refs/remotes/origin/<name>`. A branch whose name ends in `.md` therefore
appears there as a file matching the glob, and the linter reads the ref's hex
object name as Markdown, failing on MD010, MD013 and MD041.

Both halves are required. `.markdownlint-cli2.jsonc` carries `.git/**` in its
`ignores` array, which is what protects the CI action, since the action applies
the configured ignores to the files its glob matched. `MD_FILES_FIND` carries
`-not -path './.git/*'`, because `find` applies no such filtering of its own,
so the `make markdownlint` and `make nixie` targets would lose the guard if the
config entry were ever dropped. `nixie` shares the variable, so the CI "Mermaid
lint" step is covered by the same line.

Two contracts pin this, and each fails when its half of the fix is reverted:
`tests/test_markdown_baseline_contract.py` names the mechanism and asserts the
ignores entry, and `tests/test_build_spine_units.py` asserts the `find`
exclusion. Add a new generated tree to both lists rather than to one.

The failure is invisible in a linked worktree: its `.git` is a file pointing at
a shared bare repository, so no local glob can descend into it. Reproducing it
needs a normal clone, or an explicit check that the config and the `find` list
name `.git`.

Spelling policy has two maintainer-facing homes:

- Generic Oxford stems, accepted terms, and phrase corrections belong in the
  shared dictionary in `leynos/typos-config-builder`. Do not add genuinely
  `-ise`-only words (`advise`, `revise`, `exercise`, `supervise`).
- Stilyagi-only accepted words, ignore patterns, and file exclusions belong in
  `typos.local.toml`. Keep exceptions narrow: quoted APIs retain upstream
  spelling and should normally be put in backticks rather than added as
  word-level exceptions.

The phrase pass enforces shared multi-word corrections that `typos` cannot
represent after tokenizing a hyphenated phrase. Fix its findings by hand; the
gate reports the file, line, and replacement. Review any automated rewrite
before committing, because spelling corrections must not touch code samples,
API names, or quoted material.

The gate ships as the `typos-config-builder` command, pinned by the Makefile's
`TYPOS_CONFIG_BUILDER_VERSION` variable and run in an isolated Python 3.14
environment. Bump that variable to adopt a newer release.

### 6e. Tool version alignment between the Makefile and CI

The Makefile and `.github/workflows/smoke.yml` must resolve identical lint tool
versions. The repository uses workflow-level pins and Makefile commands:

- Ruff is pinned by the Makefile's `RUFF_VERSION` variable and the workflow's
  `RUFF_VERSION` environment variable. The `RUFF` command invokes
  `uv tool run ruff@$(RUFF_VERSION)` in both cases. Interrogate is pinned in the
  `pyproject.toml` `dev` dependency group and runs through
  `uv run --group dev`; CI must not install it separately.
- `ty` is pinned by the Makefile's `TY_VERSION` variable and the workflow's
  `TY_VERSION` environment variable. The `TY` command invokes
  `uv tool run ty@$(TY_VERSION)`.
- The spelling gate is pinned once in the Makefile
  `TYPOS_CONFIG_BUILDER_VERSION` variable and run through `uv tool run`. That
  release also fixes the `typos` binary version it invokes, so `typos` needs no
  separate pin. CI inherits both by calling `make markdownlint`.

When bumping any of these versions, update the corresponding Makefile and
workflow-level pin (or the dependency-group pin for Interrogate), refresh
`uv.lock` where relevant, and rerun the affected gates.

### 6f. Workflow pins and Dependabot

Dependabot owns the upgrade of GitHub Actions and reusable workflows, including
calls into `leynos/shared-actions`. Contract tests that assert a caller's exact
commit SHA create a lockstep dependency: every time Dependabot opens a bump PR,
the test fails until a human edits the pinned constant to match. That defeats
the purpose of automated dependency updates and turns a routine bump into a
manual chore.

Contract tests may still verify the _shape_ of a reusable-workflow caller. They
must not verify the specific SHA value.

- Do assert the workflow references the correct reusable workflow path.
- Do assert the ref is pinned to a full 40-character commit SHA, not a
  mutable branch such as `main` or `rolling`.
- Do assert the expected `on:` triggers, least-privilege `permissions:`, and
  the inputs the caller relies on.
- Do not hard-code the current SHA value as an expected string. Match it with
  a pattern instead.
- Do not fail a test purely because Dependabot bumped the pinned SHA.

```python
import re

SHA_RE = re.compile(r"^[0-9a-f]{40}$")


def test_uses_pinned_full_sha(caller_step):
    ref = caller_step["uses"].split("@")[-1]
    assert SHA_RE.match(ref), f"expected a 40-hex commit SHA, got {ref!r}"
```

If a workflow's behaviour genuinely depends on a feature only present from a
particular commit onwards, express that as a comment or a changelog note, not
as a test assertion on the SHA string.

### 6f-ter. The Concordat declaration and Dependabot dependency families

`.concordat` at the repository root declares `language.rust.surfaces`, the
Cargo manifests the estate's Rust rules may govern. The list holds the
workspace root and every member crate. It is what the
`dependency-family-contracts` rule needs before it can read a nested manifest.
At Concordat `2a10f37`, the revision a Rust refresh audit ran, the rule without
a declaration read the root `Cargo.toml` only and reported DF-006 indeterminate
for any nested manifest that declared a package some recorded relationship
named. That was the finding on `sha2` in `crates/stilyagi-ir` and `pyo3` in
`crates/stilyagi-pyext`. A later Concordat reaches a workspace's members
through the root manifest, so the fallback no longer needs the declaration;
what the declaration still does is make the facts readable without depending on
that fallback, and leave a manifest outside the workspace unable to slip past.

The schema is Concordat's, and it accepts `path` plus an optional `role` of
`workspace` or `crate`. There is no `language.python.surfaces`: the rule reads
the root `pyproject.toml` and every nested one against the lock beside it, so a
Python project needs no declaration. Do not invent a key an audit ignores.

Declaring a member crate that has no `[profile]` table does not subject it to
the development-build, footprint, or Makefile rules. Concordat stamps every
resolved surface with `build_root` — true for the root manifest, and for
another only when it declares a profile — and those rules judge build roots
alone. Every surface stays in the resolution, so the dependency-family
collector still reads them all.

`tests/test_concordat_surfaces.py` holds the declaration to the manifests Cargo
actually builds: the `members` globs less `exclude`, plus every crate reached
transitively through an in-workspace path dependency. A crate reached only that
way is built just as a globbed one is, so it needs a declaration too. A literal
`members` entry survives an `exclude` that names it, because Cargo subtracts
the exclusions from what the globs produce, and its path dependencies are
followed like any other member's; `./vendor` and `vendor/` name the same
excluded directory.

Adding a crate under `crates/` therefore means adding one declaration entry,
and forgetting it fails the suite rather than letting the crate escape the
audit. The contract also refuses an undeclared block, an empty list, a path
that does not exist, a path the workspace does not build, and a role the schema
would reject. `tests/test_concordat_readers.py`,
`tests/test_concordat_workspace.py`, `tests/test_concordat_path_members.py` and
`tests/test_concordat_audit_target.py` drive the same readers over constructed
texts, workspaces and the `make` target, because this repository exercises one
path through each and cannot tell it from a broken one.
`tests/test_concordat_workspace_properties.py` holds the workspace reading to
an independent model of Cargo's rules over drawn workspaces — literal members,
globs, `exclude` spellings and path-dependency chains — so combinations not
listed in the named tests are covered too.

#### The Concordat and Dependabot readers

The contracts, like the workflow readers in section 6g, are split so that
validation is shared and each filesystem boundary is narrow:

- `concordat_documents.py` is the shared text layer: `read_text` is the
  filesystem access, and `parse_yaml`, `mapping`, `sequence` and `strings`
  validate decoded documents, raising `ReadingError` with the file named.
- `concordat_manifest.py` parses the `.concordat` declaration through
  `read_declared_surfaces`.
- `concordat_dependencies.py` reads one Cargo manifest's dependency tables,
  including inherited and target-specific path dependencies, and owns the
  manifest read through `parse_manifest`.
- `concordat_workspace.py` owns the workspace glob and path-dependency
  traversal (`workspace_member_manifests`), through the filesystem only for the
  workspace root's `Cargo.toml` and the crate manifests it resolves.
- `concordat_workspace_model.py` draws generated workspaces and computes the
  independent model of Cargo's member rules that
  `tests/test_concordat_workspace_properties.py` compares the reading against;
  it writes the drawn tree and never calls the production reading.
- `concordat_declarations.py` composes the readers to answer `declares`.
- `dependabot_config.py` reads `.github/dependabot.yml` into `updates` entries
  and supplies `glob_match`, whose shape
  `tests/test_dependabot_pattern_properties.py` pins with Hypothesis.
- `dependabot_groups.py` reads one entry's groups, patterns, excludes and
  ignore rules, and answers which group takes a member first.
- `dependabot_group_admission.py` reads a group's `update-types` and
  `applies-to` admission fields; `tests/test_dependabot_group_admission.py`
  covers the omitted default and both explicit `applies-to` values.

`.github/dependabot.yml` supplies the protection the same rule judges. Two
recorded relationships apply to this repository:

- `maturin-pyo3` (a tuple) is repaired by joining both members to one
  `maturin-pyo3` multi-ecosystem group. Dependabot raises one pull request for
  the group, so one CI run builds the pair together. The group's own schedule
  supplies the cadence; each member's group entry carries the `patterns`, and
  the plain entry for the same ecosystem carries an `ignore` of that member so
  it is handled once. An exact pin is not a ceiling — it is the thing a version
  update replaces — which is why the pin alone never satisfied DF-002.
- `pytest-pytest-bdd` (a tuple) is protected by the explicit
  `pytest-bdd>=9.0.0,<10.0.0` ceiling, which the rule accepts, so it needs no
  group.

`tests/test_dependency_family_contracts.py` asserts that arrangement in the
rule's own terms: one group entry per member, that entry not also ignoring it,
the plain entry ignoring it, and the group defined and scheduled.
`tests/test_dependency_family_first_match.py` asserts the ordering, which the
rule reads as "first group wins": the narrow groups precede the catch-all, and
the same group takes every member of a family.
`tests/test_dependabot_pattern_contracts.py` pins the pattern reading that
decides both — `*` is the only wildcard, every other character including `?` is
literal, matching is case-insensitive, and a group's `exclude-patterns` are
applied before a member is credited to it.
`tests/test_dependabot_group_admission.py` pins the group's admission fields:
`update-types` is a list, while `applies-to` is a scalar naming
`version-updates` or `security-updates` and defaulting to the former.

`make concordat-audit` runs the dependency-family rule when the `concordat`
command is installed. It is not part of `make lint`: Concordat is not a
repository dependency, and a gate that silently skipped when it was absent
would report compliance it had not established. The target fails with
`concordat-not-installed` rather than passing when the command is missing. To
run one package directly:

```shell
concordat artefact rule run dependency-family-contracts --repo . --format json
```

The `rust-toolchain` entry stays weekly, which `dependabot-update-shape`
(DB-005) reports. That predates the declaration and is deliberate: a
Thursday-dated nightly is published weekly, so a weekly check keeps pace with
it. The entry carries no cooldown, and the cadence is not a substitute for one:
a cadence sets _when_ Dependabot looks, a cooldown sets the minimum release age.

### 6f-bis. Whitaker in continuous integration

`.github/workflows/smoke.yml` provisions Whitaker through the shared
`leynos/shared-actions/.github/actions/install-whitaker` action, pinned to full
SHA `0eabb6bc07148981de5da395e30cd78d83f5c7c2` (shared-actions commit
`0eabb6bc`, which pins whitaker-installer 0.2.12), and passing only
`cranelift: true`. The action owns the installer version, the digest-verified
download, the cache and the `--no-source-fallback` rule, so the workflow
carries no install script, no suite pin, no source-build fallback and no
`WHITAKER_INSTALLER_VERSION` variable. The local requirement is unchanged:
`make lint` still expects `whitaker` on `PATH` and reaches it through the
`lint-whitaker` stage.

The `cranelift: true` input predates the development build standard. The
repository's configuration selects no codegen backend (see "Why Cranelift is
not part of the standard" in section 5a), so the build standard does not
require the input; it stays as the Whitaker provisioning policy has it. The
`make lint-whitaker` recipe gives Whitaker `RUSTFLAGS="-D warnings"`
(`WHITAKER_RUST_FLAGS`) alone, a known boundary with none of the development
flags; `WHITAKER_LIBRARIES` defaults to `--all`, which loads all discovered
Dylint libraries, while the package and target scope is the
`--workspace --all-targets --all-features` passed after `--`. Whitaker's
installer-managed toolchain is independent of the pin in `rust-toolchain.toml`.

`tests/test_ci_workflow_units.py` asserts the step uses the action at a full
commit hash with no script and only the `cranelift` input. The concordat QG-002
rule accepts the pin because the action directory is content-identical to the
reviewed revision.

### 6g. CodeScene coverage belongs to main

`coverage-main.yml` is the only workflow in this repository that runs a
CodeScene action. It runs on pushes to main and on manual dispatch, it
generates ratcheted coverage, and it uploads with `mode: upload`. No workflow
serving pull requests names a CodeScene action, invokes `cs-coverage`, or puts
`CS_ACCESS_TOKEN` in reach of any process.

**The environment is a deployment boundary, not a naming convention.** The
publisher job declares `environment: codescene`, and that environment carries a
`branch_policy` protection rule whose only custom branch policy is `main`.
GitHub refuses a run of that job on any other ref before its first step, so a
dispatch aimed at a feature branch is stopped there rather than merely finding
the secret absent. No pull-request-reachable workflow declares the environment,
transitively through `workflow_call`. `tests/test_cv005_publisher_contract.py`
holds both halves: exactly one job in the tree declares it, that job is the
publisher, and the publisher serves no pull request.

This is the estate rule `main-owned-codescene-coverage`, and it is a policy
rather than a gap. A pull request from a fork cannot read the repository's
secrets, so a changed-line check on that lane was a silent skip for exactly the
contributions least likely to have been measured already. On a branch it put a
second tool on the critical path, and when that tool's CLI stopped parsing
cobertura it failed every pull request in six repositories for two days over a
defect in none of them.

What a pull-request lane keeps is the ratchet. `smoke.yml` runs
`generate-coverage` with `with-ratchet: 'true'`, comparing against the baseline
`coverage-main.yml` writes, and that applies the same "do not go backwards"
gate from the repository's own history with no token and no second tool.

**The two selections have to match.** The ratchet compares this commit's report
against that baseline, so the inputs deciding _what_ is measured — the output
path, the format, the runner, the Python source scope and the feature set —
must agree between the two lanes. A difference there makes the comparison
report the difference between two builds rather than between two commits, and
it does so silently. Only inputs that decide where a report or the baseline
_goes_ may differ, and each lane's own publisher duty is why:
`publish-artefact` is `'false'` on the pull-request lane because the publisher
owns the artefact and two uploads of one name from two lanes race;
`publish-baseline: never` and `baseline-artefact-name` are the publisher's,
because its cache store is not the one the pull-request lanes read.
`tests/test_suite_runs_once.py` holds the rule: it reads both lanes' `with:`
blocks, requires an identical `python-source` of `python/stilyagi` on each, and
compares every other input across the lanes, naming the ones that differ.

**The Python scope is part of that selection.** Both lanes pass
`python-source: python/stilyagi`, which SlipCover receives as one `--source`
argument. Without it SlipCover measures every file it imports, `tests/`
included, and the df12 lint's multi-line assertion messages then count as
uncovered lines: a message line never executes unless its assertion fails. A
pull request that adds tests and touches no product code therefore lowered the
measured total, and the ratchet read that as a regression in the product (#136
measured 91.72% against a 93.08% baseline for exactly that reason, and passed
only once it added product-path tests). Scoping the measurement to the package
makes the figure move with the package.

**A scope change moves the baseline once.** Test lines stop counting when the
scope narrows, so the denominator changes and the first report measured under
the new scope is not comparable with the baseline written under the old one.
The first successful push-triggered `coverage-main.yml` run on `main` after the
change writes the new baseline; a pull request measured before that run still
compares against the old, wider one, and a pull request measured after it has
the narrower baseline to fall from.

**Only a push refreshes the baseline, so a dispatch cannot recover it.** A
merge that lands through the automerge workflow's `GITHUB_TOKEN` fires no push
event, and at shared-actions `6f53870b` the hand-over step that feeds
`publish-coverage-baseline` runs only when `github.event_name == 'push'` and
the ref is `refs/heads/main`. A `workflow_dispatch` therefore measures and
uploads coverage but hands over no figure, and the baseline keeps its previous
value. Recovery needs a successful push-triggered run; a dispatch regenerates
and uploads a report, and nothing more. When an automerged change leaves the
baseline stale, the remedy is the next push to `main`, not a dispatch. The
repository documents no way to reset a baseline, so a scope change is announced
in the pull request that makes it and settled by that first push.

**The runner is part of that selection.** Both lanes pin the same
`generate-coverage` action commit, and at shared-actions `6f53870b` that
action's `scripts/install_cargo_nextest.py` declares
`CARGO_NEXTEST_VERSION = "0.9.145"` and reuses a preinstalled `cargo-nextest`
rather than installing its own. `smoke.yml` therefore preinstalls exactly
`cargo-nextest@0.9.145`, and `coverage-main.yml` preinstalls none so the action
installs the same version for the baseline. These are one rule, not two: a lane
on `0.9.138` and a baseline on `0.9.145` run different test binaries, and the
ratchet then compares two builds. Re-read the action's constant whenever the
shared-actions pin moves. `tests/test_cv005_publisher_contract.py` records the
expected version beside the pin and fails when the lane preinstall disagrees,
so a bump that changes the constant has to update both deliberately.

**Type-only blocks are not part of the denominator.** slipcover runs with
`--branch`, so it records a line for every executable line it instruments. An
`if TYPE_CHECKING:` guard and the imports beneath it never run, so those lines
are a permanent miss in every module that follows the typing convention. A
change that adds many modules accumulates those misses faster than tests can
cover real code, and the ratchet then fails on lines no test can reach. Mark
the guard `# pragma: no cover - typing only`, as `tests/conftest.py` does;
slipcover honours the pragma on an `if` line by excluding the whole block from
the report. The pragma states that the block is unreachable by construction,
which is why it is applied only to the guard and never to ordinary code that
merely happens to be untested. Adding real tests is the remedy for a genuine
gap; the pragma is not a substitute for one.

**No checksum input.** `installer-checksum` is rejected outright when non-empty
from the pinned action onwards, and `archive-checksum` is not a rename of it:
it digests the action's CLI manifest archive, while the `CODESCENE_CLI_SHA256`
repository variable holds the installer script's digest. Carrying the old value
across under the new name fails every run. The action pins the CLI through its
own manifest now, which is what that variable was standing in for. The variable
is unreferenced and no workflow refreshes it, so it can be removed from the
repository's settings. There is no `get-codescene-sha.yml` here to delete;
repositories that have one retire it with the same change.

**The publisher is guarded on the ref, not only on the token.**
`workflow_dispatch` is on that workflow deliberately, because an automerged
change to main fires no push event and can only be measured on demand. A
dispatch can be aimed at any branch, and the upload carries no ref, so
CodeScene cannot tell that what arrived was not the trunk. Without
`github.ref == 'refs/heads/main'` beside the token check, one dispatch from a
feature branch replaces the baseline every pull request ratchets against, and
nothing reports it.

The shared contract library holds that guard as one `&&` term and refuses any
`||`, because a substring match passes `... && ref == main || dispatch`, which
makes every conjunct optional so a dispatch from any branch uploads.

**The token stays out of every `env`.** A `Check CodeScene token` step (id
`codescene-token`) runs exactly
`echo "available=${{ secrets.CS_ACCESS_TOKEN != '' }}" >> "$GITHUB_OUTPUT"`,
with no `if:` and no `env`. GitHub evaluates the expression before the shell
starts, so the command writes a literal `true` or `false` and the token enters
no process. The upload's condition reads
`steps.codescene-token.outputs.available == 'true'` beside the ref guard, and
the upload takes `access-token: ${{ secrets.CS_ACCESS_TOKEN }}` directly. The
upload is a composite action, and a composite action's nested steps inherit the
calling step's environment, so a token bound in the step's `env` reached every
one of them. The library holds the shape. Its positive half requires the token
to be named exactly in the check's command and the upload's input, because
deleting the token would otherwise pass for keeping it out of an `env` while
the upload skipped forever.

**Those names are canonical.** The shared checker finds the check step through
whatever id the upload guard reads, so it accepts an older spelling such as
`codescene_token`. This repository keeps one spelling, name
`Check CodeScene token` and id `codescene-token`, because the guard, this
document and any future audit then all name the same thing.
`tests/test_cv005_publisher_contract.py` holds the exact name, id and command,
and requires the check step to declare nothing but `name`, `id` and `run`, so
an added `env:` or `if:` fails rather than slipping past a substring match.

**And it runs one at a time.** The baseline is a single value with a single
writer, so two publisher runs racing would decide it by which finished last.
The workflow declares the estate's canonical concurrency block:

```yaml
concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: false
```

Keying on the ref alone keeps every run for main in one queue, and naming the
group after the workflow keeps a rename from needing a matching edit here. A
job-level `concurrency` block would be a second queue governing the same
upload, so no job declares one. `cancel-in-progress` is the literal `false`: a
cancelled run abandons both its upload and its baseline write, while a queued
one publishes later and the later push still wins because it runs last.

That queue is ordered by when runs reach it, not by commit time. It does not
make a manual dispatch of an older commit monotonic: dispatch that commit after
a newer one has published and the older coverage becomes the baseline. The
guarantee is that concurrently triggered runs for main serialize, not that the
baseline can never move backwards through history.

**What the baseline means until the token is present.** The token step publishes
`available=false` when no secret is configured, and the upload is skipped, but
`generate-coverage` still ran with `with-ratchet: 'true'`: the comparison
against the baseline is still enforced, and a regression still fails the run.
The ratchet is the gate; the upload is the record. The first eligible `main`
push after this shape merges, whether a push or a dispatch aimed at main and
with the secret present, is the first real upload and baseline write under the
corrected guard. No pre-merge test establishes that runtime behaviour; it is
observable only in that run. A run made while the secret or the environment was
still being provisioned skipped the upload, not the ratchet.

`make test-workflow-contracts` holds all of this by running
`cv005-contracts check`, the shared contract library in `leynos/shared-actions`
(`packages/cv005-contracts`), from a full commit named by `CV005_CONTRACTS_REF`
in the Makefile; the smoke workflow runs it as its own step. A fix to the rules
is therefore a pin bump. The target needs `uv`, which fetches the Python 3.13
the library runs under. The repository's only parameter is `repository` in
`.github/cv005.toml`. The library's own suite proves each rule refuses the
shape it exists to refuse, so this repository keeps no copy of the readers or
the refusal cases. Two things about its reading are worth knowing before
changing the workflows.

The publisher is "pushes to main **and serves no pull request**". Both halves
are load-bearing: `smoke.yml` declares `pull_request` and
`push: branches: [main]` together, so a predicate reading only the push makes
that one file simultaneously required to upload and forbidden from uploading,
and the contract contradicts itself rather than failing.

And the trigger reader looks under both `"on"` and the boolean `True`. YAML 1.1
resolves an unquoted `on:` to a boolean, so a loader that resolves scalars keys
every workflow in this estate under `True` and none under `on`. Every rule in
the library derives its subject from the triggers, so a reader finding nothing
makes all of them pass over an empty set: not an error, and not a report of
zero, but a report of compliance. `load_workflow` uses `yaml.BaseLoader` and
keeps the string, and the reader covers both, so neither choice can empty the
contract quietly.

#### The workflow readers

The contracts read through `tests/support`, split so that one module owns the
filesystem and everything else is pure over supplied text or documents:

- `workflows.py` parses and reads one document. `load_workflow` uses a
  `yaml.BaseLoader` subclass that keeps every scalar a string and refuses a
  mapping declaring one key twice: PyYAML otherwise keeps the last value
  silently, so a job declaring `runs-on` twice would read as the half GitHub
  may not run. `WorkflowDocument` is keyed `str | bool` because a resolving
  loader keys `on:` under `True`; `triggers` reads both and accepts the
  mapping, list and bare-string forms. `pushes_to_main` answers every filter
  form and fails closed on one it does not recognize. `workflow_jobs` and
  `workflow_steps` drop a fragment that is not a mapping rather than refuse the
  document.
- `workflow_files.py` is the only filesystem access. `read_workflows`,
  `read_workflow_texts` and `read_text` take the path to read rather than
  finding one, so a test can point them at a fixture tree.
- `markdownlint_config.py` reads `.markdownlint-cli2.jsonc`: the JSONC comment
  stripper and `configured_ignores` are pure over text, and
  `read_configured_ignores` reaches the file through `read_text`.

Failures are structured. Every helper raises a `SupportError` carrying
`reader`, the reading that failed. `ReadingError` adds `path` and is raised for
a file that cannot be read or parsed; `WorkflowReadingError` is its workflow
form, also raised when a reading finds nothing it must have found, because
every rule built on these readings is a refusal and a refusal over an empty set
is satisfied by any repository at all. A test catching `ReadingError` covers
both.

**One contract compares the coverage lanes' inputs.** `_coverage_inputs()` in
`tests/test_suite_runs_once.py` returns each lane's measuring coverage step,
keyed by workflow file, skipping the build-only step that measures nothing.
`test_coverage_lanes_measure_the_same_scope` then requires both lanes to carry
the same `python-source`, that its every comma-separated entry names a
directory under the repository root, and that every other input agrees across
the lanes. `LANE_SPECIFIC_INPUTS` names the exceptions: `publish-artefact`,
`publish-baseline` and `baseline-artefact-name`, which decide where a report or
the baseline goes rather than what is measured.
`test_every_coverage_lane_is_named` refuses a workflow that invokes the
coverage action but is absent from `COVERAGE_LANES`, so a third lane cannot
arrive unmeasured by the parity rule.

**The pull-request lane is a closure, not a trigger list.** A workflow
declaring only `workflow_call` runs on a pull request when a pull-request
workflow calls it, and `secrets: inherit` hands it the token, so every
pull-request clause (the action, the command, the secret and the host) runs
over the pull-request workflows and everything they call, transitively. A call
is recognized by shape rather than by a list of prefixes: a leading `./` is
stripped, and the remainder must be a file directly under `.github/workflows/`.
The library's suite holds a `workflow_call` probe that curls the CodeScene API
with an inherited token, and asserts that the secret clause and the host clause
both catch it. The host clause reads every value in each parsed workflow rather
than a list of expected places, because a URL reaches a step through the
workflow's, the job's or the step's `env`, a step's inputs, or a
reusable-workflow call's `with`; comments are not read, because the parser
discards them.

The step reading is also driven by Hypothesis in
`tests/test_workflow_reader_properties.py`, over generated workflows of any
number of jobs and steps with malformed fragments among them.

Per section 6f, none of those tests names a pin's SHA. They assert the shape,
that both coverage lanes name the _same_ commit, and that the Markdown linter
is not pinned to the one annotated tag object this repository is known to have
used. A Dependabot bump that moves both lanes together stays green.

### 6h. Docstring examples are executed

`make test` runs the Python suite, then runs `pytest --doctest-modules` over
`PY_DOCTEST_PATHS`: the library under `python/stilyagi` and the test support
package under `tests/support`. Both document helpers with `Examples` sections,
and an example nothing runs is prose that can quietly stop being true.

Wiring the flag found five examples in that state. Two in `discovery` were
written against whatever Markdown happened to sit in the working tree, so the
module example claimed a single `docs/guide.md` while the repository holds
fifty-odd documents, and the function example indexed an empty list for a
`notes.md` that does not exist. Both now build their input in a temporary
directory and are true wherever they run. Two more were escaping mistakes
inside raw docstrings: the renderer example expected a literal backslash-n in a
repr, and the workflow loader example passed YAML whose newlines were two
characters rather than one, so it raised instead of parsing. The fifth echoed a
whole extracted document from inside a `try` block. All five were corrected in
the docstring; none needed a code change, and only the pre-existing `+SKIP` on
the command-line entry point remains inert.

The doctest pass collects twenty items, of which nineteen run and one is that
`+SKIP`. The ordinary pass moves from 336 items to 340, which is the four
contracts below.

`tests/test_doctest_collection.py` keeps the list honest. It asserts that the
recipe actually hands `PY_DOCTEST_PATHS` to `--doctest-modules`, because a
variable nobody passes is inert; it sweeps the two directories for modules
containing `>>>` and fails when one is not covered; it fails when the list
names a path that is gone, since that ends the whole lane rather than
collecting less; and it pins the sweep itself, because the two contracts above
are both satisfied by a discovery that returns nothing.

Seven mutations are caught. Four belong to those contracts: a swept directory
dropped from the list, the flag unwired from the recipe, a named path
misspelled, and the sweep narrowed to a suffix no file uses. Three belong to
`test_makefile_recipes.py`, which reads the two invocations and the `&&` that
joins them as one contiguous fragment rather than as separate lines: deleting
the doctest command fails it, chaining the two with `;` fails it, and so does
slipping a line between them. That last one is why adjacency is asserted at
all. Two membership checks are both satisfied by `true || \` sitting between
the commands, which makes the effective expression
`(pytest && true) || doctest`, so a failing suite is followed by a passing
doctest run and the failure never reaches the recipe's exit status.

### 6i. Runner placement

`smoke.yml`'s `lint-test` runs on `ubicloud-standard-4`. `coverage-main.yml`
splits three ways. `coverage-upload` runs the tests and coverage and uploads to
CodeScene on `ubuntu-latest`: a hosted runner cannot write Ubicloud's cache
store, so it carries no compiler cache and hands the measured ratchet figures
over as an artefact (`publish-baseline: never`). `coverage-baseline`
(`ubicloud-standard-2`) saves that baseline into the store the Ubicloud
pull-request lane reads, and `coverage-warmup` (`ubicloud-standard-4`) compiles
the instrumented tests so their compiler-cache entries sit in main's scope. The
two Ubicloud jobs run on pushes to main only and name their class outright,
with no fork fallback.

`smoke.yml`'s `lint-test` runs on pull requests, so its expression also sends
Dependabot's pull requests to the hosted pool:

```yaml
runs-on: >-
  ${{ (github.event.pull_request.head.repo.fork
  || github.event.pull_request.user.login == 'dependabot[bot]')
  && 'ubuntu-latest' || 'ubicloud-standard-4' }}
```

It is `standard-4` rather than the estate's `standard-2` on a measured
shortfall: `lint-test` took 12.4 and 13.5 minutes on two vCPUs (runs
36599858297 and 36601811696) against a hosted median of 6.3.

A pull request from a fork cannot obtain an Ubicloud runner, so it falls back to
`ubuntu-latest`; a push and a dispatch have no pull request, so the fork value
is null and they select Ubicloud. A push to `main` runs `lint-test` and the two
Ubicloud coverage jobs, so main writes the Ubicloud cache scope a pull request
reads. Ubicloud's cache proxy is scoped by ref, so a pull request's lane reads
a warm main scope only when a main job on Ubicloud writes it. A fork's pull
request restores a hosted cache that main no longer refreshes; fork pull
requests are rare here, and a second hosted writer would pay double on every
main push. `release-smoke` states no runner of its own: it delegates to
`build-wheels.yml`, whose `build-linux` job carries the fork-fallback form of
the Ubicloud expression above, whose `verify-wheel-install` job runs on
`ubuntu-latest` for every caller, and whose `build-hosted` job keeps an
operating system matrix because each of those targets needs its own hosted
runner.

The Ubicloud jobs (`lint-test`, `build-linux`, `coverage-baseline` and
`coverage-warmup`) run the shared `ci-telemetry-start` action first and
`ci-telemetry-finish` last. The pair prints busy cores, peak memory, least free
disk and, where the job starts `sccache`, its statistics as one line in the job
log, which the estate's CI collector reads.

`lint-test` also sends Dependabot's pull requests to the hosted pool. Hosted
minutes are free on a public repository, so a bot's pull request costs nothing
there, whereas an Ubicloud runner is billed. The cache trade-off is the fork's:
a Dependabot run restores a hosted cache that main no longer refreshes, which
costs it a slower cold build and nothing else, while a second hosted writer
would pay double on every main push. The expression tests the pull request's
author, not the actor, so a person re-running or pushing to a Dependabot branch
does not move the run onto Ubicloud.

`lint-test`, `coverage-upload` and `coverage-warmup` keep 100-minute ceilings
(`coverage-baseline` states 15), and every job of `build-wheels.yml` keeps its
own 60. An Ubicloud runner is a self-hosted just-in-time runner, so GitHub's
six-hour cap for hosted jobs does not bound it and each job must state its own;
section 12 holds every job invoking the coverage action above the 4,080 s cargo
watchdog, so none can be set to twice a warm run. `coverage-baseline` invokes
no coverage action and inherits no watchdog, so its 15-minute ceiling bounds
only the baseline handover. `tests/test_coverage_main_runners.py` names each
`coverage-main.yml` job's runner outright and admits no other job.

`tests/test_runner_placement_contract.py` holds the placement to the files. It
models the two accepted expressions rather than evaluating them in GitHub
Actions. It reads the placement each expression gives a push or dispatch, a
same-repository pull request, a Dependabot pull request and a fork, expects the
Dependabot arm only on the lanes listed in its `DEPENDABOT_HOSTED` inventory
(today `lint-test`), rejects a literal label, inverted arms, another label and
another condition, inventories and refuses a runner named through the matrix,
and asserts an exact inventory of the jobs that can land on Ubicloud with their
runner class and ceiling. A change that adds, removes or re-times such a job
fails it until the inventory is updated in the same commit.

### The Makefile parser in CI

The Makefile contract tests parse the `Makefile` with `makeutil`, so every
workflow that runs the full suite (`smoke.yml`'s `lint-test` job and
`coverage-main.yml`'s `coverage-upload` job) installs it. They use the shared
`install-makeutil` action, pinned by commit, and take its default version: the
action downloads a prebuilt release and checks it against a pinned digest and
the release's own `.sha256` file, so nothing is built from source and the
release is never named in this repository.

A `Verify makeutil` step directly follows the install. It requires the binary's
`makeutil --version` to equal the version the action reports
(`steps.makeutil.outputs.version`) and `makeutil parse Makefile` to report a
complete parse. It compares versions and never names one, so a default bump in
the action needs no edit here.

`tests/support/makeutil_contract.py` owns the assertions, and
`tests/test_makeutil_ci_contract.py` calls them for each workflow: the exact
action reference, no `run` or `with` on the install step, the from-source
variables gone, the smoke step directly after the install, and no literal
version in it. Bump the pinned action reference in that module and the two
workflows together.

### 6j. Code-duplication gate

`make lint` ends by running a blocking code-duplication gate. It is the second
tool gate in this repository, after the Skylos dead-code scan in section 6b,
and it is covered by
[ADR 0010](adrs/adr-0010-adopt-the-nose-code-duplication-gate.md). Run it alone
with `make duplication`.

The detector is `nose` (`corca-ai/nose`), the Rust-built `nose-cli` binary, not
the PyPI test framework of the same name. It lowers every supported language
into one intermediate representation (IL) and reports ranked clone families
across three channels: `syntax` for exact token runs, `semantic` for
value-fingerprint shared cores, and `near` for fuzzy matches.

Two units need stating plainly, because both are easy to misread:

- **`min-size` counts IL tokens, not Python lines and not AST nodes.** The
  configured floor of 24 is neither a line count nor a node count.
- **Ranking is unbounded.** The configured `top = 0` asks the detector for
  every family, so the gate adjudicates all of them however many the package
  grows to (nine at present). concordat's `python-duplication-gate` rule
  (NS-001) requires `top = 0`.

#### Scan scope

`[tool.nose]` in `pyproject.toml` names one root, `python/stilyagi`. The
exclusions are deliberate:

- **`tests/` is out of scope.** A scan of it reports an order of magnitude more
  families than the package (125 against 9 when this was written),
  overwhelmingly assertion-shape and fixture-setup repetition. Adjudicating
  those would dominate the ranked budget with test scaffolding and would need
  mass exception entries. The figure is a measurement of one tree and has moved
  with each rebase, so the exclusion rests on the gap and the character of the
  duplication rather than on the digit. `tests/support/` remains the documented
  home for reusable test helpers and is already reused.
- **`scripts/` is out of scope**, so the gate's own modules are not
  self-referential.
- **`crates/` is out of scope.** It is a Rust workspace with its own Clippy and
  Whitaker gates, and this adoption covers the Python surface only.
- **Docs and fixtures are not production sources.**

`surface = "all"` is required rather than cosmetic: the detector's curated
default dashboard reports almost nothing for this package, while `all` reports
every family the gate adjudicates. Re-measure rather than quoting a count:
adding the gate to a branch that had been rebased onto newer package code
turned up families the original entries did not cover, one of which was genuine
duplication and was extracted.

#### Exceptions

An exception is a reasoned entry under `[tool.duplication_gate]`, not an opaque
ignore file or a generated baseline. A baseline records _what_ was duplicated;
an entry records _why_ it may stay, stays visible in a diff, and is reported as
stale once it silences nothing.

Keys are locations, not line spans, because spans churn whenever code above
them moves. A key is a path glob matched with `PurePosixPath.full_match`,
optionally suffixed `::name` to require the detector's unit name. An entry
names either one key (`unit`) or several (`members`), and it silences a family
only when **every** location in that family matches one of the entry's keys. A
single exception must therefore cover every location; a new copy in an unlisted
file still blocks.

Record one with:

```shell
make duplication-allow FIRST=python/stilyagi/a.py \
  SECOND=python/stilyagi/b.py::helper \
  REASON="Independent contracts: the two guards differ in what they reject"
```

`FIRST` and a non-blank `REASON` are required, and the target exits 2 without
either, so a mistyped invocation cannot record an empty or unexplained entry.
For a family with more than two members, pass the additional keys in that one
quoted `SECOND` value, whitespace-separated:

```shell
make duplication-allow FIRST=python/stilyagi/a.py \
  SECOND="python/stilyagi/b.py::helper python/stilyagi/c.py::other" \
  REASON="Independent contracts: the two guards differ in what they reject"
```

Repeating `SECOND` does not add keys: GNU `make` keeps only the last
command-line assignment to a variable, so an earlier one is dropped without
warning. The writer is atomic and holds a sidecar advisory lock
(`.pyproject.toml.df12.lock`) so concurrent `allow` runs do not lose updates.
That lock coordinates processes that participate in the protocol; it does not
constrain an editor writing `pyproject.toml` directly.

Prefer the narrowest key that covers the family. In this repository every
reported family is fragment-level — the detector supplies no unit name at all —
and a `::name` key never matches an unnamed location, so the narrowest key the
schema allows for those families is the whole file. That means each such entry
also silences any later fragment-level family in the same file. Use a
`path::name` key whenever the detector does supply a name.

Never record a key that would cover every repository path, such as `**`,
`**/**` or `**/*`: any of them would silence every finding in the scan, and a
plain `**` carries no information about which family is intended. The installed
`df12-duplication` command does not yet refuse these keys at validation (the
vendored gate did); that gap is tracked in
[df12-python-lints#80](https://github.com/leynos/df12-python-lints/issues/80),
so review any new entry's keys by hand until it is closed. A recursive prefix
that still names a real segment, such as `python/stilyagi/**/models.py`, stays
narrowed to paths of that shape and is fine.

When the gate reports an entry as stale, confirm the duplication is actually
gone before removing it. A family can drop out of the ranking because it fell
below `top` or shrank under `min-size`, not because it was fixed. Confirm
removals by inspecting the source or by re-running with an adequately widened
relevant scan.

#### Reading a failure

Exit status is 0 for a clean or fully allowed scan, 1 for unsuppressed
families, and 2 for a configuration or tool-execution error. Status 2 covers a
missing binary, a version mismatch, a timeout, and a malformed report.

Scope is validated on two axes, because a root can be wrong in two ways. A root
that does not exist makes `nose` exit non-zero, which the wrapper reports as a
tool-execution error. A root that exists but holds nothing `nose` can parse is
the subtler case: `nose` exits 0 with an empty family list, exactly as a clean
scan does, and names the condition only on stderr. The wrapper promotes that
diagnostic to a configuration error, so a package moved out from under the
configured root cannot turn the gate green while checking nothing. An empty
`roots` array is rejected at load time, before the detector runs, so the
diagnostic names the empty scope rather than a downstream argument. A mistyped
or empty scope therefore fails loudly rather than passing vacuously.

The empty-scope guard is textual: it matches the pinned detector's
`no supported source files found under:` line rather than enumerating source
files itself. A detector release that reworded that diagnostic would disable
the guard silently, which is one more reason the version pin is enforced by
contract test rather than by convention.

That guarantee covers a scope that narrows to nothing. It does not cover a
_partial_ narrowing, where several roots are configured and at least one still
selects supported files: measured on `nose` 0.20.0, that run exits 0 writing
nothing at all to stderr, so there is no diagnostic to promote and the
remaining roots' families are ranked as if the silent root were absent. The
wrapper does not try to attribute families to individual roots, because a
multi-root configuration can legitimately rank families from a subset. Partial
narrowing is an accepted boundary of the gate, not a covered case.

A manifest that cannot be read, that is not valid TOML, or that holds a scalar
where a table belongs is likewise reported as a named configuration error with
status 2, not as a traceback. Editing `pyproject.toml` by hand is supported
provided the shape stays a table; the diagnostic names the offending key, such
as `[tool] must be a table`, so a malformed edit points at itself rather than
at the gate.

Findings print as `path:start-end ~ path:start-end` families, with the unit
name appended wherever the detector supplied one, alongside the witness kind
and the refactoring value that ordered the family. A family whose locations
carry no name is reported as an unnamed fragment rather than an invented
qualified name.

#### Provisioning

The gate is the installed `df12-duplication` command from
[df12-python-lints](https://github.com/leynos/df12-python-lints), pinned by
commit in the Makefile (`DF12_GATES_SHA`). `make duplication` runs
`df12-duplication install` first, which downloads the `nose` release named by
`[tool.nose] version` into `.tools/nose` and verifies it against the digest
table shipped in the package; it is a no-op when the binary is already present
and correct. Source compilation never happens, so a missing prebuilt artefact
fails provisioning rather than starting a costly build. `[tool.nose] version`
is the only detector pin. The command's behaviour, tests and benchmarks live in
df12-python-lints, and CI runs it through the shared-actions `df12-duplication`
action. Bumping the package means editing `DF12_GATES_SHA` and the action SHAs
in `.github/workflows/smoke.yml` together.

## 7. Development responsibilities

Maintainer responsibilities in this repository are stricter than a normal
single-language package.

- Keep the Rust and Python boundary narrow and explicit.
- Preserve source-fidelity guarantees when changing extraction or span logic.
- Update the design or RFC documents when implementation decisions materially
  change the architecture or public contracts.
- Keep Makefile targets honest; do not let local convenience diverge from
  documented or CI behaviour.
- Treat third-party plugins as trusted code. The repository should never imply
  sandboxing that does not exist.
- Keep documentation current when toolchain, workflow, or ownership boundaries
  change.

## References

[^1]: [ADR 0002: Ratify the packaging boundary](adrs/adr-0002-ratify-the-packaging-boundary.md)
[^2]: [ADR 0003: Ratify the v1 contract scope](adrs/adr-0003-ratify-the-v1-contract-scope.md)
[^3]: [PyO3 FAQ: linker issues with `cargo test`](https://pyo3.rs/main/faq)
[^4]: [ADR 0004: Adopt layered Python linting](
    adrs/adr-0004-adopt-layered-python-linting.md)
[^5]: [ADR 0005: Scope Markdown region vocabulary](
    adrs/adr-0005-scope-markdown-region-vocabulary.md)

Substantial architecture changes should update both the code and the documents
that define the current contracts. Stale documentation is treated as a defect,
not as optional follow-up work.

## 8. API boundaries

The most important API boundaries are:

- Rust extractor API
  - should expose stable primitives for extraction, spans, and source mapping
  - should avoid embedding lint-policy decisions
- Python runtime API
  - should expose rule-facing objects and orchestration surfaces
  - should not bypass the Rust extractor for source parsing
- Rule and plugin API
  - should remain stable enough for third-party rule packs
  - should make required capabilities explicit
- CLI and output contracts
  - should remain aligned with the CLI RFC and machine-readable output
    guarantees

When a change crosses one of these boundaries, the change should be treated as
contract work rather than a local refactor. That usually means tests,
documentation, and compatibility review all need to move together.

## 9. Grammar layer and capability planning

RFC 0005 extends the narrower rule API contract with a grammar layer for
sentence-aware and syntax-aware rules. Maintainers should treat this as an
analysis-layer extension, not as an extractor-level replacement for the
region-oriented IR.

The grammar layer has six maintainer-facing pieces that should move together:
the `GrammarNode` hierarchy, normalized enums, morphology access, pattern
objects, capability planning, and visitor hooks.

### 9.1 GrammarNode hierarchy

`GrammarNode` is the shared source-backed base for derived grammar objects:

```python
class GrammarNode:
    span: SourceSpan
    text: str
    region: RegionNode
    document: DocumentNode

    def walk(self) -> Iterable["GrammarNode"]: ...
    def nearest(self, kind: type[T]) -> T | None: ...
```

`TokenNode` and `SentenceNode` are the first compatibility wave and should land
before higher-order helpers such as `NounPhraseNode`, `ClauseNode`, and
`CoordinationNode`.

```python
class TokenNode(GrammarNode):
    index: int

    lemma: str | None
    pos: UPos | None
    fine_pos: str | None
    morph: MorphFeatures

    dep: Dep | None
    raw_dep: str | None

    head: TokenNode | None
    children: tuple[TokenNode, ...]

    prev: TokenNode | None
    next: TokenNode | None

    confidence: float | None
    provider: str

    def ancestors(self) -> tuple[TokenNode, ...]: ...
    def descendants(self) -> tuple[TokenNode, ...]: ...
    def subtree(self) -> SpanNode: ...
    def next_content(self) -> TokenNode | None: ...
    def prev_content(self) -> TokenNode | None: ...
    def children_with_dep(self, *deps: Dep) -> tuple[TokenNode, ...]: ...
    def has_child(
        self,
        *,
        dep: Dep | None = None,
        pos: UPos | None = None,
    ) -> bool: ...
    def subject(self) -> TokenNode | None: ...
    def object(self) -> TokenNode | None: ...
    def governing_verb(self) -> TokenNode | None: ...
    def is_finite_verb(self) -> bool: ...
    def is_content(self) -> bool: ...
    def is_coordinated(self) -> bool: ...


class SentenceNode(GrammarNode):
    tokens: tuple[TokenNode, ...]

    def content_tokens(self) -> tuple[TokenNode, ...]: ...
    def first_content_token(self) -> TokenNode | None: ...
    def roots(self) -> tuple[TokenNode, ...]: ...
    def verbs(self) -> tuple[TokenNode, ...]: ...
    def finite_verbs(self) -> tuple[TokenNode, ...]: ...
```

The six `SentenceNode` helpers removed above are reserved for a later grammar
wave: `noun_phrases()`, `clauses()`, `coordinations()`, `main_clause()`,
`leading_modifier_clause()`, and `fronted_subordinate_clauses()` MAY return as
later-wave or preview surface once the layer-one token and sentence model has
proven stable.

Maintainers should preserve three behavioural points from RFC 0005:

- `next_content()` and `prev_content()` skip non-content tokens according to
  `is_content()` and must not cross sentence boundaries.
- `is_coordinated()` is the published guard for tokens participating in
  coordination structures that agreement-sensitive rules should treat as
  syntactically plural or multi-headed.
- Higher-order nodes are analysis-layer views derived from token and dependency
  data, not extractor-owned base facts persisted into the IR by default.

### 9.2 Canonical enums and morphology

`UPos` and `Dep` are the normalized enums that make the public grammar API
backend-neutral. `UPos` represents canonical universal part-of-speech tags,
while `Dep` represents normalized dependency relations. Rules should match on
these enums rather than on backend-owned labels. Raw backend labels still
matter, but they stay in `fine_pos` and `raw_dep` for debugging and provider
escape hatches.

`MorphFeatures` is the normalized morphology wrapper that preserves raw feature
data while exposing typed accessors for common cases:

```python
class MorphFeatures:
    raw: Mapping[str, tuple[str, ...]]

    @property
    def number(self) -> str | None: ...

    @property
    def person(self) -> str | None: ...

    @property
    def tense(self) -> str | None: ...

    @property
    def verb_form(self) -> str | None: ...

    @property
    def voice(self) -> str | None: ...

    def has(self, feature: str, value: str) -> bool: ...
    def has_any(self, feature: str, values: set[str]) -> bool: ...
```

When maintainers add provider support, they should normalize onto these fields
instead of re-exporting backend morphology objects directly.

### 9.3 Pattern APIs

RFC 0005 defines two Stilyagi-owned pattern layers:

- `TokenPattern`
  - matches linear token sequences against normalized token fields
  - example shape:

    ```python
    TokenPattern([
        {"POS": UPos.ADV, "LEMMA": {"IN": {"very", "really"}}},
        {"POS": UPos.ADJ},
    ])
    ```

- `DependencyPattern`
  - matches syntactic relations anchored on normalized dependency data
  - example shape:

    ```python
    DependencyPattern(
        anchor={"POS": UPos.VERB},
        children=[
            {"DEP": Dep.NSUBJ_PASS},
            {"DEP": Dep.AUX_PASS, "OPTIONAL": True},
        ],
    )
    ```

Providers may compile these patterns into backend matchers internally, but the
rule-facing contract stays Stilyagi-owned.

### 9.4 Capability enum and provider protocol

RFC 0005's grammar capability model currently defines the following public
names:

```python
class Capability(Enum):
    # Layer-one compatibility wave
    SENTENCES = "sentences"
    TOKENS = "tokens"
    POS = "pos"
    FINE_POS = "fine_pos"
    LEMMA = "lemma"
    MORPH = "morph"
    DEPENDENCY = "dependency"

    # Later wave / preview surface
    NOUN_PHRASES = "noun_phrases"
    CLAUSES = "clauses"
    COORDINATION = "coordination"
    COREFERENCE = "coreference"  # reserved for later wave / preview
    SEMANTIC_LEXICON = "semantic_lexicon"
```

The normative planner relationships are:

- `POS` implies `TOKENS`.
- `FINE_POS` implies `POS`.
- `DEPENDENCY` implies `TOKENS` and `SENTENCES`.
- `NOUN_PHRASES`, `CLAUSES`, and `COORDINATION` require `DEPENDENCY` or a
  provider-specific equivalent.
- `MORPH` may imply `POS` for some providers, but rules must still declare both
  when they need both.

The planner must reject a rule when the configured provider cannot satisfy its
declared capabilities. RFC 0002 remains the current canonical planner
vocabulary until implementation and RFC wording converge, so maintainers should
avoid shipping parallel public constant sets.

The `GrammarProvider` protocol should remain narrow:

```python
class GrammarProvider(Protocol):
    name: str
    capabilities: frozenset[Capability]

    def annotate(
        self,
        regions: Sequence[RegionNode],
        required: set[Capability],
    ) -> GrammarDocument: ...
```

Providers annotate extracted regions after capability planning has decided what
enrichment is required. Backend-owned objects such as spaCy tokens may exist
behind explicit unstable escape hatches, but they are not the public maintainer
contract.

### 9.5 Visitor hook signatures

Rules may implement the following grammar-aware hooks:

```python
# Layer-one hooks
def visit_token(self, ctx, token: TokenNode): ...
def visit_sentence(self, ctx, sentence: SentenceNode): ...


# Later-wave hooks
def visit_noun_phrase(self, ctx, noun_phrase: NounPhraseNode): ...
def visit_clause(self, ctx, clause: ClauseNode): ...
def visit_coordination(self, ctx, coordination: CoordinationNode): ...
```

These hooks extend, rather than replace, the base visitor surface from RFC 0002:

- `prepare(ctx, document)`
- `visit_document(ctx, document)`
- `visit_region(ctx, region)`
- `visit_node(ctx, node)`
- `visit_sentence(ctx, sentence)`
- `visit_token(ctx, token)`
- `finalize(ctx, document)`

The runtime should only invoke hooks whose required capabilities were
materialized for the current run. New hook types should be treated as public
rule-API work and reviewed with the same care as new CLI or IR fields.

### 9.6 Debug surfaces and maintainer rule

`dump-ir` remains the canonical extractor debug view. Grammar-aware debugging
should be additive, for example `dump-ir --include-grammar`, rather than by
baking provider-owned grammar objects into the base IR schema.

The practical rule for maintainers is simple: extracted regions and source
spans come first, provider-backed grammar objects come second, and rule hooks
sit on top of both. If a change tries to invert that order, it is almost
certainly crossing the wrong boundary.

## 10. Debugging and verification workflow

When behaviour looks wrong, debugging should start at the boundary most likely
to be at fault.

- Suspected span or extraction bug:
  - inspect the Rust extractor and its tests first
  - confirm the source offsets before touching rule logic
- Suspected rule or capability-planning bug:
  - inspect the Python runtime and rule-selection flow
  - verify whether the required enrichment was actually requested
- Suspected packaging or import bug:
  - rerun `make build`
  - verify that the editable install still points at the `maturin develop`
    extension rather than a stale wheel

For verification, prefer the Makefile targets over ad hoc tool runs. The
targets encode the repository's intended order of operations and catch
cross-language regressions that isolated commands can miss.

## 11. Release expectations

Release work should assume every artefact the reusable build produces — the
native wheels and the one source distribution — is a distributable output of
the mixed package, and that the two must reach PyPI and the tag's GitHub
Release together.

- Use `make release` for release builds. It assigns `RUSTFLAGS` from the
  caller alone, so the development flags never reach the wheel.
- Use `make smoke-release` when you need to rerun only the release-wheel smoke
  proof after a release artefact has been built.
- Keep the Python package metadata and the Rust extension build path in sync.
- Treat release-affecting changes to the Makefile, `pyproject.toml`, or
  `crates/stilyagi-pyext/Cargo.toml` as coupled changes that need end-to-end
  verification.
- A release is cut by pushing a `v*.*.*` tag; nothing is uploaded from a
  workstation. A failed release is repaired by re-running the same tag — see
  section 5b and [ADR 0015](adrs/adr-0015-release-pipeline.md).

If release packaging changes, this guide, the design document, and the relevant
RFCs should be reviewed together so the documented contract remains accurate.

## 12. Test timeout ordering

Four independent timers can end a test run, and the canonical statement of how
they must be ordered lives in the `generate-coverage` README in
`leynos/shared-actions`.[^6]

| Tier                     | What it bounds                     | Where it is set                                                                    | Current value                     |
| ------------------------ | ---------------------------------- | ---------------------------------------------------------------------------------- | --------------------------------- |
| Per-test `slow-timeout`  | one test                           | `.config/nextest.toml`                                                             | 180 s; 1,500 s for trybuild       |
| nextest `global-timeout` | the whole test run                 | `.config/nextest.toml`                                                             | 56 m                              |
| Cargo watchdog           | one `cargo` invocation, wall clock | `RUN_RUST_CARGO_WAIT_TIMEOUT` at workflow level                                    | 4,080 s (68 m)                    |
| Job `timeout-minutes`    | the whole job                      | job level in `smoke.yml`, `coverage-main.yml`, and every job of `build-wheels.yml` | 100 m; 60 m in `build-wheels.yml` |

_Table: the timers that can end a run, innermost first._

### What the watchdog does and does not cover

Nextest identifies a hung test and terminates it after its allowance. The
watchdog bounds the entire `cargo` invocation, including compilation before
nextest starts. The job ceiling also covers work outside `cargo`.

### The two nextest tiers

`.config/nextest.toml` sets both. The default profile keeps the 180 s per-test
budget that `generate-coverage` writes when the file is absent, with a 5 s
grace period and `terminate-after = 1`, and adds a 56-minute `global-timeout`.
That leaves both serial trybuild tests their full allowance, one after the
other, before the 4,080 s watchdog.

One override widens the budget for the two trybuild binaries, `stilyagi-ir`'s
`ui` and `stilyagi-pyext`'s `compile_tests`, to 1,500 s. They build a scratch
crate per case, so their duration is a compile, not a computation. On a pull
request whose workflow change left the Cargo cache cold, both were terminated
at 180 s in the `Generate coverage` step (exit code 100). A later local run
also exceeded 600 s while shared compiler admission was heavily queued. In the
preceding run, the first UI test passed in 260 s; the second spent 8 minutes
compiling its dev profile and timed out at 900 s while compiling its first UI
fixture. The next full run passed both UI tests in 143 s and 464 s, with all
357 Nextest tests passing in 607 s. The per-test allowance is now 1,500 s. The
two binaries share a serial `trybuild` test group because their nested Cargo
builds use the same target-directory lock. A 2026-11-05 rebased run spent 1,137
s in the first UI test, then hit the 33-minute whole-run timeout 842 s into the
second UI test; 373/374 tests had passed while trybuild was compiling another
fixture. The 56-minute whole-run allowance covers both serial 1,500 s per-test
allowances, with six minutes for suite overhead and reporting. Sizing it from
one allowance plus that observed prefix was the mistake the pair corrects: a
run slow for both builds can spend 3,000 s before either test reaches its own
limit, and a budget derived from a 1,137 s prefix cancels the second one for
being slow rather than for overrunning. Every other test keeps 180 s, so a hung
test is still reported as one rather than absorbed by a generous default.

`tests/test_trybuild_timeout_contract.py` asserts the override names both
binaries with a budget of at least 1,500 s, below the 56-minute whole-run
budget, and that the profile default is unchanged;
`tests/test_timeout_ordering_contract.py` holds the ordering against the
68-minute watchdog and 100-minute job ceiling.

The pinned coverage action passes no `--profile`, so coverage uses `default`.
The empty `[profile.ci]` table lets `make test-ci` inherit the same per-test
policy, trybuild override and whole-run budget. The ordering contract requires
the file and reads `global-timeout` from `profile.default`.

In seconds, `1500 < 3360` and `3360 + 5 + 60 + 600 = 4025 ≤ 4080`. After
termination and a 600 s cold-build reserve, the watchdog has 55 s of slack.

PR 181[^7] originally allowed 180 s per test, 600 s for each trybuild binary,
18 minutes for nextest, 1,800 s for Cargo and 60 minutes for the job. That also
left 55 s of slack (`600 < 1080` and `1080 + (5 + 60) + 600 = 1745 ≤ 1800`).
The suggested 20-minute run would have exceeded that watchdog with the
cold-build reserve (`1200 + 65 + 600 = 1865 s`). Even 20 minutes would now cut
short a single trybuild test within its allowance.

### What the ceilings are sized against

The watchdog plus the work outside its window, measured from the worst of many
runs rather than one. Runs of every conclusion are read, not only successful
ones: a run cancelled at its ceiling is the very case the sizing exists to
prevent, so excluding it would size the ceiling against the runs that never
needed it.

| Lane                                  | Worst coverage step | Worst whole job | Widest gap | Run         |
| ------------------------------------- | ------------------- | --------------- | ---------- | ----------- |
| `smoke.yml` `lint-test`               | 221 s               | 758 s           | 541 s      | 34069884428 |
| `coverage-main.yml` `coverage-upload` | 221 s               | 314 s           | 98 s       | 32946918439 |

_Table: measured coverage-step and whole-job durations. The gap is the job's
duration less its `Generate coverage` step, so it is the work the job timer
bounds and the watchdog does not._

The sample is the last 60 runs of `smoke.yml`, 43 successful and 17 failed, and
all 25 runs of `coverage-main.yml`, all successful. Neither history contains a
cancelled or timeout-terminated run, so no run in the sample was ended by any
of these four timers, and the measurements are of work that completed.
`coverage-baseline` and `coverage-warmup` are absent from the table because
they postdate that history: they have no runs to measure yet, so they take the
same 15-minute allowance and the same margin as the lanes that do.

The widest gap is 541 s, so the contract allows 15 minutes, and a further 15 is
the estate's margin above the requirement. Against the 68-minute watchdog that
is 4,080 + 900 + 900 = 5,880 s, or 98 minutes, so the ceilings are 100: two
minutes above it. A ceiling equal to the sum it contains cancels the job at the
moment the watchdog would have reported the overrun, and the report is the only
thing that makes an overrun actionable, so the margin is a term of the
requirement rather than slack that happens to be there. The two-minute excess
is thin by design: the ceiling is sized to the watchdog, and the watchdog is
what has headroom. A longer job ceiling would only let a job that has already
outlived every timer above it run unattended. On the pull-request lane most of
that gap is the linting and the Python suite, which run outside the coverage
step and so outside the watchdog.

Issue 137[^8] sampled ten successful runs per lane separately. The longest
coverage steps were 273 s for smoke (run 33818072977[^9]) and 235 s for trunk
(run 33999270470[^10]). None of the 60 smoke runs, 25 trunk runs or ten
successful runs per lane in issue 137 included a genuinely cold build. The
measurements therefore cannot replace the cold-build reserve.

### The contract

`tests/test_timeout_ordering_contract.py` asserts this by value over every job
invoking the coverage action, in both the `.yml` and `.yaml` extensions. It
reads the workflows through `tests/support/coverage_workflows.py` and the
nextest budgets through `tests/support/nextest_config.py` and
`tests/support/nextest_durations.py`, `tests/support/nextest_units.py`,
`tests/support/nextest_errors.py` and `tests/support/timeout_budgets.py`, so
the readings can be driven with controlled inputs apart from the assertions
over the tree.

Each reading takes what it reads rather than fetching it. `coverage_jobs_in`
queries supplied workflow documents and `coverage_jobs` is the acquisition
around it, taking the directory it scans, which is how a lane that does not
exist in this repository can be put to the reading at all.
`tests/test_coverage_workflow_reading.py` does exactly that: both coverage
lanes here are well formed and both set the watchdog at workflow level, so the
real files cannot tell a correct reading from one confined to the job, one
counting a non-coverage step, one raising on a malformed document, or one
reporting a missing ceiling as zero. A shape that cannot be read contributes no
lane rather than ending the contract, because a workflow with nothing to do
with coverage must not be able to fail it.

A file that cannot be read at all is the opposite case, and ends the contract
rather than being skipped: a workflow the reading never saw could hold the lane
the contract exists to bound. Acquisition is fallible in two ways the query
above it is not, since the file may not be readable and its text may not be
YAML, so both are reported as a `WorkflowReadingError` naming the path with the
original error as its cause. Letting either escape raw gives a scanner message
with a line and column but no file, or a bare errno, and a reader of the
failure then looks for a timeout that is wrong when the workflow never parsed.
The shapes and that fault live in `tests/support/workflow_shapes.py`, apart
from the reading that raises it.

The nextest reading parses its input with `tomllib` rather than matching text.
This repository's `.config/nextest.toml` now sets both nextest tiers, and these
readings are what hold it: `tests/support/nextest_config.py` parses it for the
ordering contract, and `tests/test_trybuild_timeout_contract.py` reads the same
file through an explicit reader that reports a missing or malformed file as
such. A text match would find a key inside a comment, inside a `filter` string,
or in a table nextest never consults: a commented-out `global-timeout` would
keep the presence assertion passing over a tier somebody had switched off, and
a commented-out `grace-period` would raise the requirement this contract puts
on the tier above it. `terminate-after` is optional, and a `slow-timeout`
without it marks a test slow and never stops it, so the reading refuses that
form rather than reporting one period as the budget. When it is set, nextest
reads it as a non-zero unsigned integer, so a zero, a negative, a fraction, a
quoted number and a boolean are each refused: coercing them numerically
produced a budget for a configuration nextest will not load, and the rest
raised out of the reading rather than being reported as a fault.

Durations are read with the grammar `humantime` accepts, which is what nextest
deserializes them with: a sequence of components each carrying a unit, written
`45m`, `1h 30m` or `1h30m`, with the long unit spellings. A reader taking a
single short-unit component would reject `1h 30m`, `1d` and `1w`, which nextest
loads, and the contract would then fail on a correct file and name the file
rather than the reader. The grammar was measured against humantime 2.3.0, which
is what the lockfile of the pinned cargo-nextest release resolves, by compiling
that parser and running the cases through it. Naming the version matters: an
earlier note here cited 2.4.0, which is the newest release rather than the one
`cargo-nextest@0.9.145` pins. A value may carry a fractional part, and
whitespace is tolerated around the point, so `1.5m` and `1 . 5 m` are both
ninety seconds. Whitespace inside the number is ignored too, so `1 0s` is ten
seconds and `1 2 . 3 4 s` is 12.34. The short spellings `wk`, `wks`, `yr` and
`yrs` are units alongside the longer ones. The bare `0` is the one duration
humantime reads without a unit, and it is the exact text: its parser
special-cases `0` before reading a character, so `" 0 "` is refused and a
reader that stripped whitespace first would accept a duration nextest rejects.
Case is significant, `m` being minutes and `M` months.

The watchdog is resolved at the innermost scope that declares it, blank
included. GitHub takes the most specific declaration of an environment
variable, and an empty string is a declaration: a step setting
`RUN_RUST_CARGO_WAIT_TIMEOUT` to `""` hands that step's process an empty value,
not the job's number. It reads as absent here, because neither bounds the
`cargo` invocation; what must not happen is the reading passing a blank and
crediting the lane with an outer scope's budget.

The test fixture had the same defect, which is why nothing caught this. It
populated each scope behind a truthiness check, so a scope declared empty was
simply omitted and the case silently became the absent one. It tests membership
now. A reading that skips a declared blank fails the two cases that describe
it, and nothing else.

The ceiling is the same distinction one field over, and the fixture had the
same defect there too. `timeout-minutes:` with a blank scalar parses to `None`,
and so does a job with no such key, but the two mean opposite things: the
second declares no ceiling, which the contract reports on and GitHub answers
with its own six-hour default, while the first declares one and declares it as
nothing. Read through `job.get("timeout-minutes")` they are one value, so the
blank form took the no-ceiling path and was reported as an absent ceiling. The
reading tests membership now, and so does the builder, which could not construct
`timeout-minutes:` with nothing after it while its ceiling arm was written as
a truthiness check. A fixture that cannot build a case is a contract that could
never have caught it.

Two readings of one field must not disagree, and `grace_period` disagreed with
the budget derivation. It filtered its input rather than validating it: it kept
tables and dropped everything else, then kept tables carrying a `grace-period`.
So a `slow-timeout = 0`, and a table whose `period` nextest will not read, both
contributed nothing, and `termination_allowance` returned nextest's ten-second
default for a configuration the runner refuses. The budget derivation refused
those same two forms. That is the dangerous direction: the reading that refuses
is the one nobody acts on, while the reading that returns a default puts a
number on the termination tier and the ordering contract then approves a
watchdog against it. Both now go through one `_slow_timeout_table`, in
`tests/support/nextest_slow_timeouts.py`, which is the single place deciding
what a well-formed `slow-timeout` is. A missing `period` and a malformed one
are also reported apart, so the fault names the key to change rather than
handing back the whole table.

The budget readings work in exact arithmetic, and only convert to `float` for
display. A `float` carries 53 bits of mantissa, so near the u64 ceiling
`humantime` accumulates seconds in, representable values are about 2048 seconds
apart and every duration inside one of those gaps becomes the same number:
`18446744073709551615s` and `18446744073709551615s 999999999ns` are one
`float`. The whole-run budget is compared with the largest per-test allowance
by a strict `>`, so two correctly ordered durations at that end of the range
would read as equal and the contract would fail a configuration nextest runs.
The reader already accumulated whole seconds and a nanosecond remainder as
integers, so `exact_seconds` simply hands both back as a `Fraction` and the
collapse never happens; `seconds` remains for callers wanting a number to
print. The safety margin and the cold-build allowance are `float` constants and
are converted rather than added, because one `float` in a sum rounds the whole
of it.

The `test` target is watched rather than read. `test_makefile_recipes.py`
asserts the recipe's text, and text is not execution: a phase can be present in
the file and unreachable in the run, behind a prerequisite that fails or a
conditional that never takes its branch. `test_make_test_execution.py` runs the
target with every tool pointed at a cmd-mox shim, including the interpreter,
which the recipe resolves in shell rather than through a Make variable, so the
resolution itself is what the test overrides. The journal is then the evidence.

The four Makefile modules share `tests/support/make_under_shims.py`, which
spawns the real `make` as a plain subprocess with CmdMox's shim directory ahead
of `PATH`. `make` is not a CmdMox double, because the recipe graph and its exit
status are the subject of these tests; the tools `make` invokes are. Until
CmdMox 0.3.0 the helper was `cmd_mox.command_runner.CommandRunner`, which is
importable but outside the documented public API, and upstream issue 419
proposes deleting its only public method. The migration guide's section 12 does
not name it; the obligation to drop it follows from that section's general
policy that unexported modules are not a supported surface.

The helper closes standard input. A CmdMox shim reads its input through to EOF
before reporting the call, so a child that inherits an open, non-terminal input
stream can hang until `CMOX_IPC_TIMEOUT` and then fail with a diagnostic rather
than being journalled. It is not certain to: an inherited `/dev/null`, or any
other stream already at EOF, lets the shim proceed, and under pytest's default
capture that is what a spawned child usually gets. The hazard is real but
conditional, which is exactly why the helper states it: a new Makefile test
that omits `stdin=subprocess.DEVNULL` will pass locally and then fail, by
timeout rather than by assertion, when the suite runs with capture disabled.
That is a confusing place to arrive from an assertion that never ran.

Two things are asserted there and the second is the reason for the first. Both
pytest phases run, in order, and the doctest phase names both of its paths. And
a failing unit phase ends the run: only that phase is failed, by argument,
because the same interpreter runs the smoke check `build` performs first, and a
spy failing every call would fail that instead and pass for the wrong reason.

Asserting that the recipe contains `&&` would not show the propagation, because
the `&&` could be there and the failure still swallowed by a preceding `-` or
by a subshell. Proved by mutation instead: deleting the doctest phase, dropping
one of its paths, and joining the two phases with `;` each fail exactly one of
the two.

A value that is neither blank nor a number is a third case, and it is reported
rather than read as absent. Both numeric fields, the watchdog and
`timeout-minutes`, come out of YAML as whatever was written, and a `${{ }}`
expression is the one that matters: GitHub substitutes it at run time and this
contract cannot. Calling such a lane unbounded would credit it with the
action's default watchdog, or with GitHub's six-hour ceiling, and every
ordering assertion would then pass over a budget nobody has checked.

Converting it raw is the other wrong answer. `float` reports the text alone, so
a fault in a tree of workflows would name neither the file, nor the job, nor
which of the two fields it came from. Both are converted at the boundary
between the parsed document and the budgets, by `numeric_field`, which raises
`WorkflowConfigurationError` carrying all four. The cases for it live in
`tests/test_workflow_budget_faults.py`, apart from the rest of the reading's
cases so that neither module passes the 400-line limit. It joins the
`WorkflowError` family, so a caller catching that family keeps catching this.
The shape is narrowed before the conversion rather than after it: `float` raises
`TypeError` for a `timeout-minutes` written as a YAML list and `ValueError`
for one written as text, so a reading that caught only the second would let the
first escape naming nothing. Refusing by shape covers both, and leaves no
type-check suppression behind.

Whitespace is Rust's, not Python's, and the class is written out for the same
reason the digit class below is. Rust's `char::is_whitespace` is the Unicode
White_Space property; Python's `\s` is that property plus U+001C to U+001F, the
file, group, record and unit separators, and `str.strip` and `str.split` carry
the same excess. Measured over the whole of Unicode from a Rust probe, that is
the only disagreement and it runs one way: Rust matches nothing Python does
not. A reader spelling its whitespace `\s` therefore skips a separator wherever
it skips a space, and reads `1\x1cs` as one second from a configuration nextest
refuses at startup.

Five sites carry the class: the digit run, the fraction, the unit, the outer
trim, and the join that collapses a spaced number's digits. The join cannot
change an answer while the pattern refuses a separator, so nothing through
`seconds` distinguishes it from `str.split`; it is written correctly anyway and
tested through the widest whitespace the class allows, because a later widening
of the pattern would otherwise turn a refusal into a silently different number.

Two contracts hold it. Four refusal cases name the separators, including one
between a digit and its unit, which is the shape nobody would notice in a file.
The other pins the class in both directions, and the second direction is the
one the refusal cases cannot see: a class that had lost a genuine space would
make the reader refuse configurations nextest loads. Three mutations are
caught, one per site.

A digit is `0` to `9` and nothing else. Python's `\d` matches every Unicode
decimal digit and `int` reads them, so a reader written with it returns three
hundred seconds for `\u0663\u0660\u0660s` and for the mixed `3\u0660\u0660s`,
both of which humantime refuses: its parser compares against `'0'..='9'`,
reporting "expected number at 0" for the run that opens with such a digit and
"invalid character at 1" for the run that does not. The mixed spelling is the
sharper case, because a reader that checked only its first character would
still accept it. That is the wrong direction for a contract, which would then
certify a configuration nextest cannot load.

The arithmetic is exact and in integers, because humantime's is: its parser
works in checked `u64` throughout and reports every failure as an overflow.
Reading a value through a float instead rounds what humantime refuses into
something plausible and certifies a configuration nextest cannot load.

Which integer depends on the unit. A fraction of an hour or anything longer is
converted into whole _seconds_, so `0.000001h` is refused although its value is
a whole 3,600,000 ns, while `0.25h` is fifteen minutes. A fraction of a minute
or anything shorter is converted into whole nanoseconds, so `1.999999999s` is
accepted and `0.0000000015s` is not. A fraction of a nanosecond is refused
outright, whatever it spells, so even `1.0ns` will not load. The unit tables in
`tests/support/nextest_units.py` are split by which of the two a unit is
measured in, because one table in nanoseconds cannot express the rule at the
hour.

Four ceilings come with it, and they are different. A numeric literal must fit
the `u64` humantime reads it into, so `1000000000000000000000ns` is refused
even though its value in seconds is small. A fraction's own arithmetic is
checked, so `0.1000000000000000000s` overflows on the multiplication and
`1.00000000000000000000s` on the denominator, although both would fit as
durations. The accumulated seconds must fit the `u64` they are summed into, so
`18446744073709551615s` loads and one second more does not.

And the nanosecond remainder has a ceiling of its own, which is the one that
catches a reader summing into an unbounded integer. `add_current` opens with
`(out.subsec_nanos() as u64).add(nsec)?`, before any carry, so the remainder
held so far plus the component's nanoseconds must fit a `u64` by themselves.
Two values of `u64::MAX` nanoseconds carry the first to 18,446,744,073 seconds
and then overflow on the second. The duration they name, about 36.9 billion
seconds or some 1,169 years, is nowhere near the seconds ceiling; it is the
remainder that overflows, and it overflows first. That is exactly why checking
only the accumulated seconds afterwards reports a duration for text nextest
will not start under.

That same asymmetry fixes the order components must be summed in, and exactly
one pair of inputs shows it. `18446744073709551615ns 1ns` is about
18,446,744,073.7 seconds and `1ns 18446744073709551615ns` is refused, although
they are the same two components written the other way round. Taken left to
right the first carries into whole seconds at once, leaving a remainder of
709,551,615 ns that one more nanosecond fits beside; taken right to left the
remainder is 1 ns when `u64::MAX` nanoseconds arrive, and that addition
overflows before anything carries. Every other input in the estate differential
passes whichever order a reader folds in, so a reader that summed right to left
would agree with humantime on all of them and still be wrong. Both halves are
named cases, and reversing the order in `seconds` fails them and nothing else.

The reading was checked against the parser rather than against its
documentation: 4,016 generated durations, spanning every unit spelling,
fractions of up to twenty-one digits, values around the `u64` boundary and
humantime's tolerated whitespace, were run through both this reader and
humantime 2.3.0 compiled from the pinned release, and the two agreed on every
one.

A `grace-period` or a `global-timeout` that is present but is not a duration
string is refused rather than filtered out. Filtered out, `grace-period = 0`
selected nextest's ten-second default and `global-timeout = 0` read as no
whole-run budget at all, so a malformed tier read as an unset one. The reader
distinguishes an absent value from a malformed one. The repository contract
fails on either for `global-timeout`. Nextest requires a duration string such as
`"0s"`.

It resolves the watchdog from the step, then the job, then the workflow, as
GitHub does. Both workflows here set it at workflow level, so a contract
reading only the job would have found nothing and reported every lane as
inheriting the action's default, which is exactly backwards.

`tests/test_timeout_budget_properties.py` holds the same readings over
generated configurations: every unit and value, several `slow-timeout` entries
with their multipliers, and several grace periods. It also fixes the error
paths, so a duration nextest would reject raises rather than becoming a
plausible number the ordering is then checked against.

There is no `act` run behind any of this. `act` does not implement
`timeout-minutes`, which GitHub enforces in the runner scheduler rather than in
the job, and proving a 100-minute ceiling by observation would take a
100-minute run. What can be checked statically is checked statically.

It pins the condition each lane carries as well as its budgets. A skipped step
runs no `cargo`, so its watchdog never arms and every assertion about the tiers
says nothing about it: `if: false` on the step or on its job would leave a lane
that looks bounded and is not. The conditions are pinned rather than forbidden
because both are legitimate. The per-test tier is present only when a profile
sets `terminate-after`. `slow-timeout = "2m"` and
`slow-timeout = { period = "2m" }` both mark a test slow after two minutes and
then let it run for ever, so the contract refuses either as a budget rather
than reading it as two minutes: reporting the tier as present when it is absent
would leave the whole-run budget checked against a number nextest never applies.

`smoke.yml` runs on pushes too, where the release smoke matters and coverage
does not, so its coverage step is conditional on the pull-request event;
`coverage-main.yml` is the trunk lane and runs unconditionally. A lane gaining,
losing or changing a condition has to change this section with it.

It pins each ceiling to the documented 100 minutes as well as deriving the 98
minutes required. The derivation alone would accept a ceiling anywhere above
98, including one that had drifted away from this guide without anything
failing; the pin makes the table above the source of the value.

The watchdog must cover the largest configured grace period plus a 60 s
termination safety margin. If no grace period is set, the calculation uses
nextest's ten-second default. The grace period lets a test exit after
`SIGTERM`. The margin covers process teardown and report writing.

Controlled configurations vary `terminate-after` and `grace-period` to check
that the per-test budget is `period` multiplied by `terminate-after` and
excludes the grace period.

[^6]: [`generate-coverage`: test timeouts](
    https://github.com/leynos/shared-actions/blob/main/.github/actions/generate-coverage/README.md)

[^7]: [PR 181](
    https://github.com/leynos/stilyagi/pull/181)

[^8]: [Issue 137](
    https://github.com/leynos/stilyagi/issues/137)

[^9]: [run 33818072977](
    https://github.com/leynos/stilyagi/actions/runs/33818072977)

[^10]: [run 33999270470](
    https://github.com/leynos/stilyagi/actions/runs/33999270470)

## YAML lint

`make lint` runs `make yamllint` and `make actionlint` as prerequisites.
`make yamllint` runs `yamllint --strict` over every tracked `.yml` and `.yaml`
file, reading `.yamllint.yml`, which extends the estate base
`.yamllint-estate.yml` (a verbatim copy of the estate canon; do not edit it).
The base ignores Helm chart templates (`**/charts/**/templates/`), so a tracked
file there is passed to yamllint but not checked, and a local `ignore` in
`.yamllint.yml` replaces that entry rather than adding to it. Run it from the
repository root, because yamllint resolves `extends` against the current
directory. `make actionlint` checks the GitHub Actions workflows, accepting the
runner labels in `.github/actionlint.yaml`, and runs ShellCheck over their Bash
and `sh` `run:` scripts when it is on `PATH` (it skips PowerShell steps).

Install the tools locally at the versions CI uses:
`uv tool install yamllint==1.38.0`, and the `actionlint` 1.7.12 and
`shellcheck` 0.11.0 release binaries (a package manager's builds can differ and
change what the lint reports). CI installs the same pinned versions with the
`install-yaml-lint` action of `leynos/shared-actions` before it runs
`make lint`. The `YAMLLINT` and `ACTIONLINT` variables name the commands when
they are not on `PATH`.
