"""Reading how a Dependabot group admits updates.

A group's `update-types` is a list, while `applies-to` is a scalar naming
`version-updates` or `security-updates`; omitting either admits the broad
default. These contracts pin the scalar reading and its default spelling,
because a reader that expected a list refuses the explicit setting and one
that names the default differently makes the same setting compare unequal.

Run via `make test`.
"""

import pytest

from tests.support.dependabot_group_admission import group_applies_to
from tests.support.errors import ReadingError


@pytest.mark.parametrize(
    ("group", "expected"),
    [
        ({"patterns": ["*"]}, "version-updates"),
        (
            {"patterns": ["*"], "applies-to": "version-updates"},
            "version-updates",
        ),
        (
            {"patterns": ["*"], "applies-to": "security-updates"},
            "security-updates",
        ),
    ],
)
def test_applies_to_is_a_scalar_with_a_version_updates_default(
    group: dict[str, object], expected: str
) -> None:
    """An omitted `applies-to` and an explicit value read in the same terms.

    Dependabot accepts the scalar values `version-updates` and
    `security-updates`, and treats an omitted key as `version-updates`. The
    explicit spelling of the default must equal the default itself.
    """
    entry: dict[str, object] = {"groups": {"family": group}}
    assert group_applies_to(entry, "family") == expected, (
        f"the group should read as applying to {expected!r}"
    )


@pytest.mark.parametrize("declared", ["version", ["version-updates"], 3])
def test_an_unsupported_applies_to_is_refused(declared: object) -> None:
    """A value Dependabot does not accept is a refused reading, not a default.

    Treating a list or a misspelled target as version updates would let a
    contract infer admission from a setting Dependabot itself rejects.
    """
    entry: dict[str, object] = {"groups": {"family": {"applies-to": declared}}}
    with pytest.raises(ReadingError) as raised:
        group_applies_to(entry, "family")
    assert raised.value.reader == "group_applies_to", raised.value
