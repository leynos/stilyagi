"""Property tests for structural probe repository-path normalization.

The example tests pin a few hand-chosen paths. These properties generate
relative POSIX paths, the repository root itself, escaping siblings, parent
segments, and a symlink that leaves the root, so classification follows the
filesystem boundary rather than one host's layout.

The generated inputs live in ``tests.support.structural_probe_strategies`` so
the path strategies stay in one place.
"""

import os
import pathlib
import tempfile

import hypothesis as hyp
import pytest

from tests.performance import structural_probe
from tests.support.assertions import assert_with_context
from tests.support.structural_probe_strategies import (
    FILE_BYTES,
    PATH_COMPONENT,
    RELATIVE_PATH,
)


@hyp.given(
    relative_path=RELATIVE_PATH,
    root_fragment=PATH_COMPONENT,
    byte_count=FILE_BYTES,
)
@hyp.settings(max_examples=64, deadline=None)
def test_normalize_repository_path_returns_posix_relative_text(
    relative_path: str,
    root_fragment: str,
    byte_count: int,
) -> None:
    """A path beneath the root normalizes to a relative POSIX string.

    ``deadline=None`` because each example creates and removes a directory
    tree; elapsed time tracks filesystem latency under a shared runner.
    """
    with tempfile.TemporaryDirectory(prefix=root_fragment) as root_dir:
        root = pathlib.Path(root_dir)
        target = root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x" * byte_count)

        normalized = structural_probe.normalize_repository_path(target, root)

    assert_with_context(
        normalized == relative_path,
        "expected the path beneath the root to survive verbatim",
    )
    assert_with_context(
        not normalized.startswith("/"),
        "expected no leading separator",
    )
    assert_with_context(
        "\\" not in normalized,
        "expected POSIX separators only",
    )


@hyp.given(root_fragment=PATH_COMPONENT)
@hyp.settings(max_examples=64, deadline=None)
def test_normalize_repository_path_accepts_the_root_itself(
    root_fragment: str,
) -> None:
    """The root is beneath itself and normalizes to the current-directory marker.

    ``relative_to`` renders the empty relative path as ``Path('.')``, whose
    POSIX form is ``"."`` rather than the empty string. The example tests keep
    this boundary visible; the property keeps it from depending on one host.
    """
    with tempfile.TemporaryDirectory(prefix=root_fragment) as root_dir:
        root = pathlib.Path(root_dir)

        normalized = structural_probe.normalize_repository_path(root, root)

    assert_with_context(
        normalized == ".",
        "expected the root to normalize to the current-directory marker",
    )


@hyp.given(relative_path=RELATIVE_PATH, root_fragment=PATH_COMPONENT)
@hyp.settings(max_examples=64, deadline=None)
def test_normalize_repository_path_rejects_paths_outside_the_root(
    relative_path: str,
    root_fragment: str,
) -> None:
    """A sibling directory is outside the root and always raises."""
    with tempfile.TemporaryDirectory(prefix=root_fragment) as root_dir:
        root = pathlib.Path(root_dir)
        # The prefix makes the sibling distinct from the random temporary
        # directory itself, which would otherwise normalize to ``"."``.
        outside = root.parent / f"outside-{relative_path}"

        with pytest.raises(ValueError, match="is not under repository root"):
            structural_probe.normalize_repository_path(outside, root)


@hyp.given(relative_path=RELATIVE_PATH, root_fragment=PATH_COMPONENT)
@hyp.settings(max_examples=64, deadline=None)
def test_normalize_repository_path_follows_parent_segments(
    relative_path: str,
    root_fragment: str,
) -> None:
    """A parent segment is resolved before the path is classified."""
    with tempfile.TemporaryDirectory(prefix=root_fragment) as root_dir:
        root = pathlib.Path(root_dir)
        target = root / relative_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"x")
        # Generated components always start with ``f-``, so this anchor can
        # never collide with one of them.
        anchor = root / "zz-anchor"
        anchor.mkdir()
        indirect = anchor / ".." / relative_path

        normalized = structural_probe.normalize_repository_path(indirect, root)

    assert_with_context(
        normalized == relative_path,
        "expected the resolved path to survive verbatim",
    )


@hyp.given(root_fragment=PATH_COMPONENT)
@hyp.settings(max_examples=64, deadline=None)
def test_normalize_repository_path_rejects_parent_segments_that_escape(
    root_fragment: str,
) -> None:
    """A parent segment that leaves the root is rejected, not normalized."""
    with tempfile.TemporaryDirectory(prefix=root_fragment) as root_dir:
        root = pathlib.Path(root_dir)
        anchor = root / "zz-anchor"
        anchor.mkdir()
        escaping = anchor / ".." / ".." / "outside"

        with pytest.raises(ValueError, match="is not under repository root"):
            structural_probe.normalize_repository_path(escaping, root)


@pytest.mark.skipif(
    os.name == "nt",
    reason="creating a symlink needs elevated rights on Windows",
)
def test_normalize_repository_path_rejects_symlink_escape(
    tmp_path: pathlib.Path,
) -> None:
    """A symlink inside the root that resolves outside is rejected."""
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "file.md").write_text("x", encoding="utf-8")
    (root / "link").symlink_to(outside, target_is_directory=True)

    with pytest.raises(ValueError, match="is not under repository root"):
        structural_probe.normalize_repository_path(root / "link" / "file.md", root)
