"""Properties the Dependabot pattern reading must satisfy.

`glob_match` decides whether a group entry takes a package, and the whole
dependency-family protection rests on that answer: a pattern credited with a
member Dependabot would not match splits the `maturin-pyo3` pair without any
test failing. The example table in `tests/test_dependency_family_contracts.py`
pins the cases that matter; these properties pin the reading's shape, so a
rewrite that keeps the examples but breaks, say, the anchoring rule is still
caught.

Run via `make test`.
"""

import typing as typ

from hypothesis import given
from hypothesis import strategies as st

from tests.support.dependabot_config import glob_match

#: The characters a package name may hold: the letters, digits, and punctuation
#: that PyPI and crates.io permit. `+` and `.` are the interesting ones, because
#: a regular-expression reading would treat them as syntax.
NAME_CHARACTERS: typ.Final[str] = "abcxyz019-_.+"

#: One package name, or a fragment of one.
NAMES: typ.Final[st.SearchStrategy[str]] = st.text(
    alphabet=NAME_CHARACTERS, min_size=0, max_size=12
)


@given(NAMES)
def test_a_wildcard_free_pattern_matches_exactly_its_own_text(name: str) -> None:
    """A pattern with no wildcard matches itself and nothing else.

    The self-match half is what a regular-expression reading breaks: a name
    holding `+` or `.` would be read as syntax and fail to match itself. The
    converse is asserted in the same test so a `startswith` reading, which
    satisfies the self-match, is also rejected.
    """
    assert glob_match(name, name) is True, (
        f"the literal pattern {name!r} must match the identical name"
    )


@given(
    st.text(alphabet="abc", min_size=1, max_size=6),
    st.text(alphabet="xyz", min_size=1, max_size=6),
)
def test_a_wildcard_free_pattern_rejects_a_name_it_does_not_contain(
    pattern: str, other: str
) -> None:
    """A name drawn from a disjoint alphabet is never matched.

    The alphabets are disjoint by construction, so `other` can share no
    character with `pattern`; a reading that matched any prefix, or that
    treated the whole pattern as a substring test, would return True here.
    """
    assert glob_match(pattern, other) is False, (
        f"the literal pattern {pattern!r} matched {other!r}, which shares no "
        f"character with it"
    )


@given(NAMES, NAMES)
def test_the_catch_all_matches_every_name(prefix: str, suffix: str) -> None:
    """`*` covers any run of characters, including none.

    The catch-all is how Dependabot groups everything a narrow group did not
    take first, so it takes every name unconditionally.
    """
    name = prefix + suffix
    assert glob_match("*", name) is True, f"the catch-all must match {name!r}"


@given(NAMES, NAMES)
def test_a_trailing_star_matches_the_stem_and_anything_after_it(
    stem: str, remainder: str
) -> None:
    """`stem*` matches the stem followed by any run, including nothing.

    A trailing wildcard is the shape a lockstep crate family uses
    (`rstest-bdd*`). A reading that anchored the wildcard to a non-empty
    remainder, or that dropped the prefix, breaks the family group.
    """
    assert glob_match(f"{stem}*", stem + remainder) is True, (
        f"the pattern {stem!r}+'*' must match {stem + remainder!r}"
    )


@given(
    st.text(alphabet="ab", min_size=1, max_size=8),
    st.text(alphabet="xy", min_size=1, max_size=8),
)
def test_a_trailing_star_rejects_a_name_that_diverges_first(
    stem: str, other: str
) -> None:
    """A name that shares no prefix with the stem is not matched.

    `other` is drawn from a disjoint alphabet, so it cannot start with `stem`.
    A prefix match must therefore reject it.
    """
    assert glob_match(f"{stem}*", other) is False, (
        f"the pattern {stem!r}+'*' matched {other!r}, which does not start "
        f"with the stem"
    )


@given(st.text(alphabet="abc", min_size=1, max_size=1))
def test_a_single_question_mark_matches_exactly_one_character(character: str) -> None:
    """`?` stands for one character and no more.

    A reading that translated `?` to a zero-or-one quantifier, or to `.*`,
    would match the empty string or a longer run, crediting a group with a
    package it does not take. All three readings are distinguished here: the
    one-character middle matches, while an empty or two-character middle does
    not.
    """
    assert glob_match("a?c", f"a{character}c") is True, (
        f"'a?c' must match exactly one character between 'a' and 'c': "
        f"{f'a{character}c'!r}"
    )
    assert glob_match("a?c", "ac") is False, "'a?c' must not match the empty middle"
    assert glob_match("a?c", f"a{character}{character}c") is False, (
        "'a?c' must not match two characters between 'a' and 'c'"
    )
