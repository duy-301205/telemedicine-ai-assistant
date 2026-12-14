import hashlib
import logging
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.engine import Connection, RowMapping
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from app.db.medical_record_models import MedicalCase, MedicalDocument
from app.modules.authorization.dependencies import Permission, RequestAuthorization
from app.modules.cases.authorization import (
    authorized_case_mutation,
    case_visibility,
    require_case,
)
from app.modules.documents.storage import PrivateStorage, StagedPdf, storage_unavailable
from app.modules.documents.validation import ValidatedPdf

_CASES = MedicalCase.__table__
_DOCUMENTS = MedicalDocument.__table__
_PUBLIC = tuple(
    _DOCUMENTS.c[name]
    for name in (
        "id",
        "case_id",
        "original_filename",
        "size_bytes",
        "page_count",
        "uploaded_at",
    )
)
_LOG = logging.getLogger(__name__)


def _require_empty_slot(connection: Connection, case_id: UUID) -> None:
    if connection.scalar(
        select(_DOCUMENTS.c.id).where(_DOCUMENTS.c.case_id == case_id)
    ):
        raise HTTPException(409, detail="DOCUMENT_ALREADY_EXISTS")


def require_upload_access(auth: RequestAuthorization, case_id: UUID) -> None:
    actor = auth.require(Permission.ACCOUNT)
    with auth.service.engine.connect() as connection:
        require_case(connection, actor, case_id)
        _require_empty_slot(connection, case_id)


def _reconcile(
    auth: RequestAuthorization,
    case_id: UUID,
    document_id: UUID,
    storage: PrivateStorage,
    stage: StagedPdf,
) -> None:
    # The case lock serializes this fresh transaction with the unknown commit.
    try:
        with auth.service.engine.begin() as connection:
            connection.execute(
                select(_CASES.c.id).where(_CASES.c.id == case_id).with_for_update()
            ).scalar_one_or_none()
            committed = connection.scalar(
                select(_DOCUMENTS.c.id).where(_DOCUMENTS.c.id == document_id)
            )
            if committed is None:
                storage.discard_published(stage)
    except SQLAlchemyError:
        _LOG.warning("MEDICAL_STORAGE_RECONCILIATION_PENDING")


def save_upload(
    auth: RequestAuthorization,
    case_id: UUID,
    filename: str,
    storage: PrivateStorage,
    stage: StagedPdf,
    pdf: ValidatedPdf,
) -> RowMapping:
    document_id = uuid4()
    commit_started = False
    try:
        with authorized_case_mutation(auth, case_id) as (mutation, _case):
            connection = mutation.connection
            _require_empty_slot(connection, case_id)
            document = (
                connection.execute(
                    _DOCUMENTS.insert()
                    .values(
                        id=document_id,
                        case_id=case_id,
                        original_filename=filename,
                        size_bytes=pdf.size_bytes,
                        page_count=pdf.page_count,
                        content_sha256=pdf.content_sha256,
                        uploaded_at=auth.service.clock(),
                    )
                    .returning(*_PUBLIC)
                )
                .mappings()
                .one()
            )
            storage.publish(stage, document_id)
            auth.record_mutation_activity(mutation)
            commit_started = True
    except Exception:
        if stage.published is not None:
            if commit_started:
                _reconcile(auth, case_id, document_id, storage, stage)
            else:
                storage.discard_published(stage)
        raise
    return document


def require_document(
    auth: RequestAuthorization,
    case_id: UUID,
    document_id: UUID,
) -> RowMapping:
    """Return access-checked internal metadata, including the digest."""
    actor = auth.require(Permission.ACCOUNT)
    with auth.service.engine.connect() as connection:
        document = (
            connection.execute(
                select(_DOCUMENTS)
                .join(_CASES, _CASES.c.id == _DOCUMENTS.c.case_id)
                .where(
                    _CASES.c.id == case_id,
                    _DOCUMENTS.c.id == document_id,
                    case_visibility(actor),
                )
            )
            .mappings()
            .one_or_none()
        )
    if document is None:
        raise HTTPException(404, detail="NOT_FOUND")
    return document


def read_document_bytes(storage: PrivateStorage, document: RowMapping) -> bytes:
    """Read immutable bytes against the size and digest stored for this record."""
    content = storage.read(document["id"], document["size_bytes"])
    if hashlib.sha256(content).hexdigest() != document["content_sha256"]:
        raise storage_unavailable()
    return content


def read_content(auth: RequestAuthorization, case_id: UUID, document_id: UUID) -> bytes:
    document = require_document(auth, case_id, document_id)
    content = read_document_bytes(PrivateStorage.from_environment(), document)
    auth.record_successful_activity(Permission.ACCOUNT)
    return content


def read_content_range(
    auth: RequestAuthorization,
    document: RowMapping,
    start: int,
    end: int,
) -> bytes:
    content = PrivateStorage.from_environment().read_range(
        document["id"], document["size_bytes"], start, end
    )
    auth.record_successful_activity(Permission.ACCOUNT)
    return content
