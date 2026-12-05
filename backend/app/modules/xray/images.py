import logging
from dataclasses import asdict
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.engine import Connection, Engine, RowMapping
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from app.db.medical_record_models import MedicalCase
from app.db.xray_models import XrayAnalysis, XrayImage
from app.modules.audit.service import AuditWriteError, warn_audit_failure, write_audit
from app.modules.authorization.dependencies import Permission, RequestAuthorization
from app.modules.cases.authorization import case_visibility, require_case
from app.modules.documents.storage import StagedPdf
from app.modules.xray.authorization import (
    authorized_xray_mutation,
    require_current_image,
)
from app.modules.xray.schemas import ImageMetadata
from app.modules.xray.storage import XrayStorage
from app.modules.xray.validation import NormalizedImage

_CASES = MedicalCase.__table__
_IMAGES = XrayImage.__table__
_ANALYSES = XrayAnalysis.__table__
_LOG = logging.getLogger(__name__)


def _metadata(row: RowMapping) -> ImageMetadata:
    return ImageMetadata(
        imageId=row["id"],
        mediaType="image/png",
        sizeBytes=row["stored_size_bytes"],
        width=row["width"],
        height=row["height"],
        paConfirmed=row["pa_confirmed"],
        uploadedAt=row["uploaded_at"],
        uploadedBy=row["uploaded_by"],
        sourceOrientation=row["source_orientation"],
    )


def _check_slot(conn: Connection, case_id: UUID, image_id: UUID | None) -> None:
    if image_id is None:
        if conn.scalar(select(_IMAGES.c.id).where(_IMAGES.c.case_id == case_id)):
            raise HTTPException(409, "XRAY_IMAGE_EXISTS")
    elif conn.scalar(
        select(_ANALYSES.c.image_id).where(_ANALYSES.c.image_id == image_id)
    ):
        raise HTTPException(409, "REPLACE_NOT_ALLOWED")


def require_upload_access(
    auth: RequestAuthorization, case_id: UUID, image_id: UUID | None
):
    actor = auth.require(Permission.ACCOUNT)
    with auth.service.engine.connect() as conn:
        if image_id is None:
            require_case(conn, actor, case_id)
        else:
            require_current_image(conn, actor, case_id, image_id)
        _check_slot(conn, case_id, image_id)


def current_image(auth: RequestAuthorization, case_id: UUID) -> ImageMetadata | None:
    actor = auth.require(Permission.ACCOUNT)
    with auth.service.engine.connect() as conn:
        row = (
            conn.execute(
                select(_IMAGES)
                .select_from(
                    _CASES.outerjoin(_IMAGES, _CASES.c.id == _IMAGES.c.case_id)
                )
                .where(_CASES.c.id == case_id, case_visibility(actor))
            )
            .mappings()
            .one_or_none()
        )
    if row is None:
        raise HTTPException(404, "NOT_FOUND")
    auth.record_successful_activity(Permission.ACCOUNT)
    return _metadata(row) if row["id"] is not None else None


def _lock_case(conn: Connection, case_id: UUID, *, read: bool = False) -> None:
    conn.execute(
        select(_CASES.c.id).where(_CASES.c.id == case_id).with_for_update(read=read)
    )


def _reconcile(
    engine: Engine,
    case_id: UUID,
    old_id: UUID | None,
    new_id: UUID,
    storage: XrayStorage,
    stage: StagedPdf,
) -> None:
    try:
        with engine.begin() as conn:
            _lock_case(conn, case_id)
            ids = [new_id] if old_id is None else [new_id, old_id]
            referenced = set(
                conn.scalars(select(_IMAGES.c.id).where(_IMAGES.c.id.in_(ids)))
            )
            if new_id not in referenced:
                storage.discard_published(stage)
            if old_id is not None and old_id not in referenced:
                storage.remove_replaced(old_id)
    except SQLAlchemyError:
        _LOG.warning("XRAY_STORAGE_RECONCILIATION_PENDING")


def save_image(
    auth: RequestAuthorization,
    case_id: UUID,
    expected_id: UUID | None,
    storage: XrayStorage,
    stage: StagedPdf,
    image: NormalizedImage,
) -> ImageMetadata:
    new_id = uuid4()
    commit_started = False
    action = "XRAY_UPLOAD" if expected_id is None else "XRAY_REPLACE"
    try:
        with authorized_xray_mutation(auth, case_id, expected_id) as (
            mutation,
            previous,
        ):
            conn = mutation.connection
            _check_slot(conn, case_id, expected_id)
            if previous is not None:
                if previous["source_sha256"] == image.source_sha256:
                    raise HTTPException(409, "XRAY_DUPLICATE")
                conn.execute(_IMAGES.delete().where(_IMAGES.c.id == expected_id))
            row = (
                conn.execute(
                    _IMAGES.insert()
                    .values(
                        id=new_id,
                        case_id=case_id,
                        uploaded_by=mutation.actor.user_id,
                        uploaded_at=auth.service.clock(),
                        pa_confirmed=True,
                        **asdict(image),
                    )
                    .returning(*_IMAGES.c)
                )
                .mappings()
                .one()
            )
            metadata = _metadata(row)
            storage.publish(stage, new_id)
            write_audit(
                conn,
                action=action,
                outcome="SUCCESS",
                occurred_at=auth.service.clock(),
                actor_user_id=mutation.actor.user_id,
                case_id=case_id,
                xray_image_id=new_id,
                previous_xray_image_id=expected_id,
            )
            auth.record_mutation_activity(mutation)
            commit_started = True
    except Exception as error:
        if stage.published is not None:
            if commit_started:
                _reconcile(
                    auth.service.engine, case_id, expected_id, new_id, storage, stage
                )
            else:
                storage.discard_published(stage)
        if isinstance(error, AuditWriteError):
            raise HTTPException(503, "SERVICE_UNAVAILABLE") from None
        raise
    if expected_id is not None:
        storage.remove_replaced(expected_id)
    return metadata


def read_content(auth: RequestAuthorization, case_id: UUID, image_id: UUID) -> bytes:
    actor = auth.require(Permission.ACCOUNT)
    try:
        with auth.service.engine.begin() as conn:
            require_case(conn, actor, case_id)
            _lock_case(conn, case_id, read=True)
            row = require_current_image(conn, actor, case_id, image_id)
            content = XrayStorage.from_environment().read_verified(
                image_id, row["stored_size_bytes"], row["stored_sha256"]
            )
        # The audit insert can lock the actor FK. Release the case read lock
        # first so it cannot deadlock with an identity-first case mutation.
        with auth.service.engine.begin() as conn:
            write_audit(
                conn,
                action="XRAY_CONTENT_READ",
                outcome="SUCCESS",
                occurred_at=auth.service.clock(),
                actor_user_id=actor.user_id,
                case_id=case_id,
                xray_image_id=image_id,
            )
    except AuditWriteError:
        raise HTTPException(503, "SERVICE_UNAVAILABLE") from None
    auth.record_successful_activity(Permission.ACCOUNT)
    return content


def audit_error(auth: RequestAuthorization, action: str, error: Exception) -> None:
    try:
        actor = auth.require(Permission.ACCOUNT)
    except (HTTPException, SQLAlchemyError):
        return
    outcome = (
        "DENIED"
        if isinstance(error, HTTPException) and error.status_code in {403, 404}
        else "FAILURE"
    )
    try:
        with auth.service.engine.begin() as conn:
            write_audit(
                conn,
                action=action,
                outcome=outcome,
                occurred_at=auth.service.clock(),
                actor_user_id=actor.user_id,
            )
    except (AuditWriteError, SQLAlchemyError):
        warn_audit_failure(action=action)


def sweep_startup(engine: Engine) -> None:
    try:
        storage = XrayStorage.from_environment()
        with engine.connect() as conn:
            referenced = set(conn.scalars(select(_IMAGES.c.id)))
        storage.sweep_offline(referenced)
    except (HTTPException, SQLAlchemyError):
        _LOG.warning("XRAY_STORAGE_STARTUP_CLEANUP_DEFERRED")
