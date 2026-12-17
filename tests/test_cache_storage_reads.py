"""Bounded reads of cache-owned files, and the faults they classify.

`_READ_SIZE` bounds one `os.read`; it does not bound what a caller accumulates.
These contracts own the two checks that do, and the fact that they are
complementary: the metadata check refuses an oversized file before a buffer
exists, and the accumulating check bounds a file that grew after that
snapshot. A test for either alone would pass against code that omitted the
other.
"""

import os
import stat
import typing as typ

if typ.TYPE_CHECKING:
    import collections.abc as cabc
    import pathlib

import pytest
from stilyagi.cache import storage_reads
from stilyagi.cache.storage_failure import StorageFailureCategory
from stilyagi.cache.storage_primitives import CacheStorageError

from tests.support.assertions import assert_with_context

#: The largest file each bounded read in this module is allowed to accumulate.
SMALL_LIMIT = 1024


def _raise_oserror(*_args: object, **_kwargs: object) -> typ.NoReturn:
    """Raise one classified descriptor fault for a patched primitive."""
    raise OSError


def _with_descriptor(
    path: pathlib.Path,
    flags: int,
    subject: cabc.Callable[[int], object],
) -> object:
    """Run ``subject`` on a descriptor for ``path``, closing it afterwards."""
    descriptor = os.open(path, flags)
    try:
        return subject(descriptor)
    finally:
        os.close(descriptor)


def _read_bounded(descriptor: int) -> bytes:
    """Read one descriptor through the accumulating primitive under test."""
    return storage_reads._read_all(
        descriptor,
        maximum_bytes=SMALL_LIMIT,
        subject="cache entry",
        category=StorageFailureCategory.ENTRY_INVALID,
    )


def _read_regular_bounded(descriptor: int) -> bytes | None:
    """Read one descriptor through the regular-file primitive under test."""
    return storage_reads._read_regular_file(
        descriptor,
        subject="cache entry",
        maximum_bytes=SMALL_LIMIT,
        category=StorageFailureCategory.ENTRY_INVALID,
    )


def test_read_all_classifies_a_read_fault(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Report a read that fails after the descriptor was opened."""
    regular = tmp_path / "file"
    regular.write_bytes(b"contents")
    monkeypatch.setattr(storage_reads.os, "read", _raise_oserror)

    with pytest.raises(CacheStorageError, match="cannot read cache file"):
        _with_descriptor(regular, os.O_RDONLY, _read_bounded)


def test_read_all_accepts_a_file_at_the_limit(tmp_path: pathlib.Path) -> None:
    """Read a file whose size is exactly the configured bound."""
    regular = tmp_path / "file"
    regular.write_bytes(b"x" * SMALL_LIMIT)

    content = _with_descriptor(regular, os.O_RDONLY, _read_bounded)

    assert_with_context(
        content == b"x" * SMALL_LIMIT,
        "a file at the limit is within the bound and must be read in full",
    )


def test_read_regular_file_refuses_an_oversized_file_before_reading(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Refuse an oversized file from its metadata, reading no bytes at all.

    A regular file's size is known from ``fstat``, so an oversized entry can
    be refused before a buffer is allocated for it. This is the path a cache
    read takes, and the point at which the bound protects the process rather
    than merely observing that it was exceeded.
    """
    regular = tmp_path / "file"
    regular.write_bytes(b"x" * (SMALL_LIMIT + 1))
    reads: list[int] = []
    original_read = storage_reads.os.read

    def record_read(descriptor: int, size: int) -> bytes:
        """Record each read so an unread file can be told from an empty one."""
        reads.append(size)
        return original_read(descriptor, size)

    monkeypatch.setattr(storage_reads.os, "read", record_read)

    with pytest.raises(CacheStorageError, match="exceeds the") as failure:
        _with_descriptor(regular, os.O_RDONLY, _read_regular_bounded)

    assert_with_context(
        failure.value.category is StorageFailureCategory.ENTRY_INVALID,
        "an oversized entry is a spoiled entry, not a lease or marker fault",
    )
    assert not reads, "an oversized file must be refused before any read"


def test_read_regular_file_accepts_a_file_at_the_limit(
    tmp_path: pathlib.Path,
) -> None:
    """Read a file whose size is exactly the configured bound."""
    regular = tmp_path / "file"
    regular.write_bytes(b"x" * SMALL_LIMIT)

    content = _with_descriptor(regular, os.O_RDONLY, _read_regular_bounded)

    assert content == b"x" * SMALL_LIMIT, "a file at the bound is still within it"


def _understate_reported_size(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make every `fstat` report one byte, whatever the file really holds."""
    original_fstat = storage_reads.os.fstat

    def understate_size(descriptor: int) -> os.stat_result:
        """Report a size below the limit whatever the file actually holds."""
        actual = original_fstat(descriptor)
        return os.stat_result((
            actual.st_mode,
            actual.st_ino,
            actual.st_dev,
            actual.st_nlink,
            actual.st_uid,
            actual.st_gid,
            1,
            actual.st_atime,
            actual.st_mtime,
            actual.st_ctime,
        ))

    monkeypatch.setattr(storage_reads.os, "fstat", understate_size)


def test_read_all_refuses_a_file_that_grows_past_the_limit(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Enforce the bound while accumulating when the metadata understates it.

    ``fstat`` is a snapshot; a file can grow between it and the reads. The
    accumulated total is therefore checked as well, or a file-sized bound
    would be advisory.

    The file really holds more than the bound; only its reported size lies,
    which is what isolates the accumulating check from the metadata one.
    """
    regular = tmp_path / "file"
    regular.write_bytes(b"x" * (2 * SMALL_LIMIT))
    _understate_reported_size(monkeypatch)

    with pytest.raises(CacheStorageError, match="exceeds the"):
        _with_descriptor(regular, os.O_RDONLY, _read_bounded)


def test_read_regular_file_refuses_a_file_that_grows_past_the_limit(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep the accumulating bound on the path a cache read actually takes.

    The direct `_read_all` case above cannot show that `_read_regular_file`
    still enforces the accumulated total after accepting a small reported
    size. A regression that kept the metadata rejection but dropped the
    accumulation check would leave that case green, so the production entry
    point is exercised here with the same understated size.
    """
    regular = tmp_path / "file"
    regular.write_bytes(b"x" * (2 * SMALL_LIMIT))
    _understate_reported_size(monkeypatch)

    with pytest.raises(CacheStorageError, match="exceeds the") as failure:
        _with_descriptor(regular, os.O_RDONLY, _read_regular_bounded)

    assert_with_context(
        failure.value.category is StorageFailureCategory.ENTRY_INVALID,
        "a grown entry is a spoiled entry on the regular-file path too",
    )


def test_read_regular_file_returns_none_for_a_fifo(tmp_path: pathlib.Path) -> None:
    """Refuse to read a FIFO as though it were an owned regular file."""
    fifo = tmp_path / "fifo"
    os.mkfifo(fifo)
    descriptor = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
    try:
        content = storage_reads._read_regular_file(
            descriptor,
            subject="cache entry",
            maximum_bytes=SMALL_LIMIT,
            category=StorageFailureCategory.ENTRY_INVALID,
        )
        assert_with_context(
            content is None,
            "a non-regular descriptor must not be read as cache content",
        )
    finally:
        os.close(descriptor)


def test_read_regular_file_classifies_an_inspection_fault(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Report a descriptor whose metadata cannot be read."""
    monkeypatch.setattr(storage_reads.os, "fstat", _raise_oserror)

    with pytest.raises(CacheStorageError, match="cannot inspect cache entry"):
        storage_reads._read_regular_file(
            0,
            subject="cache entry",
            maximum_bytes=SMALL_LIMIT,
            category=StorageFailureCategory.ENTRY_INVALID,
        )


def test_a_read_fault_carries_the_callers_category(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Keep the caller's category when `os.read` itself fails, not only `fstat`.

    A marker read is a read fault waiting to happen: the descriptor opens, the
    size is fine, and then the read fails. Classifying that as an entry fault
    would tell cleanup to treat an unreadable ownership marker as a spoiled
    entry, which is not a class its recovery path knows how to act on.
    """
    regular = tmp_path / "file"
    regular.write_bytes(b"contents")
    monkeypatch.setattr(storage_reads.os, "read", _raise_oserror)
    descriptor = os.open(regular, os.O_RDONLY)

    try:
        with pytest.raises(
            CacheStorageError, match="cannot read cache file"
        ) as failure:
            storage_reads._read_regular_file(
                descriptor,
                subject="cache owner marker",
                maximum_bytes=SMALL_LIMIT,
                category=StorageFailureCategory.MARKER_UNTRUSTED,
            )
    finally:
        # The production caller closes the borrowed descriptor in its own
        # `finally`; mirror that here so a raising case leaks nothing.
        os.close(descriptor)

    assert_with_context(
        failure.value.category is StorageFailureCategory.MARKER_UNTRUSTED,
        "a failed read must keep the class its caller supplied, as a size fault does",
    )


def test_a_size_fault_carries_the_callers_category() -> None:
    """Keep the failure class the caller chose, not a default of the reader.

    The same primitive reads an entry and an ownership marker, and the two
    callers act on different classes: extraction treats `ENTRY_INVALID` as a
    miss, while cleanup records `MARKER_UNTRUSTED` and keeps the namespace.
    A reader that decided the class for itself would mislabel one of them.
    """
    with pytest.raises(CacheStorageError) as failure:
        storage_reads._require_within_size_limit(
            SMALL_LIMIT + 1,
            SMALL_LIMIT,
            "cache owner marker",
            StorageFailureCategory.MARKER_UNTRUSTED,
        )

    assert_with_context(
        failure.value.category is StorageFailureCategory.MARKER_UNTRUSTED,
        "the reader must not substitute its own failure class",
    )
    assert_with_context(
        "storage_read_marker_untrusted" in str(failure.value),
        "the bounded outcome must name the class a log or operator can read",
    )


def test_read_regular_file_keeps_a_regular_files_identity(
    tmp_path: pathlib.Path,
) -> None:
    """Confirm the bound applies only to regular files it can size."""
    regular = tmp_path / "file"
    regular.write_bytes(b"contents")
    metadata = regular.stat()

    assert_with_context(
        stat.S_ISREG(metadata.st_mode),
        "the fixture must be a regular file for this contract to mean anything",
    )
    content = _with_descriptor(regular, os.O_RDONLY, _read_regular_bounded)

    assert content == b"contents", "a small regular file must be read in full"
