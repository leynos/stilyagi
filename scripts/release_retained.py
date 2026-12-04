"""Decide whether the tag's retained build covers a run's artefacts.

The GitHub Release is the tag's retained build: ``draft-release`` attaches the
complete, attested set there before ``publish-pypi`` is touched, and every
later run publishes from it rather than from its own rebuild. The rules here
answer whether that retained set is complete enough for the run to continue.

Like the other release modules, this one resolves no third-party code and makes
no network call: the workflow's ``gh`` steps list the assets it reads. It lives
apart from ``release_assets`` so that module stays within the repository's file
boundary; ``release_assets`` owns the plan and the two destinations' readings.
"""

import typing as typ

from release_assets import ReleaseAssetError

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


def require_retained_build(
    local: cabc.Iterable[str], on_github: cabc.Collection[str]
) -> None:
    """Refuse a run whose Release does not hold every artefact it built.

    The Release is the one source a re-run may publish from, so a missing name
    is a broken retained build rather than a gap to fill locally. The refusal
    arrives before PyPI is touched, because a published filename can never be
    replaced.

    Parameters
    ----------
    local
        The artefact names this run built.
    on_github
        The names the tag's GitHub Release already holds.

    Raises
    ------
    ReleaseAssetError
        If any name this run built is absent from the Release.

    Examples
    --------
    >>> require_retained_build(["a.whl"], {"a.whl"})
    >>> require_retained_build(["a.whl"], set())
    Traceback (most recent call last):
        ...
    release_assets.ReleaseAssetError: the tag's retained build is incomplete: ...
    """
    missing = unretained_names(local, on_github)
    if missing:
        msg = (
            "the tag's retained build is incomplete: "
            f"{', '.join(missing)} missing from the GitHub Release. Every "
            "artefact must come from the one build retained there before the "
            "first upload; do not fill the gap from this run's rebuild. If "
            "PyPI holds none of the tag's names, delete the incomplete draft "
            "and re-run the tag."
        )
        raise ReleaseAssetError(msg)


__all__ = ["require_retained_build", "unretained_names"]
