# User's guide

This guide is for people who use Stilyagi rather than modify its internals. It
describes the settled user-visible promises for Stilyagi 0.2.0, an
early-adopter release whose interfaces may change while the linter is under
construction.

## 1. Packaging model

Stilyagi's v1 packaging boundary is a single Python-distributed application
with an embedded Rust extension module. Users should expect one installable
Python package, not a Python wrapper that shells out to a separately managed
Rust helper binary.[^1][^2]

For users, that means:

- installation and environment selection happen through the Python package
  surface;
- the Rust extraction engine is part of that package's runtime, not a second
  tool to locate or configure separately; and
- normal execution does not depend on launching a helper process for every
  extraction call.

Released versions install from the Python Package Index with
`pip install "stilyagi>=0.2.0"`; the floor keeps out the unrelated 0.1.0
upload. A wheel is published for every platform the release builds — Linux
`x86_64` and `aarch64`, macOS `arm64` and `x86_64`, and Windows — together with
one source distribution, so a platform without a wheel installs from the sdist
and needs a Rust toolchain. Python 3.14 or newer is required either way.[^5]

Building from a source checkout needs `uv`, `rustup`, and, on Linux, the pinned
`mold` linker. The
[README section on building from source](../README.md#building-from-source)
lists the prerequisites and the commands that install them.

In editable development installs, the embedded extension now lives under the
package as `stilyagi._stilyagi_rs` rather than as a separate top-level module.
That relocation is an internal packaging detail. User code should still import
the public `stilyagi` package rather than importing the extension module
directly.

## 1a. Current import surface and migration notes

The mixed-package skeleton already exposes a small, concrete import surface
that later roadmap slices will extend in place:

<!-- tested-example: import-surface -->
```python
import stilyagi
from stilyagi import engine, model
from stilyagi.config import StilyagiConfig
from stilyagi.diagnostics import Diagnostic
from stilyagi.nlp import SpacyProviderConfig
```

The current placeholder modules are intentionally narrow, but each one already
owns a long-lived architectural role:

- `stilyagi.hello()` is a placeholder that exercises the embedded Rust bridge
  directly; it is not the canonical smoke check. See §1b for the supported
  package smoke check.
- `stilyagi.engine` is the future home for execution planning, fix planning,
  rendering, and runner orchestration. It now also exposes the first real
  extraction call:

  <!-- tested-example: engine-extract-markdown -->
  ```python
  from stilyagi import engine, model

  document = engine.extract_document("# Heading", model.Syntax.MARKDOWN)
  assert document.syntax is model.Syntax.MARKDOWN
  assert document.regions[0].kind == "heading"
  assert document.regions[0].text == "Heading"
  assert document.ir is not None
  assert document.ir["schema_version"] == "1.2.0"
  ```

  Query the current IR region-kind vocabulary before writing code that branches
  on region kinds:

  <!-- tested-example: supported-region-kinds -->
  ```python
  from stilyagi import engine

  assert "heading" in engine.supported_region_kinds()
  assert "link_title" in engine.supported_region_kinds()
  ```

- `stilyagi.model` is the future home for document, region, sentence, and
  token runtime objects.
- `stilyagi.config.StilyagiConfig` is the Python-side configuration boundary.
- `stilyagi.diagnostics.Diagnostic` is the Python-side diagnostic boundary.
- `stilyagi.nlp` is the future natural-language-processing (NLP) provider and
  provider-configuration boundary.
- `stilyagi.plugins` defines the entry-point group names that future external
  rule and capability packages will use.
- `stilyagi.rules` and `stilyagi.rules.builtin` reserve the bundled-rule and
  third-party-rule namespace layout.

Users migrating from the provisional repository layout should also note one
removal:

<!-- tested-example: legacy-smoke-module-removal -->
```shell
python -m stilyagi.smoke
```

The supported smoke-check entrypoint is `python -m stilyagi.smoke`. It exits
with status `0` when the embedded Rust extension is installed and reachable
from Python, and `1` on any smoke-check failure.

The same check is available as a public Python API:

<!-- tested-example: smoke-check-api -->
```python
from stilyagi.smoke import SmokeCheckError, smoke_installed_package

try:
    smoke_installed_package()
except SmokeCheckError as err:
    print(f"Bridge check failed: {err}")
```

`stilyagi.pure` was a compatibility shim from the pre-workspace layout and is
no longer part of the supported package contract. Use
`smoke_installed_package()` when code needs to prove the installed package can
cross the Python-to-Rust bridge; it raises `SmokeCheckError` for bridge errors,
unexpected return types, and document validation failures.

The new extraction path is intentionally narrow in this slice:

- `stilyagi.engine.extract_document(...)` is the supported public API for the
  first real Rust extraction call.
- `model.Syntax.MARKDOWN` and `model.Syntax.PYTHON_DOCSTRING` are currently
  implemented for that API.
- `model.Syntax.RUST_DOC_COMMENT` is implemented for that API.
- Markdown documents, Python docstrings, and Rust doc comments expose a
  parsed `document.ir` mapping containing the canonical IR envelope. That
  mapping includes schema metadata, `line_index`, tree nodes, region
  `segments`, and content hashes.
- Canonical IR from any of the three producers restores through
  `engine.hydrate_ir_json`. Hydration follows the schema's minor-compatibility
  rule: a document whose major schema version matches is accepted, and one with
  an unknown major version is rejected.
- `schema_version` is a semantic version. Only the major component decides
  compatibility, so `1.2.0+build.7` and `1.3.0-rc.1` are both accepted by a
  `1.x` reader. A string that is not a semantic version is rejected.
- Upgrade the reading installation before passing it a document produced by a
  newer one. A `stilyagi` release older than this one required an exact schema
  version match, so it rejects a `1.2.0` document; an upgraded reader accepts
  any same-major document, including documents from older producers.
- Every producer validates its IR envelope against the source before returning
  it, in release builds as well as debug. Markdown rejects a document whose
  nodes, trees, regions, or segments disagree with the source, naming the fault
  in a specific `ir-*` rule id. The Python and Rust docstring producers instead
  record a recoverable `python-envelope-invalid` or `rust-envelope-invalid`
  error on the document, like the other extraction anomalies, and return the
  partial document. Neither path echoes segment prose:
  `ir-segment-source-mismatch` names the region, byte length, and span instead
  of the disputed bytes, so a log or snapshot cannot reproduce rejected
  document content.
- Markdown IR regions currently include text-bearing `heading`, `paragraph`,
  and `table_cell` regions; structural `list_item` and `blockquote` container
  regions; source-backed whole-block `frontmatter`; and synthetic decoded
  `image_alt` and `link_title` regions.
- Python docstring extraction emits `python_docstring` regions for module,
  class, and function docstrings. Each region includes source-backed `segments`
  and `owner` metadata in `document.ir`, so later rules can tell whether the
  prose belongs to a module, class, method, or function without walking raw
  Python syntax nodes.
- `document.regions` exposes the same supported region-kind spellings as a
  compact typed Python view. Inspect `region.kind` and `region.text` for common
  workflows, and use `document.ir["regions"]` when byte spans, scopes, or
  segment origins are needed.
- When `document.ir["regions"]` contains an unknown future region kind, the
  Python adapter logs a warning and preserves the region in `document.ir`
  rather than rejecting the document.
- `list_item` and `blockquote` regions are containers. Their prose normally
  appears in child regions linked through `parent_region`.
- `image_alt` and `link_title` expose decoded lint text. They are inspection
  surfaces in `document.ir`, but their segments are synthetic until
  byte-accurate edit spans are implemented.
- `stilyagi._stilyagi_rs` remains an internal bridge module. User code should
  call `stilyagi.engine.extract_document(...)` rather than importing the raw
  bridge directly.

### Supplying a source identity

`stilyagi.engine.extract_document(...)` and
`stilyagi.engine.extract_document_result(...)` accept keyword-only `path` and
`uri` arguments. Each value is recorded verbatim in canonical IR under
`document.ir["document"]`: the default `None` records `null`, and a supplied
string is stored without normalization or validation. Neither value affects the
content hash, and neither identifies a file Stilyagi may write. The earlier
`source_path` keyword is replaced by `path`; update a call that passed
`source_path=...` to pass `path=...` instead.

<!-- tested-example: engine-extract-source-identity -->
```python
from stilyagi import engine, model

result = engine.extract_document_result(
    "# Heading",
    model.Syntax.MARKDOWN,
    path="docs/notes.md",
    uri="urn:stilyagi:notes",
)
assert result.document.ir["document"]["path"] == "docs/notes.md"
assert result.document.ir["document"]["uri"] == "urn:stilyagi:notes"

anonymous = engine.extract_document("# Heading", model.Syntax.MARKDOWN)
assert anonymous.ir["document"]["path"] is None
assert anonymous.ir["document"]["uri"] is None
```

A minimal Python docstring extraction example:

<!-- tested-example: docstring-extraction-example -->
```python
from stilyagi import engine, model

source = '''"""Module docs."""


class Example:
    """Class docs."""
'''

document = engine.extract_document(source, model.Syntax.PYTHON_DOCSTRING)
assert [region.kind for region in document.regions] == [
    "python_docstring",
    "python_docstring",
]
assert document.ir is not None
assert document.ir["regions"][1]["owner"] == {
    "kind": "class",
    "name": "Example",
    "qualname": "Example",
}
```

> **Bridge helpers:** `stilyagi_extract::RegionKind::ALL` and
> `RegionKind::ir_region_kind()` are Rust-internal bridge helpers and are not
> exposed across the Python boundary. Use `engine.supported_region_kinds()` as
> the Python-facing source of truth for supported region kinds. See the
> [RegionKind and typed ExtractRegion API](developers-guide.md#regionkind-and-typed-extractregion-api)
> for the Rust details.

### Calling `check` from Python

`cli.run_check` is part of the public import surface, and this release adds a
`collaborators` keyword to it:

<!-- tested-example: run-check-api -->
```python
from stilyagi import cli

exit_code = cli.run_check(cli.CheckOptions(targets=("docs",)))
```

`options` is still positional, so an existing `cli.run_check(options)` call is
unaffected. `collaborators` is keyword-only (`run_check` declares it after a
bare `*`), and it takes a `cli.CheckCollaborators` bundle so a test can inject
the pipeline's boundaries — the config resolver, renderer, rule runner, output
stream, and error reporter — without constructing a command line:

<!-- tested-example: run-check-collaborators -->
```python
from stilyagi import cli


def my_rules(_request):
    """Run no rules; a stand-in for a project's own runner."""
    return []


exit_code = cli.run_check(
    cli.CheckOptions(targets=("docs",)),
    collaborators=cli.CheckCollaborators(rule_runner=my_rules),
)
```

Omitted fields fall back to their production defaults. There is deliberately no
`writer` field: a mutating run reaches the filesystem through the real executor
rather than through an injected boundary, so a collaborator for it would
advertise an injection point that does nothing. Injection is a testing
affordance, not a supported extension point for changing command behaviour.

## 1b. Package smoke check

Stilyagi ships a built-in smoke check that confirms the embedded Rust extension
module is correctly installed and reachable from Python. It is available as a
CLI entrypoint:

<!-- tested-example: smoke-cli-entrypoint -->
```shell
python -m stilyagi.smoke
```

The command exits with status `0` when the bridge is healthy and `1` on any
failure, making it suitable for Makefile targets and CI steps.

The same check is also callable programmatically:

<!-- tested-example: smoke-check-programmatic-api -->
```python
from stilyagi.smoke import SmokeCheckError, smoke_installed_package

try:
    smoke_installed_package()
except SmokeCheckError as err:
    print(f"Bridge check failed: {err}")
```

`smoke_installed_package()` accepts an optional `extract_fn` keyword argument
for testing purposes; in normal use the default `engine.extract_document` is
used. `SmokeCheckError` is a `RuntimeError` subclass raised for any failure,
including bridge errors, unexpected return types, and document validation
failures.

## 2. What this does and does not promise

The accepted v1 contract is narrower than the architecture's long-term
ambitions. Stilyagi is intentionally fixing a small, explicit day-one promise
before broader syntax and locale work lands.

It does promise:

- one package-oriented installation story for v1;
- one in-process runtime boundary between Python orchestration and Rust
  extraction;
- no mandatory helper-binary management in normal use;
- a global `-V` / `--version` flag alongside the `version` subcommand;
- a `--no-cache` option for `stilyagi check`;
- stable support for Markdown documents, Python docstrings, and Rust
  documentation comments; and
- English as the only formally supported v1 locale.[^1][^4]

It also promises that `dump-ir` and related debugging or fixture workflows will
use canonical JSON output, even though the in-process runtime may use a more
efficient transport internally.[^4]

It does not yet promise:

- the final release command set or release channels;
- full Markdown with JSX (MDX) support as part of the stable v1 syntax matrix;
- support for locales beyond English;
- installation routes outside the Python Package Index and the sdist, such as
  a system package or a standalone installer; or
- broader rule-debugging workflows beyond canonical IR inspection.[^3]

## 3. Supported surfaces in v1

The stable v1 support matrix currently covers these prose surfaces:

- Markdown files;
- Python docstrings; and
- Rust documentation comments.[^4]

MDX remains preview-only. That means the architecture may continue to explore
it, but users should not yet depend on MDX behaviour as part of Stilyagi's
stable v1 contract.[^4]

The command-line interface (CLI) recursively discovers `.md`, `.markdown`,
`.mdc`, `.py`, and `.rs` files. MDX and Python stubs remain outside the default
set until their support graduates into the stable matrix. Directory discovery
skips the known build and cache directories `.eggs`, `.git`, `.mypy_cache`,
`.nox`, `.pytest_cache`, `.ruff_cache`, `.stilyagi_cache`, `.tox`, `.uv-cache`,
`.uv-tools`, `.venv`, `.venv-release-smoke`, `.vtcode`, `__pycache__`, `build`,
`dist`, `node_modules`, `site-packages`, and `target`; files with other
extensions are skipped. V1 has no `include` or `exclude` configuration for
changing that fixed set.

### Checking mixed repositories with `stilyagi check`

The first command-line surface in v1 is `stilyagi check`. It discovers
supported targets recursively, resolves the nearest supported configuration for
each file, and renders deterministic diagnostics. Recoverable extraction
anomalies are warnings; authored suppression-directive mistakes are errors. The
text output ends with
`checked N files (M skipped, K unreadable); E errors, W warnings`, and JSON
output contains the same counts in its `summary` object. See the
[mixed-source discovery change notes](mixed-source-discovery-notes.md) for a
concise overview of this behaviour.

Markdown extraction is cached under the configured cache directory. Cache hits
reuse only the canonical extracted IR; current rules, diagnostics, and fix
planning still run. `--no-cache` forces fresh extraction without reading,
creating, or writing persistent cache state. Stdin and the verification pass
after `--fix` also always extract the current source again. Cache write errors
warn and fall back to fresh extraction.

Cache entries are treated as untrusted input, because any process that can
write the cache directory can rewrite one. An entry that is too large or whose
JSON the decoder refuses is discarded as if it were corrupt, and the file is
extracted afresh; this costs one extraction, not a failed run. The ownership
marker is bounded too, and `stilyagi clean` reports a marker above its limit as
a fault without removing the namespace that holds it.

Use `stilyagi clean` to remove recognized caches beneath the current working
directory. It preserves the configured parent directory, unknown files, source
files and symlink targets. Cleanup needs no project configuration and returns
status `2` if a safe cleanup operation fails. Cache entries do not expire
automatically.

#### Output formats

Use `--output-format text` (the default) for human-readable output: one line
per diagnostic followed by a summary line. Use `--output-format json` for
machine-readable output: a stable JSON document with no summary sentence
appended to it, so what a consumer parses is the document alone. A run that
changes nothing hands that document alone to the stream; a run that writes
files reports to standard error, which it shares with its rerun hint and its
log records, so a consumer of that run extracts the document from the stream
rather than treating the stream as the document. In both cases the summary line
itself is text-format output only, and the same sentence is still logged at
`--verbose`. `--output-format sarif` is planned for a later slice and is not
yet available; requesting it fails with a message stating it is planned but not
yet available.

#### Verbosity and progress logs

Three flags control how much the command narrates what it did. The diagnostics
themselves are unaffected: all three change logging only, never which findings
are reported or what the exit code is.

| Flag        | Level logged | Formatted fields                       |
| ----------- | ------------ | -------------------------------------- |
| *(none)*    | `WARNING`    | No; warnings print unformatted.        |
| `--verbose` | `INFO`       | Yes.                                   |
| `--quiet`   | `WARNING`    | Yes.                                   |
| `--silent`  | `WARNING`    | Yes; currently identical to `--quiet`. |

`--verbose` is the only flag that raises the level above warning. It is what
shows the progress records: which files were discovered, what the planner
decided per file, how long a pass took. Progress records go to standard error,
so `--verbose` never contaminates a pipeline. Each begins with a level, the
emitting logger, and the message:

<!-- tested-example: verbose-progress-record -->
```text
INFO stilyagi.cli: check pass finished (checked_files=1, elapsed_ms=1,
operation='collect_checked_files')
```

The parenthesized tail is the record's structured fields. They carry the values
the message alone cannot — file identity, counters, durations — and they are
rendered in a fixed alphabetical order so two runs are comparable by eye. The
fields a run emits depend on what it did; the ones a `check --diff` run emits
are described under
[Previewing fixes with `--diff`](#previewing-fixes-with---diff).

A warning is always shown, whatever the flags. What `--quiet` and `--silent`
change is its *shape*: with no flag the command installs no log handler and
Python's unformatted `lastResort` handler prints the bare message, while
`--quiet` or `--silent` install the structured handler, so the same warning
arrives with its level and logger name attached, followed by the diagnostics
line the reporter writes to standard error. Neither flag hides a warning, and
neither is a muting switch for standard error; redirect it if a caller needs
silence.

`--quiet` and `--silent` currently select the same level and handler; the two
names are kept because they read differently at a call site.

#### Projection anomaly records

The projection drops or demotes any part of the extracted IR it cannot use,
rather than diagnosing against bytes it cannot verify. `--verbose` reports that
recovery as one record per affected document:

<!-- tested-example: projection-anomaly-record -->
```text
projection recovered anomalies: total=1; source_mismatch=1
```

At `--verbose` the record is rendered like every other progress record. The
level and the emitting logger, `INFO stilyagi.engine.projection_anomalies:`,
come before the message, and the parenthesized fields
`operation='projection_anomalies'` and `path='docs/example.md'` follow it, in
the fixed alphabetical order described under
[verbosity and progress logs](#verbosity-and-progress-logs). The `path` field
is the reported path of the checked file, never the document's text: the
argument named on the command line, or, when that argument is a directory, the
path discovery built for a file found beneath it. A `--verbose` run over a
directory therefore discloses the names of the files it discovered, not only
the arguments on the command line. The labels are a fixed vocabulary:

- `malformed_node` and `invalid_node_span`: a node entry could not be read, or
  its span is not an ordered, non-negative pair of UTF-8 boundaries inside the
  source.
- `malformed_region` and `malformed_segment`: a region or segment entry could
  not be read.
- `invalid_segment_span`: a segment's `source` could not be read as a span at
  all — an offset is missing or not an integer, an offset is negative, or the
  end precedes the start.
- `source_mismatch`: the span is well ordered but does not address the
  segment's own text: it runs past the end of the source, it is not aligned to
  a UTF-8 boundary, or the bytes it covers decode to something else.

A recovered anomaly is not a finding. It does not appear in the diagnostics,
does not change the exit code, and does not mean the document is wrong; it
means a rule saw less of the document than it contains. A count that persists
across runs points at the extractor rather than at the file.

#### Verbose metrics

Use `--verbose` to include a `stilyagi check metrics: {...}` JSON snapshot on
standard error. This snapshot uses Stilyagi-owned bounded counters and
histograms and is independent of the process-global metrics recorder. The
normal diagnostics and run summary remain on standard output. If an embedding
host has installed a recorder, existing metrics-facade calls continue to reach
it; Stilyagi neither claims nor replaces that recorder.

The `stilyagi_check_phase_duration_seconds` histogram has the fixed labels
`discovery`, `read`, `extract`, `config`, `rules`, `render`, and `total`. The
`total` observation measures one whole `stilyagi check` invocation.

#### Configuration

Pass `--config` with an explicit config file path or an inline TOML fragment to
supply configuration directly. Use `--isolated` to bypass configuration
discovery entirely.

#### Builtin rules

The builtin pack ships three deterministic Markdown rules and three opt-in
documentation rules. None of them uses a natural language processing (NLP)
component, downloads a model, or makes a locale claim.

| Code      | Name                  | Severity | Offered fix                                   |
| --------- | --------------------- | -------- | --------------------------------------------- |
| `MD001`   | `heading-depth`       | error    | Manual only; no edit is proposed.             |
| `STY001`  | `repeated-word`       | warning  | Unsafe suffix removal; needs explicit opt-in. |
| `TERM001` | `banned-term`         | error    | None.                                         |
| `DOC001`  | `summary-separation`  | warning  | None; needs explicit opt-in.                  |
| `DOC002`  | `summary-punctuation` | warning  | None; needs explicit opt-in.                  |
| `DOC003`  | `owner-only-summary`  | warning  | None; needs explicit opt-in.                  |

*Table 2: The builtin rules, their default severities, and fixability.*

`MD001` reports a heading whose depth is more than one greater than the
previous heading. The first heading may be any depth. The diagnostic covers the
whole heading node, marker included, and it cannot be fixed automatically
because the `#` marker is not source-backed text that a rule may rewrite.

`STY001` reports an adjacent repeated word inside one prose segment, for example
`the the`. Matching is exact and case-sensitive, and only ASCII spaces or tabs
may separate the tokens; a line break, markup boundary, punctuation, inline
code, or different spelling ends the run. The diagnostic covers the second
word, and the proposed edit removes the repeated suffix, leaving one word. That
edit is classified **unsafe**, so `--fix` alone withholds it and the text
output names `--unsafe-fixes`.

`TERM001` is opt-in. It does nothing until it is selected *and* given at least
one term. Each term must be a single alphabetic word; a multi-word, empty, or
non-alphabetic term is a configuration error (exit code `2`). Comparison folds
Unicode case by default; `case_sensitive = true` requires the configured
spelling. The rule reports the original token span and never offers a fix.

#### Builtin documentation rules

`DOC001`, `DOC002`, and `DOC003` read Python docstrings and Rust documentation
comments (`///` and `//!`). Standalone Markdown and ordinary comments are
outside their surface: an ordinary `#` comment in Python, a `//` comment in
Rust, and any Markdown paragraph never earns one of these codes.

| Code     | Syntaxes                              | Owner kinds                                                                                                         |
| -------- | ------------------------------------- | ------------------------------------------------------------------------------------------------------------------- |
| `DOC001` | Python `python_docstring`             | `module`, `class`, `function`                                                                                       |
| `DOC002` | Python and Rust documentation regions | Any owner state, including an absent owner                                                                          |
| `DOC003` | Python and Rust documentation regions | Python `class`, `function`; Rust `struct`, `enum`, `union`, `trait`, `function`, `const`, `static`, `type`, `macro` |

*Table 3: The documentation rules' supported syntaxes and owner kinds.*

Each rule is inert until its own table sets `enabled = true`. The default
`lint.select` already includes the `DOC` prefix, so selection alone cannot
express opt-in.

<!-- tested-example: doc-rules-enable-toml -->
```toml
[rule.DOC001]
enabled = true

[rule.DOC002]
enabled = true

[rule.DOC003]
enabled = true
```

`DOC001` reports a Python docstring whose summary line runs straight into
further explanation. The first nonblank line is the summary; a one-line
docstring, or one followed by a blank line, passes. The finding anchors on the
first non-whitespace character of the second content line, so an indented
second line reports its first visible character. Blank-only docstrings are
skipped, because missing documentation is not checked.

`DOC002` reports a summary that does not end in `.`, `!`, or `?`. The candidate
is the first nonblank line of a Python docstring or the first paragraph of a
Rust documentation comment. The finding anchors on the summary's final visible
character. The check is deliberately conservative and is not a Markdown parser:
a candidate containing a backtick, backslash, square or angle bracket, emphasis
marker, or double quote is skipped, as is any whose lines begin with a Markdown
heading, block quote, list marker, fence, thematic break, or doctest prompt.
The exclusion is by content, not by comment form: a plain Rust block comment
such as `/** Read records */` is checked like any other candidate, while one
whose lines carry the conventional decorative `*` prefix is skipped because
that asterisk is an emphasis marker. Decorative prefixes are never stripped.

`DOC003` reports a summary that only repeats the documented owner's name.
Matching is whole-summary and case-sensitive. A function's summary may name
itself with `()` and any summary may end with one period. Python module owners,
Rust module, `impl`, and fallback item owners, and anonymous owners are
skipped, because none has a name a summary should describe by itself. `DOC002`
and `DOC003` may both report the same summary; both findings are kept.

All three rules are warnings, propose no edit, and therefore leave the exit
status at `0`. A malformed `enabled` value is a configuration error (exit code
`2`) even when the rule is ignored or unselected.

The tables below configure a standalone `.stilyagi.toml` or `stilyagi.toml`.
Stilyagi discovers those files, or `pyproject.toml`, in the target's directory
and then its ancestors; inside `pyproject.toml` every table gains a
`tool.stilyagi` prefix.

<!-- tested-example: standalone-config-toml -->
```toml
# .stilyagi.toml or stilyagi.toml
[lint]
select = ["MD", "STY", "TERM"]
ignore = ["STY001"]

[lint.per-file-ignores]
"docs/generated/*.md" = ["MD"]

[rule.TERM001]
terms = ["obviously", "clearly"]
case_sensitive = false
```

<!-- tested-example: pyproject-config-toml -->
```toml
# pyproject.toml
[tool.stilyagi.lint]
select = ["MD", "STY", "TERM"]
ignore = ["STY001"]

[tool.stilyagi.lint.per-file-ignores]
"docs/generated/*.md" = ["MD"]

[tool.stilyagi.rule.TERM001]
terms = ["obviously", "clearly"]
case_sensitive = false
```

`lint.select` defaults to `["MD", "DOC", "PUN", "STY", "PYDOC"]`, so `MD001` and
`STY001` run without configuration while `TERM001` and the `DOC` rules stay
dormant until each is given its own opt-in. An entry may be a full code such as
`STY001`, a prefix such as `STY`, or `ALL`. Prefixes expand against the builtin
codes that are actually enabled. `lint.ignore` is applied after `select` and
wins regardless of which prefix is longer. `lint.per-file-ignores` maps a glob
to codes; the glob is matched against the path relative to the directory
holding the effective config file, and `*` crosses directory separators.

The whole pack is disabled when `plugins` omits `builtin`:

<!-- tested-example: plugins-empty-toml -->
```toml
plugins = []
```

Each finding is filtered by its primary span's start byte. The supported
directives are:

<!-- tested-example: inline-directives-markdown -->
```markdown
<!-- stilyagi: disable STY -->
<!-- stilyagi: enable STY001 -->
<!-- stilyagi: ignore-next MD001 -->
<!-- stilyagi: ignore-file -->
```

`disable` and `enable` toggle named codes or prefixes from that point in the
document; `enable STY001` re-enables just that code inside a disabled `STY`
range. Repeated disables are harmless, an unmatched `enable` does nothing, and
an unclosed disable lasts to the end of the file. `ignore-file` covers the
whole document, and an empty code list there means every builtin. `ignore-next`
consumes the next nonempty heading, paragraph, or table-cell unit, so a blank
line between the directive and the text it protects is allowed.

JSON output carries the byte contract directly. Each diagnostic has a `span`
object with `byte_start` and `byte_end` offsets into the original file, or
`null` when no byte span is attached. A `null` span does not mean the location
is unknown: a diagnostic mapped from an extractor error can still carry
`location.line` and `location.column`, and consumers should keep those
coordinates. `fix_applicable` says whether the rule offered a fix at all.
`fix.applicability` distinguishes a `manual` fix from an `unsafe` one.

#### Inspecting effective configuration

Use `stilyagi config` to inspect the effective configuration for the current
working directory. Add `--target PATH` to inspect one existing file or
directory without linting it. Pass a TOML dotted key, such as `lint.select` or
`extract.markdown.gfm`, to show one value or table. The output includes schema
defaults and preserved settings.

The command accepts the same `--config`, `--isolated`, `--select`, `--ignore`,
and `--extend-select` options as `check`. It observes the same configuration
precedence and selection translation, and it does not write config files or
create a cache. It does not load user-level configuration.
`--output-format text` is the deterministic human-readable default; use
`--output-format json` for a machine-readable result.

For JSON output without a key, `values` contains the complete effective
configuration and `origins` maps each leaf path to its source. For example,
`stilyagi config lint.select --output-format json` returns this shape:

<!-- tested-example: config-effective-json -->
```json
{
  "key": "lint.select",
  "value": ["MD", "DOC", "PUN", "STY", "PYDOC"],
  "origins": {
    "lint.select": {
      "kind": "default",
      "source_file": null,
      "cli_overridden": false
    }
  }
}
```

Origins distinguish `default`, `file`, `inline`, and `flag` values. File
origins name the file that defined the value, including inherited values.
Inline and flag overrides set `cli_overridden` and retain the displaced file
path when one supplied the previous value. Tables report origins for their
descendant leaves, while an empty table has its own origin. Key components that
are not bare keys are quoted, because a component may itself contain dots: a
`per-file-ignores` glob such as `*.md` is reported as
`"lint.per-file-ignores.\"*.md\""`. A key printed this way can be passed back
to the command unchanged and selects the same value. An unknown key, missing
target, invalid TOML, or cyclic `extend` returns status 2, writes an error to
standard error, and leaves standard output empty.

#### Standard input

Pass `-` as the target to read a supported source from standard input instead
of from files on disk. Use `--stdin-filename PATH` to attribute diagnostics to
PATH rather than the default `<stdin>`. The filename's final suffix selects the
extractor; without a filename, Stilyagi uses Markdown. An unregistered suffix
is skipped with a warning, as it is for a file on disk. Combining `-` with file
targets is a usage error (exit code 2).

The canonical IR records the same reported name. A `--stdin-filename` value
becomes the IR document's `path`; an unnamed stream records `path` as `null`
because `<stdin>` names no source. The IR path is reporting metadata only: it
never identifies a file Stilyagi may write.

#### Previewing fixes with `--diff`

`stilyagi check --diff` plans the safe fixes for each file and prints a unified
patch instead of changing anything. No source byte on disk is touched. The
patch uses `a/<path>` and `b/<path>` headers with three lines of context, so it
is accepted by `git apply`:

<!-- tested-example: diff-patch-to-file -->
```shell
stilyagi check --diff > fixes.patch
git apply fixes.patch
```

Under `--diff`, standard output carries the patch and nothing else. The
rendered diagnostics and the summary line move to standard error, so a shell
pipeline can consume the patch directly:

<!-- tested-example: diff-patch-pipe -->
```shell
stilyagi check --diff | git apply
```

An empty patch means no safe fix preview was rendered, which does not by itself
mean there was nothing to fix. Three situations produce one, and they do not
share an exit status:

- Nothing was reported for the checked files. The run exits `0`.
- A diagnostic was reported but carries no *safe* fix — it is unsafe, or a
  configuration such as `lint.unfixable` filtered it out — so nothing was
  eligible to preview. The run exits `1`.
- A fix was eligible and the planner refused it, most often because its span
  falls outside source-backed text. The refusal is reported on standard error
  and the run exits `1`.

A `--diff` run exits `1` whenever a *failing* diagnostic is present, whatever
the preview would apply, because the preview deliberately leaves the source for
the user to apply. A failing diagnostic is one at error severity: a run whose
only diagnostics are warnings exits `0`, the same as a run with none. The
severity policy is the one [Exit codes](#exit-codes) describes, and `--diff`
does not vary it. Only the first case above is a clean run, and only it exits
`0`.

The three cases are indistinguishable from the output alone: all three write a
byte-empty standard output and may write nothing to standard error. To tell
them apart, run with `--verbose` and read the `render_diff` record, which is
emitted once per `--diff` run:

<!-- tested-example: diff-rendered-record -->
```text
INFO stilyagi.check_outcome: diff rendered (elapsed_ms=0, operation='render_diff',
patch_byte_count=0, patched_files=0, planned_files=1)
```

| Field              | Meaning                                                     |
| ------------------ | ----------------------------------------------------------- |
| `planned_files`    | Files the planner produced a plan for.                      |
| `patched_files`    | Files whose plan rendered a non-empty patch.                |
| `patch_byte_count` | Bytes of the patch written to standard output, as measured. |
| `elapsed_ms`       | Whole milliseconds spent rendering the patch.               |

`patch_byte_count` counts the patch as written, not the replacement document. A
unified diff carries a header, hunk context and markers the replacement does
not, so the two quantities differ and only this one describes the artefact.

The pair of counters is the diagnostic: a run where `planned_files` is non-zero
and `patched_files` is zero planned something and emitted nothing, which is
cases two and three above. A run where both are zero had nothing to plan, which
is case one. `patch_byte_count` is `0` in every empty-patch case, so it cannot
distinguish them by itself.

#### Applying fixes with `--fix`

`stilyagi check --fix` applies the safe fixes to the files on disk.
`stilyagi check --fix --unsafe-fixes` additionally applies fixes that a rule
marked unsafe. `--unsafe-fixes` on its own is accepted and changes nothing, as
its help text says it requires `--fix` to take effect.

`--fix` combined with `--diff` is a usage error (exit code 2). The two flags
cannot silently outrank one another, so the pair is rejected rather than given
an implicit winner.

A `--fix` run that writes at least one file reports on standard error and
prints a note that re-running may apply further fixes. That note is honest
rather than cautious: applying a fix can expose further fixable text, because
an insertion shifts the spans after it. `--fix` is not a fixpoint loop — one
run applies one round of fixes, and any diagnostics that remain are reported,
not applied. Run it again if the note appears.

A `--fix` run that writes nothing reports exactly like a plain check, on the
ordinary stream, so `--fix` on an already-clean tree is byte-identical to a
check without it. That is the outcome whenever no diagnostic the run reports
carries a fix this run may apply.

##### Why a fix can be refused

Stilyagi only edits text it can trace back to the original file byte-for-byte.
Each proposed edit has to name a byte range that lies wholly inside one
source-backed region of the file as it was read. An edit that names a range
outside the file, that cuts a UTF-8 character in half, that targets text the
extractor synthesized rather than read, or whose region text disagrees with the
source, is refused.

YAML frontmatter is protected on the same footing. A Markdown file that opens
with a fenced YAML metadata block has that block recognized from the file's own
intermediate representation, and the block plus its closing line ending is
preserved byte-for-byte. Any fix that would touch it is refused, and since the
metadata is not a body region, the refusal is reported as
`fix-error/frontmatter-protected` rather than as a bad span. One insertion is
allowed at the position immediately after the closing line ending. When a
closing line ending is present, that position is the start of the body, so
inserted text lands in front of the body rather than inside the metadata. When
the closing fence ends the file, that position is the end of the source; the
insertion is admitted and then refused by the after-the-fact comparison that
re-extracts the result. Frontmatter keeps this protection under
`--unsafe-fixes`; no level of opt-in edits it.

If the frontmatter cannot be verified — the file claims more than one metadata
region, a region's span is unusable, or the region's text disagrees with the
bytes it claims — then every fix in that file is refused. The file is treated
as having metadata that cannot be vouched for, not as having none.

The protection applies to a file, not to a single fix. If any planned edit
would touch the metadata, every fix for that file is refused, including the
ones that had nothing to do with it, so the file is left exactly as it was
rather than partly repaired around the refusal. The guard also runs in the
other direction: an edit is refused when applying it would leave the result
opening with a fenced YAML block that the file did not already have. A fix
cannot create metadata, and therefore cannot create a protected region that
later edits must work around. Overlapping, unverifiable, and newly created
metadata are all refused under the same `fix-error/frontmatter-protected`
identifier.

Two edits that overlap and are not identical are a conflict. **A conflict
leaves the whole file completely unmodified** — including fixes that had
nothing to do with the conflict. Resolving the conflict needs a human. This is
the conservative direction: a partly-fixed file whose plan differs between runs
would be harder to audit than a file that was left alone.

Every refusal is reported and states that the file was not modified. Most also
name the rule codes responsible:

<!-- tested-example: fix-error-synthetic-span -->
```text
fix-error/synthetic-span: docs/notes.md: PUN201: span is not source-backed;
file was not modified
```

Two identifiers name no rule, because no rule proposed the edit they refuse. A
stream input and a file that changed on disk are both discovered after the
rules have run, so their lines carry the reason alone:

<!-- tested-example: fix-error-changed-on-disk -->
```text
fix-error/changed-on-disk: docs/notes.md: the file changed on disk after it was
planned, so the planned edits were not written; file was not modified; no edits
were applied to this file
```

| Identifier                        | Meaning                                               |
| --------------------------------- | ----------------------------------------------------- |
| `fix-error/invalid-span`          | The byte range is outside the file.                   |
| `fix-error/non-utf8-boundary`     | The byte range cuts a UTF-8 character in half.        |
| `fix-error/synthetic-span`        | The range targets text the extractor synthesized.     |
| `fix-error/source-mismatch`       | The region's text disagrees with the source bytes.    |
| `fix-error/frontmatter-protected` | The edit touches, or cannot verify, YAML frontmatter. |
| `fix-error/overlapping-edits`     | Two non-identical edits overlap.                      |
| `fix-error/standard-input`        | The input came from a stream, which is never written. |
| `fix-error/changed-on-disk`       | The file changed between planning and writing.        |
| `fix-error/write-failed`          | The filesystem refused the write.                     |

*Table 1: Refusal identifiers a `--fix` or `--diff` run can report.*

These identifiers are engine reports, not rule codes. They cannot be silenced
with `--select`, `--ignore`, or a suppression comment, because they are the
evidence that a rule's proposed edits were unusable — silencing them would hide
the fact that a file is still not fixed.

They do not change the exit status, with one exception. The diagnostic that
prompted a refusal is still standing, so the run already exits `1` without the
refusal contributing anything. `fix-error/write-failed` is the exception: a
filesystem that refuses the write is an environment fault, not a planning
decision, so it exits `2`, like any other operational error.

##### Fixes and standard input

A file read from standard input is never written to disk. `--stdin-filename`
names the input for reporting only; it does not identify a file to write. Under
`--fix`, therefore, a piped document's repaired text is written to standard
output, and the diagnostics and summary move to standard error:

<!-- tested-example: fix-stdin-rewrite -->
```shell
stilyagi check --fix - --stdin-filename README.md < README.md > fixed.md
```

The exit status describes the files on disk, and a stream input is never one of
them: the run re-checks only the files it wrote, so a diagnostic the planning
pass found on a stream input is never cleared by the repair. Any such
diagnostic still forces exit `1`, even though the repaired text is on standard
output. The repaired text is the result to capture; the status tells you what
remains on disk, not whether the pipe succeeded.

##### Which fixes are eligible

Two independent settings decide whether a diagnostic can become an edit.

- `lint.fixable` and `lint.unfixable` are code-prefix lists that decide which
  diagnostics may contribute edits to a plan. `lint.fixable` defaults to
  `["ALL"]`; `lint.unfixable` defaults to empty and is checked after
  `lint.fixable`, so a code matching both is refused.
- `--select` and `--ignore` decide which rules run at all.

The two are orthogonal, and deliberately so. A rule excluded by `--ignore`
produces no diagnostic and therefore no edit. A code excluded by
`lint.unfixable` still produces its diagnostic and still exits `1` — it is
simply never planned over. A fix setting is not a way to hide a finding:

<!-- tested-example: fixable-unfixable-toml -->
```toml
[lint]
fixable = ["MD", "PUN"]
unfixable = ["PUN201"]
```

#### Exit codes

The command exits with one of three codes:

- `0` — no error diagnostics found; warnings alone do not fail the command.
- `1` — one or more error diagnostics found.
- `2` — error: a failed file read, invalid configuration, an extractor
  failure, a directory traversal failure, a write the filesystem refused, or a
  usage error. If traversal fails after some files have been found, Stilyagi
  checks those files and prints a summary for them before returning `2`; the
  traversal warning goes to stderr.

Under `--fix`, the status is measured rather than assumed: the run re-checks
the files it actually wrote and derives the code from the result. So a fix that
did not remove its diagnostic still exits `1`, and a run that wrote nothing
exits as a plain check would. A file that failed to read or extract still exits
`2`, whether or not other files were written.

The status covers every file the run looked at, not only the ones it wrote. A
file left unwritten — because its edits conflicted, or because it had nothing
fixable — still holds the bytes that were checked, so its diagnostics still
count. Fixing one file therefore cannot hide a surviving diagnostic in another.

A refusal and a write failure mean different things, and only the second
changes the exit code. A conflict is a planning decision: the file is untouched
and the diagnostic that prompted the plan still stands, so the run exits `1`. A
write failure is an environment fault — a full or read-only filesystem — and
exits `2` like any other operational error, because nothing about the source
explains it.

Examples:

<!-- tested-example: check-exit-code-invocations -->
```shell
stilyagi check .
stilyagi check docs/ --output-format json
stilyagi check README.md --isolated
stilyagi check - --stdin-filename README.md
stilyagi check --diff > fixes.patch
stilyagi check --fix .
stilyagi check --fix --unsafe-fixes .
stilyagi check --fix - --stdin-filename README.md < README.md
```

### Inspecting Markdown IR with `stilyagi dump-ir`

Use `dump-ir` to inspect the canonical JSON produced by the Rust extractor:

<!-- tested-example: dump-ir-invocations -->
```shell
stilyagi dump-ir README.md
stilyagi dump-ir docs/ --output-format json
stilyagi dump-ir - --stdin-filename notes.mdc < notes.mdc
```

The command accepts `.md`, `.markdown`, and `.mdc` files. One input emits one
IR object; multiple inputs emit an array, and an empty directory emits `[]`.
The JSON retains Rust's source path, byte spans, line index, content hash,
frontmatter region, and extraction errors. Standard input is accepted only with
`--stdin-filename` naming a Markdown file: the supplied name is recorded as the
IR document's `path` and `uri` is `null`. An unnamed stream is rejected, unlike
`check`, where it records `path` as `null`; see
[Standard input](#standard-input). An input or extraction failure exits `2`
without writing partial JSON. Use `--config`, `--isolated`, and `--no-cache` as
with `check`; `dump-ir` does not accept fix or rule-selection options.
`--no-cache` bypasses persistent reads and writes.

`--verbose` writes the extraction cache counters — hits, misses, invalid
entries, bypasses, and write failures — to standard error. They are the same
fixed fields `check --verbose` reports, and they stay off the JSON stream, so
`dump-ir --verbose` still emits a parseable document on standard output. A
failed cache operation warns with a bounded `storage_<operation>_<category>`
outcome instead of the underlying system message, so a cache directory path
never reaches the log. Each cache read, write, and open is timed in the debug
log under the same bounded operation name.

### Discovering builtin rules with `stilyagi rules`

`stilyagi rules` lists the builtin rule inventory without reading project
configuration, extracting a document, or running a rule. It works in an empty
directory and in a repository whose configuration is malformed, which makes it
useful when a check fails before it can explain itself.

<!-- tested-example: rules-invocations -->
```shell
stilyagi rules
stilyagi rules --output-format json
stilyagi rules --select TERM
stilyagi rules --severity warning
stilyagi rules --preview no --fixable yes
```

Filters combine with logical AND. `--select` matches a case-sensitive code
prefix; `--pack` matches an exact pack name; `--severity` accepts `error`,
`warning`, or `info`; `--preview` and `--fixable` accept `all` (the default),
`yes`, or `no`. An unknown prefix or pack is an empty result, not an error. A
repeated single-valued filter uses its last value. The command exits `0` even
when nothing matches. Text output then prints
`No builtin rules match the supplied filters.`; JSON output keeps its envelope
and reports `{"schema_version": 1, "rules": []}`, so a consumer parsing the
machine-readable form never has to special-case prose.

The list describes the shipped inventory, not the effective configuration of a
particular file. A listed rule may still be unselected, ignored, suppressed, or
disabled by the `plugins` gate. `--fixable yes` selects only `STY001`, because
`MD001` reports a manual suggestion without editing and `TERM001` offers no fix.

#### Inspecting one rule with `stilyagi rule CODE`

`stilyagi rule CODE` prints the complete documentation for one exact,
case-sensitive code:

<!-- tested-example: rule-invocations -->
```shell
stilyagi rule TERM001
stilyagi rule STY001 --output-format json
```

The detail states the default severity, pack, default enablement, preview and
fix status, fix mode, fix guidance, targets, capability requirements,
configuration guidance with TOML, typed options and their boolean variants,
executable examples with their expected exit status, limitations, and
references. An unknown code, a prefix, or a lower-case spelling exits `2` with
an actionable message on standard error and nothing on standard output, even
when JSON output was requested.

<!-- tested-example: rule-unknown-code -->
```shell
$ stilyagi rule MD
stilyagi rule: unknown rule code: MD
$ echo $?
2
```

#### Machine-readable catalogue output

Both commands accept `--output-format text|json`. The text list has fixed
`CODE`, `NAME`, `SEVERITY`, `FIX-MODE`, `DEFAULT`, and `PREVIEW` columns. The
JSON envelopes are schema version 1: `{"schema_version": 1, "rules": [...]}`
for a list and `{"schema_version": 1, "rule": {...}}` for a detail. Each
descriptor carries `code`, `name`, `pack`, `summary`, `explanation`,
`default_severity`, `targets`, `requires`, `requires_nlp`, `fixable`,
`fix_mode`, `fixes`, `enabled_by_default`, `preview`, `configuration`,
`examples`, `limitations`, and `references`. Each target carries `syntax`,
`kinds`, `scope_has`, and `owner_kinds`; an empty `owner_kinds` places no
requirement on the region's owner, including a region that records none. Each
example carries `title`, `source`, `configuration`, `expected_codes`, and the
documented `exit_code`, which is always the integer `0` or `1`. Empty
collections are arrays; booleans are JSON booleans. Errors always use standard
error as text, so a consumer can treat standard output as the machine-readable
result alone.

Fixability describes a capability, not a guarantee. `STY001` can propose an
unsafe edit, which `--fix` applies only with `--unsafe-fixes`; `MD001` reports
manual guidance and never edits; `TERM001` offers no fix at all.

## 4. Locale policy in v1

English is the only formally supported v1 locale. The design keeps locale and
natural-language metadata explicit so other locales can be added later, but v1
does not claim broader best-effort language support.[^4]

For users, that means any language-aware rule behaviour and performance
expectations in the first releases are defined around English only.

## 5. Current state of the product

Stilyagi is still in the roadmap phase where architectural contracts are being
ratified before feature-complete releases land.[^2][^3] The stable user-facing
surface is still the Python package API, but `stilyagi check` is now available
for Markdown, Python, and Rust repositories.

Use `engine.extract_document()` to extract Markdown through the public engine
boundary. Non-blank Markdown input returns typed `document.regions` for
source-backed regions such as `heading`, `paragraph`, and `table_cell`, plus
container and decoded-text region kinds when the source contains lists,
blockquotes, frontmatter, images, or link titles. Blank Markdown input returns
zero regions.

Markdown input also carries a canonical IR envelope on `Document.ir`, and
Python docstring plus Rust doc-comment inputs expose `python_docstring` and
`rust_doc_comment` regions with owner metadata through the same payload.
`engine.supported_region_kinds()` returns the region-kind vocabulary supported
by the installed package version.

The `check`, `config`, `dump-ir`, `clean`, `rule`, and `rules` commands are
available. Markdown extraction caching reuses only canonical IR; each run still
evaluates its current rules and fix plan. `--no-cache` bypasses persistent
cache access, and `clean` removes only recognized Stilyagi cache data beneath
the working directory. The `rule` and `rules` commands read the static builtin
catalogue and never load project configuration. Treat this guide as a record of
the settled user-facing v1 contract rather than as a complete operating manual.

Readers moving from v0.1.0 to v0.2.0 should follow the
[v0.2.0 migration guide](v0-2-0-migration-guide.md), which sets out what must
change, what is worth reviewing, and what is unaffected. The
[Markdown inspection and cache change notes](markdown-inspection-and-cache-notes.md)
collect what the `config`, `dump-ir`, and `clean` commands add, the default
cache behaviour and how to opt out of it, the `.mdc` file type that discovery
now claims, and the frontmatter protection described above, in one place
without claiming a release boundary.

## References

[^1]: [ADR 0002: Ratify the packaging boundary](adrs/adr-0002-ratify-the-packaging-boundary.md)
[^2]: [Developer's guide](developers-guide.md)
[^3]: [Roadmap](roadmap.md)
[^4]: [ADR 0003: Ratify the v1 contract scope](adrs/adr-0003-ratify-the-v1-contract-scope.md)
[^5]: [ADR 0015: Publish the sdist and make releases idempotent](adrs/adr-0015-release-pipeline.md)
