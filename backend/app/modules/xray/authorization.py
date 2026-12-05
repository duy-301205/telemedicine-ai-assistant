from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.engine import Connection, RowMapping
from starlette.exceptions import HTTPException

from app.db.medical_record_models import MedicalCase
from app.db.xray_models import XrayImage
from app.modules.authorization.dependencies import (
    AuthorizedMutation,
    Principal,
    RequestAuthorization,
)
from app.modules.cases.authorization import authorized_case_mutation, case_visibility

_CASES = MedicalCase.__table__
_IMAGES = XrayImage.__table__


def require_current_image(
    connection: Connection, actor: Principal, case_id: UUID, image_id: UUID
) -> RowMapping:
    """Resolve case scope and current image identity in one database snapshot."""
    image = (
        connection.execute(
            select(_IMAGES)
            .join(_CASES, _CASES.c.id == _IMAGES.c.case_id)
            .where(
                _CASES.c.id == case_id, _IMAGES.c.id == image_id, case_visibility(actor)
            )
        )
        .mappings()
        .one_or_none()
    )
    if image is None:
        raise HTTPException(404, detail="NOT_FOUND")
    return image


@contextmanager
def authorized_xray_mutation(
    authorization: RequestAuthorization, case_id: UUID, image_id: UUID | None = None
) -> Iterator[tuple[AuthorizedMutation, RowMapping | None]]:
    """Use the existing identity then case lock order and recheck the image under lock."""
    with authorized_case_mutation(authorization, case_id) as (mutation, _case):
        image = (
            require_current_image(
                mutation.connection, mutation.actor, case_id, image_id
            )
            if image_id is not None
            else None
        )
        yield mutation, image
