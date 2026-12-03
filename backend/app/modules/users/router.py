from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Response
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SecretStr,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from app.core.auth_http import auth_error
from app.modules.authentication.credentials import (
    CredentialServiceError,
    CredentialValidationError,
)
from app.modules.authentication.rate_limit import LoginRejection
from app.modules.authentication.router import CurrentUser, RequestAuth, Runtime, _errors
from app.modules.authorization.dependencies import Role
from app.modules.users import service
from app.modules.users.password_reset import reset_password

router = APIRouter(prefix="/api/admin/users")


def _strip_name(value: object):
    return value.strip() if isinstance(value, str) else value


DisplayName = Annotated[
    str, Field(min_length=1, max_length=120), BeforeValidator(_strip_name)
]
Page = Annotated[int, Query(ge=1)]
PageSize = Annotated[int, Query(ge=1, le=100)]


class AdminCreateUserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=320)
    display_name: DisplayName
    role: Role
    temporary_password: SecretStr = Field(min_length=8, max_length=128, repr=False)


class AdminUpdateUserRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"minProperties": 1})
    display_name: DisplayName | SkipJsonSchema[None] = None
    role: Role | SkipJsonSchema[None] = None

    @model_validator(mode="after")
    def check_supplied_fields(self):
        if not self.model_fields_set or any(
            getattr(self, key) is None for key in self.model_fields_set
        ):
            raise ValueError("Invalid update fields")
        return self


class UserPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[CurrentUser]
    page: int = Field(ge=1)
    page_size: int = Field(ge=1, le=100)
    total: int = Field(ge=0)


class AdminResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    temporary_password: SecretStr = Field(min_length=8, max_length=128, repr=False)


@router.get(
    "",
    operation_id="listUsers",
    response_model=UserPage,
    responses=_errors(401, 403, 422, 503),
)
def list_users(auth: RequestAuth, page: Page = 1, page_size: PageSize = 20):
    return service.list_users(auth, page, page_size)


@router.post(
    "",
    operation_id="createUser",
    status_code=201,
    response_model=CurrentUser,
    responses=_errors(401, 403, 409, 422, 503),
)
def create_user(body: AdminCreateUserRequest, auth: RequestAuth, runtime: Runtime):
    try:
        return service.create_user(
            auth,
            runtime.limiter,
            body.email,
            body.display_name,
            body.role,
            body.temporary_password.get_secret_value(),
        )
    except CredentialValidationError as error:
        return auth_error(error.code)
    except (CredentialServiceError, LoginRejection):
        return auth_error("SERVICE_UNAVAILABLE")


@router.get(
    "/{userId}",
    operation_id="getUser",
    response_model=CurrentUser,
    responses=_errors(401, 403, 404, 422, 503),
)
def get_user(userId: UUID, auth: RequestAuth):
    return service.get_user(auth, userId)


@router.patch(
    "/{userId}",
    operation_id="updateUser",
    response_model=CurrentUser,
    responses=_errors(401, 403, 404, 409, 422, 503),
)
def update_user(userId: UUID, body: AdminUpdateUserRequest, auth: RequestAuth):
    return service.change_user(
        auth, userId, display_name=body.display_name, role=body.role
    )


@router.post(
    "/{userId}/lock",
    operation_id="lockUser",
    response_model=CurrentUser,
    responses=_errors(401, 403, 404, 409, 422, 503),
)
def lock_user(userId: UUID, auth: RequestAuth):
    return service.change_user(auth, userId, status="LOCKED")


@router.post(
    "/{userId}/unlock",
    operation_id="unlockUser",
    response_model=CurrentUser,
    responses=_errors(401, 403, 404, 422, 503),
)
def unlock_user(userId: UUID, auth: RequestAuth):
    return service.change_user(auth, userId, status="ACTIVE")


@router.post(
    "/{userId}/reset-password",
    operation_id="resetUserPassword",
    status_code=204,
    response_class=Response,
    responses=_errors(401, 403, 404, 422, 503),
)
def reset_user_password(
    userId: UUID, body: AdminResetPasswordRequest, auth: RequestAuth, runtime: Runtime
):
    try:
        reset_password(
            auth, runtime.limiter, userId, body.temporary_password.get_secret_value()
        )
    except CredentialValidationError as error:
        return auth_error(error.code)
    except (CredentialServiceError, LoginRejection):
        return auth_error("SERVICE_UNAVAILABLE")
    return Response(status_code=204)
