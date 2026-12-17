# Documentation contents

- [Documentation contents](contents.md) lists the current documentation set and
  where each document fits.
- [Stilyagi design](stilyagi-design.md) is the primary technical design for the
  wholesale replacement of the current Vale-oriented repository with the new
  prose, documentation, comment, and docstring linter.
- [Roadmap](roadmap.md) sequences the implementation work into foundations and
  vertical slices, so the project can deliver useful functionality before the
  full architecture is complete.
- [Developer's guide](developers-guide.md) describes the maintainer-facing
  environment setup, Rust and Python boundaries, build workflow, and
  verification flow for the mixed PyO3 package.
- [User's guide](users-guide.md) records the current user-facing promises for
  Stilyagi, including the accepted packaging boundary, supported syntax
  surfaces, and current locale policy for v1.
- [Mixed-source discovery change notes](mixed-source-discovery-notes.md)
  summarize the user-facing discovery behaviour without implying a release
  target.
- [Markdown inspection and cache change notes](
  markdown-inspection-and-cache-notes.md) summarize the `config`, `dump-ir`, and
  `clean` commands, the Markdown extraction cache, and frontmatter protection
  without implying a release target.
- [v0.2.0 migration guide](v0-2-0-migration-guide.md) carries a reader from
  v0.1.0 to v0.2.0: the cache directory to ignore, the `.mdc` files discovery
  now claims, and the frontmatter-protected fix refusals.
- [ExecPlans](execplans/) records approved and in-progress execution plans for
  substantial repository work:
  - [1.1.1 packaging boundary decision ADR](
    execplans/1-1-1-packaging-boundary-decision-adr.md)
    tracks the implementation work that ratifies the v1 packaging boundary
    before later build-spine work lands.
  - [1.1.2 record the v1 syntax scope](
    execplans/1-1-2-record-the-v1-syntax-scope.md)
    plans the documentation-first work that ratifies the remaining v1 syntax,
    IR transport, and locale-policy promises before RFC alignment begins.
  - [1.1.3 harmonize RFC design contracts](
    execplans/1-1-3-harmonize-rfc-design-contracts.md)
    plans the RFC amendment pass that aligns RFCs 0001, 0002, 0003, and 0005
    with the ratified v1 design and ADR contract set.
  - [1.2.1 Python package and Rust crate structure](
    execplans/1-2-1-python-package-and-rust-crate-structure.md)
    plans the repository migration from the provisional `stilyagi/` plus
    `rust_extension/` tree to the long-lived `python/` and `crates/`
    mixed-package skeleton.
  - [1.2.2 Rust-to-Python extraction through the PyO3 bridge](
    execplans/1-2-2-rust-to-python-extraction-call-through-pyo3.md)
    plans the first real document-shaped extraction call from Python into the
    embedded Rust extension without helper-binary transport.
  - [1.2.3 Makefile and CI smoke tests](
    execplans/1-2-3-makefile-and-ci-smoke-tests.md)
    plans the Makefile and CI smoke path that proves development installs and
    release artefacts exercise the same embedded Rust extension boundary.
  - [1.3.1 assemble representative fixtures](
    execplans/1-3-1-assemble-representative-fixtures.md)
    plans the corpus fixture set that supports syntax, extraction, diagnostic,
    and round-trip regression testing.
  - [1.3.2 round-trip test helpers](
    execplans/1-3-2-round-trip-test-helpers.md)
    plans the internal golden IR, CLI snapshot, and fix round-trip helper work
    that lets later slices regression-test spans, segments, diagnostics, and
    edits cheaply.
  - [1.3.3 cold and warm baseline performance probes](
    execplans/1-3-3-cold-and-warm-baseline-performance-probes.md)
    plans the repository-local cold and warm structural performance probes
    that let later slices preserve the structural fast path.
  - [3.1.1 Python docstring extraction](
    execplans/3-1-1-python-docstring-extraction.md)
    plans owner-aware Python docstring extraction for modules, classes, and
    functions, including IR bridge coverage and validation evidence.
  - [3.2.2 builtin documentation rules](
    execplans/3-2-2-add-builtin-docstring-rules.md)
    plans opt-in documentation rules over the rule substrate delivered in
    2.3.1, including bounded owner projection and syntax-target extensions.
  - [maturin and PyO3 compatibility tests](
    execplans/maturin-pyo3-test-upgrade.md)
    plans the maturin pin update, native wheel snapshot coverage, and PyO3
    compile-time compatibility tests that support future build-tool upgrades.
  - [PR #102 layered Python linting](
    execplans/pr-102-layered-python-linting.md)
    records the completed layered Python linting implementation, its locked
    toolchain, configuration validation coverage, and extraction contracts.
  - [2.2.2 safe fix planning and conflict resolution](
    execplans/2-2-2-safe-fix-planning-conflict-resolution.md)
    plans and records the safe-fix planner, `--diff` preview, `--fix`
    execution, and the conflict rules that keep automatic edits auditable.
  - [2.2.3 Markdown inspection and cache commands](
    execplans/2-2-3-cli-sub-commands-for-markdown.md)
    records the approved implementation and acceptance evidence for effective
    configuration inspection, canonical IR dumps, cache bypass and safe
    cleanup.
  - [2.3.1 Markdown rule starter pack](
    execplans/2-3-1-markdown-rules-starter-pack.md)
    plans the approval-gated builtin Markdown rules, source spans, policy
    targeting, and fix validation.
  - [2.3.2 builtin rule discovery commands](
    execplans/2-3-2-stilyagi-rule-code-and-stilyagi-rules.md)
    plans the approval-gated rule catalogue, command output, typed options,
    and discovery verification.
  - [Harden cache entry and ownership-marker reads](
    execplans/issue-295-harden-cache-entry-and-ownership-marker-reads.md)
    records bounding cache-owned reads and classifying JSON decoder refusals
    as recoverable cache misses.
  - [Issue 157 Python coverage scope](
    execplans/issue-157-measure-python-coverage-over-the-package-not-the-tests.md)
    confines the coverage ratchet to the shipped package so test-only pull
    requests cannot lower it.
  - [Issue 23 source identity for IR metadata](
    execplans/issue-23-redesign-markdown-extraction-source-identity-for-ir-metadata.md)
    plans caller-owned `path` and `uri` at the extractor boundary, the
    identity-aware bridge export, and the CLI reporting-identity mapping.
- [Repository layout](repository-layout.md) maps the major repository paths,
  their responsibilities, and the generated or constrained directories that
  contributors should treat carefully.
- [Documentation style guide](documentation-style-guide.md) defines the
  repository-wide writing and Markdown conventions.
- [`rstest-bdd` user's guide](rstest-bdd-users-guide.md) documents the
  repository's Rust BDD test framework conventions.
- [CmdMox user's guide](cmd-mox-users-guide.md) is the imported upstream guide
  for the command-mocking library this repository's Python tests use.
- [CmdMox v0.3.0 migration guide](cmd-mox-v0-3-0-migration-guide.md) records
  the upgrade from CmdMox 0.2.0 to 0.3.0. Both CmdMox documents are vendored
  from the `v0.3.0-beta1` tag and must not be edited by hand.
- [Reliable testing in Rust via dependency injection](
  reliable-testing-in-rust-via-dependency-injection.md) records deterministic
  Rust testing patterns for IO and process-boundary code.
- [Rust testing with `rstest` fixtures](rust-testing-with-rstest-fixtures.md)
  records Rust fixture and parameterized-test conventions.
- [Scripting standards](scripting-standards.md) describes the expectations for
  shell and automation scripts in this repository.
- [Local validation with act and pytest](
  local-validation-of-github-actions-with-act-and-pytest.md) explains the
  current local workflow for validating GitHub Actions behaviour.

## Architecture decision records (ADRs)

- ADRs record narrower implementation and architecture choices that refine the
  main design:
  - [ADR 0001: Select a spell checking provider](
    adrs/adr-0001-select-a-spell-checking-provider.md)
    records the proposed backend choice for dictionary-based spelling support
    and the fallback path if the first provider spike fails.
  - [ADR 0002: Ratify the packaging boundary](
    adrs/adr-0002-ratify-the-packaging-boundary.md)
    records the accepted v1 build and runtime boundary between the Python
    package and the embedded Rust extension.
  - [ADR 0003: Ratify the v1 contract scope](adrs/adr-0003-ratify-the-v1-contract-scope.md)
    records the accepted v1 syntax support matrix, IR transport policy, and
    locale boundary that later roadmap slices may assume.
  - [ADR 0004: Adopt layered Python linting](
    adrs/adr-0004-adopt-layered-python-linting.md)
    records the accepted layered Python linting architecture using Ruff,
    Interrogate, focused Pylint, df12 Pylint, ambrleaks, and Skylos, plus its
    Makefile execution model.
  - [ADR 0005: Scope Markdown region vocabulary](
    adrs/adr-0005-scope-markdown-region-vocabulary.md)
    records the accepted thin-container convention and the reserved
    `frontmatter_field` / source-backing deferrals for Markdown IR regions.
  - [ADR 0006: Adopt docstring owner metadata](
    adrs/adr-0006-adopt-docstring-owner-metadata.md)
    records the accepted owner metadata shape, Python `__qualname__`
    semantics, verbatim docstring extraction, and bounded Python node-store
    policy.
  - [ADR 0007: Adopt Rust documentation-comment owner metadata](
    adrs/adr-0007-adopt-rust-documentation-comment-owner-metadata.md)
    records the Rust `owner` contract reuse, `::` qualified-name semantics,
    verbatim doc-comment extraction, and bounded Rust node-store policy.
  - [ADR 0008: Adopt v1 discovery defaults](adrs/adr-0008-adopt-v1-discovery-defaults.md)
    records mixed-source discovery, extraction-anomaly classification, run
    summaries, and the deliberately deferred discovery-policy work.
  - [ADR 0009: Safe-fix planning and conflict resolution](
    adrs/adr-0009-safe-fix-planning-and-conflict-resolution.md)
    records the admissibility bound, file-atomic conflict abort, machine
    artefact stream ownership, the refusal channel, byte fidelity, and the
    verification re-lint that decides a `--fix` exit status.
  - [ADR 0010: Adopt the `nose` code-duplication gate](
    adrs/adr-0010-adopt-the-nose-code-duplication-gate.md)
    records the blocking duplication gate, its reasoned exception entries,
    scan scope, and detector provisioning policy.
  - [ADR 0011: Pinned nightly and the development build standard](
    adrs/adr-0011-pinned-nightly-and-build-standard.md)
    records the dated-nightly decision, the removed `rust-version`, the
    `mold` and parallel-frontend build standard, the Cranelift verdict, and
    the routes that exclude the standard.
  - [ADR 0012: The source-backed builtin rule contract](
    adrs/adr-0012-adopt-the-source-backed-builtin-rule-contract.md)
    records the per-document projection, span verification, one-time
    tokenization, policy resolution, and the three starter-pack rules.
  - [ADR 0013: Prove the lint policy through readers and compiled fixtures](
    adrs/adr-0013-prove-the-lint-policy-through-readers-and-fixtures.md)
    records the shared readers, the `cargo metadata` seam, the scratch crates
    that copy the workspace tables, and the unique run directory.
  - [ADR 0014: Markdown CLI inspection and cache](
    adrs/adr-0014-markdown-cli-inspection-and-cache.md)
    records the accepted command framing, extraction-cache ownership and
    cleanup boundaries for roadmap 2.2.3.
  - [ADR 0015: Publish the sdist and make releases idempotent](
    adrs/adr-0015-release-pipeline.md)
    records the tag-triggered release pipeline: one sdist beside the native
    wheels, attestation of every artefact, canonical bytes chosen from the
    destinations rather than the build, provenance verified in both
    directions before either destination receives a carried file, and the
    draft-then-publish GitHub Release that makes a re-run converge.
  - [ADR 0016: Declare the Rust surfaces and join the maturin-pyo3 group](
    adrs/adr-0016-declare-rust-surfaces-and-join-the-maturin-pyo3-group.md)
    records the `.concordat` surface declaration that lets the estate's
    dependency-family rule read every workspace manifest, and the
    multi-ecosystem group that protects the independently versioned maturin
    and PyO3 tuple.
  - [ADR 0017: Generalize the IR envelope](
    adrs/adr-0017-generalize-the-ir-envelope.md)
    records the shared envelope validator in `stilyagi-ir`, the separation of
    the source format from the extractor identity, and the major-only
    schema-version compatibility policy.

## Requests for comments (RFCs)

- [RFCs](rfcs/) capture narrower draft contracts and design inputs that feed the
  main design:
  - [RFC 0001: Stilyagi IR](rfcs/rfc-0001-stilyagi-intermediate-representation.md)
    proposes the initial IR contract between the Rust extractor and Python
    analysis engine.
  - [RFC 0002: Stilyagi Python rule API](rfcs/rfc-0002-stilyagi-python-rule-api.md)
    proposes the Python-facing rule model and plugin surface.
  - [RFC 0003: Stilyagi CLI contract](rfcs/rfc-0003-stilyagi-cli-contract.md)
    proposes the command surface, config discovery rules, and suppression
    semantics.
  - [RFC 0004: Stilyagi rule tests](
    rfcs/rfc-0004-stilyagi-rule-testing-framework.md)
    proposes a first-party pytest plugin for exercising rules, temporary
    packs, diagnostics, fixes, and IR output against the real Stilyagi engine.
  - [RFC 0005: Grammar capability and syntactic API extensions](
    rfcs/rfc-0005-grammar-capability-and-syntactic-api-extensions.md)
    proposes the provider-neutral grammar-node API, capability model, and
    syntax-aware rule helpers for richer editorial analysis.
  - [RFC 0006: Editorial policy vertical slices](
    rfcs/rfc-0006-editorial-policy-vertical-slices.md)
    proposes policy-oriented spelling, punctuation, person,
    imperative, and `write-good` gap-probe slices that build on the roadmap's
    structural, source-tree, grammar, and spelling phases.
