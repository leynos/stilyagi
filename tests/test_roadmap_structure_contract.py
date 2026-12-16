"""Hold `docs/roadmap.md` to the structure `mapsplice export` accepts.

The roadmap is consumed structurally, so a document that Markdown accepts but
`mapsplice` rejects silently degrades every structured reader to a plain
outline. The failure this module guards is specific: an addendum sub-task
written at task level rather than nested beneath the task it extends.

The cases below drive the reader on constructed documents, so the rule is
pinned independently of what the roadmap currently contains. The final case
reads the roadmap itself, which is what makes the guard real.

`mapsplice` is not installed in CI, so the rules are asserted here rather than
by invoking the tool.
"""

import typing as typ

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from tests.conftest import REPOSITORY_ROOT
from tests.support.errors import ReadingError
from tests.support.roadmap_tasks import numbered_tasks, orphaned_subtasks
from tests.support.workflow_files import read_text

if typ.TYPE_CHECKING:
    import pathlib

#: The roadmap whose structure `mapsplice export` has to accept.
ROADMAP: typ.Final = REPOSITORY_ROOT / "docs" / "roadmap.md"


@pytest.mark.parametrize(
    ("document", "expected"),
    [
        pytest.param(
            "## 1. P\n\n### 1.1. S\n\n- [ ] 1.1.1. Task.\n  - [ ] 1.1.1.1. Sub-task.\n",
            (),
            id="nested-sub-task-belongs",
        ),
        pytest.param(
            "## 1. P\n\n### 1.1. S\n\n- [ ] 1.1.1. Task.\n"
            "  - [ ] 1.1.1.1. Sub-task.\n"
            "  - [ ] 1.1.1.2. Another.\n",
            (),
            id="sibling-sub-tasks-belong",
        ),
        pytest.param(
            "## 1. P\n\n### 1.1. S\n\n- [ ] 1.1.1. Task.\n"
            "- [ ] 1.1.1.1. Flat sub-task.\n",
            ("1.1.1.1",),
            id="flat-sub-task-is-an-orphan",
        ),
        pytest.param(
            "## 1. P\n\n### 1.1. S\n\n  - [ ] 1.1.1.1. Orphan below a step.\n",
            ("1.1.1.1",),
            id="sub-task-before-any-task-is-an-orphan",
        ),
        pytest.param(
            "## 1. P\n\n### 1.1. S\n\n- [ ] 1.1.1. Task.\n"
            "  - [ ] 1.1.9.1. Mismatched sub-task.\n",
            ("1.1.9.1",),
            id="sub-task-must-extend-the-task-above-it",
        ),
        pytest.param(
            "## 1. P\n\n### 1.1. S\n\n- [ ] 1.1.1. Task.\n"
            "  - [x] 1.1.1.1. Done sub-task.\n",
            (),
            id="a-done-sub-task-still-belongs",
        ),
        pytest.param(
            "## 1. P\n\n### 1.1. S\n\n- [ ] 1.1.1. Task.\n"
            "  - [ ] 1.1.1.1. Sub-task.\n\n### 1.2. Next\n\n"
            "  - [ ] 1.1.1.2. Sub-task after a heading.\n",
            ("1.1.1.2",),
            id="a-heading-ends-the-parents-list-scope",
        ),
        pytest.param(
            "## 1. P\n\n### 1.1. S\n\n  - [ ] 1.1.1. Task at sub-task indent.\n"
            "  - [ ] 1.1.1.1. Same-indent sub-task.\n",
            ("1.1.1.1",),
            id="a-parent-at-sub-task-indent-is-not-a-parent",
        ),
        pytest.param(
            "## 1. P\n\n### 1.1. S\n\n- [ ] 1.1.1. Task.\n\n"
            "Unindented prose leaves the list.\n\n"
            "  - [ ] 1.1.1.1. Sub-task after prose.\n",
            ("1.1.1.1",),
            id="unindented-prose-ends-the-parents-list-scope",
        ),
        pytest.param(
            "## 1. P\n\n### 1.1. S\n\n- [ ] 1.1.1. Task.\n"
            "  An indented continuation stays in the list.\n"
            "  - [ ] 1.1.1.1. Sub-task after a continuation.\n",
            (),
            id="indented-continuation-keeps-the-parents-list-scope",
        ),
    ],
)
def test_sub_task_placement(document: str, expected: tuple[str, ...]) -> None:
    """Only sub-tasks nested under the task they extend are accepted."""
    offenders = orphaned_subtasks(document)
    assert tuple(task.number for task in offenders) == expected, (
        f"expected offending sub-tasks {expected!r}, got "
        f"{tuple(task.number for task in offenders)!r}"
    )


def test_offender_reports_the_line_to_fix() -> None:
    """An offence names the line it sits on, which is what a fix needs."""
    document = "## 1. P\n\n### 1.1. S\n\n- [ ] 1.1.1. Task.\n- [ ] 2.1.3.1. Flat.\n"

    offenders = orphaned_subtasks(document)

    assert [task.line for task in offenders] == [6], (
        f"expected the flat sub-task on line 6, got "
        f"{[task.line for task in offenders]!r}"
    )


def test_unnumbered_detail_bullets_are_not_tasks() -> None:
    """A detail bullet under a task is prose, not a mis-indented sub-task."""
    document = (
        "## 1. P\n\n### 1.1. S\n\n- [ ] 1.1.1. Task.\n"
        "  - Requires 1.1.1.\n  - [ ] 1.1.1.1. Sub-task.\n"
    )

    tasks = numbered_tasks(document)

    assert [task.number for _, task in tasks] == ["1.1.1", "1.1.1.1"], (
        f"expected the two numbered items only, got "
        f"{[task.number for _, task in tasks]!r}"
    )


def test_the_roadmap_nests_every_sub_task() -> None:
    """The repository's roadmap parses with `mapsplice export`."""
    offenders = orphaned_subtasks(read_text(ROADMAP, reader="roadmap"))

    described = ", ".join(f"{task.number} on line {task.line}" for task in offenders)
    assert not offenders, (
        f"roadmap sub-tasks must nest beneath the task they extend; flat: {described}"
    )


def test_the_reader_reports_an_unreadable_roadmap(tmp_path: pathlib.Path) -> None:
    """A missing roadmap surfaces as a named reading failure, not an empty pass."""
    missing = tmp_path / "roadmap.md"

    with pytest.raises(ReadingError, match="could not be read") as raised:
        read_text(missing, reader="roadmap")

    assert str(missing) in str(raised.value), (
        f"expected the failure to name {missing}, got {raised.value}"
    )
    assert raised.value.reader == "roadmap", (
        f"expected the reading to be named roadmap, got {raised.value.reader!r}"
    )


def _reference_item(line: str) -> tuple[int, str] | None:
    """Return a checklist line's indent and number, or None for other lines."""
    stripped = line.lstrip(" \t")
    if not stripped.startswith("- ["):
        return None
    number = stripped.split("] ", 1)[1].split(". ", 1)[0]
    return len(line) - len(stripped), number


def _reference_offenders(text: str) -> list[str]:
    """Return the orphaned sub-task numbers by a direct reading of the rules.

    This is an independent model of the grammar, written from the specification
    rather than by reusing `orphaned_subtasks`: a sub-task belongs when it sits
    one list level in from a root task in the same list scope, and its number
    extends that task's number.

    Parameters
    ----------
    text : str
        The roadmap document.

    Returns
    -------
    list[str]
        The offending sub-task numbers in document order.
    """
    offenders: list[str] = []
    parent: tuple[str, int] | None = None
    for line in text.splitlines():
        parent, offender = _reference_step(line, parent)
        if offender is not None:
            offenders.append(offender)
    return offenders


def _reference_step(
    line: str, parent: tuple[str, int] | None
) -> tuple[tuple[str, int] | None, str | None]:
    """Apply one line to the reference state, returning the new state.

    Parameters
    ----------
    line : str
        One line of the document.
    parent : tuple[str, int] or None
        The current root task's number and indent, if a list is open.

    Returns
    -------
    tuple[tuple[str, int] or None, str or None]
        The updated parent, and the offending sub-task number when this line
        is an orphan, otherwise None.
    """
    item = _reference_item(line)
    if item is None:
        # A heading or unindented prose ends the list; indented prose and
        # blank lines do not.
        ends_scope = line.startswith("#") or (line.strip() and not line[:1].isspace())
        return (None if ends_scope else parent), None
    indent, number = item
    if number.count(".") != 3:
        return (number, indent), None
    belongs = indent == 2 and parent == (number.rsplit(".", 1)[0], 0)
    return parent, (None if belongs else number)


#: A numbered task number: one to four dotted levels.
_NUMBER = st.lists(st.integers(min_value=1, max_value=9), min_size=1, max_size=4).map(
    lambda parts: ".".join(str(part) for part in parts)
)

#: One document line, drawn from the shapes mapsplice distinguishes.
_LINE = st.one_of(
    st.integers(min_value=1, max_value=3).map(lambda level: "#" * level + " Head"),
    st.tuples(st.sampled_from((0, 2, 4)), _NUMBER).map(
        lambda pair: " " * pair[0] + f"- [ ] {pair[1]}. Task."
    ),
    st.tuples(st.sampled_from((2, 4)), _NUMBER).map(
        lambda pair: " " * pair[0] + f"  - [ ] {pair[1]}. Sub."
    ),
    st.just("  - a detail bullet"),
    st.just("A prose paragraph at column zero."),
    st.just("  An indented continuation paragraph."),
    st.just(""),
)

#: A whole document. The default 200 ms deadline is off because the guard is a
#: cheap scan and the machine may be loaded; the property is about ordering.
_DOCUMENT = st.lists(_LINE, min_size=0, max_size=12).map("\n".join)


@settings(max_examples=200, deadline=None)
@given(document=_DOCUMENT)
def test_orphaned_subtasks_matches_an_independent_reference(document: str) -> None:
    """The reader and a direct model agree on every generated document."""
    reported = [task.number for task in orphaned_subtasks(document)]
    expected = _reference_offenders(document)

    assert reported == expected, (
        f"reader and reference disagree for document {document!r}: "
        f"reader {reported!r}, reference {expected!r}"
    )
