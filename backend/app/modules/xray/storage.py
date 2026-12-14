import hashlib
import logging
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO
from uuid import UUID

from starlette.exceptions import HTTPException

from app.modules.documents.r2_storage import (
    R2Config,
    R2ObjectStorage,
    get_storage_provider,
    load_r2_config,
    storage_unavailable,
)
from app.modules.documents.storage import (
    PrivateStorage,
    StagedPdf,
    _regular,
)
from app.modules.xray.config import (
    MAX_SOURCE_BYTES,
    MAX_STORED_BYTES,
    XrayConfigurationError,
    load_xray_storage_root,
)

_LOG = logging.getLogger(__name__)
_IMAGE_FILE = re.compile(r"([a-f0-9]{32})\.png")
_STAGE_FILE = re.compile(r"\.stage-[a-f0-9]{32}")


class XrayStorage(PrivateStorage):
    _suffix = ".png"
    _staging_limit = MAX_SOURCE_BYTES
    _log_prefix = "XRAY_STORAGE"

    @classmethod
    def from_environment(cls) -> "XrayStorage | R2XrayStorage":
        if get_storage_provider() == "r2":
            return R2XrayStorage(load_r2_config())
        try:
            return cls(load_xray_storage_root())
        except XrayConfigurationError:
            raise storage_unavailable() from None

    @contextmanager
    def output(self, stage: StagedPdf) -> Iterator[BinaryIO]:
        self._check_root()
        try:
            expected = _regular(stage.path)
            flags = (
                os.O_WRONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
            )
            flags |= getattr(os, "O_NONBLOCK", 0)
            with os.fdopen(os.open(stage.path, flags), "wb") as stream:
                if not os.path.samestat(expected, os.fstat(stream.fileno())):
                    raise storage_unavailable()
                yield stream
        except OSError:
            raise storage_unavailable() from None

    def read_verified(self, image_id: UUID, size: int, digest: str) -> bytes:
        if not 1 <= size <= MAX_STORED_BYTES:
            raise storage_unavailable()
        contents = self.read(image_id, size)
        if hashlib.sha256(contents).hexdigest() != digest:
            raise storage_unavailable()
        return contents

    def _discard(self, path: Path) -> None:
        try:
            self._check_root()
            _regular(path)
            path.unlink()
            self._sync_directory()
        except FileNotFoundError:
            pass
        except (OSError, HTTPException):
            _LOG.warning("XRAY_STORAGE_CLEANUP_DEFERRED")

    def remove_replaced(self, image_id: UUID) -> None:
        self._discard(self.root / f"{image_id.hex}.png")

    def sweep_offline(self, referenced: set[UUID]) -> None:
        """Run only with exclusive service startup/maintenance access."""
        self._check_root()
        try:
            for path in self.root.iterdir():
                match = _IMAGE_FILE.fullmatch(path.name)
                if (
                    match
                    and UUID(hex=match[1]) not in referenced
                    or _STAGE_FILE.fullmatch(path.name)
                ):
                    self._discard(path)
        except OSError:
            raise storage_unavailable() from None


class R2XrayStorage(R2ObjectStorage):
    """Cloudflare R2 storage for normalized private X-ray PNG images."""

    def __init__(self, config: R2Config, *, client=None) -> None:
        super().__init__(
            config,
            prefix="xrays",
            suffix=".png",
            content_type="image/png",
            staging_limit=MAX_STORED_BYTES,
            log_prefix="XRAY_STORAGE",
            client=client,
        )

    def read_verified(self, image_id: UUID, size: int, digest: str) -> bytes:
        if not 1 <= size <= MAX_STORED_BYTES:
            raise storage_unavailable()
        contents = self.read(image_id, size)
        if hashlib.sha256(contents).hexdigest() != digest:
            raise storage_unavailable()
        return contents

    def remove_replaced(self, image_id: UUID) -> None:
        self.delete_object(image_id)

    def sweep_offline(self, referenced: set[UUID]) -> None:
        """No local filesystem sweep is required for R2 object storage."""
        del referenced
