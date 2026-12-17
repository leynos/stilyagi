"""Which group actually takes a member, and the order that decides it.

Dependabot assigns a dependency to the first group that matches it, so a narrow
group listed after the catch-all never sees the member it was written for. That
is DF-003 for the ordering, and DF-001 for the family whose repair is exactly
such a narrow group. These contracts read the assignment rather than the
presence of a group name, because a group's name selects nothing on its own.

Run via `make test`.
"""

import typing as typ

import pytest

from tests.conftest import REPOSITORY_ROOT
from tests.support.dependabot_config import (
    DEPENDABOT_NAME,
    ecosystem_entries,
    read_update_entries,
)
from tests.support.dependabot_group_admission import (
    group_applies_to,
    group_update_types,
)
from tests.support.dependabot_groups import first_matching_group, group_names

#: The catch-all a narrow group must precede.
CATCH_ALL: typ.Final[str] = "minor-and-patch"


def _entries() -> list[dict[str, object]]:
    """Return this repository's Dependabot `updates` entries."""
    return read_update_entries(REPOSITORY_ROOT / DEPENDABOT_NAME)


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
            member: first_matching_group(entry, member)
            for member in ("rstest-bdd", "rstest-bdd-macros")
        }
        assert set(first.values()) == {"rstest-bdd"}, (
            f"the family members are taken first by {first}; one group must "
            f"take every member for the family to move together"
        )
        # Membership is not enough: a group that admits only minor and patch
        # updates leaves the family's majors outside it, and the catch-all does
        # too, so the family splits on exactly the release that most needs to
        # move together. An omitted `update-types` admits every type, which the
        # reader reports as all three; `applies-to` defaults to version updates.
        admitted = group_update_types(entry, "rstest-bdd")
        assert admitted == {"major", "minor", "patch"}, (
            f"the rstest-bdd group admits {sorted(admitted)}; a family group "
            f"must admit every update type or the excluded ones fall outside "
            f"every group"
        )
        applies = group_applies_to(entry, "rstest-bdd")
        assert applies == "version-updates", (
            f"the rstest-bdd group applies to {applies!r}; version updates "
            f"are what the family is grouped for"
        )
