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
