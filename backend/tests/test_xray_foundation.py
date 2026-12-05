import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import TypeAdapter, ValidationError
from starlette.exceptions import HTTPException

from app.core.auth_http import _safe_http_error
from app.modules.xray import schemas
from app.modules.xray.config import XrayConfigurationError, load_xray_storage_root

CONTRACT = (
    Path(__file__).resolve().parents[2]
    / "specs/004-xray-management/contracts/xray-management.openapi.json"
)


def test_xray_root_is_independent(monkeypatch, tmp_path):
    pdf, xray = tmp_path / "pdf", tmp_path / "xray"
    monkeypatch.setenv("MEDICAL_RECORD_STORAGE_ROOT", str(pdf))
    monkeypatch.delenv("X_RAY_STORAGE_ROOT", raising=False)
    with pytest.raises(XrayConfigurationError):
        load_xray_storage_root()
    for invalid in (
        "relative",
        str(pdf),
        str(pdf / "child"),
        str(tmp_path),
        str(xray / ".." / "pdf"),
        tmp_path.anchor,
    ):
        monkeypatch.setenv("X_RAY_STORAGE_ROOT", invalid)
        with pytest.raises(XrayConfigurationError):
            load_xray_storage_root()
    monkeypatch.setenv("X_RAY_STORAGE_ROOT", str(xray))
    assert load_xray_storage_root() == xray


def test_xray_wire_schema_and_errors_match_all_contract_operations():
    doc = json.loads(CONTRACT.read_text(encoding="utf-8"))
    components = doc["components"]
    for name in (
        "ImageMetadata",
        "CurrentImageResponse",
        "ImageResponse",
        "AnalysisRequest",
        "NotStarted",
        "InProgress",
        "Succeeded",
        "NoFixture",
        "Failed",
        "Provider",
        "Prediction",
        "Roi",
    ):
        model = getattr(schemas, name).model_json_schema()
        expected = components["schemas"][name]
        assert set(model["required"]) == set(expected["required"])
        assert set(model["properties"]) == set(expected["properties"])
        assert model["additionalProperties"] == expected["additionalProperties"]
    for field in ("width", "height", "sizeBytes", "sourceOrientation"):
        for limit in ("minimum", "maximum"):
            assert (
                schemas.ImageMetadata.model_json_schema()["properties"][field][limit]
                == (components["schemas"]["ImageMetadata"]["properties"][field][limit])
            )
    ops = []
    for path in doc["paths"].values():
        for operation in (value for value in path.values() if isinstance(value, dict)):
            if "operationId" not in operation:
                continue
            ops.append(operation["operationId"])
            for status, response in operation["responses"].items():
                if int(status) < 400:
                    continue
                ref = response["$ref"].rsplit("/", 1)[1]
                code_enum = components["responses"][ref]["content"]["application/json"][
                    "schema"
                ]["properties"]["code"]["enum"]
                for code in code_enum:
                    result = _safe_http_error(HTTPException(int(status), code))
                    assert result.status_code == int(status)
                    assert json.loads(result.body)["code"] == code
                    assert result.headers["cache-control"] == "no-store"
    assert len(ops) == 6
    assert schemas.IMAGE_CONTENT_HEADERS["X-Content-Type-Options"] == "nosniff"


def test_wire_rejects_sensitive_fields_and_invalid_dimensions():
    now = datetime.now(UTC)
    values = dict(
        imageId=uuid4(),
        mediaType="image/png",
        sizeBytes=12,
        width=4096,
        height=4096,
        paConfirmed=True,
        uploadedAt=now,
        uploadedBy=uuid4(),
        sourceOrientation=6,
    )
    assert schemas.ImageMetadata(**values).width == 4096
    for invalid in (
        {"width": 4097},
        {"paConfirmed": False},
        {"sourceOrientation": 9},
        {"stored_sha256": "x"},
        {"storage_key": "x"},
        {"mediaType": "image/jpeg"},
    ):
        with pytest.raises(ValidationError):
            schemas.ImageMetadata(**(values | invalid))


def test_analysis_states_and_predictions_validate_contract():
    adapter = TypeAdapter(schemas.Analysis)
    base = dict(imageId=uuid4())
    provider = dict(kind="mock", id="mock", version="1")
    terminal = dict(provider=provider, processedAt=datetime.now(UTC))
    roi = dict(id="roi", x=0.5, y=0.5, width=0.5, height=0.5)
    predictions = [
        dict(label=label, score=1, rois=[] if index else [roi])
        for index, label in enumerate(
            ("Cardiomegaly", "Pleural Effusion", "Lung Opacity")
        )
    ]
    valid = [
        dict(status="not_started"),
        dict(status="in_progress", provider=provider),
        dict(status="no_fixture", **terminal),
        dict(status="succeeded", predictions=predictions, **terminal),
        dict(
            status="failed",
            error=dict(code="PROCESSING_INTERRUPTED", retryable=True),
            **terminal,
        ),
    ]
    for value in valid:
        assert adapter.validate_python(base | value).status == value["status"]
    for invalid in (
        valid[2] | dict(predictions=predictions),
        valid[3] | dict(predictions=predictions[:2]),
        valid[3] | dict(predictions=[predictions[0]] * 3),
        valid[3]
        | dict(
            predictions=[predictions[0] | {"score": float("nan")}, *predictions[1:]]
        ),
        valid[3]
        | dict(
            predictions=[
                predictions[0] | {"rois": [roi | {"x": 0.6}]},
                *predictions[1:],
            ]
        ),
        valid[3]
        | dict(predictions=[predictions[0] | {"rois": [roi, roi]}, *predictions[1:]]),
    ):
        with pytest.raises(ValidationError):
            adapter.validate_python(base | invalid)
