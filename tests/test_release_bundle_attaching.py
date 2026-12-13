"""Specify the bundle a tag's Release receives when it lacks provenance.

A run that fills a Release gap must attach one bundle whose statement names
every asset the Release then holds. A bundle for a rebuild, for only some of
the assets, or carrying a foreign DSSE payload type must not be attached. The
coverage check on a Release that already holds a bundle lives in
``test_release_bundles.py``.
"""

import base64
import json
import typing as typ

import pytest
import release_bundles
import release_github_upload
from release_assets import PypiFile, ReleaseAssetError, State

from tests.support.release_assets_fixtures import (
    bundle_document,
    digest,
    write_bundle,
    write_file,
)

if typ.TYPE_CHECKING:
    import collections.abc as cabc
    import pathlib


# -- attaching a bundle to the Release -------------------------------------


def _foreign_type_bundle(
    directory: pathlib.Path,
    name: str,
    publish: pathlib.Path,
    assets: cabc.Iterable[str],
) -> pathlib.Path:
    """Write a bundle naming ``assets`` but declaring a foreign payload type."""
    statement = {
        "subject": [
            {"name": asset, "digest": {"sha256": digest(publish / asset)}}
            for asset in assets
        ]
    }
    payload = base64.b64encode(json.dumps(statement).encode("utf-8")).decode("ascii")
    document = bundle_document(payload)
    envelope = typ.cast("dict[str, object]", document["dsseEnvelope"])
    envelope["payloadType"] = "application/octet-stream"
    path = directory / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def test_a_bundle_with_a_foreign_payload_type_satisfies_neither_path(
    tmp_path: pathlib.Path,
) -> None:
    """A covering statement under the wrong DSSE type is not provenance."""
    publish = tmp_path / "publish"
    bundles = tmp_path / "attestations"
    output = tmp_path / "upload"
    write_file(publish, "a.whl", b"a")
    bundle = _foreign_type_bundle(bundles, "run7.sigstore.json", publish, ["a.whl"])
    pypi = {"a.whl": PypiFile(sha256=digest(publish / "a.whl"), url="https://x/a")}

    upload_state = State(publish=publish, pypi=pypi, github={})
    with pytest.raises(ReleaseAssetError, match="no provenance bundle"):
        release_github_upload.stage_github(upload_state, bundles, output)
    assert not list(output.iterdir()), "the refusal must stage nothing"

    release_state = State(
        publish=publish,
        pypi=pypi,
        github={
            "a.whl": digest(publish / "a.whl"),
            "run7.sigstore.json": digest(bundle),
        },
    )
    with pytest.raises(ReleaseAssetError, match="provenance bundle"):
        release_bundles.check_release_bundle(release_state, bundles)


def test_a_release_without_provenance_receives_one_bundle(
    tmp_path: pathlib.Path,
) -> None:
    """A first release attaches one record, not one per bundle it was handed."""
    publish = tmp_path / "publish"
    bundles = tmp_path / "attestations"
    output = tmp_path / "upload"
    write_file(publish, "a.whl", b"a")
    write_bundle(bundles, "run7.sigstore.json", {"a.whl": b"a"})
    write_bundle(bundles, "run6.sigstore.json", {"a.whl": b"a"})
    state = State(
        publish=publish,
        pypi={"a.whl": PypiFile(sha256=digest(publish / "a.whl"), url="https://x/a")},
        github={},
    )

    release_github_upload.stage_github(state, bundles, output)

    staged = sorted(path.name for path in output.iterdir())
    assert [name for name in staged if name.endswith(".sigstore.json")] == [
        "run6.sigstore.json"
    ], staged


def test_a_bundle_for_other_bytes_is_not_attached_to_this_release(
    tmp_path: pathlib.Path,
) -> None:
    """A re-run carries PyPI's bytes, so its own bundle attests the wrong ones.

    The Release is left with no bundle rather than one naming a rebuild it does
    not hold: a consumer cannot check provenance for bytes the Release lacks,
    and a bundle attached for them would be evidence of something else.
    """
    publish = tmp_path / "publish"
    bundles = tmp_path / "attestations"
    output = tmp_path / "upload"
    write_file(publish, "a.whl", b"this-runs-rebuild")
    write_bundle(bundles, "run7.sigstore.json", {"a.whl": b"this-runs-rebuild"})
    state = State(
        publish=publish,
        pypi={"a.whl": PypiFile(sha256="ab", url="https://x/a")},
        github={},
    )

    with pytest.raises(ReleaseAssetError, match="no provenance bundle"):
        release_github_upload.stage_github(state, bundles, output)
    assert not list(output.iterdir()), "the refusal must stage nothing"


def test_a_bundle_covering_only_some_assets_is_not_coverage(
    tmp_path: pathlib.Path,
) -> None:
    """Every asset the Release receives must be named by the bundle attached."""
    publish = tmp_path / "publish"
    bundles = tmp_path / "attestations"
    output = tmp_path / "upload"
    write_file(publish, "a.whl", b"a")
    write_file(publish, "b.whl", b"b")
    write_bundle(bundles, "run7.sigstore.json", {"a.whl": b"a"})
    state = State(
        publish=publish,
        pypi={
            "a.whl": PypiFile(sha256=digest(publish / "a.whl"), url="https://x/a"),
            "b.whl": PypiFile(sha256=digest(publish / "b.whl"), url="https://x/b"),
        },
        github={},
    )

    with pytest.raises(ReleaseAssetError, match="no provenance bundle"):
        release_github_upload.stage_github(state, bundles, output)


def test_an_unreadable_bundle_is_not_read_as_coverage(
    tmp_path: pathlib.Path,
) -> None:
    """A staged file that is not a verifier answer covers nothing.

    Coverage is decided by reading the bundle, so a placeholder -- an empty
    file, a truncated copy, or a differently shaped document -- must refuse
    rather than pass as a bundle whose subjects happen to be unread.
    """
    publish = tmp_path / "publish"
    bundles = tmp_path / "attestations"
    write_file(publish, "a.whl", b"a")
    write_file(bundles, "run7.sigstore.json", b"not a verifier answer")
    state = State(
        publish=publish,
        pypi={"a.whl": PypiFile(sha256=digest(publish / "a.whl"), url="https://x/a")},
        github={},
    )

    with pytest.raises(ReleaseAssetError, match="no provenance bundle"):
        release_github_upload.stage_github(state, bundles, tmp_path / "upload")


def test_a_release_holding_its_bundle_receives_no_second_one(
    tmp_path: pathlib.Path,
) -> None:
    """The bundle is attached once, on the run that first fills the Release.

    A later run that also has a local gap must not attach its own bundle as
    well: the Release then carries two records of the same bytes, and the
    run-unique name means neither is ever replaced.
    """
    publish = tmp_path / "publish"
    bundles = tmp_path / "attestations"
    output = tmp_path / "upload"
    write_file(publish, "b.whl", b"b")
    write_bundle(bundles, "run7.sigstore.json", {"b.whl": b"b"})
    state = State(
        publish=publish,
        pypi={"b.whl": PypiFile(sha256=digest(publish / "b.whl"), url="https://x/b")},
        github={"run6.sigstore.json": "ab"},
    )

    assert release_github_upload.stage_github(state, bundles, output) == [
        ("b.whl", "https://x/b")
    ], "the name the Release lacks is fetched from PyPI, the canonical source"
    assert not list(output.iterdir()), "no second bundle is staged beside it"
