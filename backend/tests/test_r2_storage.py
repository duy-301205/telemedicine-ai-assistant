import hashlib
from uuid import uuid4

import pytest
from botocore.exceptions import ClientError
from starlette.exceptions import HTTPException

from app.modules.documents.r2_storage import (
    R2Config,
    get_storage_provider,
    load_r2_config,
)
from app.modules.documents.router import _parse_byte_range
from app.modules.documents.storage import PrivateStorage, R2PrivateStorage
from app.modules.xray.storage import R2XrayStorage, XrayStorage


class _FakeBody:
    def __init__(self, data: bytes) -> None:
        self._data = data
        self._offset = 0
        self.closed = False

    def read(self, amt: int = -1) -> bytes:
        if amt < 0:
            chunk = self._data[self._offset :]
            self._offset = len(self._data)
            return chunk
        chunk = self._data[self._offset : self._offset + amt]
        self._offset += len(chunk)
        return chunk

    def close(self) -> None:
        self.closed = True


class _FakeS3Client:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], dict] = {}
        self.fail_on: str | None = None

    def _maybe_fail(self, op: str) -> None:
        if self.fail_on == op:
            raise ClientError(
                {"Error": {"Code": "InternalError", "Message": "Simulated S3 failure"}},
                op,
            )

    def put_object(
        self,
        *,
        Bucket: str,
        Key: str,
        Body: bytes,
        ContentType: str,
        ContentLength: int,
    ) -> None:
        self._maybe_fail("put_object")
        assert len(Body) == ContentLength
        self.objects[(Bucket, Key)] = {
            "Body": Body,
            "ContentType": ContentType,
            "ContentLength": ContentLength,
        }

    def head_object(self, *, Bucket: str, Key: str) -> dict:
        self._maybe_fail("head_object")
        obj = self.objects.get((Bucket, Key))
        if obj is None:
            raise ClientError(
                {"Error": {"Code": "404", "Message": "Not Found"}}, "HeadObject"
            )
        return {
            "ContentLength": obj["ContentLength"],
            "ContentType": obj["ContentType"],
        }

    def get_object(self, *, Bucket: str, Key: str, Range: str | None = None) -> dict:
        self._maybe_fail("get_object")
        obj = self.objects.get((Bucket, Key))
        if obj is None:
            raise ClientError(
                {"Error": {"Code": "NoSuchKey", "Message": "Not Found"}}, "GetObject"
            )
        data = obj["Body"]
        if Range is not None:
            assert Range.startswith("bytes=")
            start_s, end_s = Range[6:].split("-")
            start, end = int(start_s), int(end_s)
            data = data[start : end + 1]
        return {"Body": _FakeBody(data), "ContentLength": len(data)}

    def delete_object(self, *, Bucket: str, Key: str) -> None:
        self._maybe_fail("delete_object")
        self.objects.pop((Bucket, Key), None)


def _config() -> R2Config:
    return R2Config(
        bucket="telemedicine-demo",
        endpoint_url="https://example-account.r2.cloudflarestorage.com",
        access_key_id="test-access-key",
        secret_access_key="test-secret-key",
    )


def test_storage_provider_selection():
    assert get_storage_provider({}) == "local"
    assert get_storage_provider({"STORAGE_PROVIDER": "local"}) == "local"
    assert get_storage_provider({"STORAGE_PROVIDER": "R2"}) == "r2"
    with pytest.raises(HTTPException) as exc:
        get_storage_provider({"STORAGE_PROVIDER": "s3"})
    assert exc.value.status_code == 503


def test_load_r2_config_explicit_and_derived():
    cfg = load_r2_config(
        {
            "R2_BUCKET_NAME": "telemedicine-demo",
            "R2_ACCESS_KEY_ID": "ak",
            "R2_SECRET_ACCESS_KEY": "sk",
            "R2_ENDPOINT_URL": "https://acct.r2.cloudflarestorage.com/",
        }
    )
    assert cfg.bucket == "telemedicine-demo"
    assert cfg.endpoint_url == "https://acct.r2.cloudflarestorage.com"

    derived = load_r2_config(
        {
            "R2_BUCKET_NAME": "telemedicine-demo",
            "R2_ACCESS_KEY_ID": "ak",
            "R2_SECRET_ACCESS_KEY": "sk",
            "R2_ACCOUNT_ID": "0123456789abcdef0123456789abcdef",
        }
    )
    assert (
        derived.endpoint_url
        == "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com"
    )

    with pytest.raises(HTTPException) as exc:
        load_r2_config({"R2_BUCKET_NAME": "BAD_BUCKET"})
    assert exc.value.status_code == 503


def test_r2_private_storage_lifecycle_and_range():
    client = _FakeS3Client()
    storage = R2PrivateStorage(_config(), client=client)
    doc_id = uuid4()
    payload = b"%PDF-1.4\nhello world content\n%%EOF"

    assert storage.object_key(doc_id) == f"medical-records/{doc_id.hex}.pdf"
    assert storage.has_content(doc_id) is False

    with storage.stage() as stage:
        storage.append(stage, payload[:10])
        storage.append(stage, payload[10:])
        assert storage.staged_bytes(stage) == payload
        storage.publish(stage, doc_id)
        assert storage.has_content(doc_id) is True
        assert storage.read(doc_id, len(payload)) == payload
        assert storage.read_range(doc_id, len(payload), 0, 8) == payload[0:9]
        assert storage.read_range(doc_id, len(payload), 9, 13) == payload[9:14]

        storage.discard_published(stage)
        assert storage.has_content(doc_id) is False


def test_r2_xray_storage_lifecycle():
    client = _FakeS3Client()
    storage = R2XrayStorage(_config(), client=client)
    image_id = uuid4()
    png_bytes = b"\x89PNG\r\n\x1a\nnormalized-image-data"
    digest = hashlib.sha256(png_bytes).hexdigest()

    assert storage.object_key(image_id) == f"xrays/{image_id.hex}.png"

    with storage.stage() as stage:
        with storage.output(stage) as out:
            out.write(png_bytes)
        storage.publish(stage, image_id)

    assert storage.read_verified(image_id, len(png_bytes), digest) == png_bytes
    storage.sweep_offline(set())
    assert storage.has_content(image_id) is True
    storage.remove_replaced(image_id)
    assert storage.has_content(image_id) is False


def test_r2_error_handling_and_env_dispatch(monkeypatch):
    client = _FakeS3Client()
    storage = R2PrivateStorage(_config(), client=client)
    doc_id = uuid4()

    client.fail_on = "put_object"
    with storage.stage() as stage:
        storage.append(stage, b"%PDF-1.4")
        with pytest.raises(HTTPException) as exc:
            storage.publish(stage, doc_id)
        assert exc.value.status_code == 503

    client.fail_on = None
    with pytest.raises(HTTPException) as exc:
        storage.read(doc_id, 10)
    assert exc.value.status_code == 503

    monkeypatch.setenv("STORAGE_PROVIDER", "r2")
    monkeypatch.setenv("R2_BUCKET_NAME", "telemedicine-demo")
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "ak")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "sk")
    monkeypatch.setenv("R2_ENDPOINT_URL", "https://acct.r2.cloudflarestorage.com")
    assert isinstance(PrivateStorage.from_environment(), R2PrivateStorage)
    assert isinstance(XrayStorage.from_environment(), R2XrayStorage)


@pytest.mark.parametrize(
    ("header", "size", "expected"),
    [
        ("bytes=0-3", 10, (0, 3)),
        ("bytes=4-", 10, (4, 9)),
        ("bytes=-3", 10, (7, 9)),
        ("bytes=-50", 10, (0, 9)),
        ("bytes=0-999", 10, (0, 9)),
        ("bytes=10-12", 10, None),
        ("bytes=5-2", 10, None),
        ("bytes=0-1, 2-3", 10, None),
        ("bytes=-0", 10, None),
        ("items=0-3", 10, None),
        ("bytes=0-0", 0, None),
    ],
)
def test_parse_byte_range(header, size, expected):
    assert _parse_byte_range(header, size) == expected
