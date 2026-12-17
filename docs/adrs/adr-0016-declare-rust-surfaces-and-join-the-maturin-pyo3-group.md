# Architectural decision record (ADR) 0016: Declare the Rust surfaces and join the maturin-pyo3 group

## Status

Accepted.

## Date

2026-12-16.

## Context and problem statement

The estate's `dependency-family-contracts` rule[^1] (DF-001 to DF-003 and
DF-006) checks that a repository's recorded dependency relationships are
protected by its Dependabot configuration. It can only judge a manifest it has
been told about: a repository that has not declared `language.rust.surfaces` in
`.concordat` is read at its root only, and a nested `Cargo.toml` that declares
a package some relationship names is reported as DF-006 indeterminate — a
failure, because the rule fails closed rather than reading missing evidence as
compliance.

A Rust refresh audit against Concordat
`2a10f37dca005274c18bc5189a8af901ba09441b` and Stilyagi `fb2e19f` reported
exactly that, twice: `crates/stilyagi-ir` declares `sha2` and
`crates/stilyagi-pyext` declares `pyo3`, both outside the root surface. This
repository had no `.concordat` at all, so the audit could establish nothing
about either.

Two questions had to be answered before the declaration could be written, and
neither is answered by copying another repository's file:

- Which manifests does the schema expect, and does declaring the member crates
  change any other rule's verdict?
- With the manifests readable, which recorded relationships actually apply, and
  is each one protected?

## Decision drivers

- The declaration must be the schema's, not an approximation of it. A
  `language.python.surfaces` key would be invented: no such key exists, and a
  declaration the audit ignores is worse than none.
- Declaring surfaces must not silently widen other rules.
  `rust-makefile-baseline`, `rust-build-defaults` and
  `rust-dev-build-footprint` judge a surface as a build root[^2], and a member
  crate is not one.
- A dependency relationship that applies and is unprotected is a real finding.
  Suppressing it with an exception, or writing a speculative ceiling, would
  record a decision the evidence does not support.
- The repair must leave the family updating. The pair is versioned
  independently and one build produces both halves of the wheel, so an `ignore`
  rule would freeze it, and an exact pin is what a version update replaces
  rather than a ceiling.

## Options considered

**Declare the root surface only.** This is the smallest declaration, and it is
enough for the dependency-family rule: the members of a governed workspace root
are read for the relationship facts, so `sha2` and `pyo3` become visible. It
does not say anything about a crate added outside the `members` globs, and it
leaves the declaration and the workspace free to diverge.

**Declare the root and every member crate.** The declaration then states what
the build produces, and a contract test can hold it to the workspace's
`members` globs. Declaring a member whose manifest carries no `[profile]` table
is a scope decision rather than a finding: Concordat stamps each surface with
`build_root`[^3] and the development-build and Makefile rules judge only build
roots, so no gate is demanded of a nested crate.

**Record a reviewed exception for `maturin-pyo3`.** The schema supports it, and
it is the right tool for staying deliberately on an older generation. It is the
wrong tool here: nothing about this repository's state requires staying on an
older PyO3, and an exception would stop the audit from noticing the pair
drifting apart.

**Join both members to one multi-ecosystem group.** Dependabot raises a single
pull request for the group, so one CI run builds the pair together. The rule
accepts this in place of a bound, and it is what cuprum, femtologging, and
tei-rapporteur already do.

## Decision outcome

Declare `language.rust.surfaces` with the workspace root and every member
crate, and protect the `maturin-pyo3` tuple with a multi-ecosystem group. The
estate's rule then reports the repository compliant, and the declaration is
held to the workspace by a contract test rather than by review.

The measurement that made this safe is that declaring the member crates changes
no other rule's verdict. Resolving every one of the 30 rule packages Concordat
then carried against this checkout with no declaration, with the root surface
alone, and with all nine surfaces produced identical findings in all three
cases. At that commit the root-surface fallback already reaches workspace
members, so the declaration is not what makes the facts readable today; it is
what makes them readable without depending on a fallback. The finding the group
removes is a separate one — DF-002 — and reproducing the historical DF-006
needed the older Concordat the audit actually ran: at `2a10f37` this checkout
reports DF-006 for `sha2` and for `pyo3`, and declaring the root surface alone
clears both.

The tuple is repaired by joining both members to one `maturin-pyo3` group[^4],
with the plain entry for each ecosystem ignoring its group member so the pair
is handled once. `pytest` and `pytest-bdd` also form a recorded tuple and apply
here, but `pytest-bdd>=9.0.0,<10.0.0` is an explicit ceiling, which the rule
accepts, so no change was needed. The locked `pytest-bdd` is `9.0.0`, which is
below the `9.0.1` the relationship records as ending its incompatibility, so
the ceiling remains the mechanism rather than a redundancy.

There is no Python surface to declare. The dependency-family rule reads the root
`pyproject.toml` and every nested one against the lock beside it, so a single
Python project needs no declaration, and the schema defines no
`language.python.surfaces` key. A nested Python project added later would be
read the same way and would not need one either.

The declaration is not speculative. It names manifests that exist, the group it
introduces replaces an arrangement the audit had proved unprotected, and no
version constraint was added: the exact `maturin` pin and the caret `pyo3`
requirement are unchanged, because the group coordinates the update rather than
selecting versions for it.

### Coverage of the declared surfaces

All nine declared surfaces resolve: the root manifest as `workspace` and eight
member crates as `crate`, with `build_root` true for the root alone. Seven of
the nine contribute dependency facts to the audit. The two that do not are the
root `Cargo.toml` and `crates/stilyagi-core`:

- The root manifest is read, but its `[workspace.dependencies]` are inherited
  rather than declared, so the fact appears on the member that inherits it. The
  `pyo3` and `sha2` rows the audit reports carry `workspace_inherited: true`,
  which is the root's declaration attributed to the manifest that consumes it.
- `crates/stilyagi-core` declares no dependency at all, so there is nothing for
  the audit to read. It is declared because it is a workspace member and the
  declaration is held to `members`, not because it carries a relationship.

Every recorded relationship was checked against the declared packages. Two
apply — `maturin-pyo3` and `pytest-pytest-bdd` — and are handled above. The
other five do not apply and are therefore not measured for this repository:
`pyo3-build-config-family` and `pyo3-serde-bridge` need a second member this
repository does not declare; `rustcrypto-digest-family` needs `digest`, `sha1`
and `md-5` beside `sha2`; `pylint-astroid` needs both members declared, and
this repository runs Pylint through `uv tool run` rather than as a project
dependency; `ortho-config-fluent-bundle` declares nothing here. A relationship
that does not apply is not an unmeasured one — the rule records it as
inapplicable, and adding a second member would make it apply and be measured.

Python has one project and no surface declaration, as above. Both applicable
relationships have a Python-side member: `maturin` is declared in
`pyproject.toml`, and so are `pytest` and `pytest-bdd`. Each is protected by
the mechanism named above — the `maturin-pyo3` group for the first, and the
`pytest-bdd` ceiling for the second.

## Consequences

- The dependency-family rule reads every manifest the workspace builds, so a
  crate added to `members` without a matching declaration fails
  `tests/test_concordat_surfaces.py` before it can reach the audit.
- `make concordat-audit` runs the dependency-family rule when Concordat is
  installed, and fails with `concordat-not-installed` when it is not, so the
  estate's verdict is available locally without becoming a gate that silently
  skips when an optional tool is absent.
- The Dependabot arrangement is asserted in the rule's own terms:
  `tests/test_dependency_family_contracts.py` holds the grouping — one group
  entry per member, that entry not also ignoring it, the plain entry ignoring
  it, and the group defined and scheduled —
  `tests/test_dependency_family_first_match.py` holds the ordering that decides
  which group actually takes a member, and
  `tests/test_dependabot_pattern_contracts.py` holds the pattern reading those
  rest on: `*` as the only wildcard, every other character including `?`
  literal, case-insensitive matching, and `exclude-patterns` applied before a
  member is credited to a group. A regression that would split the pair fails
  there rather than waiting for the next estate audit.
- The `rust-toolchain` entry remains weekly, which the estate's
  `dependabot-update-shape` rule (DB-005) reports. That predates this decision,
  is deliberate: a Thursday-dated nightly is published weekly, so a weekly
  check keeps pace with it, and the entry carries no cooldown — a cadence sets
  *when* Dependabot looks, a cooldown sets the minimum release age, and the two
  are not substitutes. It is out of scope here and is recorded rather than
  changed.
- The guarantee is confined to the declared surfaces and the workspace members.
  A `Cargo.toml` outside `members` is not a declared surface, so the audit
  reads it only loosely and reports DF-006 if it declares a package some
  relationship names; it is not silently read. Recording a new crate therefore
  means adding it to `members` and to the declaration together, which the
  contract test enforces for anything under `crates/`.

## References

[^1]: The Concordat
    [`dependency-family-contracts`](https://github.com/leynos/concordat/tree/main/platform-standards/canon/lint-rules/dependency-family-contracts)
    rule package records the checks, the exception schema, and the relationship
    data.
[^2]: [ADR 0011](adr-0011-pinned-nightly-and-build-standard.md) records the
    build standard that a declared nested surface does not acquire.
[^3]: The
    [Concordat design](https://github.com/leynos/concordat/blob/main/docs/concordat-design.md)
    document gives the `.concordat` schema and the `build_root` distinction.
[^4]: [ADR 0002](adr-0002-ratify-the-packaging-boundary.md) records the
    in-process PyO3 plus maturin packaging boundary the tuple serves.
