from datetime import datetime
from enum import Enum
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select

from app.db.auth_models import AuditLog
from app.modules.audit.service import ACTIONS, AUDIT_RETENTION, OUTCOMES
from app.modules.authentication.router import RequestAuth, _errors
from app.modules.authorization.dependencies import Permission
from app.modules.users.router import Page, PageSize

router = APIRouter(prefix="/api/admin/audit-logs")
AuditAction = Enum("AuditAction", {name: name for name in sorted(ACTIONS)}, type=str)
AuditOutcome = Enum("AuditOutcome", {name: name for name in sorted(OUTCOMES)}, type=str)
OperatorReference = Annotated[
    str,
    Field(
        max_length=192,
        pattern=r"^(windows-sid:S-[0-9]+(?:-[0-9]+)+|posix-euid:[0-9]+)$",
    ),
]


class AuditActor(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "allOf": [
                {
                    "if": {"properties": {"kind": {"const": "OPERATOR"}}},
                    "then": {"properties": {"id": {"type": "null"}}},
                    "else": {"properties": {"operator_ref": {"type": "null"}}},
                },
                {
                    "if": {"properties": {"kind": {"const": "SYSTEM"}}},
                    "then": {"properties": {"id": {"type": "null"}}},
                },
            ],
        },
    )
    kind: Literal["USER", "OPERATOR", "SYSTEM"]
    id: UUID | None
    operator_ref: OperatorReference | None

    @model_validator(mode="after")
    def check_actor(self):
        if (self.kind != "USER" and self.id is not None) or (
            self.kind != "OPERATOR" and self.operator_ref is not None
        ):
            raise ValueError("Invalid audit actor")
        return self


class AuditTarget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["USER"]
    id: UUID


class AuditRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    actor: AuditActor | None
    target: AuditTarget | None
    action: AuditAction
    timestamp: datetime
    outcome: AuditOutcome


class AuditPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AuditRecord]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total: int = Field(ge=0)


@router.get(
    "",
    operation_id="listAuditLogs",
    response_model=AuditPage,
    responses=_errors(401, 403, 422, 503),
)
def list_audit_logs(auth: RequestAuth, page: Page = 1, page_size: PageSize = 20):
    auth.require(Permission.ADMIN)
    # Preserve the Feature 002 event catalog exposed by this endpoint.
    eligible = (
        AuditLog.occurred_at > auth.service.clock() - AUDIT_RETENTION
    ) & AuditLog.action.in_(ACTIONS)
    with auth.service.engine.connect().execution_options(
        isolation_level="REPEATABLE READ"
    ) as conn:
        total = conn.scalar(select(func.count()).select_from(AuditLog).where(eligible))
        rows = conn.execute(
            select(
                AuditLog.id,
                AuditLog.actor_kind,
                AuditLog.actor_user_id,
                AuditLog.operator_ref,
                AuditLog.target_user_id,
                AuditLog.action,
                AuditLog.occurred_at,
                AuditLog.outcome,
            )
            .where(eligible)
            .order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc())
            .limit(page_size)
            .offset(min((page - 1) * page_size, total)),
        ).all()
    items = [
        AuditRecord(
            id=row.id,
            actor=AuditActor(
                kind=row.actor_kind, id=row.actor_user_id, operator_ref=row.operator_ref
            ),
            target=AuditTarget(kind="USER", id=row.target_user_id)
            if row.target_user_id
            else None,
            action=row.action,
            timestamp=row.occurred_at,
            outcome=row.outcome,
        )
        for row in rows
    ]
    auth.record_successful_activity(Permission.ADMIN)
    return AuditPage(items=items, page=page, page_size=page_size, total=total)
