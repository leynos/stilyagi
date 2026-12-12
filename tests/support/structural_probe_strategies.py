"""Generated readings for the structural probe's property tests.

The example tests pin the report against readings chosen by hand. These
strategies supply the readings those examples cannot cover: arbitrary
duration sequences, repository-relative paths, and probe runs, all small
enough that 64 examples stay cheap.

Every generated fixture is an in-memory request with a recorded byte count,
under one per-example temporary root. The report builder reads no fixture
content, so the corpus needs no files on disk; the temporary root still gives
path normalization a real ancestor.
"""

import contextlib
import pathlib
import tempfile
import typing as typ

import hypothesis.strategies as st
from stilyagi import model

from tests.performance import structural_probe
from tests.performance.structural_probe_boundary import ProbeCorpus, ProbeRequest

if typ.TYPE_CHECKING:
    import collections.abc as cabc

#: Largest generated fixture. A few hundred kilobytes across a whole run
#: keeps per-example temporary directories cheap to create and remove.
FILE_BYTES = st.integers(min_value=0, max_value=2048)

#: A single clock reading in nanoseconds. Non-negative because a clock never
#: runs backwards. The summary computes its median with integer arithmetic, so
#: the full non-negative range is valid, including readings above ``2**53``
#: where a floating-point mean would lose precision.
DURATION_NS = st.integers(min_value=0)

#: One summary's readings: at least one, because ``summarize_durations``
#: rejects an empty sequence, and few enough to keep 64 examples cheap.
DURATIONS = st.lists(DURATION_NS, min_size=1, max_size=8)

#: A run's clock reading. Bounded because the report converts the median to a
#: float for throughput; one thousand seconds keeps that conversion finite and
#: is far longer than any probe run.
RUN_DURATION_NS = st.integers(min_value=0, max_value=10**12)

#: One run's readings: at least one, because ``build_report`` documents that
#: every run carries a duration, and few enough to keep 64 examples cheap.
RUN_DURATIONS = st.lists(RUN_DURATION_NS, min_size=1, max_size=8)


def _portable_component(segment: str) -> str:
    """Return a component Windows cannot mistake for a device name."""
    return f"f-{segment}"


#: Plain ASCII segments keep the path invariant about separators rather than
#: about which Unicode code points the host filesystem happens to accept. The
#: fixed prefix keeps a generated ``con`` or ``nul`` from naming a Windows
#: reserved device.
PATH_COMPONENT = st.text(
    alphabet="abcdefghijklmnopqrstuvwxyz0123456789-_",
    min_size=1,
    max_size=8,
).map(_portable_component)

#: A relative path with ordinary POSIX separators.
RELATIVE_PATH = st.lists(PATH_COMPONENT, min_size=1, max_size=4).map("/".join)

#: One of the registered extractor syntaxes.
SYNTAXES = st.sampled_from(tuple(model.Syntax))

#: Runs the probe could measure: cold or warm, at any registered syntax.
RUNS = st.lists(
    st.builds(
        structural_probe.ProbeRun,
        mode=st.sampled_from(("cold", "warm")),
        syntax=SYNTAXES,
        byte_count=FILE_BYTES,
        durations_ns=RUN_DURATIONS.map(tuple),
    ),
    max_size=4,
)


@st.composite
def fixture_corpora(
    draw: st.DrawFn,
) -> list[tuple[pathlib.Path, int, model.Syntax]]:
    """Draw distinct files with distinct syntaxes that cannot collide on disk.

    Every fixture gets its own top-level directory, so no generated path is
    ever a directory prefix of another. Drawing arbitrary relative paths
    instead lets Hypothesis find pairs such as ``0`` and ``0/0``, which
    cannot both be files. Syntaxes are drawn without replacement because
    ``build_report`` documents one fixture per syntax for an unambiguous
    per-syntax total.

    Returns
    -------
    list
        One ``(relative_path, byte_count, syntax)`` triple per fixture.
    """
    count = draw(st.integers(min_value=0, max_value=len(tuple(model.Syntax))))
    syntaxes = draw(st.lists(SYNTAXES, min_size=count, max_size=count, unique=True))
    return [
        (
            pathlib.Path(f"fixture-{index}") / draw(RELATIVE_PATH),
            draw(FILE_BYTES),
            syntax,
        )
        for index, syntax in enumerate(syntaxes)
    ]


def create_corpus(
    root: pathlib.Path,
    fixture_specs: cabc.Iterable[tuple[pathlib.Path, int, model.Syntax]],
) -> ProbeCorpus:
    """Describe one in-memory request per spec beneath ``root``.

    Parameters
    ----------
    root:
        Root the generated paths are normalized against.
    fixture_specs:
        One ``(relative_path, byte_count, syntax)`` triple per request.

    Returns
    -------
    ProbeCorpus
        One request per spec, in the order supplied.
    """
    requests = tuple(
        ProbeRequest(
            path=root / relative_path,
            source="x" * byte_count,
            syntax=syntax,
            byte_count=byte_count,
        )
        for relative_path, byte_count, syntax in fixture_specs
    )
    return ProbeCorpus(root=root, requests=requests)


@contextlib.contextmanager
def built_report(
    fixture_specs: cabc.Iterable[tuple[pathlib.Path, int, model.Syntax]],
    runs: cabc.Sequence[structural_probe.ProbeRun],
) -> cabc.Iterator[structural_probe.ReportPayload]:
    """Build a report over a temporary root and remove it afterwards.

    Parameters
    ----------
    fixture_specs:
        One ``(relative_path, byte_count, syntax)`` triple per request.
    runs:
        Measured runs to place in the report.

    Yields
    ------
    ReportPayload
        A report describing the generated corpus.
    """
    with tempfile.TemporaryDirectory(prefix="structural-probe-") as root_dir:
        root = pathlib.Path(root_dir)
        yield structural_probe.build_report(
            corpus=create_corpus(root, fixture_specs),
            runs=tuple(runs),
        )
