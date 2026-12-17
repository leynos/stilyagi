"""How one Dependabot pattern selects a package, and what it must not select.

`glob_match` decides group membership, so its reading has to match Dependabot:
`*` is the only wildcard, every other character is literal, and matching is
case-insensitive. These contracts pin the cases that matter for the
relationships this repository declares; the Hypothesis properties in
`tests/test_dependabot_pattern_properties.py` pin the reading's shape.

Run via `make test`.
"""

import typing as typ

import pytest

from tests.support.dependabot_groups import first_matching_group, glob_match

#: The catch-all the constructed entry lists after its narrow group, so an
#: excluded member falls through to a real sibling rather than to nothing.
CATCH_ALL: typ.Final[str] = "minor-and-patch"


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


@pytest.mark.parametrize(
    ("group", "member", "expected", "why"),
    [
        pytest.param(
            {"patterns": ["pyo3*"]},
            "pyo3",
            "narrow",
            "a plain match takes it",
            id="match",
        ),
        pytest.param(
            {"patterns": ["pyo3*"], "exclude-patterns": ["pyo3"]},
            "pyo3",
            CATCH_ALL,
            "a member excluded from the group falls through to the next one",
            id="excluded",
        ),
        pytest.param(
            {"patterns": ["pyo3*"], "exclude-patterns": ["PyO3"]},
            "pyo3",
            CATCH_ALL,
            "exclude-patterns match case-insensitively too",
            id="excluded-case",
        ),
        pytest.param(
            {"patterns": ["pyo3*"], "exclude-patterns": ["pyo3-ffi"]},
            "pyo3",
            "narrow",
            "an exclusion of another package does not remove this one",
            id="other-excluded",
        ),
        pytest.param(
            {"patterns": ["maturin"]},
            "pyo3",
            CATCH_ALL,
            "no pattern matches",
            id="no-match",
        ),
    ],
)
def test_a_group_that_excludes_the_member_does_not_take_it(
    *, group: dict[str, object], member: str, expected: str, why: str
) -> None:
    """`exclude-patterns` removes a member a group's own `patterns` selected.

    Dependabot takes a dependency out of a group when it matches both the
    group's `patterns` and its `exclude-patterns`, and then the next group is
    consulted. A reading that ignored the exclusions would report the narrow
    group as taking a member Dependabot hands to the catch-all, and the
    family-ordering contract would pass on a configuration that splits it.
    """
    entry: dict[str, object] = {
        "groups": {"narrow": group, CATCH_ALL: {"patterns": ["*"]}}
    }
    assert first_matching_group(entry, member) == expected, why
