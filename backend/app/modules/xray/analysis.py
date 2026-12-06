import logging
from threading import Lock
from uuid import UUID, uuid4

from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from app.db.medical_record_models import MedicalCase
from app.db.xray_models import XrayAnalysis, XrayImage
from app.modules.audit.service import AuditWriteError, write_audit
from app.modules.authorization.dependencies import Permission, RequestAuthorization
from app.modules.cases.authorization import case_visibility
from app.modules.xray.authorization import (
    authorized_xray_mutation,
)
from app.modules.xray.provider import (
    InvalidXrayFixtureError,
    InvalidXrayInputError,
    MockXrayProvider,
    XrayAnalysisInput,
    XrayProviderResult,
    XrayProviderUnavailableError,
    validate_provider_result,
)
from app.modules.xray.schemas import (
    Analysis,
    AnalysisError,
    Failed,
    InProgress,
    NoFixture,
    NotStarted,
    Provider,
    Succeeded,
)
from app.modules.xray.storage import XrayStorage

_TABLE = XrayAnalysis.__table__
_IMAGES = XrayImage.__table__
_CASES = MedicalCase.__table__
_ACTIVE: set[UUID] = set()
_ACTIVE_LOCK = Lock()
_LOG = logging.getLogger(__name__)


class AnalysisStorageUnavailable(HTTPException):
    """The storage failure has already been committed and audited."""

    def __init__(self):
        super().__init__(503, "STORAGE_UNAVAILABLE")


def _active(attempt_id: UUID) -> bool:
    with _ACTIVE_LOCK:
        return attempt_id in _ACTIVE


def _state(conn, image_id):
    return (
        conn.execute(select(_TABLE).where(_TABLE.c.image_id == image_id))
        .mappings()
        .one_or_none()
    )


def _public(image_id, row) -> Analysis:
    if row is None:
        return NotStarted(imageId=image_id, status="not_started")
    status = row["status"]
    values = dict(
        imageId=image_id,
        status=status,
        provider=Provider(
            kind="mock",
            id=row["provider_id"],
            version=row["provider_version"],
        ),
    )
    if status == "in_progress":
        return InProgress(**values)
    values["processedAt"] = row["finished_at"]
    if status == "succeeded":
        return Succeeded(**values, predictions=row["predictions"])
    if status == "no_fixture":
        return NoFixture(**values)
    return Failed(
        **values,
        error=AnalysisError(code=row["error_code"], retryable=row["retryable"]),
    )


def _recover(conn, row, now):
    if row is None or row["status"] != "in_progress" or _active(row["attempt_id"]):
        return row
    return (
        conn.execute(
            update(_TABLE)
            .where(
                _TABLE.c.image_id == row["image_id"],
                _TABLE.c.attempt_id == row["attempt_id"],
                _TABLE.c.status == "in_progress",
            )
            .values(
                status="failed",
                finished_at=now,
                error_code="PROCESSING_INTERRUPTED",
                retryable=True,
            )
            .returning(*_TABLE.c)
        )
        .mappings()
        .one()
    )


def recover_startup(engine: Engine, clock) -> None:
    """Reconcile abandoned attempts before a single worker begins serving."""
    try:
        with engine.begin() as conn:
            pending = conn.execute(
                select(_IMAGES.c.case_id, _TABLE.c.image_id, _TABLE.c.attempt_id)
                .join(_IMAGES, _IMAGES.c.id == _TABLE.c.image_id)
                .where(_TABLE.c.status == "in_progress")
                .order_by(_IMAGES.c.case_id)
            ).all()
            for case_id, image_id, attempt_id in pending:
                conn.execute(
                    select(_CASES.c.id).where(_CASES.c.id == case_id).with_for_update()
                )
                row = _state(conn, image_id)
                if row is not None and row["attempt_id"] == attempt_id:
                    _recover(conn, row, clock())
    except SQLAlchemyError:
        _LOG.warning("XRAY_ANALYSIS_STARTUP_RECOVERY_DEFERRED")


def read_analysis(
    auth: RequestAuthorization, case_id: UUID, image_id: UUID
) -> Analysis:
    actor = auth.require(Permission.ACCOUNT)
    with auth.service.engine.connect() as conn:
        row = (
            conn.execute(
                select(_TABLE)
                .select_from(
                    _IMAGES.join(_CASES, _CASES.c.id == _IMAGES.c.case_id).outerjoin(
                        _TABLE, _TABLE.c.image_id == _IMAGES.c.id
                    )
                )
                .where(
                    _IMAGES.c.id == image_id,
                    _CASES.c.id == case_id,
                    case_visibility(actor),
                )
            )
            .mappings()
            .one_or_none()
        )
    if row is None:
        raise HTTPException(404, "NOT_FOUND")
    if row["image_id"] is None:
        row = None
    if (
        row is not None
        and row["status"] == "in_progress"
        and not _active(row["attempt_id"])
    ):
        with authorized_xray_mutation(auth, case_id, image_id) as (mutation, _):
            row = _recover(
                mutation.connection,
                _state(mutation.connection, image_id),
                auth.service.clock(),
            )
    auth.record_successful_activity(Permission.ACCOUNT)
    return _public(image_id, row)


def _audit(auth, mutation, case_id, image_id, action, outcome):
    write_audit(
        mutation.connection,
        action=action,
        outcome=outcome,
        occurred_at=auth.service.clock(),
        actor_user_id=mutation.actor.user_id,
        case_id=case_id,
        xray_image_id=image_id,
    )


def _start(auth, case_id, image_id, intent, action, attempt_id, identity):
    conflict = None
    result = None
    with authorized_xray_mutation(auth, case_id, image_id) as (mutation, image):
        conn = mutation.connection
        now = auth.service.clock()
        row = _recover(conn, _state(conn, image_id), now)
        status = row["status"] if row is not None else "not_started"
        if status in {"in_progress", "succeeded", "no_fixture"}:
            _audit(auth, mutation, case_id, image_id, action, "SUCCESS")
            auth.record_mutation_activity(mutation)
            result = _public(image_id, row)
        elif intent == "run" and status == "failed":
            conflict = "ANALYSIS_RETRY_REQUIRED"
        elif intent == "retry" and (row is None or not row["retryable"]):
            conflict = "ANALYSIS_RETRY_NOT_ALLOWED"
        else:
            values = dict(
                status="in_progress",
                attempt_id=attempt_id,
                started_at=now,
                provider_id=identity.id,
                provider_version=identity.version,
                finished_at=None,
                predictions=None,
                error_code=None,
                retryable=None,
            )
            with _ACTIVE_LOCK:
                _ACTIVE.add(attempt_id)
            if row is None:
                conn.execute(_TABLE.insert().values(image_id=image_id, **values))
            else:
                conn.execute(
                    _TABLE.update()
                    .where(_TABLE.c.image_id == image_id)
                    .values(**values)
                )
            _audit(auth, mutation, case_id, image_id, action, "SUCCESS")
            auth.record_mutation_activity(mutation)
            result = image
    # Commit any abandoned-attempt recovery before returning a state conflict.
    if conflict is not None:
        raise HTTPException(409, conflict)
    return result


def _finalize(auth, case_id, image_id, attempt_id, action, values):
    with authorized_xray_mutation(auth, case_id, image_id) as (mutation, _):
        conn = mutation.connection
        row = (
            conn.execute(
                update(_TABLE)
                .where(
                    _TABLE.c.image_id == image_id,
                    _TABLE.c.attempt_id == attempt_id,
                    _TABLE.c.status == "in_progress",
                )
                .values(finished_at=auth.service.clock(), **values)
                .returning(*_TABLE.c)
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return _public(image_id, _state(conn, image_id))
        if values["status"] == "failed":
            _audit(auth, mutation, case_id, image_id, action, "FAILURE")
        return _public(image_id, row)


def _failure(code, *, retryable):
    return {"status": "failed", "error_code": code, "retryable": retryable}


def _run_provider(provider, identity, image_id, row):
    try:
        content = XrayStorage.from_environment().read_verified(
            image_id, row["stored_size_bytes"], row["stored_sha256"]
        )
    except HTTPException as error:
        if error.detail != "STORAGE_UNAVAILABLE":
            raise
        raise InvalidXrayInputError() from None
    source = XrayAnalysisInput(
        image_id=image_id,
        source_sha256=row["source_sha256"],
        stored_sha256=row["stored_sha256"],
        width=row["width"],
        height=row["height"],
        content=content,
    )
    result = provider.analyze(source)
    if not isinstance(result, XrayProviderResult):
        raise InvalidXrayFixtureError("Invalid provider result.")
    result = validate_provider_result(result, source)
    if result.provider != identity:
        raise InvalidXrayFixtureError("Provider identity changed during processing.")
    if result.outcome == "no_fixture":
        return {"status": "no_fixture"}
    validated = Succeeded.model_validate(
        {
            "imageId": image_id,
            "status": "succeeded",
            "provider": identity,
            "processedAt": "2000-01-01T00:00:00Z",
            # Revalidate plain values even when the provider returns model instances.
            "predictions": [item.model_dump() for item in result.predictions],
        }
    )
    return {
        "status": "succeeded",
        "predictions": [item.model_dump(mode="json") for item in validated.predictions],
    }


def process_analysis(
    auth: RequestAuthorization, case_id: UUID, image_id: UUID, intent
) -> Analysis:
    action = "XRAY_ANALYZE" if intent == "run" else "XRAY_RETRY"
    attempt_id = uuid4()
    provider = MockXrayProvider()
    identity = provider.identity
    try:
        started = _start(auth, case_id, image_id, intent, action, attempt_id, identity)
        if not _active(attempt_id):
            return started
        unavailable = False
        try:
            values = _run_provider(provider, identity, image_id, started)
        except InvalidXrayInputError:
            unavailable = True
            values = _failure("PROCESSING_UNAVAILABLE", retryable=True)
        except (InvalidXrayFixtureError, ValidationError):
            values = _failure("INVALID_FIXTURE", retryable=False)
        except XrayProviderUnavailableError:
            values = _failure("PROCESSING_UNAVAILABLE", retryable=True)
        except Exception:
            _LOG.warning("XRAY_ANALYSIS_PROVIDER_FAILED")
            values = _failure("PROCESSING_UNAVAILABLE", retryable=True)
        result = _finalize(auth, case_id, image_id, attempt_id, action, values)
        if unavailable:
            raise AnalysisStorageUnavailable()
        return result
    except AuditWriteError:
        raise HTTPException(503, "SERVICE_UNAVAILABLE") from None
    finally:
        with _ACTIVE_LOCK:
            _ACTIVE.discard(attempt_id)
