import io
import logging
import os
import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, BinaryIO, Literal
from uuid import UUID

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from starlette.exceptions import HTTPException

_LOG = logging.getLogger(__name__)
_BUCKET_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")
_ACCOUNT_ID_RE = re.compile(r"^[a-z0-9]{16,64}$")


def storage_unavailable() -> HTTPException:
    return HTTPException(503, detail="STORAGE_UNAVAILABLE")


def get_storage_provider(
    env: Mapping[str, str] | None = None,
) -> Literal["local", "r2"]:
    source = os.environ if env is None else env
    provider = source.get("STORAGE_PROVIDER", "local").strip().lower()
    if provider == "local":
        return "local"
    if provider == "r2":
        return "r2"
    raise storage_unavailable()


@dataclass(frozen=True, slots=True)
class R2Config:
    bucket: str
    endpoint_url: str
    access_key_id: str = field(repr=False)
    secret_access_key: str = field(repr=False)


def load_r2_config(env: Mapping[str, str] | None = None) -> R2Config:
    source = os.environ if env is None else env
    bucket = source.get("R2_BUCKET_NAME", "").strip()
    access_key_id = source.get("R2_ACCESS_KEY_ID", "").strip()
    secret_access_key = source.get("R2_SECRET_ACCESS_KEY", "").strip()
    endpoint_url = source.get("R2_ENDPOINT_URL", "").strip().rstrip("/")
    account_id = source.get("R2_ACCOUNT_ID", "").strip()

    if not endpoint_url and account_id:
        if _ACCOUNT_ID_RE.fullmatch(account_id) is None:
            raise storage_unavailable()
        endpoint_url = f"https://{account_id}.r2.cloudflarestorage.com"

    if (
        not _BUCKET_RE.fullmatch(bucket)
        or not access_key_id
        or not secret_access_key
        or not endpoint_url.startswith("https://")
    ):
        raise storage_unavailable()

    return R2Config(
        bucket=bucket,
        endpoint_url=endpoint_url,
        access_key_id=access_key_id,
        secret_access_key=secret_access_key,
    )


def create_r2_client(config: R2Config) -> Any:
    return boto3.client(
        "s3",
        endpoint_url=config.endpoint_url,
        aws_access_key_id=config.access_key_id,
        aws_secret_access_key=config.secret_access_key,
        region_name="auto",
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": "path"},
            connect_timeout=5,
            read_timeout=30,
            retries={"max_attempts": 2, "mode": "standard"},
        ),
    )


@dataclass(slots=True)
class StagedR2Object:
    buffer: io.BytesIO = field(default_factory=io.BytesIO)
    published_key: str | None = None


class R2ObjectStorage:
    """S3-compatible Cloudflare R2 object storage with private object keys."""

    def __init__(
        self,
        config: R2Config,
        *,
        prefix: str,
        suffix: str,
        content_type: str,
        staging_limit: int,
        log_prefix: str,
        client: Any | None = None,
    ) -> None:
        self._bucket = config.bucket
        self._prefix = prefix.strip("/")
        self._suffix = suffix
        self._content_type = content_type
        self._staging_limit = staging_limit
        self._log_prefix = log_prefix
        self._client = create_r2_client(config) if client is None else client

    def object_key(self, resource_id: UUID) -> str:
        if not isinstance(resource_id, UUID):
            raise storage_unavailable()
        return f"{self._prefix}/{resource_id.hex}{self._suffix}"

    @contextmanager
    def stage(self) -> Iterator[StagedR2Object]:
        staged = StagedR2Object()
        try:
            yield staged
        finally:
            staged.buffer.close()

    def append(self, stage: StagedR2Object, chunk: bytes) -> None:
        if stage.buffer.tell() + len(chunk) > self._staging_limit:
            raise storage_unavailable()
        stage.buffer.write(chunk)

    def staged_bytes(self, stage: StagedR2Object) -> bytes:
        data = stage.buffer.getvalue()
        if len(data) > self._staging_limit:
            raise storage_unavailable()
        return data

    @contextmanager
    def output(self, stage: StagedR2Object) -> Iterator[BinaryIO]:
        stage.buffer.seek(0)
        stage.buffer.truncate(0)
        yield stage.buffer

    def publish(self, stage: StagedR2Object, resource_id: UUID) -> None:
        key = self.object_key(resource_id)
        data = stage.buffer.getvalue()
        try:
            self._client.put_object(
                Bucket=self._bucket,
                Key=key,
                Body=data,
                ContentType=self._content_type,
                ContentLength=len(data),
            )
            stage.published_key = key
        except (ClientError, BotoCoreError, OSError):
            raise storage_unavailable() from None

    def discard_published(self, stage: StagedR2Object) -> None:
        if stage.published_key is None:
            return
        try:
            self._client.delete_object(Bucket=self._bucket, Key=stage.published_key)
        except (ClientError, BotoCoreError, OSError):
            _LOG.warning(f"{self._log_prefix}_PUBLISH_CLEANUP_FAILED")

    def delete_object(self, resource_id: UUID) -> None:
        key = self.object_key(resource_id)
        try:
            self._client.delete_object(Bucket=self._bucket, Key=key)
        except (ClientError, BotoCoreError, OSError):
            _LOG.warning(f"{self._log_prefix}_CLEANUP_DEFERRED")

    def has_content(self, resource_id: UUID) -> bool:
        key = self.object_key(resource_id)
        try:
            self._client.head_object(Bucket=self._bucket, Key=key)
            return True
        except (ClientError, BotoCoreError, OSError):
            return False

    def read(self, resource_id: UUID, size_bytes: int) -> bytes:
        key = self.object_key(resource_id)
        try:
            response = self._client.get_object(Bucket=self._bucket, Key=key)
            body = response["Body"]
            try:
                content = body.read(size_bytes + 1)
            finally:
                body.close()
        except (ClientError, BotoCoreError, KeyError, OSError):
            raise storage_unavailable() from None
        if len(content) != size_bytes:
            raise storage_unavailable()
        return content

    def read_range(
        self, resource_id: UUID, size_bytes: int, start: int, end: int
    ) -> bytes:
        if start < 0 or end < start or end >= size_bytes:
            raise storage_unavailable()
        expected_length = end - start + 1
        key = self.object_key(resource_id)
        try:
            response = self._client.get_object(
                Bucket=self._bucket,
                Key=key,
                Range=f"bytes={start}-{end}",
            )
            body = response["Body"]
            try:
                content = body.read(expected_length + 1)
            finally:
                body.close()
        except (ClientError, BotoCoreError, KeyError, OSError):
            raise storage_unavailable() from None
        if len(content) != expected_length:
            raise storage_unavailable()
        return content
