from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest
from starlette.exceptions import HTTPException

from app.db.medical_record_models import MedicalDocument, MedicalExtraction
from app.db.xray_models import XrayAnalysis, XrayImage
from app.modules.reports.schemas import Generator
from tests.test_medical_record_schema import insert_case, insert_user
from tests.test_xray_models import (
    attempt_values,
    auth_db_engine,
    auth_schema,
    image_values,
    medical_schema,
    xray_schema,
)

__all__ = ["auth_db_engine", "auth_schema", "medical_schema", "xray_schema"]

NOW = datetime(2026, 12, 7, tzinfo=UTC)
GROUPS = ("symptoms", "medical_history", "medications", "allergies", "test_times")
LABELS = ("Cardiomegaly", "Pleural Effusion", "Lung Opacity")
GENERATOR = Generator(id="mock", version="1")


def _medical(connection, case_id, state, *, alien_citation=False):
    if state == "missing":
        return None
    ident = uuid4()
    connection.execute(
        MedicalDocument.__table__.insert().values(
            id=ident,
            case_id=case_id,
            original_filename="synthetic.pdf",
            size_bytes=100,
            page_count=2,
            content_sha256="a" * 64,
            uploaded_at=NOW,
        )
    )
    if state != "not_processed":
        groups = {group: [] for group in GROUPS}
        if state == "valid":
            for group in GROUPS:
                if group != "allergies":
                    groups[group].append(
                        {
                            "value": f"Dữ kiện {group}",
                            "citation": {
                                "document_id": str(
                                    uuid4() if alien_citation else ident
                                ),
                                "page": 2,
                                "source_text": f"Nguồn {group}",
                                "rect": {
                                    "left": 0.1,
                                    "top": 0.1,
                                    "right": 0.5,
                                    "bottom": 0.5,
                                },
                            },
                        }
                    )
        connection.execute(
            MedicalExtraction.__table__.insert().values(
                document_id=ident,
                source="mock",
                status="succeeded" if state == "valid" else state,
                groups=groups if state == "valid" else None,
                error_code="EXTRACTION_UNAVAILABLE" if state == "failed" else None,
                updated_at=NOW,
            )
        )
    return ident


def _xray(connection, case_id, owner, state, *, duplicate_label=False):
    if state == "missing":
        return None, None
    image = image_values(case_id, owner)
    connection.execute(XrayImage.__table__.insert().values(**image))
    if state == "not_processed":
        return image["id"], None
    attempt = attempt_values(image["id"])
    predictions = [
        {
            "label": LABELS[0] if duplicate_label else label,
            "score": 0.25 + i / 8,
            "rois": [{"id": "roi-1", "x": 0.1, "y": 0.2, "width": 0.3, "height": 0.4}]
            if i == 0
            else [],
        }
        for i, label in enumerate(LABELS)
    ]
    connection.execute(
        XrayAnalysis.__table__.insert().values(
            **(
                attempt
                | {
                    "status": "succeeded" if state == "valid" else state,
                    "finished_at": None
                    if state == "in_progress"
                    else attempt["started_at"] + timedelta(seconds=1),
                    "predictions": predictions if state == "valid" else None,
                    "error_code": "PROCESSING_INTERRUPTED"
                    if state == "failed"
                    else None,
                    "retryable": True if state == "failed" else None,
                }
            )
        )
    )
    return image["id"], attempt["attempt_id"]


@pytest.mark.parametrize(
    "medical,xray,eligible",
    [
        ("valid", "valid", True),
        ("valid", "missing", True),
        ("missing", "valid", True),
        ("missing", "missing", False),
        ("not_processed", "in_progress", False),
        ("no_fixture", "failed", False),
        ("failed", "no_fixture", False),
        ("not_processed", "not_processed", False),
    ],
)
def test_projects_source_states_and_evidence(xray_schema, medical, xray, eligible):
    from app.modules.reports.sources import project_sources, source_readiness

    with xray_schema.begin() as connection:
        owner = insert_user(connection)
        case_id = insert_case(connection, owner=owner)
        document = _medical(connection, case_id, medical)
        image, attempt = _xray(connection, case_id, owner, xray)
    with xray_schema.connect() as connection:
        snapshot = project_sources(connection, case_id)
        again = project_sources(connection, case_id)
    assert snapshot == again
    ready = source_readiness(snapshot, GENERATOR)
    assert (ready.medicalRecord, ready.xray, ready.canGenerate) == (
        medical,
        xray,
        eligible,
    )
    assert snapshot.caseId == case_id
    assert snapshot.medicalRecord.provenance.resourceId == document
    assert snapshot.xray.provenance.resourceId == image
    assert snapshot.xray.provenance.attemptId == attempt
    if medical == "valid":
        facts = {fact.group: fact for fact in snapshot.medicalRecord.facts}
        assert set(facts) == {
            "symptoms",
            "medical_history",
            "medications",
            "lab_test_times",
        }
        assert facts["lab_test_times"].citation.documentId == document
        assert facts["lab_test_times"].citation.page == 2
        assert facts["lab_test_times"].citation.sourceText == "Nguồn test_times"
        assert snapshot.medicalRecord.provenance.providerVersion is None
    else:
        assert snapshot.medicalRecord.facts == []
    if xray == "valid":
        assert [item.label for item in snapshot.xray.predictions] == list(LABELS)
        assert [item.score for item in snapshot.xray.predictions] == [0.25, 0.375, 0.5]
        assert snapshot.xray.predictions[0].rois[0].id == "roi-1"
        assert snapshot.xray.provenance.providerVersion == "1"
    else:
        assert snapshot.xray.predictions == []
    assert "documentDigest" not in ready.model_dump_json()
    assert "imageDigest" not in ready.model_dump_json()


@pytest.mark.parametrize("corrupt", ["medical", "xray"])
def test_inconsistent_persisted_evidence_fails_closed(xray_schema, corrupt):
    from app.modules.reports.sources import project_sources

    with xray_schema.begin() as connection:
        owner = insert_user(connection)
        case_id = insert_case(connection, owner=owner)
        _medical(connection, case_id, "valid", alien_citation=corrupt == "medical")
        _xray(connection, case_id, owner, "valid", duplicate_label=corrupt == "xray")
        with pytest.raises(HTTPException) as error:
            project_sources(connection, case_id)
        assert (error.value.status_code, error.value.detail) == (
            503,
            "REPORT_UNAVAILABLE",
        )
        assert error.value.__cause__ is None


def test_case_isolation_image_replacement_and_source_tokens(xray_schema):
    from app.modules.reports.sources import (
        project_sources,
        source_fingerprint,
        source_readiness,
    )

    with xray_schema.begin() as connection:
        owner = insert_user(connection)
        case_id = insert_case(connection, owner=owner)
        other = insert_case(connection, owner=owner)
        _medical(connection, other, "valid")
        _xray(connection, other, owner, "valid")
        old_image, _ = _xray(connection, case_id, owner, "not_processed")
        first = project_sources(connection, case_id)
        assert first.medicalRecord.provenance.state == "missing"
        assert first.xray.provenance.resourceId == old_image
        assert first.xray.predictions == []
        connection.execute(
            XrayImage.__table__.delete().where(XrayImage.id == old_image)
        )
        new_image, _ = _xray(connection, case_id, owner, "not_processed")
        second = project_sources(connection, case_id)
        assert second.xray.provenance.resourceId == new_image
        assert second.xray.predictions == []
        with pytest.raises(HTTPException) as error:
            project_sources(connection, uuid4())
        assert error.value.status_code == 404
    assert source_fingerprint(first) != source_fingerprint(second)
    assert source_readiness(first, GENERATOR) == source_readiness(first, GENERATOR)
    assert (
        source_readiness(first, GENERATOR).sourceToken
        != source_readiness(second, GENERATOR).sourceToken
    )
    assert (
        source_readiness(first, GENERATOR).sourceToken
        != source_readiness(first, Generator(id="mock", version="2")).sourceToken
    )


def test_canonical_fingerprint_normalizes_unicode_and_timezone(xray_schema):
    from app.modules.reports.sources import project_sources, source_fingerprint

    with xray_schema.begin() as connection:
        owner = insert_user(connection)
        case_id = insert_case(connection, owner=owner)
        _medical(connection, case_id, "valid")
        snapshot = project_sources(connection, case_id)
    raw = snapshot.model_dump()
    raw["medicalRecord"]["facts"][0]["value"] = "Da\u0303"
    raw["medicalRecord"]["provenance"]["resultUpdatedAt"] = NOW.astimezone(
        timezone(timedelta(hours=7))
    )
    first = type(snapshot).model_validate(raw)
    raw["medicalRecord"]["facts"][0]["value"] = "Dã"
    raw["medicalRecord"]["provenance"]["resultUpdatedAt"] = NOW
    second = type(snapshot).model_validate(raw)
    assert source_fingerprint(first) == source_fingerprint(second)


def test_gemini_extraction_provenance_and_pipeline_key_fingerprint(xray_schema):
    from app.modules.reports.sources import (
        project_sources,
        source_fingerprint,
        source_readiness,
    )

    with xray_schema.begin() as connection:
        owner = insert_user(connection)
        case_id = insert_case(connection, owner=owner)
        doc_id = uuid4()
        connection.execute(
            MedicalDocument.__table__.insert().values(
                id=doc_id,
                case_id=case_id,
                original_filename="synthetic.pdf",
                size_bytes=100,
                page_count=2,
                content_sha256="b" * 64,
                uploaded_at=NOW,
            )
        )
        groups = {group: [] for group in GROUPS}
        groups["symptoms"].append(
            {
                "value": "Ho khan",
                "citation": {
                    "document_id": str(doc_id),
                    "page": 1,
                    "source_text": "Ho khan",
                    "rect": {"left": 0.1, "top": 0.1, "right": 0.5, "bottom": 0.2},
                },
            }
        )
        connection.execute(
            MedicalExtraction.__table__.insert().values(
                document_id=doc_id,
                source="gemini",
                pipeline_key="k" * 64,
                metadata_json={"model": "gemini-3.5-flash-lite"},
                status="succeeded",
                groups=groups,
                updated_at=NOW,
            )
        )
        first = project_sources(connection, case_id)
        assert first.medicalRecord.provenance.providerId == "gemini"
        assert first.medicalRecord.provenance.providerVersion == "k" * 64

        connection.execute(
            MedicalExtraction.__table__.update()
            .where(MedicalExtraction.document_id == doc_id)
            .values(pipeline_key="m" * 64)
        )
        second = project_sources(connection, case_id)

    assert source_fingerprint(first) != source_fingerprint(second)
    assert (
        source_readiness(first, GENERATOR).sourceToken
        != source_readiness(second, GENERATOR).sourceToken
    )
