"""Stage the artefact set PyPI receives, refusing an unsafe carry.

``stage_pypi`` is the command ``release.yml``'s ``publish-pypi`` job runs
before the upload: it leaves in ``dist/publish`` exactly the canonical bytes
PyPI lacks, and refuses rather than proceed where the bytes it was promised are
not the bytes it has.

It lives apart from ``release_assets`` because it is a command rather than a
decision. The pure rules it dispatches over -- which destination is canonical
for a name, and what each side lacks -- are in ``release_assets``; this module
performs the filesystem work and states the three refusals that guard it.

``scripts/release_assets_cli.py`` imports the command through
``release_assets``, which re-exports it, so the wrapper's constraint is
unchanged: no third-party code is resolved at release time.
"""

import dataclasses as dc
import shutil
import typing as typ

from release_assets import (
    Plan,
    PypiFile,
    ReleaseAssetError,
    Source,
    State,
    local_names,
    plan,
    require_digest,
    sha256_of,
)
from release_provenance import ProvenanceRecordError, require_matching_record

if typ.TYPE_CHECKING:
    import collections.abc as cabc
    from pathlib import Path


@dc.dataclass(frozen=True, slots=True)
class Staged:
    """What one staging command leaves to upload and reports to the operator.

    ``notices`` are the workflow's ``::notice::`` lines as data. The CLI prints
    them, so a command that decides what happened is not also the thing that
    presents it.
    """

    remaining: bool
    notices: tuple[str, ...]


def _require_carried_asset(
    name: str, carried: Path, provenance: Path | None, digest: str | None
) -> None:
    """Refuse a carried asset whose bytes or provenance are not established.

    The digest check alone proves only that the downloaded file matches what
    the Release's API reports *now*, which is not the same as proving that
    this repository's release workflow built it. A repository writer can
    manage releases without holding the PyPI token, so an asset substituted
    into a failed run's draft would otherwise reach PyPI under the expected
    name. The provenance record is the only evidence that did not come from
    the Release, so a carry without one is refused rather than trusted.

    That record is only worth as much as the verifier that wrote it. The step
    producing it pins ``--repo``, ``--signer-workflow release.yml``,
    ``--source-ref "${GITHUB_REF}"`` and ``--deny-self-hosted-runners``, so a
    record can only exist when this repository's release workflow signed
    these bytes for this tag; an asset attached by hand has none. Do not
    relax that step without restoring an equivalent binding here.

    ``provenance`` is ``None`` when the job that verified the assets uploaded
    no record -- which is a refusal, not a licence to skip.

    Raises
    ------
    ReleaseAssetError
        If the file's digest differs from the Release's, or no verified record
        attests it.
    """
    require_digest(carried, digest)
    if provenance is None:
        msg = (
            f"cannot safely carry GitHub asset {name} to PyPI: no provenance "
            "record was supplied; rerun once the verification step has run"
        )
        raise ReleaseAssetError(msg)
    try:
        require_matching_record(provenance, name, sha256_of(carried))
    except ProvenanceRecordError as error:
        msg = f"cannot safely carry GitHub asset {name} to PyPI: {error}"
        raise ReleaseAssetError(msg) from error


def _pypi_mismatches(
    decided: Plan,
    on_pypi: cabc.Mapping[str, PypiFile],
    on_github: cabc.Mapping[str, str | None],
) -> list[str]:
    """Describe tag names whose PyPI bytes differ from the retained build's."""
    problems = []
    for name in sorted(decided.canonical):
        if name not in on_pypi:
            continue
        retained = on_github.get(name)
        if retained is None or on_pypi[name].sha256 != retained:
            problems.append(
                f"{name} (PyPI sha256 {on_pypi[name].sha256}, "
                f"retained {retained if retained is not None else 'none'})"
            )
    return problems


def _refuse_pypi_bytes_from_another_build(
    decided: Plan,
    on_pypi: cabc.Mapping[str, PypiFile],
    on_github: cabc.Mapping[str, str | None],
) -> None:
    """Refuse a tag whose PyPI bytes differ from its retained build's.

    ``stage_pypi`` skips a name PyPI lists, and a published filename can never
    be replaced. If PyPI's bytes for a tag name differ from the retained
    build's, carrying the remaining names from the Release would leave PyPI
    holding two builds that never formed a pair. The later digest comparison
    would notice, but only after that upload; this check runs before anything
    is deleted or copied.

    Raises
    ------
    ReleaseAssetError
        If PyPI lists a tag name whose digest is not the retained build's.
    """
    problems = _pypi_mismatches(decided, on_pypi, on_github)
    if problems:
        msg = (
            "refusing to reconcile the tag against PyPI: PyPI holds bytes "
            "that differ from the tag's retained build: "
            + "; ".join(problems)
            + ". A published filename can never be replaced, so this tag "
            "cannot be completed from these bytes."
        )
        raise ReleaseAssetError(msg)


def _rebuilt_uploads(decided: Plan) -> list[str]:
    """Return the names this run would add from its own rebuild."""
    return sorted(
        name
        for name, source in decided.canonical.items()
        if source is Source.LOCAL and name in decided.pypi_uploads
    )


def _earlier_run_evidence(
    decided: Plan,
    on_pypi: cabc.Collection[str],
    on_github: cabc.Collection[str],
) -> list[str]:
    """Describe each destination holding that proves an earlier run began."""
    held = sorted(set(on_pypi) & set(decided.canonical))
    evidence = [f"PyPI holds {', '.join(held)}"] if held else []
    if on_github:
        evidence.append("the GitHub Release holds the tag's retained build")
    return evidence


def _mixed_release_refusal(
    rebuilt: cabc.Collection[str], evidence: cabc.Collection[str]
) -> str:
    """State why a rebuild may not join an earlier run's bytes."""
    return (
        f"refusing to add this run's rebuild ({', '.join(sorted(rebuilt))}) "
        f"beside an earlier run of the tag ({'; '.join(evidence)}). Every "
        "artefact must come from the build retained on the Release; this "
        "run's bytes would leave PyPI holding two builds, and a published "
        "filename can never be replaced. The tag cannot be completed until "
        "the Release holds that build's complete set."
    )


def _refuse_rebuild_beside_an_earlier_build(
    decided: Plan,
    on_pypi: cabc.Collection[str],
    on_github: cabc.Collection[str],
) -> None:
    """Refuse to add this run's rebuild beside an earlier run of the tag.

    ``pypa/gh-action-pypi-publish`` uploads file by file, so an interrupted
    attempt can leave PyPI holding some of the tag's names and not the rest.
    A re-run that sent its own bytes for the remainder would leave PyPI with
    two builds that never formed a pair, and no single provenance statement
    covers both. It cannot be repaired, because a published filename can
    never be replaced.

    The distinction from the legitimate carry is where the missing name's
    bytes come from, not how many names PyPI holds. A run that fills the gap
    from the Release sends bytes an earlier run built and signed
    (``Source.GITHUB``); a run that fills it from its own rebuild sends bytes
    no destination has seen (``Source.LOCAL``). Only the second is refused.

    The evidence is deliberately wider than PyPI's index. The Release is the
    tag's retained build, uploaded before PyPI is touched, so once it holds
    anything an earlier run of this tag has begun; a name it does not hold
    cannot be filled locally even when the index reports nothing at all. That
    is what keeps a cached 404, or an index that omits every name, from
    licensing a rebuild: a genuine first release is the only state in which
    neither destination holds anything.

    Raises
    ------
    ReleaseAssetError
        If either destination evidences an earlier run of the tag and this
        run would add one of its own built bytes to PyPI.
    """
    rebuilt = _rebuilt_uploads(decided)
    evidence = _earlier_run_evidence(decided, on_pypi, on_github)
    if rebuilt and evidence:
        raise ReleaseAssetError(_mixed_release_refusal(rebuilt, evidence))


def _carried_upload_names(decided: Plan) -> list[str]:
    """Return the names whose bytes are carried from the GitHub Release."""
    return sorted(
        name for name, source in decided.canonical.items() if source is Source.GITHUB
    )


def _validate_carries(
    decided: Plan,
    github_files: Path,
    provenance: Path | None,
    on_github: cabc.Mapping[str, str | None],
) -> None:
    """Refuse any carried asset whose bytes or provenance are not established."""
    for name in _carried_upload_names(decided):
        _require_carried_asset(name, github_files / name, provenance, on_github[name])


def stage_pypi(
    state: State, github_files: Path, provenance: Path | None = None
) -> Staged:
    """Leave in ``publish`` exactly the canonical bytes PyPI lacks.

    Parameters
    ----------
    state
        The staged artefacts and both destinations' holdings.
    github_files
        The GitHub Release assets ``draft-release`` downloaded.
    provenance
        The directory whose ``<asset>.json`` files hold the verifier's
        results. A name carried from the Release is sent on only when a
        record attests exactly those bytes; ``None`` refuses every carry.

    Returns
    -------
    Staged
        Whether any artefact remains to upload, and the notices the caller
        prints.

    Notes
    -----
    The command refuses rather than proceed in the cases its three guards
    name: PyPI holds a tag name whose bytes are not the retained build's
    (``_refuse_pypi_bytes_from_another_build``), a run that would add its own
    rebuild beside an earlier run of the same tag
    (``_refuse_rebuild_beside_an_earlier_build``), and a carry whose bytes or
    provenance are not established (``_require_carried_asset``). Every carry
    is validated before the first deletion or copy, so any refusal leaves
    ``publish`` untouched.
    """
    decided = plan(local_names(state.publish), state.pypi, state.github)
    _refuse_pypi_bytes_from_another_build(decided, state.pypi, state.github)
    _refuse_rebuild_beside_an_earlier_build(decided, state.pypi, state.github)
    _validate_carries(decided, github_files, provenance, state.github)
    notices = []
    for name, source in sorted(decided.canonical.items()):
        artefact = state.publish / name
        if source is Source.PYPI:
            notices.append(f"::notice::Skipping {name}: already on PyPI")
            artefact.unlink()
        elif source is Source.GITHUB:
            notices.append(f"::notice::Uploading the GitHub Release's bytes for {name}")
            shutil.copyfile(github_files / name, artefact)
    if not decided.pypi_uploads:
        notices.append("Every artefact is already on PyPI; nothing to publish.")
    return Staged(remaining=bool(decided.pypi_uploads), notices=tuple(notices))


__all__ = ["Staged", "stage_pypi"]
