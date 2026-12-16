"""Share descriptor-relative filesystem primitives across cache adapters.

These helpers enforce no-follow traversal and classify operating-system faults.
Keep them limited to anchored cache storage operations shared by storage and
cleanup; policy for individual cache requests belongs in those adapters.
"""

import contextlib
import os
import pathlib
import stat
import typing as typ

from .model import (
    MAX_OWNER_MARKER_BYTES,
    OWNER_MARKER_BYTES,
    OWNER_MARKER_NAME,
)
from .storage_failure import StorageFailureCategory, storage_outcome

__all__ = ["CacheStorageError"]

_O_DIRECTORY = getattr(os, "O_DIRECTORY", 0)
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_CLOEXEC = getattr(os, "O_CLOEXEC", 0)
_O_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_DIRECTORY_FLAGS = os.O_RDONLY | _O_DIRECTORY | _O_NOFOLLOW | _O_CLOEXEC
_FILE_FLAGS = os.O_RDONLY | _O_NOFOLLOW | _O_CLOEXEC | _O_NONBLOCK
_WRITE_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | _O_NOFOLLOW | _O_CLOEXEC
_READ_SIZE = 1024 * 1024


class CacheStorageError(OSError):
    """A cache operation could not prove that it stayed in owned storage.

    Parameters
    ----------
    message
        Human detail for the operator reading a traceback. It may name a path
        and must not be used as a log field or metric label.
    category
        The bounded class of failure, safe to report.
    """

    def __init__(
        self,
        message: str,
        *,
        category: StorageFailureCategory = StorageFailureCategory.ENTRY_INVALID,
    ) -> None:
        """Keep the human detail and the bounded category together."""
        super().__init__(message)
        self.category = category


def _raise_storage_error(
    message: str,
    cause: Exception | None = None,
    *,
    category: StorageFailureCategory = StorageFailureCategory.ENTRY_INVALID,
) -> typ.NoReturn:
    """Raise a categorized storage failure after its detail is prepared."""
    error = CacheStorageError(message, category=category)
    if cause is None:
        raise error
    raise error from cause


def _require_descriptor_support() -> None:
    """Refuse cache use when required no-follow descriptor operations are absent."""
    required = (os.open, os.mkdir, os.stat, os.unlink, os.rename)
    if not all(operation in os.supports_dir_fd for operation in required) or not all(
        hasattr(os, flag)
        for flag in ("O_DIRECTORY", "O_NOFOLLOW", "O_CLOEXEC", "O_NONBLOCK")
    ):
        _raise_storage_error(
            "descriptor-relative safe cache operations unavailable",
            category=StorageFailureCategory.UNSAFE_OPERATIONS,
        )


def _close_descriptor(descriptor: int) -> None:
    """Close one descriptor while keeping operating-system errors classified."""
    try:
        os.close(descriptor)
    except OSError as error:
        _raise_storage_error(
            f"cannot close cache descriptor: {error}",
            error,
            category=StorageFailureCategory.LEASE_UNAVAILABLE,
        )


def _absolute_lexical_path(
    cache_dir: pathlib.Path,
    invocation_cwd: pathlib.Path,
) -> pathlib.Path:
    """Make a configured path absolute without resolving symlink components."""
    base = invocation_cwd
    if not base.is_absolute():
        base = pathlib.Path.cwd() / base
    candidate = cache_dir if cache_dir.is_absolute() else base / cache_dir
    return candidate.absolute()


def _open_chain_start(
    path: pathlib.Path,
    trusted_base: pathlib.Path | None,
) -> tuple[int, tuple[str, ...]]:
    """Anchor at a selected base when possible; otherwise start at the root."""
    absolute_path = path.absolute()
    base_path = trusted_base.absolute() if trusted_base is not None else None
    if base_path is not None and absolute_path.is_relative_to(base_path):
        descriptor = os.open(base_path, _DIRECTORY_FLAGS & ~_O_NOFOLLOW)
        return descriptor, absolute_path.relative_to(base_path).parts
    descriptor = os.open(absolute_path.anchor, _DIRECTORY_FLAGS)
    return descriptor, absolute_path.parts[1:]


def _open_chain_component(parent_fd: int, component: str, *, create: bool) -> int:
    """Open one no-follow directory component, creating it when requested."""
    try:
        return os.open(component, _DIRECTORY_FLAGS, dir_fd=parent_fd)
    except FileNotFoundError:
        if not create:
            raise
        with contextlib.suppress(FileExistsError):
            os.mkdir(component, mode=0o700, dir_fd=parent_fd)
        return os.open(component, _DIRECTORY_FLAGS, dir_fd=parent_fd)


def _open_directory_chain(
    path: pathlib.Path,
    *,
    create: bool,
    trusted_base: pathlib.Path | None = None,
) -> int:
    """Open a no-follow chain, following the selected base only once.

    Returns
    -------
    int
        Open descriptor for the final directory in the chain.

    """
    descriptor = -1
    try:
        descriptor, components = _open_chain_start(path, trusted_base)
        for component in components:
            child = _open_chain_component(descriptor, component, create=create)
            _close_descriptor(descriptor)
            descriptor = child
    except (OSError, ValueError) as error:
        if descriptor >= 0:
            _close_descriptor(descriptor)
        # A parent directory that cannot be opened, anchored, or created is a
        # lease fault, not a spoiled entry: no entry was ever reached, and the
        # caller should remember the root as unusable rather than retry it.
        _raise_storage_error(
            f"cannot safely open cache directory {path}: {error}",
            error,
            category=StorageFailureCategory.LEASE_UNAVAILABLE,
        )
    else:
        return descriptor


def _open_child_directory_once(
    parent_fd: int,
    name: str,
    *,
    absent_is_fault: bool,
) -> int:
    """Open one child directory without following links.

    The no-follow open is the single place a child directory is opened, so the
    callers below cannot drift on the flags they pass or on which failures
    become a storage error. ``absent_is_fault`` is the one outcome they must
    decide for themselves: before a create, a missing directory is the reason
    to create it, but after one it means something removed the namespace the
    caller just made, which is a lease fault rather than an absence.

    Returns
    -------
    int
        Descriptor for the opened child directory.

    Raises
    ------
    FileNotFoundError
        If the child is absent and ``absent_is_fault`` is false, leaving the
        caller to decide whether absence means "create it".
    """
    try:
        return os.open(name, _DIRECTORY_FLAGS, dir_fd=parent_fd)
    except FileNotFoundError as error:
        if not absent_is_fault:
            raise
        _raise_storage_error(
            f"cannot safely open cache namespace {name}: {error}",
            error,
            category=StorageFailureCategory.LEASE_UNAVAILABLE,
        )
    except OSError as error:
        _raise_storage_error(
            f"cannot safely open cache namespace {name}: {error}",
            error,
            category=StorageFailureCategory.LEASE_UNAVAILABLE,
        )


def _open_child_directory(parent_fd: int, name: str) -> tuple[int, bool]:
    """Open or create one child directory and report whether it was created."""
    try:
        return _open_child_directory_once(
            parent_fd,
            name,
            absent_is_fault=False,
        ), False
    except FileNotFoundError:
        pass
    try:
        os.mkdir(name, mode=0o700, dir_fd=parent_fd)
        created = True
    except FileExistsError:
        created = False
    except OSError as error:
        _raise_storage_error(
            f"cannot create cache namespace {name}: {error}",
            error,
            category=StorageFailureCategory.LEASE_UNAVAILABLE,
        )
    return _open_child_directory_once(parent_fd, name, absent_is_fault=True), created


def _open_existing_child_directory(parent_fd: int, name: str) -> int:
    """Open one existing child directory, refusing to create it."""
    return _open_child_directory_once(parent_fd, name, absent_is_fault=False)


def _directory_identity(descriptor: int) -> tuple[int, int]:
    """Return the stable device and inode pair for an opened directory."""
    try:
        metadata = os.fstat(descriptor)
    except OSError as error:
        _raise_storage_error(
            f"cannot inspect cache directory: {error}",
            error,
            category=StorageFailureCategory.NAMESPACE_REPLACED,
        )
    if not stat.S_ISDIR(metadata.st_mode):
        _raise_storage_error(
            "cache directory descriptor is not a directory",
            category=StorageFailureCategory.NAMESPACE_REPLACED,
        )
    return metadata.st_dev, metadata.st_ino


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


def _read_all(
    descriptor: int,
    *,
    maximum_bytes: int,
    subject: str,
    category: StorageFailureCategory,
) -> bytes:
    """Read an already-open file no further than ``maximum_bytes``.

    The bound is enforced twice, because one check cannot bound the bytes
    accumulated. ``fstat`` is a snapshot of a file any process reaching the
    cache directory may write, so a small reported size proves only that the
    file *was* small; it lets an oversized file be refused before a buffer is
    allocated, or not at all. The running total then bounds a file that grew
    after that snapshot.

    Returns
    -------
    bytes
        The file's contents, accumulated no further than the bound. A file
        that grows past the bound and a failed read are both reported as
        `CacheStorageError`, in the category the caller supplied.
    """
    chunks: list[bytes] = []
    total = 0
    while chunk := _read_chunk(descriptor):
        total += len(chunk)
        _require_within_size_limit(total, maximum_bytes, subject, category)
        chunks.append(chunk)
    return b"".join(chunks)


def _read_chunk(descriptor: int) -> bytes:
    """Read one bounded chunk, classifying an operating-system refusal."""
    try:
        return os.read(descriptor, _READ_SIZE)
    except OSError as error:
        _raise_storage_error(
            f"cannot read cache file: {error}",
            error,
            category=StorageFailureCategory.ENTRY_INVALID,
        )


def _read_regular_file(
    descriptor: int,
    *,
    subject: str,
    maximum_bytes: int,
    category: StorageFailureCategory,
) -> bytes | None:
    """Read a regular file descriptor, returning None for other file types.

    Parameters
    ----------
    descriptor
        An already-open no-follow descriptor for the candidate file.
    subject
        Bounded name of the kind of file being read, used in fault detail.
    maximum_bytes
        The most this read may accumulate.
    category
        The failure class a size or read fault carries. The caller owns it
        because the same primitive serves entries and ownership markers,
        whose faults are classified differently.

    Returns
    -------
    bytes or None
        The file's bytes, or ``None`` when the descriptor is not a regular
        file. Only a regular file is read, so a FIFO cannot stall the caller.
        An uninspectable descriptor, a size above the bound, and a failed read
        are each reported as `CacheStorageError` in the supplied category.
    """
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


def _write_all(descriptor: int, content: bytes) -> None:
    """Write every byte, handling short writes explicitly."""
    pending = memoryview(content)
    try:
        while pending:
            written = os.write(descriptor, pending)
            if written <= 0:
                _raise_storage_error(
                    "short write while storing cache data",
                    category=StorageFailureCategory.RESTORE_FAILED,
                )
            pending = pending[written:]
    except OSError as error:
        _raise_storage_error(
            f"cannot write cache file: {error}",
            error,
            category=StorageFailureCategory.RESTORE_FAILED,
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


def _write_marker(namespace_fd: int) -> None:
    """Create the ownership marker without replacing an existing path."""
    try:
        descriptor = os.open(
            OWNER_MARKER_NAME,
            _WRITE_FLAGS,
            mode=0o600,
            dir_fd=namespace_fd,
        )
    except FileExistsError:
        return
    except OSError as error:
        _raise_storage_error(
            f"cannot create cache owner marker: {error}",
            error,
            category=StorageFailureCategory.MARKER_UNTRUSTED,
        )
    try:
        try:
            _write_all(descriptor, OWNER_MARKER_BYTES)
            os.fsync(descriptor)
        except CacheStorageError:
            # A categorized failure from `_write_all` already names its own
            # class; re-labelling it here would discard the reason it carried.
            raise
        except OSError as error:
            _raise_storage_error(
                f"cannot write cache owner marker: {error}",
                error,
                category=StorageFailureCategory.MARKER_UNTRUSTED,
            )
    finally:
        _close_descriptor(descriptor)
