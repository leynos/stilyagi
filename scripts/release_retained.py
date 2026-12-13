"""Decide whether the tag's retained build covers a run's artefacts.

The GitHub Release is the tag's retained build: ``draft-release`` attaches the
complete, attested set there before ``publish-pypi`` is touched, and every
later run publishes from it rather than from its own rebuild. The rules here
answer whether the run builds that same set and whether its provenance is
retained.

Like the other release modules, this one resolves no third-party code and makes
no network call: the workflow's ``gh`` steps list the assets it reads. It lives
apart from ``release_assets`` so that module stays within the repository's file
boundary; ``release_assets`` owns the plan and the two destinations' readings.
"""

import typing as typ

from release_assets import ReleaseAssetError
from release_bundles import BUNDLE_SUFFIX

if typ.TYPE_CHECKING:
    import collections.abc as cabc


def unretained_names(
    local: cabc.Iterable[str], on_github: cabc.Collection[str]
) -> list[str]:
    """Return the names this run built that the Release does not hold.

    The tag's GitHub Release is its retained build: ``draft-release`` uploads
    the complete, attested set there before ``publish-pypi`` is allowed to run,
    and every later run of the tag publishes from it. A name the Release lacks
    therefore means the retained set is incomplete, and filling it from this
    run's rebuild would mix two builds.

    Parameters
    ----------
    local
        The artefact names this run built.
    on_github
        The names the tag's GitHub Release already holds.

    Returns
    -------
    list[str]
        The names missing from the retained build, sorted.

    Examples
    --------
    >>> unretained_names(["a.whl", "b.whl"], {"a.whl"})
    ['b.whl']
    >>> unretained_names(["a.whl"], {"a.whl", "a.whl.sigstore.json"})
    []
    """
    return sorted(set(local) - set(on_github))


def _retained_bundles(on_github: cabc.Collection[str]) -> list[str]:
    """Return the provenance bundles the Release holds."""
    return sorted(name for name in on_github if name.endswith(BUNDLE_SUFFIX))


def _retained_distributions(on_github: cabc.Collection[str]) -> list[str]:
    """Return the distribution names the Release holds, bundles left out."""
    return sorted(name for name in on_github if not name.endswith(BUNDLE_SUFFIX))


def _unbuilt_retained(
    local: cabc.Collection[str], on_github: cabc.Collection[str]
) -> list[str]:
    """Return the retained distributions this run did not build."""
    return sorted(set(_retained_distributions(on_github)) - set(local))


def _retained_problems(
    missing: cabc.Collection[str],
    unbuilt: cabc.Collection[str],
    bundles: cabc.Collection[str],
) -> list[str]:
    """Describe every way the run's build and the retained build differ."""
    problems = []
    if missing:
        problems.append(
            f"distributions this run built that the Release lacks: {', '.join(missing)}"
        )
    if unbuilt:
        problems.append(
            f"retained distributions this run did not build: {', '.join(unbuilt)}"
        )
    if not bundles:
        problems.append("no provenance bundle is retained")
    return problems


def _retained_mismatch(problems: cabc.Collection[str]) -> str:
    """State why the run's build cannot continue from the retained build."""
    return (
        "the tag's retained build does not match this run's build: "
        f"{'; '.join(problems)}. A tag's release is built once; a re-pushed "
        "tag must build the same distribution set. If PyPI holds none of the "
        "tag's names, delete the incomplete draft and re-run the tag."
    )


def require_retained_build(
    local: cabc.Iterable[str], on_github: cabc.Collection[str]
) -> None:
    """Refuse a run whose build does not match the tag's retained build.

    The retained build is every distribution the first run published plus the
    verified provenance bundle that attests them. A later run must build that
    same set: a distribution either side holds without the other cannot be
    reconciled, because the missing bytes are not recoverable and a published
    filename can never be replaced. The refusal arrives before PyPI is
    touched.

    Parameters
    ----------
    local
        The artefact names this run built.
    on_github
        The names the tag's GitHub Release already holds, bundles included.

    Raises
    ------
    ReleaseAssetError
        If the two distribution sets differ, or the Release holds no
        provenance bundle.

    Examples
    --------
    >>> require_retained_build(["a.whl"], {"a.whl", "a.sigstore.json"})
    >>> require_retained_build(["a.whl"], {"a.whl"})
    Traceback (most recent call last):
        ...
    release_assets.ReleaseAssetError: the tag's retained build does not match: ...
    >>> require_retained_build(["a.whl"], {"b.whl", "a.sigstore.json"})
    Traceback (most recent call last):
        ...
    release_assets.ReleaseAssetError: the tag's retained build does not match: ...
    """
    built = set(local)
    problems = _retained_problems(
        unretained_names(built, on_github),
        _unbuilt_retained(built, on_github),
        _retained_bundles(on_github),
    )
    if problems:
        raise ReleaseAssetError(_retained_mismatch(problems))


__all__ = ["require_retained_build", "unretained_names"]
