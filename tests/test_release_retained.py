"""Specify the retained-build rules in ``scripts/release_retained.py``.

The tag's GitHub Release is the build every later run publishes from, so these
rules decide whether it holds every name the run built. A name it lacks is a
broken retained build, not a gap to fill from the run's own rebuild, and the
refusal must arrive before PyPI is touched.
"""

import pytest
import release_retained
from release_assets import ReleaseAssetError


def test_a_built_name_the_release_lacks_is_reported() -> None:
    """The retained build is complete or the run has nothing safe to publish."""
    assert release_retained.unretained_names(["a.whl", "b.whl"], {"a.whl"}) == [
        "b.whl"
    ], "the missing name must be named"


def test_a_complete_retained_build_is_accepted() -> None:
    """The retained set is every distribution plus the bundle that attests them."""
    release_retained.require_retained_build(
        ["a.whl", "b.whl"], {"a.whl", "b.whl", "a.sigstore.json"}
    )


def test_an_incomplete_retained_build_is_refused() -> None:
    """Filling the gap locally would publish bytes from two builds."""
    with pytest.raises(ReleaseAssetError, match="retained build is incomplete"):
        release_retained.require_retained_build(
            ["a.whl", "b.whl"], {"a.whl", "a.sigstore.json"}
        )


def test_a_retained_build_without_a_bundle_is_refused() -> None:
    """Distributions without their provenance cannot reach PyPI."""
    with pytest.raises(ReleaseAssetError, match="no provenance bundle is retained"):
        release_retained.require_retained_build(["a.whl"], {"a.whl"})
