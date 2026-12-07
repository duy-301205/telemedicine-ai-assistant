from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy.engine import Connection, RowMapping
from starlette.exceptions import HTTPException

from app.modules.authorization.dependencies import (
    AuthorizedMutation,
    Permission,
    Principal,
    RequestAuthorization,
    Role,
)
from app.modules.cases.authorization import authorized_case_mutation, require_case


def _require_doctor(actor: Principal) -> None:
    if actor.role != Role.DOCTOR:
        raise HTTPException(403, detail="ACCESS_DENIED")


def require_report_case(
    authorization: RequestAuthorization,
    connection: Connection,
    case_id: UUID,
    *,
    export: bool = False,
) -> RowMapping:
    """Verify session and case before checking the extra export permission."""
    actor = authorization.require(Permission.ACCOUNT)
    case = require_case(connection, actor, case_id)
    if export:
        _require_doctor(actor)
    return case


@contextmanager
def authorized_report_mutation(
    authorization: RequestAuthorization, case_id: UUID
) -> Iterator[tuple[AuthorizedMutation, RowMapping]]:
    """Recheck DOCTOR and membership under the established identity → case locks."""
    with authorized_case_mutation(authorization, case_id) as (mutation, case):
        _require_doctor(mutation.actor)
        yield mutation, case
