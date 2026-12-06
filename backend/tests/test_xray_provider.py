import hashlib
import json
from pathlib import Path
from uuid import uuid4

import pytest

from app.modules.xray.provider import (
    InvalidXrayFixtureError,
    InvalidXrayInputError,
    MockXrayProvider,
    XrayAnalysisInput,
    XrayProviderResult,
    XrayProviderUnavailableError,
    validate_provider_input,
    validate_provider_result,
)
from app.modules.xray.schemas import Prediction, Provider
from app.modules.xray.storage import XrayStorage
from app.modules.xray.validation import normalize

_FIXTURES_DIR = (
    Path(__file__).resolve().parents[1] / "app" / "modules" / "xray" / "fixtures"
)
_INVALID_PATH = (
    Path(__file__).resolve().parent / "fixtures" / "xray" / "invalid_fixtures.json"
)


def _ingest_through_storage(raw_bytes: bytes, tmp_path: Path) -> XrayAnalysisInput:
    root = tmp_path / "xray_root"
    root.mkdir(parents=True, exist_ok=True)
    storage = XrayStorage(root)
    image_id = uuid4()
    source_hash = hashlib.sha256(raw_bytes).hexdigest()
    with storage.stage() as stage:
        with storage.output(stage) as target:
            normalized = normalize(raw_bytes, source_hash, target)
        storage.publish(stage, image_id)
    stored_bytes = storage.read_verified(
        image_id, normalized.stored_size_bytes, normalized.stored_sha256
    )
    return XrayAnalysisInput(
        image_id=image_id,
        source_sha256=normalized.source_sha256,
        stored_sha256=normalized.stored_sha256,
        width=normalized.width,
        height=normalized.height,
        content=stored_bytes,
    )


def test_mock_provider_matches_primary_fixture_and_is_filename_independent(tmp_path):
    raw_bytes = (_FIXTURES_DIR / "synthetic_cxr_primary.png").read_bytes()
    analysis_input = _ingest_through_storage(raw_bytes, tmp_path)
    provider = MockXrayProvider()

    result = provider.analyze(analysis_input)
    assert result.outcome == "succeeded"
    assert result.provider.kind == "mock"
    assert result.provider.id == "mock-xray"
    assert result.predictions is not None
    assert [p.label for p in result.predictions] == [
        "Cardiomegaly",
        "Pleural Effusion",
        "Lung Opacity",
    ]
    # Independent scores: sum is not constrained to 1.0
    assert sum(p.score for p in result.predictions) == pytest.approx(1.57)
    assert len(result.predictions[0].rois) == 1
    assert len(result.predictions[1].rois) == 1
    assert result.predictions[2].rois == []

    # Same bytes under a different image_id / unrelated filename still match identically.
    second_input = _ingest_through_storage(raw_bytes, tmp_path / "second")
    second_result = provider.analyze(second_input)
    assert second_result.outcome == "succeeded"
    assert second_result.predictions == result.predictions


def test_mock_provider_matches_rotated_exif_fixture_by_source_hash_after_normalization(
    tmp_path,
):
    raw_bytes = (_FIXTURES_DIR / "synthetic_cxr_rotated_exif.jpg").read_bytes()
    analysis_input = _ingest_through_storage(raw_bytes, tmp_path)

    # EXIF Orientation=6 transforms 640x480 JPEG -> 480x640 normalized PNG.
    assert (analysis_input.width, analysis_input.height) == (480, 640)
    assert analysis_input.source_sha256 != analysis_input.stored_sha256

    result = MockXrayProvider().analyze(analysis_input)
    assert result.outcome == "succeeded"
    assert result.predictions is not None
    opacity = next(p for p in result.predictions if p.label == "Lung Opacity")
    assert opacity.score == pytest.approx(0.81)
    assert len(opacity.rois) == 1
    assert opacity.rois[0].x == pytest.approx(0.56)
    assert opacity.rois[0].y == pytest.approx(0.28)


def test_mock_provider_returns_no_fixture_for_unmatched_or_modified_bytes(tmp_path):
    unmatched_bytes = (_FIXTURES_DIR / "synthetic_cxr_unmatched.png").read_bytes()
    unmatched_input = _ingest_through_storage(unmatched_bytes, tmp_path / "unmatched")
    res_unmatched = MockXrayProvider().analyze(unmatched_input)
    assert res_unmatched.outcome == "no_fixture"
    assert res_unmatched.predictions is None

    # Modify 1 bit in pixel payload of primary PNG -> different hash -> no_fixture.
    from io import BytesIO

    from PIL import Image

    img = Image.open(
        BytesIO((_FIXTURES_DIR / "synthetic_cxr_primary.png").read_bytes())
    )
    img.putpixel((0, 0), 19)
    buf = BytesIO()
    img.save(buf, format="PNG")
    modified_input = _ingest_through_storage(buf.getvalue(), tmp_path / "modified")
    res_modified = MockXrayProvider().analyze(modified_input)
    assert res_modified.outcome == "no_fixture"
    assert res_modified.predictions is None


def test_validate_provider_input_rejects_tampered_bytes_and_dimension_mismatch(
    tmp_path,
):
    raw_bytes = (_FIXTURES_DIR / "synthetic_cxr_primary.png").read_bytes()
    valid = _ingest_through_storage(raw_bytes, tmp_path)
    validate_provider_input(valid)

    bad_digest = XrayAnalysisInput(
        image_id=valid.image_id,
        source_sha256=valid.source_sha256,
        stored_sha256="0" * 64,
        width=valid.width,
        height=valid.height,
        content=valid.content,
    )
    with pytest.raises(InvalidXrayInputError):
        validate_provider_input(bad_digest)

    bad_dims = XrayAnalysisInput(
        image_id=valid.image_id,
        source_sha256=valid.source_sha256,
        stored_sha256=valid.stored_sha256,
        width=valid.width + 1,
        height=valid.height,
        content=valid.content,
    )
    with pytest.raises(InvalidXrayInputError):
        validate_provider_input(bad_dims)

    non_png = XrayAnalysisInput(
        image_id=valid.image_id,
        source_sha256=valid.source_sha256,
        stored_sha256=hashlib.sha256(b"not-a-png").hexdigest(),
        width=valid.width,
        height=valid.height,
        content=b"not-a-png",
    )
    with pytest.raises(InvalidXrayInputError):
        validate_provider_input(non_png)


@pytest.mark.parametrize(
    "case_name",
    [
        "missing_label",
        "duplicate_label",
        "unknown_label",
        "score_above_one",
        "score_below_zero",
        "roi_out_of_bounds",
        "roi_zero_width",
        "roi_duplicate_id",
    ],
)
def test_mock_provider_rejects_invalid_fixtures(tmp_path, case_name):
    invalid_cases = json.loads(_INVALID_PATH.read_text(encoding="utf-8"))
    raw_bytes = (_FIXTURES_DIR / "synthetic_cxr_primary.png").read_bytes()
    analysis_input = _ingest_through_storage(raw_bytes, tmp_path / "store")

    fixtures_dir = tmp_path / "bad_fixtures"
    fixtures_dir.mkdir()
    (fixtures_dir / "bad.json").write_text(
        json.dumps(
            {
                "version": "1.0.0",
                "source_sha256": analysis_input.source_sha256,
                "normalized_width": analysis_input.width,
                "normalized_height": analysis_input.height,
                "predictions": invalid_cases[case_name],
            }
        ),
        encoding="utf-8",
    )
    (fixtures_dir / "manifest.json").write_text(
        json.dumps(
            {"version": "1.0.0", "fixtures": {analysis_input.source_sha256: "bad.json"}}
        ),
        encoding="utf-8",
    )

    provider = MockXrayProvider(fixtures_dir=fixtures_dir)
    with pytest.raises(InvalidXrayFixtureError):
        provider.analyze(analysis_input)


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_mock_provider_rejects_non_finite_json_constants(tmp_path, constant):
    raw_bytes = (_FIXTURES_DIR / "synthetic_cxr_primary.png").read_bytes()
    analysis_input = _ingest_through_storage(raw_bytes, tmp_path / "store")

    fixtures_dir = tmp_path / "nan_fixtures"
    fixtures_dir.mkdir()
    (fixtures_dir / "nan.json").write_text(
        f'''{{
  "version": "1.0.0",
  "source_sha256": "{analysis_input.source_sha256}",
  "normalized_width": {analysis_input.width},
  "normalized_height": {analysis_input.height},
  "predictions": [
    {{"label": "Cardiomegaly", "score": {constant}, "rois": []}},
    {{"label": "Pleural Effusion", "score": 0.2, "rois": []}},
    {{"label": "Lung Opacity", "score": 0.1, "rois": []}}
  ]
}}''',
        encoding="utf-8",
    )
    (fixtures_dir / "manifest.json").write_text(
        json.dumps(
            {"version": "1.0.0", "fixtures": {analysis_input.source_sha256: "nan.json"}}
        ),
        encoding="utf-8",
    )

    with pytest.raises(InvalidXrayFixtureError):
        MockXrayProvider(fixtures_dir=fixtures_dir).analyze(analysis_input)


def test_mock_provider_rejects_dimension_mismatch_corrupt_manifest_and_traversal(
    tmp_path,
):
    raw_bytes = (_FIXTURES_DIR / "synthetic_cxr_primary.png").read_bytes()
    analysis_input = _ingest_through_storage(raw_bytes, tmp_path / "store")

    # 1. Dimension mismatch in fixture JSON
    dim_dir = tmp_path / "dim_fixtures"
    dim_dir.mkdir()
    primary_payload = json.loads(
        (_FIXTURES_DIR / "synthetic_cxr_primary.json").read_text(encoding="utf-8")
    )
    primary_payload["normalized_width"] = 999
    (dim_dir / "dim.json").write_text(json.dumps(primary_payload), encoding="utf-8")
    (dim_dir / "manifest.json").write_text(
        json.dumps(
            {"version": "1.0.0", "fixtures": {analysis_input.source_sha256: "dim.json"}}
        ),
        encoding="utf-8",
    )
    with pytest.raises(InvalidXrayFixtureError):
        MockXrayProvider(fixtures_dir=dim_dir).analyze(analysis_input)

    # 2. Corrupt manifest JSON
    corrupt_dir = tmp_path / "corrupt_fixtures"
    corrupt_dir.mkdir()
    (corrupt_dir / "manifest.json").write_text("{not-json", encoding="utf-8")
    with pytest.raises(InvalidXrayFixtureError):
        MockXrayProvider(fixtures_dir=corrupt_dir).analyze(analysis_input)

    # 3. Path traversal in manifest
    trav_dir = tmp_path / "trav_fixtures"
    trav_dir.mkdir()
    (trav_dir / "manifest.json").write_text(
        json.dumps(
            {
                "version": "1.0.0",
                "fixtures": {analysis_input.source_sha256: "../secret.json"},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(InvalidXrayFixtureError):
        MockXrayProvider(fixtures_dir=trav_dir).analyze(analysis_input)


def test_validate_provider_result_and_runtime_failure_separation(tmp_path):
    raw_bytes = (_FIXTURES_DIR / "synthetic_cxr_primary.png").read_bytes()
    analysis_input = _ingest_through_storage(raw_bytes, tmp_path / "store")
    provider_meta = Provider(kind="mock", id="mock-xray", version="1.0.0")

    bad_no_fixture = XrayProviderResult(
        provider=provider_meta,
        outcome="no_fixture",
        predictions=[
            Prediction(label="Cardiomegaly", score=0.1, rois=[]),
            Prediction(label="Pleural Effusion", score=0.1, rois=[]),
            Prediction(label="Lung Opacity", score=0.1, rois=[]),
        ],
    )
    with pytest.raises(InvalidXrayFixtureError):
        validate_provider_result(bad_no_fixture, analysis_input)

    assert not issubclass(XrayProviderUnavailableError, InvalidXrayFixtureError)
