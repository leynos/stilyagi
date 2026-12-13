"""Specify the checks on the bundle the published Release carries.

A Release's provenance is the Sigstore bundle attached beside its assets, and
that bundle is what a consumer checks. It names the files it attested by digest,
so it covers a Release only when one statement names *every* asset the Release
holds: a bundle attached for a rebuild, or a file added to the Release by hand,
leaves the rest of the Release unattested. These tests state that rule on the
Release the check reads afterwards; the upload that attaches a bundle is in
``test_release_bundle_attaching.py``.
"""

import typing as typ

import pytest
import release_bundles
from release_assets import PypiFile, ReleaseAssetError, State

from tests.support.release_assets_fixtures import (
    digest,
    write_bundle,
    write_bundles,
    write_file,
)

if typ.TYPE_CHECKING:
    import pathlib


def _pypi(name: str, url: str = "https://x/a") -> dict[str, PypiFile]:
    """Return a one-file PyPI holding whose digest matches no real payload."""
    return {name: PypiFile(sha256="ab", url=url)}


# -- the bundle the published Release carries -------------------------------


def _release_with_bundle(
    tmp_path: pathlib.Path, held: dict[str, bytes]
) -> tuple[State, pathlib.Path]:
    """Return a Release holding ``held`` plus a bundle attesting it."""
    publish = tmp_path / "publish"
    bundles = tmp_path / "release-bundles"
    write_file(publish, "a.whl", b"a")
    write_file(publish, "b.whl", b"b")
    write_bundle(bundles, "run6.sigstore.json", held)
    state = State(
        publish=publish,
        pypi=_pypi("a.whl") | {"b.whl": PypiFile("ab", "https://x/b")},
        github={
            "a.whl": digest(publish / "a.whl"),
            "b.whl": digest(publish / "b.whl"),
            "run6.sigstore.json": digest(bundles / "run6.sigstore.json"),
        },
    )
    return state, bundles


def test_a_releases_bundle_that_covers_every_asset_passes(
    tmp_path: pathlib.Path,
) -> None:
    """The check reads the Release's own bundle, as a consumer would."""
    state, bundles = _release_with_bundle(tmp_path, {"a.whl": b"a", "b.whl": b"b"})

    release_bundles.check_release_bundle(state, bundles)


def test_a_releases_bundle_that_misses_an_asset_does_not_pass(
    tmp_path: pathlib.Path,
) -> None:
    """A bundle naming only some of the Release's assets leaves the rest bare.

    An asset attached to the Release outside this workflow has no statement in
    the bundle, and finding the bundle present is not the same as finding the
    assets covered. Publishing would make a provenance claim that excludes
    that file.
    """
    state, bundles = _release_with_bundle(tmp_path, {"a.whl": b"a"})

    with pytest.raises(
        ReleaseAssetError, match="no verified provenance bundle covering"
    ):
        release_bundles.check_release_bundle(state, bundles)


def test_a_release_holding_no_bundle_does_not_pass_the_bundle_check(
    tmp_path: pathlib.Path,
) -> None:
    """A Release that never received a bundle is refused, and says so."""
    publish = tmp_path / "publish"
    write_file(publish, "a.whl", b"a")
    state = State(
        publish=publish,
        pypi=_pypi("a.whl"),
        github={"a.whl": digest(publish / "a.whl")},
    )

    with pytest.raises(
        ReleaseAssetError, match="no bundle that verified against every asset"
    ):
        release_bundles.check_release_bundle(state, tmp_path / "release-bundles")


def test_a_bundle_that_did_not_verify_is_refused_as_unverified(
    tmp_path: pathlib.Path,
) -> None:
    """The refusal says the bundle failed verification, not that none exists.

    The Release's listing names a bundle the verification step refused, so the
    directory coverage is judged over does not hold it. An operator reading
    "no bundle at all" would look for a missing attachment; the repair is on
    the attachment that is there.
    """
    publish = tmp_path / "publish"
    bundles = tmp_path / "release-verified"
    write_file(publish, "a.whl", b"a")
    bundles.mkdir()
    state = State(
        publish=publish,
        pypi=_pypi("a.whl"),
        github={
            "a.whl": digest(publish / "a.whl"),
            "run6.sigstore.json": digest(publish / "a.whl"),
        },
    )

    with pytest.raises(
        ReleaseAssetError, match="no bundle that verified against every asset"
    ):
        release_bundles.check_release_bundle(state, bundles)


def test_a_bundle_naming_other_bytes_does_not_pass(
    tmp_path: pathlib.Path,
) -> None:
    """The statement must name the bytes the Release holds now, not a rebuild."""
    state, bundles = _release_with_bundle(
        tmp_path, {"a.whl": b"a-rebuild", "b.whl": b"b-rebuild"}
    )

    with pytest.raises(
        ReleaseAssetError, match="no verified provenance bundle covering"
    ):
        release_bundles.check_release_bundle(state, bundles)


def test_coverage_is_one_statement_not_the_union_of_several(
    tmp_path: pathlib.Path,
) -> None:
    """Two statements naming one asset each are two signatures, not one claim.

    A Release holding a bundle per asset has a verified statement for
    everything it carries and a statement covering everything it carries. It
    has no single statement that does both, which is what publishing presents
    as provenance, and a consumer checking the attached bundle would find no
    signature naming the Release.
    """
    publish = tmp_path / "publish"
    bundles = tmp_path / "release-bundles"
    write_file(publish, "a.whl", b"a")
    write_file(publish, "b.whl", b"b")
    write_bundle(bundles, "run6-a.sigstore.json", {"a.whl": b"a"})
    write_bundle(bundles, "run6-b.sigstore.json", {"b.whl": b"b"})
    state = State(
        publish=publish,
        pypi=_pypi("a.whl") | {"b.whl": PypiFile("ab", "https://x/b")},
        github={
            "a.whl": digest(publish / "a.whl"),
            "b.whl": digest(publish / "b.whl"),
        },
    )

    with pytest.raises(ReleaseAssetError, match="no verified provenance bundle"):
        release_bundles.check_release_bundle(state, bundles)


def test_a_json_lines_file_is_read_one_statement_at_a_time(
    tmp_path: pathlib.Path,
) -> None:
    """A recovered file's lines are separate statements, not one covering both.

    ``gh attestation download`` writes JSON lines, so a single file can hold
    evidence for bytes recovered from two runs. Reading its lines together
    would let a file cover a Release that neither of its signatures does.
    """
    publish = tmp_path / "publish"
    bundles = tmp_path / "release-bundles"
    write_file(publish, "a.whl", b"a")
    write_file(publish, "b.whl", b"b")
    write_bundles(
        bundles,
        "recovered.sigstore.json",
        [{"a.whl": b"a"}, {"b.whl": b"b"}],
    )
    state = State(
        publish=publish,
        pypi=_pypi("a.whl") | {"b.whl": PypiFile("ab", "https://x/b")},
        github={
            "a.whl": digest(publish / "a.whl"),
            "b.whl": digest(publish / "b.whl"),
            "recovered.sigstore.json": digest(bundles / "recovered.sigstore.json"),
        },
    )

    with pytest.raises(ReleaseAssetError, match="no verified provenance bundle"):
        release_bundles.check_release_bundle(state, bundles)


def test_an_asset_with_no_digest_does_not_pass_the_bundle_check(
    tmp_path: pathlib.Path,
) -> None:
    """An asset GitHub reports no digest for cannot be shown to be covered."""
    publish = tmp_path / "publish"
    write_file(publish, "a.whl", b"a")
    state = State(publish=publish, pypi=_pypi("a.whl"), github={"a.whl": None})

    with pytest.raises(ReleaseAssetError, match="no digest"):
        release_bundles.check_release_bundle(state, tmp_path / "release-bundles")


def test_the_release_bundles_are_reported_by_name(tmp_path: pathlib.Path) -> None:
    """The workflow downloads exactly the bundles the Release lists."""
    publish = tmp_path / "publish"
    write_file(publish, "a.whl", b"a")
    state = State(
        publish=publish,
        pypi=_pypi("a.whl"),
        github={
            "a.whl": digest(publish / "a.whl"),
            "run7.sigstore.json": "ab",
            "run6.sigstore.json": "cd",
        },
    )

    assert release_bundles.held_bundles(state) == [
        "run6.sigstore.json",
        "run7.sigstore.json",
    ], "bundles must be listed in a stable order, and never as artefacts"
