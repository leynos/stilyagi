"""Specify the refusals ``stage_pypi`` makes before it changes an artefact.

The staging command deletes names PyPI holds and copies names the Release
holds. A name whose bytes are not the tag's retained build, or a rebuild that
would join an earlier run's bytes, must stop the command before either
mutation. These tests drive those boundaries; the command's normal operation
and the plan it dispatches over stay in ``test_release_assets_staging.py``.
"""

import typing as typ

import pytest
import release_assets
import release_staging
from release_assets import PypiFile, ReleaseAssetError, State

from tests.support.release_assets_fixtures import (
    digest,
    write_file,
    write_provenance,
)

if typ.TYPE_CHECKING:
    import pathlib


def test_a_rebuild_beside_an_earlier_build_is_refused(tmp_path: pathlib.Path) -> None:
    """An interrupted upload cannot be completed from this run's rebuild.

    ``pypa/gh-action-pypi-publish`` uploads file by file, so an attempt that
    sent ``a.whl`` and then failed leaves PyPI holding one of the tag's names.
    A re-run that sent its own ``b.whl`` would leave PyPI holding two builds
    that never formed a pair, and no statement covers both. The re-run must
    refuse before the upload rather than pollute PyPI with bytes no run can
    ever replace.
    """
    publish = tmp_path / "publish"
    write_file(publish, "a.whl", b"rebuilt-a")
    write_file(publish, "b.whl", b"rebuilt-b")
    state = State(
        publish=publish,
        pypi={"a.whl": PypiFile(sha256="whatever", url="https://x/a")},
        github={"a.whl": "whatever"},
    )
    with pytest.raises(ReleaseAssetError, match="refusing to add this run's rebuild"):
        release_staging.stage_pypi(state, tmp_path)
    assert release_assets.local_names(publish) == ["a.whl", "b.whl"], publish


def test_a_failed_carry_leaves_an_earlier_pypi_name_alone(
    tmp_path: pathlib.Path,
) -> None:
    """Every carry is checked before the first deletion, not during it.

    ``a.whl`` sorts before ``z.whl`` and PyPI holds it, so a command that
    validated as it mutated would delete it before discovering the tampered
    carry. The two-phase command refuses first and leaves the directory whole.
    """
    publish = tmp_path / "publish"
    carried = tmp_path / "github"
    write_file(publish, "a.whl", b"rebuilt-a")
    write_file(publish, "z.whl", b"rebuilt-z")
    write_file(carried, "z.whl", b"canonical-z")
    retained = digest(carried / "z.whl")
    (carried / "z.whl").write_bytes(b"tampered-z")
    state = State(
        publish=publish,
        pypi={"a.whl": PypiFile(sha256="whatever", url="https://x/a")},
        github={"a.whl": "whatever", "z.whl": retained},
    )
    with pytest.raises(ReleaseAssetError, match="expected"):
        release_staging.stage_pypi(state, carried)
    assert release_assets.local_names(publish) == ["a.whl", "z.whl"], publish


def test_pypi_bytes_that_differ_from_the_retained_build_are_refused(
    tmp_path: pathlib.Path,
) -> None:
    """A published name with other bytes cannot be completed from the Release.

    PyPI holds ``a.whl`` with different bytes from the retained one. Carrying
    the missing ``b.whl`` would leave PyPI holding a pair from two builds, and
    the later digest comparison would arrive only after that upload. The
    refusal must come before anything is deleted or copied.
    """
    publish = tmp_path / "publish"
    carried = tmp_path / "github"
    write_file(publish, "a.whl", b"rebuilt-a")
    write_file(publish, "b.whl", b"rebuilt-b")
    write_file(carried, "a.whl", b"canonical-a")
    write_file(carried, "b.whl", b"canonical-b")
    state = State(
        publish=publish,
        pypi={"a.whl": PypiFile(sha256="another-build", url="https://x/a")},
        github={
            "a.whl": digest(carried / "a.whl"),
            "b.whl": digest(carried / "b.whl"),
        },
    )
    with pytest.raises(ReleaseAssetError, match="differ from the tag's retained build"):
        release_staging.stage_pypi(state, carried)
    assert release_assets.local_names(publish) == ["a.whl", "b.whl"], publish


def test_pypi_bytes_with_no_retained_counterpart_are_refused(
    tmp_path: pathlib.Path,
) -> None:
    """A PyPI name the Release cannot account for is not assumed to match."""
    publish = tmp_path / "publish"
    write_file(publish, "a.whl", b"rebuilt-a")
    state = State(
        publish=publish,
        pypi={"a.whl": PypiFile(sha256="another-build", url="https://x/a")},
        github={},
    )
    with pytest.raises(ReleaseAssetError, match="retained none"):
        release_staging.stage_pypi(state, tmp_path)


def test_filling_the_gap_from_the_release_is_still_allowed(
    tmp_path: pathlib.Path,
) -> None:
    """The guard distinguishes the rebuild from the Release's signed bytes.

    This is the case the guard must not refuse, and it is why the rule is
    about the bytes' provenance rather than about how many names PyPI holds.
    PyPI holds ``a.whl`` and lacks ``b.whl``, exactly as an interrupted upload
    would leave it, but ``b.whl`` comes from the Release -- bytes an earlier
    run built and signed -- so the release is completed rather than mixed.
    """
    publish = tmp_path / "publish"
    carried = tmp_path / "github"
    write_file(publish, "a.whl", b"rebuilt-a")
    write_file(publish, "b.whl", b"rebuilt-b")
    write_file(carried, "b.whl", b"canonical-b")
    records = write_provenance(
        tmp_path / "records", {"b.whl": {"b.whl": b"canonical-b"}}
    )
    state = State(
        publish=publish,
        pypi={"a.whl": PypiFile(sha256="whatever", url="https://x/a")},
        github={"a.whl": "whatever", "b.whl": digest(carried / "b.whl")},
    )
    assert release_staging.stage_pypi(state, carried, records).remaining is True, state
    assert release_assets.local_names(publish) == ["b.whl"], publish
    assert (publish / "b.whl").read_bytes() == b"canonical-b", publish
