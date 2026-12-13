#!/usr/bin/env -S uv run python
# /// script
# requires-python = ">=3.14"
# dependencies = []
# ///
"""Command-line entry point for the release-asset reconciliation commands.

``release.yml`` places ``scripts/`` on ``PYTHONPATH`` and runs this module from
the workspace root as ``python -m release_assets_cli``, under the Python 3.14
each job installs, with the standard library alone: it executes inside the
job that holds the PyPI publishing token, so it resolves no third-party code
(Cyclopts or Cuprum) at release time, and every network call stays in the
workflow's ``curl`` and ``gh`` steps. That is the documented exception to the
scripting standards' Cyclopts and Cuprum defaults. Each subcommand is one step
of ``release.yml``: ``carryover`` and ``require-retained``
(``draft-release``), ``stage-pypi`` (``publish-pypi``), then ``stage-github``,
``check-fetched``, ``check-provenance``, ``bundles``, ``check-bundle``, and
``verify`` (``publish-release``). The reconciliation rules live in
``scripts/release_assets.py``, the staging commands in
``scripts/release_staging.py`` and ``scripts/release_github_upload.py``; this
module wires them to ``argparse``, prints the notices they return, and is the
only place that reads the environment or writes the workflow's
``GITHUB_OUTPUT`` protocol.
"""

import argparse
import os
import sys
import typing as typ
from pathlib import Path

from release_assets import (
    ReleaseAssetError,
    State,
    carryover,
    local_names,
    write_output,
)
from release_bundles import artefact_digests, check_release_bundle, held_bundles
from release_github_upload import (
    check_fetched,
    check_provenance,
    stage_github,
    verify,
)
from release_retained import require_retained_build
from release_staging import stage_pypi

if typ.TYPE_CHECKING:
    import collections.abc as cabc


def _parser() -> argparse.ArgumentParser:
    """Build the command-line interface the release workflow calls."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=_COMMANDS)
    parser.add_argument("--publish", type=Path, required=True)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--index", type=Path)
    parser.add_argument("--github-files", type=Path)
    parser.add_argument("--provenance", type=Path)
    parser.add_argument("--bundles", type=Path)
    parser.add_argument("--output", type=Path)
    return parser


def _path(args: argparse.Namespace, option: str) -> Path:
    """Return a path option the chosen command requires."""
    value = getattr(args, option)
    if value is None:
        msg = f"--{option.replace('_', '-')} is required for {args.command}"
        raise ReleaseAssetError(msg)
    return value


def _carryover(state: State, args: argparse.Namespace) -> None:
    """Print the names to download from the GitHub Release, one per line."""
    del args
    for name in carryover(state):
        print(name)


def _require_retained(state: State, args: argparse.Namespace) -> None:
    """Refuse a Release that lacks a name this run built."""
    del args
    require_retained_build(local_names(state.publish), state.github)


def _github_output() -> Path:
    """Return the step-output file the runner names in ``GITHUB_OUTPUT``."""
    return Path(os.environ["GITHUB_OUTPUT"])


def _stage_pypi(state: State, args: argparse.Namespace) -> None:
    """Stage PyPI's upload set, print its notices, and report what remains."""
    github_files = _path(args, "github_files")
    staged = stage_pypi(state, github_files, args.provenance)
    for notice in staged.notices:
        print(notice)
    write_output(_github_output(), "remaining", value=staged.remaining)


def _stage_github(state: State, args: argparse.Namespace) -> None:
    """Stage GitHub's upload set and print PyPI's files as TSV rows."""
    output = _path(args, "output")
    fetch = stage_github(state, _path(args, "bundles"), output)
    for name, url in fetch:
        print(f"{name}\t{url}")
    write_output(
        _github_output(), "pending", value=bool(fetch) or any(output.iterdir())
    )


def _check_fetched(state: State, args: argparse.Namespace) -> None:
    """Check every fetched PyPI file against PyPI's digest."""
    check_fetched(state, _path(args, "output"))


def _check_provenance(state: State, args: argparse.Namespace) -> None:
    """Refuse an upload set any of whose files has no verified attestation."""
    del state
    check_provenance(_path(args, "output"), _path(args, "provenance"))


def _bundles(state: State, args: argparse.Namespace) -> None:
    """Print the Release's provenance bundle names, one per line."""
    del args
    for name in held_bundles(state):
        print(name)


def _artefacts(state: State, args: argparse.Namespace) -> None:
    """Print the Release's artefact names, one per line, bundles left out.

    The attestation check verifies each attached bundle against the artefacts
    it must cover, and that step holds only the Release's listing. Printing the
    names here keeps the rule for which assets are artefacts, rather than
    evidence, in the module that already states it.
    """
    del args
    for name in artefact_digests(state.github):
        print(name)


def _check_bundle(state: State, args: argparse.Namespace) -> None:
    """Refuse a Release none of whose bundles attests as it now stands.

    Staging has already refused to attach a bundle that does not cover what it
    staged, so this is the check on the Release itself: it reads the bundles
    the Release holds and requires one of them to name every asset there. It
    is what catches a Release an upload from elsewhere has left unattested.
    """
    check_release_bundle(state, _path(args, "provenance"))


def _verify(state: State, args: argparse.Namespace) -> None:
    """Fail on any artefact the two destinations disagree on."""
    del args
    problems = verify(state)
    if problems:
        raise ReleaseAssetError("; ".join(problems))
    print("PyPI and the GitHub Release hold the same bytes for every artefact.")


_COMMANDS: dict[str, cabc.Callable[[State, argparse.Namespace], None]] = {
    "carryover": _carryover,
    "require-retained": _require_retained,
    "artefacts": _artefacts,
    "bundles": _bundles,
    "stage-pypi": _stage_pypi,
    "stage-github": _stage_github,
    "check-fetched": _check_fetched,
    "check-provenance": _check_provenance,
    "check-bundle": _check_bundle,
    "verify": _verify,
}


def main(argv: cabc.Sequence[str] | None = None) -> int:
    """Run one reconciliation command; report failures as annotations.

    Parameters
    ----------
    argv
        The argument vector, without the program name. Defaults to
        ``sys.argv[1:]``.

    Returns
    -------
    int
        ``0`` when the command completed, ``1`` when it rejected its
        inputs. The rejection is reported as a GitHub ``::error::``
        annotation so the failing step names the artefact.

    Examples
    --------
    A command that cannot read its inputs exits non-zero rather than
    raising, because the workflow needs a readable step failure:

    >>> main(
    ...     ["stage-pypi", "--publish", "/nonexistent", "--assets", "absent.json"]
    ... )
    1
    """
    args = _parser().parse_args(argv)
    try:
        state = State.load(args.publish, args.index, args.assets)
        _COMMANDS[args.command](state, args)
    except (ReleaseAssetError, OSError, KeyError, ValueError) as error:
        print(f"::error title=release-assets::{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
