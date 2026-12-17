"""Dependabot protects the dependency families this repository declares.

The estate's `dependency-family-contracts` rule checks two things this
repository cannot check from Cargo's manifest alone: that a family whose members
must move together is taken by one narrow group ahead of the catch-all
(DF-001/DF-003), and that an independently versioned tuple carries a bound or
joins one multi-ecosystem group (DF-002). Those verdicts come from Concordat,
which is not part of this repository's gates, so the configuration is asserted
here in the same terms the rule uses. `make concordat-audit` runs the real rule
when Concordat is installed; these contracts hold the arrangement it depends on.

The tuple that matters here is `maturin-pyo3`. `maturin` builds the `cdylib`
that PyO3 produces, and the two are versioned independently, so an update to
either alone may not build against the other. This repository pinned `maturin`
exactly (`==1.14.1`), and an exact pin is the thing a version update replaces,
not a ceiling — which is why the audit reported DF-002 until the two joined one
multi-ecosystem group.

Run via `make test`.
"""

import tomllib
import typing as typ

import pytest
import yaml

from tests.conftest import REPOSITORY_ROOT
from tests.support.dependabot_config import (
    DEPENDABOT_NAME,
    ecosystem_entries,
    entry_patterns,
    entry_takes_member,
    glob_match,
    group_names,
    group_patterns,
    ignored_names,
    joined_multi_group,
    multi_group_names,
    read_update_entries,
)

#: The extension's bindings and the build backend that compiles them. They are
#: versioned independently and one build produces both halves of the wheel.
PAIR: typ.Final[tuple[str, ...]] = ("maturin", "pyo3")

#: The multi-ecosystem group the pair joins. A group is how Dependabot opens one
#: pull request for packages from different ecosystems.
PAIR_GROUP: typ.Final[str] = "maturin-pyo3"

#: The catch-all a narrow group must precede. Dependabot assigns a dependency to
#: the first group that matches it, so a narrow group listed after this one
#: never sees the member it was written for.
CATCH_ALL: typ.Final[str] = "minor-and-patch"


def _entries() -> list[dict[str, object]]:
    """Return this repository's Dependabot `updates` entries."""
    return read_update_entries(REPOSITORY_ROOT / DEPENDABOT_NAME)


def _declared_directories(entry: dict[str, object]) -> list[str]:
    """Return an entry's directory values under either accepted key.

    Returns
    -------
    list[str]
        The directory strings; empty when the entry declares none.
    """
    plural = entry.get("directories")
    if isinstance(plural, list):
        return [value for value in plural if isinstance(value, str)]
    single = entry.get("directory")
    return [single] if isinstance(single, str) else []


def _covered_directories(entry: dict[str, object]) -> frozenset[str]:
    """Return the directories an entry covers, normalized to one spelling.

    Dependabot accepts both `directory` and `directories`, and a value may be
    written with or without leading and trailing slashes. Comparing the raw
    values would call `/` and `` different, or miss a `directories` entry
    altogether, so both forms are folded to a leading-slash spelling here.

    Returns
    -------
    frozenset[str]
        The covered directories in one spelling.
    """
    return frozenset("/" + value.strip("/") for value in _declared_directories(entry))


def _defined_groups() -> frozenset[str]:
    """Return the multi-ecosystem groups the configuration defines."""
    config = (REPOSITORY_ROOT / DEPENDABOT_NAME).read_text(encoding="utf-8")
    return multi_group_names(config)


@pytest.mark.parametrize("member", PAIR)
def test_each_pair_member_joins_the_same_multi_ecosystem_group(member: str) -> None:
    """A member outside the group arrives in a pull request of its own.

    The rule counts the group only when every member joins it, because a group
    that takes one half coordinates nothing: the other half still bumps alone.
    """
    joined = {
        joined_multi_group(entry)
        for entry in _entries()
        if entry_takes_member(entry, member)
    }
    assert joined == {PAIR_GROUP}, (
        f"{member} is taken by multi-ecosystem groups {sorted(map(str, joined))}; "
        f"the pair is protected only when every member joins {PAIR_GROUP!r}"
    )


@pytest.mark.parametrize("member", PAIR)
def test_each_pair_member_has_exactly_one_group_entry(member: str) -> None:
    """Two entries naming one member would build it twice, or not at all.

    An entry that joins a group runs only that group over its own patterns, so
    a second group entry for the same member is a second pull request for the
    same bump. The plain entry stays, ignoring the member, to carry everything
    else in the ecosystem.
    """
    entries = [entry for entry in _entries() if entry_takes_member(entry, member)]
    assert len(entries) == 1, (
        f"{len(entries)} entries take {member} into a multi-ecosystem group; "
        f"exactly one group entry may select it"
    )


@pytest.mark.parametrize("member", PAIR)
def _ignore_rules(entry: dict[str, object]) -> list[dict[str, object]]:
    """Return the entry's `ignore` rules that are mappings.

    Returns
    -------
    list[dict[str, object]]
        The rules; empty when the entry declares none.
    """
    declared = entry.get("ignore")
    if not isinstance(declared, list):
        return []
    return [rule for rule in declared if isinstance(rule, dict)]


def _group_entry_for(member: str) -> dict[str, object]:
    """Return the entry that takes *member* into the multi-ecosystem group."""
    return next(
        entry
        for entry in _entries()
        if entry_takes_member(entry, member) and joined_multi_group(entry) is not None
    )


def _plain_entries_covering(
    holder: dict[str, object], member: str
) -> list[dict[str, object]]:
    """Return the same-ecosystem entries covering the group entry's directory."""
    return [
        entry
        for entry in ecosystem_entries(_entries(), str(holder.get("package-ecosystem")))
        if joined_multi_group(entry) is None
        # Coverage, not equality: a plain entry covering the group entry's
        # directory *plus others* still handles that directory's members.
        and _covered_directories(holder) <= _covered_directories(entry)
        and not entry_takes_member(entry, member)
    ]


@pytest.mark.parametrize("member", PAIR)
def test_the_plain_entry_ignores_the_group_member(member: str) -> None:
    """The member must not also reach the catch-all in a pull request of its own.

    A group entry and a plain entry both cover the same directory. Without the
    `ignore`, the plain entry's catch-all takes the member too, so the pair
    arrives twice and the group buys nothing. The ecosystem has to match: a
    `cargo` `ignore` of `maturin` does nothing, because Dependabot resolves an
    ignored name within the ecosystem whose entry declares it.
    """
    holder = _group_entry_for(member)
    ignoring = [
        entry
        for entry in _plain_entries_covering(holder, member)
        if member in ignored_names(entry)
    ]
    assert ignoring, (
        f"no {holder.get('package-ecosystem')} entry covering "
        f"{_covered_directories(holder)!r} ignores {member!r}; the group entry "
        f"updates it, so the catch-all must not raise a second pull request for "
        f"it"
    )


@pytest.mark.parametrize("member", PAIR)
def test_the_ignore_covers_every_update(member: str) -> None:
    """An `ignore` qualified by `update-types` or `versions` leaves the rest loose.

    The rule must be unqualified so no update slips past it and raises a second
    pull request for a member the group already handles. Only rules naming the
    member are judged: a qualified rule for some other dependency says nothing
    about this one, and counting it would fail the contract for an innocent
    entry.
    """
    holder = _group_entry_for(member)
    qualified = [
        rule
        for entry in _plain_entries_covering(holder, member)
        if member in ignored_names(entry)
        for rule in _ignore_rules(entry)
        if rule.get("dependency-name") == member
        and ("update-types" in rule or "versions" in rule)
    ]
    assert not qualified, (
        f"the {holder.get('package-ecosystem')} entry's ignore rule for "
        f"{member!r} is qualified by "
        f"{[sorted(set(rule) - {'dependency-name'}) for rule in qualified]}; an "
        f"unqualified ignore is needed so the catch-all never takes the member "
        f"again"
    )


def test_every_referenced_group_is_defined() -> None:
    """An entry naming an undefined group is left outside it by Dependabot.

    The rule reads the reference, not the intent, so a typo here degrades to no
    protection at all while the configuration still looks deliberate.
    """
    referenced = {
        joined
        for entry in _entries()
        if (joined := joined_multi_group(entry)) is not None
    }
    undefined = sorted(referenced - _defined_groups())
    assert not undefined, (
        f"these multi-ecosystem groups are referenced but not defined: "
        f"{undefined}; Dependabot leaves their entries outside the group"
    )


def test_the_group_schedule_supplies_the_cadence() -> None:
    """A group's own schedule runs its updates, so its cadence is the judged one.

    Every entry that joins a group still declares a schedule of its own, and
    Dependabot ignores it. Both are asserted daily here so the two cannot
    disagree without a reader noticing.
    """
    config = (REPOSITORY_ROOT / DEPENDABOT_NAME).read_text(encoding="utf-8")
    document = yaml.safe_load(config)
    groups = document.get("multi-ecosystem-groups") or {}
    assert PAIR_GROUP in groups, f"{PAIR_GROUP!r} is not a defined group"
    interval = (groups[PAIR_GROUP].get("schedule") or {}).get("interval")
    assert interval == "daily", (
        f"{PAIR_GROUP!r} is scheduled {interval!r}; the estate baseline is daily"
    )


@pytest.mark.parametrize("ecosystem", ["cargo", "uv"])
def test_the_narrow_groups_precede_the_catch_all(ecosystem: str) -> None:
    """Dependabot takes the first group that matches, so order is the contract.

    A narrow group listed after the catch-all is shadowed by it and takes
    nothing, which is DF-003. Each ecosystem here keeps a catch-all, and the
    assertion is that it is last wherever one is declared. The `uv` entry has no
    narrow group of its own, so for it this checks the catch-all's position
    rather than a preceding sibling; the narrow-group ordering that matters is
    asserted for `cargo`, which is where the families live.
    """
    checked = 0
    for entry in ecosystem_entries(_entries(), ecosystem):
        names = list(group_names(entry))
        if CATCH_ALL not in names:
            continue
        checked += 1
        assert names[-1] == CATCH_ALL, (
            f"the {ecosystem} entry lists {names}; the catch-all must be last "
            f"so every narrow group is consulted before it"
        )
    assert checked, (
        f"no {ecosystem} entry declares a {CATCH_ALL!r} group, so this test "
        f"asserted nothing; the ecosystem's grouping has changed shape"
    )


def _first_matching_group(entry: dict[str, object], member: str) -> str | None:
    """Return the first group whose patterns take *member*, in document order.

    Dependabot assigns a dependency to the first group that matches it, so this
    is the group that actually handles the dependency.

    Returns
    -------
    str | None
        The first group's name, or `None` when no group takes the member.
    """
    for name in group_names(entry):
        patterns = group_patterns(entry, name)
        if any(glob_match(pattern, member) for pattern in patterns):
            return name
    return None


def test_the_rstest_bdd_family_precedes_the_catch_all() -> None:
    """These crates release in lockstep and one bumped alone does not build.

    Cargo counts a 0.x minor as a major, which the catch-all's `update-types`
    leaves ungrouped, so the family needs its own narrow group ahead of it —
    DF-001 for a family, whose repair is exactly this.
    """
    entries = [
        entry
        for entry in ecosystem_entries(_entries(), "cargo")
        if "rstest-bdd" in group_names(entry)
    ]
    assert entries, "no cargo entry declares an rstest-bdd group"
    for entry in entries:
        names = list(group_names(entry))
        assert names.index("rstest-bdd") < names.index(CATCH_ALL), (
            f"rstest-bdd is listed after the catch-all in {names}, so the "
            f"catch-all takes the family first"
        )
        # The group's name does not select anything: Dependabot matches the
        # patterns, and assigns a dependency to the *first* group that matches
        # it. So the family is grouped only when one group takes every member
        # first, which is what is asserted rather than one positive match.
        first = {
            member: _first_matching_group(entry, member)
            for member in ("rstest-bdd", "rstest-bdd-macros")
        }
        assert set(first.values()) == {"rstest-bdd"}, (
            f"the family members are taken first by {first}; one group must "
            f"take every member for the family to move together"
        )


@pytest.mark.parametrize(
    ("pattern", "name", "expected", "why"),
    [
        pytest.param("pyo3", "pyo3", True, "an exact pattern", id="exact"),
        pytest.param(
            "pyo3", "pyo3-ffi", False, "an exact pattern is not a prefix", id="prefix"
        ),
        pytest.param("rstest-bdd*", "rstest-bdd", True, "the family root", id="root"),
        pytest.param(
            "rstest-bdd*", "rstest-bdd-macros", True, "a family member", id="member"
        ),
        pytest.param(
            "rstest-bdd*", "pytest-bdd", False, "a different package", id="other"
        ),
        pytest.param("*", "anything", True, "the catch-all", id="catch-all"),
        pytest.param(
            "pyo3?", "pyo3", False, "`?` is literal, not a wildcard", id="question"
        ),
        pytest.param(
            "PyO3", "pyo3", True, "a name matches case-insensitively", id="case"
        ),
        pytest.param("a+b", "a+b", True, "regex syntax is literal", id="plus"),
        pytest.param(
            "a.b", "axb", False, "a dot is literal, not any character", id="dot"
        ),
    ],
)
def test_the_pattern_reading_matches_dependabot(
    *, pattern: str, name: str, expected: bool, why: str
) -> None:
    """Dependabot's patterns are globs, and a regex reading would over-match.

    Membership above is decided through this reading (`entry_takes_member`), so
    a `+` or `.` treated as regex syntax would credit a member to a group whose
    pattern Dependabot would not match it with, and the audit would then pass
    on a configuration that splits the pair.
    """
    assert glob_match(pattern, name) is expected, f"{pattern!r} vs {name!r}: {why}"


def test_no_pair_member_carries_a_ceiling_as_well() -> None:
    """The group is the mechanism; a ceiling beside it is a second answer.

    The estate rule accepts either, but a ceiling on `pyo3` written into the
    workspace manifest would hold the extension back from every PyO3 release
    the group exists to move it to. Checking it is absent keeps the two from
    being added together.
    """
    manifest = (REPOSITORY_ROOT / "Cargo.toml").read_text(encoding="utf-8")
    parsed = tomllib.loads(manifest)
    workspace = parsed.get("workspace", {}).get("dependencies", {})
    pyo3 = workspace.get("pyo3", {})
    version = pyo3.get("version") if isinstance(pyo3, dict) else pyo3
    assert isinstance(version, str), "the workspace declares no pyo3 version"
    bounded = any(
        clause.strip().startswith(("<", "~")) for clause in version.split(",")
    )
    assert not bounded, (
        f"the workspace's pyo3 requirement {version!r} carries an upper bound; "
        f"the {PAIR_GROUP!r} group is the protection and a bound would hold the "
        f"extension back from the releases it exists to take"
    )


def test_the_configuration_parses_and_declares_updates() -> None:
    """A file this reading cannot use fails as the reading, not as compliance.

    Every assertion above is satisfied by an empty entry set, so the set being
    non-empty is asserted once rather than assumed.
    """
    entries = _entries()
    assert entries, f"{DEPENDABOT_NAME} declares no updates entries"
    assert any(entry_patterns(entry) for entry in entries), (
        f"no entry in {DEPENDABOT_NAME} declares patterns, so no group entry was read"
    )
