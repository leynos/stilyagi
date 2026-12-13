"""Run one tag's whole release, then run the same tag again.

A tag's release is three jobs in sequence. ``draft-release`` creates the
Release and verifies what it already carries, ``publish-pypi`` decides the
upload set and sends it to PyPI, and ``publish-release`` fills the Release from
PyPI's bytes and publishes it. Every other release module runs one of those
jobs; none runs the three in order over one tag, and the tag is the unit issue
#229 states its requirement in.

So this module drives the workflow's own scripts for all three jobs, in the
workflow's order, against a scripted Release and PyPI. The harness that lays
the run out is ``tests.support.release_tag_to_release``; what a run must leave
behind is asserted here.

The re-run stages deliberately different bytes. A rebuild is never
byte-identical to the build before it, so a second run that took its own bytes
rather than the destinations' is visible here. Staging one payload twice would
hide the defect these tests exist for.
"""

import typing as typ

import pytest

from tests.support.release_assets_fixtures import write_bundle
from tests.support.release_github_workspace import (
    EARLIER_BUNDLE,
    SDIST,
    WHEEL,
    published,
    record_state,
    uploads,
)
from tests.support.release_steps import requires_bash
from tests.support.release_tag_to_release import (
    BUNDLE,
    FIRST,
    NEW_RELEASE,
    SECOND,
    SECOND_BUNDLE,
    Tag,
    finish_tag,
    hold,
    holdings,
    publish_tag,
    stage_build,
)
from tests.support.release_workflow import github_output

pytest_plugins = ("tests.support.release_workspace_fixtures",)

#: These tests drive the whole release workflow through bash subprocesses.
#: The suite's 30 s default is too tight for that on a loaded shared host.
pytestmark = pytest.mark.timeout(120)

if typ.TYPE_CHECKING:
    import pathlib

    from tests.support.release_fakes import FakeRelease
    from tests.support.release_workspace import Workspace


def first_release(
    work: pathlib.Path, fake: FakeRelease, *, tag: Tag = NEW_RELEASE
) -> tuple[str, ...]:
    """Run one tag end to end and assert it published.

    Both the first-release test and the re-run test need a tag that has
    already completed, so the run and its assertion are stated once. A re-run
    test whose first release did not publish would otherwise compare two
    states that were never the ones the requirement names.

    Parameters
    ----------
    work
        The job's working directory.
    fake
        The scripted destinations.
    tag
        The Release this run is for. It creates one by default, since a first
        release is what the run is.

    Returns
    -------
    tuple[str, ...]
        The names the PyPI transfer sent.
    """
    stage_build(work, fake, FIRST, BUNDLE)
    sent, transferred = publish_tag(work, fake, tag=tag)
    assert sent.returncode == 0, sent.stderr
    stage_build(work, fake, FIRST, BUNDLE)
    finished = finish_tag(work, fake, tag=tag)
    assert finished.returncode == 0, finished.stderr
    assert not published(fake)["draft"], "the first release must have published"
    return transferred


@requires_bash
@pytest.mark.parametrize(("prerelease", "expected"), [("false", False), ("true", True)])
def test_one_tag_run_leaves_both_destinations_holding_the_same_bytes(
    workspace: Workspace,
    prerelease: str,
    *,
    expected: bool,
) -> None:
    """The tag's own acceptance: PyPI and the Release agree, and it publishes.

    This is issue #229's first requirement stated at the level it is written:
    one tag, every artefact on PyPI, the same bytes on the Release, the
    provenance bundle beside them, and the Release published. No Release is
    seeded, so ``draft-release`` creates one rather than reusing it. The
    pre-release parameter is the value ``check-version`` derives from the tag,
    and it must reach the Release's published state.

    The byte comparison is not sharp here: on a first release the rebuild *is*
    what PyPI publishes, so taking the rebuild where a destination's bytes
    belong would agree with itself. It is sharp in the interrupted-tag test.
    """
    work, fake, _publish_dir = workspace
    tag = Tag(creates=True, prerelease=prerelease)
    transferred = first_release(work, fake, tag=tag)
    assert transferred == tuple(sorted((WHEEL, SDIST))), transferred
    assert github_output(work / "out-pypi")["remaining"] == "true", (
        "a first release leaves both artefacts for PyPI"
    )
    assert {path.name for path in fake.pypi.iterdir()} == {WHEEL, SDIST}, sorted(
        path.name for path in fake.pypi.iterdir()
    )
    assert {path.name for path in fake.github.iterdir()} == {
        WHEEL,
        SDIST,
        BUNDLE,
    }, sorted(path.name for path in fake.github.iterdir())
    for name in (WHEEL, SDIST):
        assert (fake.pypi / name).read_bytes() == (fake.github / name).read_bytes(), (
            f"the two destinations disagree about {name}"
        )
    assert published(fake) == {"draft": False, "prerelease": expected}, published(fake)


@requires_bash
def test_a_second_run_of_the_tag_uploads_nothing_to_either_destination(
    workspace: Workspace,
) -> None:
    """Issue #229's second requirement: the tag re-runs, and nothing is sent.

    The second build's bytes differ from everything already published, so a
    step that decided from its own rebuild rather than from the destinations
    would try to send them. It must not, and that is asserted directly on both
    channels: the PyPI transfer sends no name, and no ``gh release upload`` is
    made. PyPI keeps the bytes it published and the Release is given neither a
    second asset nor a second bundle.
    """
    work, fake, _publish_dir = workspace
    first_release(work, fake)
    before = holdings(fake)
    uploads_before = len(uploads(fake))

    stage_build(work, fake, SECOND, SECOND_BUNDLE)
    resent, transferred = publish_tag(work, fake)
    assert resent.returncode == 0, resent.stderr
    assert github_output(work / "out-pypi")["remaining"] == "false", (
        "a re-run must leave nothing for PyPI"
    )
    assert not transferred, transferred
    assert not any((work / "dist" / "publish").iterdir()), sorted(
        path.name for path in (work / "dist" / "publish").iterdir()
    )
    stage_build(work, fake, SECOND, SECOND_BUNDLE)
    finished = finish_tag(work, fake)
    assert finished.returncode == 0, finished.stderr
    assert not any((work / "github-upload").iterdir()), sorted(
        path.name for path in (work / "github-upload").iterdir()
    )
    assert len(uploads(fake)) == uploads_before, uploads(fake)[uploads_before:]
    assert holdings(fake) == before, "a re-run must change neither destination"
    assert published(fake) == {"draft": False, "prerelease": False}, published(fake)


@requires_bash
def test_a_pypi_hand_off_missing_a_name_keeps_the_release_a_draft(
    workspace: Workspace,
) -> None:
    """The release step refuses a PyPI index that lacks a name the tag built.

    ``publish-release`` runs only after ``publish-pypi`` succeeded, so a name
    PyPI does not list is a stale read rather than a new file. Here the upload
    really is incomplete -- the transfer sends the wheel and not the sdist --
    and the step must still refuse. The Release's retained build already holds
    the sdist, so nothing local is attached; publishing would still announce
    two destinations that disagree.

    The Release therefore stays a draft, and PyPI keeps exactly the bytes the
    transfer sent.
    """
    work, fake, _publish_dir = workspace
    record_state(fake, draft=True, prerelease=False)
    hold(fake, {}, FIRST)
    write_bundle(fake.github, EARLIER_BUNDLE, FIRST)
    stage_build(work, fake, FIRST, BUNDLE)
    sent, transferred = publish_tag(work, fake, omit=(SDIST,))
    assert sent.returncode == 0, sent.stderr
    assert transferred == (WHEEL,), transferred

    stage_build(work, fake, FIRST, BUNDLE)
    finished = finish_tag(work, fake)
    assert finished.returncode == 1, finished.stdout
    assert SDIST in finished.stderr, finished.stderr
    assert {path.name for path in fake.pypi.iterdir()} == {WHEEL}, sorted(
        path.name for path in fake.pypi.iterdir()
    )
    assert (fake.github / SDIST).read_bytes() == FIRST[SDIST], (
        "the retained sdist must not be replaced"
    )
    assert published(fake)["draft"] is True, "a Release short of PyPI must not publish"


@requires_bash
def test_a_retained_bundle_that_does_not_cover_the_build_is_refused_before_pypi(
    workspace: Workspace,
) -> None:
    """The Release's own evidence is checked before PyPI receives anything.

    The retained distributions are one build and the retained bundle names
    another, so no verified statement covers the bytes PyPI would receive.
    The run must stop in ``draft-release``, leaving PyPI empty and the Release
    a draft.
    """
    work, fake, _publish_dir = workspace
    record_state(fake, draft=True, prerelease=False)
    hold(fake, {}, FIRST)
    write_bundle(fake.github, EARLIER_BUNDLE, SECOND)
    stage_build(work, fake, SECOND, SECOND_BUNDLE)

    sent, _ = publish_tag(work, fake)
    assert sent.returncode == 1, sent.stdout
    assert "no attestations found" in sent.stderr, sent.stderr
    assert not any(fake.pypi.iterdir()), sorted(
        path.name for path in fake.pypi.iterdir()
    )
    assert published(fake)["draft"] is True, "a corrupted release must not be published"


@requires_bash
def test_a_retained_release_without_a_bundle_refuses_before_pypi(
    workspace: Workspace,
) -> None:
    """An interrupted retention cannot send bytes PyPI could never attest.

    If the first run uploaded every distribution but not the bundle, the
    Release's holdings alone look complete to a name-only check. The retained
    build must include its bundle, so the re-run stops before PyPI and the
    operator can delete the incomplete draft and re-run the tag.
    """
    work, fake, _publish_dir = workspace
    record_state(fake, draft=True, prerelease=False)
    hold(fake, {}, FIRST)
    stage_build(work, fake, SECOND, SECOND_BUNDLE)

    sent, _ = publish_tag(work, fake)
    assert sent.returncode == 1, sent.stdout
    assert "retained build does not match" in sent.stderr, sent.stderr
    assert "no provenance bundle is retained" in sent.stderr, sent.stderr
    assert not any(fake.pypi.iterdir()), sorted(
        path.name for path in fake.pypi.iterdir()
    )
    assert published(fake)["draft"] is True, "the release must still be unpublished"


@requires_bash
def test_an_interrupted_upload_is_completed_from_the_retained_build(
    workspace: Workspace,
) -> None:
    """A partial PyPI upload converges without taking this run's rebuild.

    ``pypa/gh-action-pypi-publish`` uploads file by file, so an attempt can
    leave PyPI holding the sdist and not the wheel. The Release's retained
    build holds both, so the re-run fills PyPI's gap with the wheel from that
    build -- not with its own second build -- and the tag publishes.
    """
    work, fake, _publish_dir = workspace
    record_state(fake, draft=True, prerelease=False)
    hold(fake, {SDIST: FIRST[SDIST]}, FIRST)
    write_bundle(fake.github, EARLIER_BUNDLE, FIRST)
    stage_build(work, fake, SECOND, SECOND_BUNDLE)

    sent, transferred = publish_tag(work, fake)
    assert sent.returncode == 0, sent.stderr
    assert transferred == (WHEEL,), transferred
    assert (fake.pypi / SDIST).read_bytes() == FIRST[SDIST], (
        "PyPI's own sdist must survive"
    )
    assert (fake.pypi / WHEEL).read_bytes() == FIRST[WHEEL], (
        "the gap must be filled from the retained build, not the rebuild"
    )

    stage_build(work, fake, SECOND, SECOND_BUNDLE)
    finished = finish_tag(work, fake)
    assert finished.returncode == 0, finished.stderr
    assert published(fake) == {"draft": False, "prerelease": False}, published(fake)


@requires_bash
def test_a_reused_release_missing_a_name_refuses_before_pypi(
    workspace: Workspace,
) -> None:
    """An incomplete retained build fails closed rather than mixing builds.

    The Release holds only the wheel, so the sdist's canonical bytes are
    unknown: PyPI's index may omit them merely because it is cached. Sending
    this run's sdist would put two builds on PyPI, which no re-run can
    replace. The run must stop before the upload.
    """
    work, fake, _publish_dir = workspace
    record_state(fake, draft=True, prerelease=False)
    hold(fake, {}, {WHEEL: FIRST[WHEEL]})
    stage_build(work, fake, SECOND, SECOND_BUNDLE)

    sent, _ = publish_tag(work, fake)
    assert sent.returncode == 1, sent.stdout
    assert "retained build does not match" in sent.stderr, sent.stderr
    assert not any(fake.pypi.iterdir()), sorted(
        path.name for path in fake.pypi.iterdir()
    )
    assert published(fake)["draft"] is True, "the release must still be unpublished"
