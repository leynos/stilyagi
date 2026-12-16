"""Read cache-owned files with a bounded total, without following links.

`storage_primitives` owns opening, traversing and closing descriptors, and the
fault vocabulary they raise. This module owns what happens once a descriptor
names a file that is about to be read.

They are separate because the bound is a property of reading, not of the
descriptor walk: a per-read size limits one system call, and the accumulated
total is what protects the process. Keeping the two checks beside the loop that
enforces them is what makes it obvious that neither is sufficient alone.
"""

import os
import stat

from .model import MAX_OWNER_MARKER_BYTES, OWNER_MARKER_NAME
from .storage_failure import StorageFailureCategory, storage_outcome
from .storage_primitives import (
    _FILE_FLAGS,
    _close_descriptor,
    _raise_storage_error,
)

__all__: list[str] = []

_READ_SIZE = 1024 * 1024


def _require_within_size_limit(
    actual: int,
    maximum: int,
    subject: str,
    category: StorageFailureCategory,
) -> None:
    """Refuse a file whose size exceeds the bound its caller set."""
    if actual > maximum:
        _raise_storage_error(
            f"{subject} exceeds the {maximum}-byte cache read limit "
            f"({storage_outcome('read', category)})",
            category=category,
        )


def _read_chunk(descriptor: int, category: StorageFailureCategory) -> bytes:
    """Read one bounded chunk, classifying an operating-system refusal."""
    try:
        return os.read(descriptor, _READ_SIZE)
    except OSError as error:
        _raise_storage_error(
            f"cannot read cache file: {error}",
            error,
            category=category,
        )


def _read_all(
    descriptor: int,
    *,
    maximum_bytes: int,
    subject: str,
    category: StorageFailureCategory,
) -> bytes:
    """Read an already-open file no further than ``maximum_bytes``."""
    # The running total is checked here as well as against `fstat` in
    # `_read_regular_file`. `fstat` is a snapshot of a file any process
    # reaching the cache directory may write, so a small reported size proves
    # only that the file *was* small; one check alone cannot bound the bytes
    # accumulated.
    chunks: list[bytes] = []
    total = 0
    while chunk := _read_chunk(descriptor, category):
        total += len(chunk)
        _require_within_size_limit(total, maximum_bytes, subject, category)
        chunks.append(chunk)
    return b"".join(chunks)


def _read_regular_file(
    descriptor: int,
    *,
    subject: str,
    maximum_bytes: int,
    category: StorageFailureCategory,
) -> bytes | None:
    """Read a regular file descriptor, returning None for other file types."""
    # `category` is the caller's because the same primitive serves entries and
    # ownership markers, whose faults the surrounding recovery paths classify
    # differently. Only a regular file is read, so a FIFO cannot stall the
    # caller; the `fstat` size check refuses an oversized file before a buffer
    # is allocated for it.
    try:
        metadata = os.fstat(descriptor)
    except OSError as error:
        _raise_storage_error(
            f"cannot inspect {subject}: {error}",
            error,
            category=category,
        )
    if not stat.S_ISREG(metadata.st_mode):
        return None
    _require_within_size_limit(metadata.st_size, maximum_bytes, subject, category)
    return _read_all(
        descriptor,
        maximum_bytes=maximum_bytes,
        subject=subject,
        category=category,
    )


def _read_marker(namespace_fd: int) -> bytes | None:
    """Read the exact ownership marker when it is a regular file."""
    try:
        descriptor = os.open(OWNER_MARKER_NAME, _FILE_FLAGS, dir_fd=namespace_fd)
    except FileNotFoundError:
        return None
    except OSError as error:
        _raise_storage_error(
            f"cannot safely read cache owner marker: {error}",
            error,
            category=StorageFailureCategory.MARKER_UNTRUSTED,
        )
    try:
        return _read_regular_file(
            descriptor,
            subject="cache owner marker",
            maximum_bytes=MAX_OWNER_MARKER_BYTES,
            category=StorageFailureCategory.MARKER_UNTRUSTED,
        )
    finally:
        _close_descriptor(descriptor)
