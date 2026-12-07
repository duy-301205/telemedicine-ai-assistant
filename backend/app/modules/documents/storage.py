import logging
import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID, uuid4

from starlette.exceptions import HTTPException

MAX_PDF_BYTES = 10 * 1024 * 1024
_LOG = logging.getLogger(__name__)


def storage_unavailable() -> HTTPException:
    return HTTPException(503, detail="STORAGE_UNAVAILABLE")


def _is_link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _regular(path: Path) -> os.stat_result:
    info = path.lstat()
    if _is_link(info) or not stat.S_ISREG(info.st_mode):
        raise storage_unavailable()
    return info


def _read(path: Path, length: int) -> bytes:
    try:
        expected = _regular(path)
        flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        flags |= getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(path, flags), "rb") as source:
            opened = os.fstat(source.fileno())
            if not stat.S_ISREG(opened.st_mode) or not os.path.samestat(
                expected, opened
            ):
                raise storage_unavailable()
            return source.read(length)
    except OSError:
        raise storage_unavailable() from None


@dataclass(slots=True)
class StagedPdf:
    path: Path
    published: Path | None = None


class PrivateStorage:
    """An operator-provisioned directory writable only by the service."""

    _suffix = ".pdf"
    _staging_limit = MAX_PDF_BYTES
    _log_prefix = "MEDICAL_STORAGE"

    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)
        self._check_root()

    @classmethod
    def from_environment(cls) -> "PrivateStorage":
        return cls(os.environ.get("MEDICAL_RECORD_STORAGE_ROOT", ""))

    def _check_root(self) -> None:
        if (
            not self.root.is_absolute()
            or self.root.anchor == str(self.root)
            or ".." in self.root.parts
        ):
            raise storage_unavailable()
        try:
            for directory in (*reversed(self.root.parents), self.root):
                info = directory.lstat()
                if not stat.S_ISDIR(info.st_mode) or _is_link(info):
                    raise storage_unavailable()
            if os.name == "posix" and info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
                raise storage_unavailable()
        except OSError:
            raise storage_unavailable() from None

    def _path(self, document_id: UUID) -> Path:
        self._check_root()
        return self.root / f"{document_id.hex}{self._suffix}"

    @contextmanager
    def stage(self) -> Iterator[StagedPdf]:
        self._check_root()
        stage = StagedPdf(self.root / f".stage-{uuid4().hex}")
        try:
            fd = os.open(
                stage.path,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0),
                0o600,
            )
            os.close(fd)
        except OSError:
            raise storage_unavailable() from None
        try:
            yield stage
        finally:
            try:
                self._check_root()
                stage.path.unlink(missing_ok=True)
            except (OSError, HTTPException):
                _LOG.warning(f"{self._log_prefix}_STAGING_CLEANUP_FAILED")

    def append(self, stage: StagedPdf, chunk: bytes) -> None:
        self._check_root()
        try:
            expected = _regular(stage.path)
            flags = os.O_WRONLY | os.O_APPEND | getattr(os, "O_BINARY", 0)
            flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            with os.fdopen(os.open(stage.path, flags), "ab") as target:
                if not os.path.samestat(expected, os.fstat(target.fileno())):
                    raise storage_unavailable()
                target.write(chunk)
        except OSError:
            raise storage_unavailable() from None

    def staged_bytes(self, stage: StagedPdf) -> bytes:
        self._check_root()
        return _read(stage.path, self._staging_limit + 1)

    def publish(self, stage: StagedPdf, document_id: UUID) -> None:
        destination = self._path(document_id)
        try:
            expected = _regular(stage.path)
            flags = (
                os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
            )
            flags |= getattr(os, "O_NONBLOCK", 0)
            with os.fdopen(os.open(stage.path, flags), "rb+") as source:
                if not os.path.samestat(expected, os.fstat(source.fileno())):
                    raise storage_unavailable()
                os.fsync(source.fileno())
            os.link(stage.path, destination, follow_symlinks=False)
            stage.published = destination
            self._sync_directory()
        except OSError:
            raise storage_unavailable() from None

    def _sync_directory(self) -> None:
        if os.name == "posix":
            fd = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)

    def discard_published(self, stage: StagedPdf) -> None:
        if stage.published is None:
            return
        try:
            self._check_root()
            if not os.path.samestat(_regular(stage.path), _regular(stage.published)):
                raise storage_unavailable()
            stage.published.unlink()
            self._sync_directory()
        except FileNotFoundError:
            pass
        except (OSError, HTTPException):
            _LOG.warning(f"{self._log_prefix}_PUBLISH_CLEANUP_FAILED")

    def has_content(self, document_id: UUID) -> bool:
        """Check whether the existing private content path is a regular file."""
        try:
            _regular(self._path(document_id))
        except (OSError, HTTPException):
            return False
        return True

    def read(self, document_id: UUID, size_bytes: int) -> bytes:
        content = _read(self._path(document_id), size_bytes + 1)
        if len(content) != size_bytes:
            raise storage_unavailable()
        return content
