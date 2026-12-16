"""Reading the roadmap's numbered checklist and the structure mapsplice expects.

`mapsplice` parses and rewrites `docs/roadmap.md`, so tools that read the
structured roadmap depend on it accepting the file. Its grammar is stricter
than Markdown's: a four-level number is an addendum sub-task, and a sub-task
belongs beneath the task it extends, one list level in, within the same list
scope. A heading ends that scope, and a task indented to the sub-task's own
level is a sibling rather than a parent. Written flat at task level, or outside
its parent's list, the sub-task reads as an orphan and `mapsplice export`
rejects the whole document, which leaves every reader of the structured
roadmap on a plain outline fallback.

The document's own Markdown is well formed in that case, so no Markdown gate
notices. The rules below are the ones the parser enforces, expressed over the
text so a roadmap edit can be checked without invoking the tool.
"""

import re
import typing as typ

#: A numbered checklist item: its indent, state, number, and remaining text.
_CHECKLIST: typ.Final = re.compile(
    r"^(?P<indent>[ \t]*)- \[(?P<state>[ xX])\] (?P<number>\d+(?:\.\d+)*)\.[ \t]"
    r"(?P<rest>.*)$"
)

#: A Markdown ATX heading, which ends the list scope above it.
_HEADING: typ.Final = re.compile(r"^#{1,6}[ \t]")

#: The indent in spaces a sub-task sits at, one list level in from its task.
_SUBTASK_INDENT: typ.Final[int] = 2

#: The dots a four-level sub-task's number carries: `2.1.3.1` has three.
_SUBTASK_DOTS: typ.Final[int] = 3


class RoadmapTask(typ.NamedTuple):
    """One numbered checklist item, with the line it was read from.

    Attributes
    ----------
    line : int
        The 1-based line the item starts on, for the failure message.
    number : str
        The dotted number the item claims, such as `2.1.3` or `2.1.3.1`.
    rest : str
        The first line of the item's text, after its number.
    """

    line: int
    number: str
    rest: str


def _indent_width(whitespace: str) -> int:
    """Return an indent's width in spaces, counting a tab as four."""
    return sum(4 if character == "\t" else 1 for character in whitespace)


def numbered_tasks(text: str) -> tuple[tuple[int, RoadmapTask], ...]:
    """Return every numbered checklist item, paired with its indent width.

    Only lines that start a checklist item are read. A continuation line is
    indented prose belonging to the item above it, and a nested bullet that
    carries no number is a detail line, which the grammar allows anywhere.

    Parameters
    ----------
    text : str
        The roadmap document.

    Returns
    -------
    tuple[tuple[int, RoadmapTask], ...]
        Each item with its indent width, in document order.

    Examples
    --------
    >>> document = '''- [ ] 1.1.1. Task.
    ...   - [x] 1.1.1.1. Sub.
    ...   - detail'''
    >>> [(width, task.number) for width, task in numbered_tasks(document)]
    [(0, '1.1.1'), (2, '1.1.1.1')]
    """
    found: list[tuple[int, RoadmapTask]] = []
    for index, line in enumerate(text.splitlines(), start=1):
        match = _CHECKLIST.match(line)
        if match is not None:
            task = RoadmapTask(line=index, number=match["number"], rest=match["rest"])
            found.append((_indent_width(match["indent"]), task))
    return tuple(found)


def _is_subtask(number: str) -> bool:
    """Return whether a dotted number names a four-level addendum sub-task."""
    return number.count(".") == _SUBTASK_DOTS


def _parent_of(number: str) -> str:
    """Return the task number a sub-task extends, dropping its last part."""
    return number.rpartition(".")[0]


def _ends_list_scope(line: str) -> bool:
    """Return whether a line closes the list scope opened above it.

    A heading ends the list. So does unindented prose, which in CommonMark
    leaves the list; an indented continuation paragraph stays in it.

    Parameters
    ----------
    line : str
        One line of the document.

    Returns
    -------
    bool
        Whether the line ends the current list scope.
    """
    if _HEADING.match(line):
        return True
    if _CHECKLIST.match(line):
        return False
    return bool(line.strip()) and not line[:1].isspace()


def _belongs_to(
    task: RoadmapTask, width: int, parent: RoadmapTask | None, parent_width: int
) -> bool:
    """Return whether a sub-task nests under the task it extends.

    The rules live here: the sub-task sits one list level in from its task,
    that task is itself a root checklist item, and the sub-task's number
    extends the task's number. A task and a sub-task at the same indent are
    siblings, not a parent and child.

    Parameters
    ----------
    task : RoadmapTask
        The sub-task to test.
    width : int
        The sub-task's indent width in spaces.
    parent : RoadmapTask or None
        The task most recently seen above it, if any.
    parent_width : int
        The parent task's own indent width in spaces.

    Returns
    -------
    bool
        Whether mapsplice would accept the sub-task's placement.

    Examples
    --------
    >>> task = RoadmapTask(line=1, number="2.1.3.1", rest="Sub.")
    >>> parent = RoadmapTask(line=2, number="2.1.3", rest="Task.")
    >>> _belongs_to(task, 2, parent, 0)
    True
    >>> _belongs_to(task, 2, parent, 2)
    False
    >>> _belongs_to(task, 0, parent, 0)
    False
    """
    if parent is None or parent_width != 0:
        return False
    return width == _SUBTASK_INDENT and parent.number == _parent_of(task.number)


def orphaned_subtasks(text: str) -> tuple[RoadmapTask, ...]:
    """Return sub-tasks that mapsplice would reject for having no parent task.

    A sub-task must sit one list level in from a task, and extend that task's
    number. Either rule broken leaves mapsplice reporting an orphan, or a
    sub-task that "does not belong to" the task above it, and refusing the
    document.

    Parameters
    ----------
    text : str
        The roadmap document.

    Returns
    -------
    tuple[RoadmapTask, ...]
        The offending sub-tasks in document order; empty when the grammar
        holds.

    Examples
    --------
    A sub-task written flat at task level has no parent task above it:

    >>> [task.number for task in orphaned_subtasks("- [ ] 2.1.3.1. Sub.")]
    ['2.1.3.1']

    Indented beneath the task it extends, it belongs:

    >>> nested = '''- [ ] 2.1.3. Task.
    ...   - [ ] 2.1.3.1. Sub.'''
    >>> orphaned_subtasks(nested)
    ()
    """
    offenders: list[RoadmapTask] = []
    parent: RoadmapTask | None = None
    parent_width = 0
    for index, line in enumerate(text.splitlines(), start=1):
        if _ends_list_scope(line):
            # A heading or unindented prose ends the list, so the task above
            # no longer owns any sub-task that follows it.
            parent = None
            continue
        match = _CHECKLIST.match(line)
        if match is None:
            continue
        task = RoadmapTask(line=index, number=match["number"], rest=match["rest"])
        width = _indent_width(match["indent"])
        if not _is_subtask(task.number):
            # A root checklist item owns the sub-tasks that follow it.
            parent, parent_width = task, width
        elif not _belongs_to(task, width, parent, parent_width):
            offenders.append(task)
    return tuple(offenders)
