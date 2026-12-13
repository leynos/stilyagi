"""Specify the commands the release scripts run on the artefacts.

A release reaches its steady state through a short sequence of commands, and
this module specifies the half that decides PyPI's upload set: ``stage_pypi``
(in ``scripts/release_staging.py``) deletes what PyPI holds and replaces what
the Release holds, and ``write_output`` tells the workflow what remains. The
rules it dispatches over, and the ``State`` both halves share, are in
``scripts/release_assets.py``. The GitHub Release's half lives in
``test_release_github_upload.py``. The refusals that stop staging before it
changes a name -- a carry whose bytes or provenance are not established, a
rebuild beside an earlier run, and a PyPI digest that is not the retained
build's -- are in ``test_release_staging_refusals.py``.

The running theme is that a command must be safe to run twice. A re-pushed tag
runs the whole sequence again against destinations that already hold almost
everything, so every stage must be a no-op where there is nothing to do, and
must refuse — not proceed — where the bytes it was promised are not the bytes
it has.
"""

import typing as typ

import pytest
import release_assets
import release_staging
from release_assets import (
    PypiFile,
    ReleaseAssetError,
    Source,
    State,
)
from syrupy.extensions.json import JSONSnapshotExtension

from tests.support.assertions import assert_with_context
from tests.support.release_assets_fixtures import (
    digest,
    write_file,
    write_provenance,
)

if typ.TYPE_CHECKING:
    import pathlib

    from syrupy.assertion import SnapshotAssertion


@pytest.fixture
def output_file(tmp_path: pathlib.Path) -> pathlib.Path:
    """Return a scratch step-output file."""
    return tmp_path / "github-output"


# -- staging for PyPI --------------------------------------------------------


def test_a_carried_file_with_the_wrong_bytes_is_refused(
    tmp_path: pathlib.Path,
) -> None:
    """A release asset edited after its digest was recorded must not be sent on."""
    publish = tmp_path / "publish"
    carried = tmp_path / "github"
    write_file(publish, "c.whl", b"rebuilt")
    write_file(carried, "c.whl", b"tampered")
    state = State(publish=publish, pypi={}, github={"c.whl": digest(carried / "c.whl")})
    (carried / "c.whl").write_bytes(b"changed-after-the-fact")
    with pytest.raises(ReleaseAssetError, match="expected"):
        release_staging.stage_pypi(state, carried)


def test_a_carried_file_with_no_records_at_all_is_not_sent_on(
    tmp_path: pathlib.Path,
) -> None:
    """A job that verified nothing supplies no directory, and that is a refusal.

    The digest check above cannot stand in for this one: bytes that match the
    Release's listing are still unattributed, and copying them would make the
    PyPI upload rest on the API's word alone. ``None`` is what
    ``release_assets_cli`` passes when the provenance directory was never
    given, so this is the shape a skipped verification step takes.
    """
    publish = tmp_path / "publish"
    carried = tmp_path / "github"
    write_file(publish, "c.whl", b"rebuilt")
    write_file(carried, "c.whl", b"canonical")
    state = State(publish=publish, pypi={}, github={"c.whl": digest(carried / "c.whl")})
    with pytest.raises(ReleaseAssetError, match="no provenance record was supplied"):
        release_staging.stage_pypi(state, carried, None)
    assert (publish / "c.whl").read_bytes() == b"rebuilt", (
        "the refusal must leave the artefact alone"
    )


def test_staging_pypi_leaves_only_what_pypi_lacks_and_says_so(
    tmp_path: pathlib.Path,
    snapshot: SnapshotAssertion,
) -> None:
    """A published name is deleted, and a carried one is replaced.

    PyPI holds ``a.whl`` and ``c.whl`` and the Release holds the same canonical
    set plus ``b.whl``, so the tag is complete and the release is not mixed.
    The one name this run would send is the Release's signed bytes rather than
    its rebuild. ``b.whl`` is the only survivor, and it survives as the
    canonical bytes.
    """
    publish = tmp_path / "publish"
    carried = tmp_path / "github"
    write_file(publish, "a.whl", b"rebuilt-a")
    write_file(publish, "b.whl", b"rebuilt-b")
    write_file(publish, "c.whl", b"rebuilt-c")
    write_file(carried, "b.whl", b"canonical-b")
    records = write_provenance(
        tmp_path / "records", {"b.whl": {"b.whl": b"canonical-b"}}
    )
    state = State(
        publish=publish,
        pypi={
            "a.whl": PypiFile(sha256=digest(publish / "a.whl"), url="https://x/a"),
            "c.whl": PypiFile(sha256=digest(publish / "c.whl"), url="https://x/c"),
        },
        github={
            "a.whl": digest(publish / "a.whl"),
            "b.whl": digest(carried / "b.whl"),
            "c.whl": digest(publish / "c.whl"),
        },
    )
    staged = release_staging.stage_pypi(state, carried, records)
    assert staged.remaining is True, state
    assert release_assets.local_names(publish) == ["b.whl"], publish
    assert (publish / "b.whl").read_bytes() == b"canonical-b", publish
    assert_with_context(
        staged.notices == snapshot(extension_class=JSONSnapshotExtension),
        "expected each staged name to be reported with its disposition",
    )


def test_staging_pypi_reports_that_nothing_remains(tmp_path: pathlib.Path) -> None:
    """A fully published tag reaches PyPI's upload step with an empty set."""
    publish = tmp_path / "publish"
    write_file(publish, "a.whl", b"a")
    state = State(
        publish=publish,
        pypi={"a.whl": PypiFile(sha256=digest(publish / "a.whl"), url="https://x/a")},
        github={"a.whl": digest(publish / "a.whl")},
    )
    staged = release_staging.stage_pypi(state, tmp_path)
    assert not staged.remaining, state
    assert "Every artefact is already on PyPI; nothing to publish." in staged.notices, (
        "an empty upload set must be reported"
    )


# -- state, outputs, and the plan -------------------------------------------


def test_state_loads_an_absent_index_as_an_empty_one(tmp_path: pathlib.Path) -> None:
    """A project PyPI has never seen has no index, and that is not a failure."""
    publish = tmp_path / "publish"
    write_file(publish, "a.whl", b"a")
    listing = tmp_path / "assets.json"
    listing.write_text('{"assets": []}', encoding="utf-8")
    state = State.load(publish, None, listing)
    assert not state.pypi, state
    assert not state.github, state
    decided = release_assets.plan(
        release_assets.local_names(publish), state.pypi, state.github
    )
    assert decided.pypi_uploads == frozenset({"a.whl"}), decided


def test_the_step_output_is_written_lowercase(output_file: pathlib.Path) -> None:
    """GitHub compares the output with a quoted ``'true'``, so the case matters."""
    release_assets.write_output(output_file, "pending", value=True)
    release_assets.write_output(output_file, "remaining", value=False)
    written = output_file.read_text(encoding="utf-8")
    assert written == "pending=true\nremaining=false\n", written


# -- the reconciliation is idempotent ----------------------------------------


def test_staging_the_same_state_twice_changes_nothing(tmp_path: pathlib.Path) -> None:
    """A stage is a command, and running it twice is running it once."""
    publish = tmp_path / "publish"
    carried = tmp_path / "github"
    write_file(publish, "a.whl", b"rebuilt-a")
    write_file(publish, "b.whl", b"rebuilt-b")
    write_file(publish, "c.whl", b"rebuilt-c")
    write_file(carried, "b.whl", b"canonical-b")
    records = write_provenance(
        tmp_path / "records", {"b.whl": {"b.whl": b"canonical-b"}}
    )
    state = State(
        publish=publish,
        pypi={
            "a.whl": PypiFile(sha256="whatever", url="https://x/a"),
            "c.whl": PypiFile(sha256="whatever", url="https://x/c"),
        },
        github={
            "a.whl": "whatever",
            "b.whl": digest(carried / "b.whl"),
            "c.whl": "whatever",
        },
    )
    assert release_staging.stage_pypi(state, carried, records).remaining is True, state
    after_first = sorted(path.name for path in publish.iterdir())
    assert after_first == ["b.whl"], after_first
    # The second pass sees the same state and must leave the same survivors.
    second = State(
        publish=publish,
        pypi={
            "a.whl": PypiFile(sha256="whatever", url="https://x/a"),
            "c.whl": PypiFile(sha256="whatever", url="https://x/c"),
        },
        github={
            "a.whl": "whatever",
            "b.whl": digest(carried / "b.whl"),
            "c.whl": "whatever",
        },
    )
    assert release_staging.stage_pypi(second, carried, records).remaining is True, (
        second
    )
    assert sorted(path.name for path in publish.iterdir()) == after_first, (
        sorted(path.name for path in publish.iterdir()),
        after_first,
    )
    assert (publish / "b.whl").read_bytes() == b"canonical-b", publish


def test_an_empty_index_with_no_destination_evidence_is_a_first_release(
    tmp_path: pathlib.Path,
) -> None:
    """Neither destination holds anything, so this run's bytes are canonical.

    This is the one state in which a local upload is allowed, and it is not
    decided by PyPI's index alone: the Release is the tag's retained build, so
    a genuine first release has no Release holdings either. The test pins the
    bootstrap case that must keep working.
    """
    publish = tmp_path / "publish"
    write_file(publish, "a.whl", b"rebuilt-a")
    write_file(publish, "b.whl", b"rebuilt-b")
    state = State(publish=publish, pypi={}, github={})
    assert release_staging.stage_pypi(state, tmp_path).remaining is True, state
    assert release_assets.local_names(publish) == ["a.whl", "b.whl"], publish


def test_an_empty_index_beside_a_retained_release_is_refused(
    tmp_path: pathlib.Path,
) -> None:
    """A stale index cannot license a rebuild while the Release holds a build.

    The Release holds ``a.whl`` from an earlier run, and PyPI's index omits
    every name of the tag -- the cached read, or a 404, that used to look
    byte-for-byte like a first release. It is not one: the tag's retained
    build proves an earlier run began, and the missing ``b.whl`` must come
    from that build rather than this run's rebuild.
    """
    publish = tmp_path / "publish"
    carried = tmp_path / "github"
    write_file(publish, "a.whl", b"rebuilt-a")
    write_file(publish, "b.whl", b"rebuilt-b")
    write_file(carried, "a.whl", b"canonical-a")
    state = State(
        publish=publish,
        pypi={},
        github={"a.whl": digest(carried / "a.whl")},
    )
    with pytest.raises(ReleaseAssetError, match="refusing to add this run's rebuild"):
        release_staging.stage_pypi(state, carried)
    assert release_assets.local_names(publish) == ["a.whl", "b.whl"], publish


def test_a_release_holding_only_evidence_still_refuses_a_rebuild(
    tmp_path: pathlib.Path,
) -> None:
    """Any Release holding is evidence an earlier run began.

    A retention attempt that uploaded the bundle before its artefacts leaves
    exactly this state. There is no name to compare with the index, which is
    why the guard cannot be asked of names alone: the Release's own existence
    is the index-independent evidence that this tag is no longer a first
    release.
    """
    publish = tmp_path / "publish"
    write_file(publish, "a.whl", b"rebuilt-a")
    write_file(publish, "b.whl", b"rebuilt-b")
    bundle = "stilyagi-v0.2.0-run1-1.sigstore.json"
    state = State(publish=publish, pypi={}, github={bundle: "ab"})
    with pytest.raises(ReleaseAssetError, match="refusing to add this run's rebuild"):
        release_staging.stage_pypi(state, tmp_path)


def test_a_complete_retained_build_is_carried_on_an_empty_index(
    tmp_path: pathlib.Path,
) -> None:
    """A stale index leaves nothing to fill: every name comes from the Release.

    No local byte is sent, so the release cannot become mixed even though
    PyPI's index reports nothing. This is the re-run the retention mechanism
    exists for.
    """
    publish = tmp_path / "publish"
    carried = tmp_path / "github"
    write_file(publish, "a.whl", b"rebuilt-a")
    write_file(publish, "b.whl", b"rebuilt-b")
    write_file(carried, "a.whl", b"canonical-a")
    write_file(carried, "b.whl", b"canonical-b")
    records = write_provenance(
        tmp_path / "records",
        {
            "a.whl": {"a.whl": b"canonical-a"},
            "b.whl": {"b.whl": b"canonical-b"},
        },
    )
    state = State(
        publish=publish,
        pypi={},
        github={
            "a.whl": digest(carried / "a.whl"),
            "b.whl": digest(carried / "b.whl"),
        },
    )
    assert release_staging.stage_pypi(state, carried, records).remaining is True, state
    assert (publish / "a.whl").read_bytes() == b"canonical-a", publish
    assert (publish / "b.whl").read_bytes() == b"canonical-b", publish


def test_a_release_that_agrees_plans_nothing_on_a_second_run(
    tmp_path: pathlib.Path,
) -> None:
    """The published steady state is the fixed point every stage must reach."""
    publish = tmp_path / "publish"
    write_file(publish, "a.whl", b"a")
    state = State(
        publish=publish,
        pypi={"a.whl": PypiFile(sha256=digest(publish / "a.whl"), url="https://x/a")},
        github={"a.whl": digest(publish / "a.whl")},
    )
    decided = release_assets.plan(
        release_assets.local_names(publish), state.pypi, state.github
    )
    assert decided.canonical == {"a.whl": Source.PYPI}, decided
    assert not decided.pypi_uploads, decided
    assert not decided.github_uploads, decided
    assert release_assets.carryover(state) == ["a.whl"], state
