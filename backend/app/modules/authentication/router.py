from collections.abc import Callable
from datetime import UTC, datetime
from math import floor
from threading import Lock
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, Security
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyCookie
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr
from sqlalchemy.engine import Connection, Engine

from app.core.auth_config import AuthConfig, load_auth_config
from app.core.auth_http import auth_error
from app.modules.authentication.access_tokens import (
    AccessTokenError,
    verify_access_token,
)
from app.modules.authentication.credentials import CredentialValidationError
from app.modules.authentication.login import LoginService
from app.modules.authentication.password_changes import (
    PasswordChangeError,
    change_own_password,
)
from app.modules.authentication.rate_limit import LoginLimiter
from app.modules.authentication.sessions import (
    SessionCredentials,
    SessionError,
    SessionService,
)
from app.modules.authorization.dependencies import (
    Permission,
    RequestAuthorization,
    Role,
    request_authorization,
)

router = APIRouter(prefix="/api/auth")
_RUNTIME_LOCK = Lock()
_COOKIE = "refresh_token"
_COOKIE_PATH = "/api/auth"
RefreshCookie = Annotated[
    str | None,
    Security(
        APIKeyCookie(
            name=_COOKIE,
            scheme_name="RefreshCookie",
            auto_error=False,
        )
    ),
]


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=320)
    password: str = Field(
        max_length=128, repr=False, json_schema_extra={"writeOnly": True}
    )


class TokenResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    access_token: str = Field(min_length=1, repr=False)
    session_id: UUID
    token_type: Literal["Bearer"]
    expires_in: int = Field(ge=1, le=900)
    must_change_password: bool


class CurrentUser(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    email: EmailStr
    display_name: str = Field(min_length=1, max_length=120)
    role: Role
    status: Literal["ACTIVE", "LOCKED"]
    must_change_password: bool


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: SecretStr = Field(max_length=128, repr=False)
    new_password: SecretStr = Field(min_length=8, max_length=128, repr=False)


class ErrorBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str
    message: str


def _errors(*statuses: int):
    return {status: {"model": ErrorBody} for status in statuses}


class AuthRuntime:
    def __init__(
        self, engine: Engine, config: AuthConfig, clock: Callable[[], datetime] | None
    ) -> None:
        self.config = config
        self.clock = clock or (lambda: datetime.now(UTC))
        if clock is None:
            self.sessions = SessionService(engine, config)
            self.limiter = LoginLimiter(engine, config)
        else:

            def database_clock(_connection: Connection) -> datetime:
                return clock()

            self.sessions = SessionService(engine, config, clock=database_clock)
            self.limiter = LoginLimiter(engine, config, clock=database_clock)
        self.login = LoginService(self.sessions)


def auth_runtime(request: Request) -> AuthRuntime:
    state = request.app.state
    runtime = getattr(state, "auth_runtime", None)
    if runtime is not None:
        return runtime
    with _RUNTIME_LOCK:
        runtime = getattr(state, "auth_runtime", None)
        if runtime is None:
            config = getattr(state, "auth_config", None) or load_auth_config()
            runtime = AuthRuntime(
                state.database_engine, config, getattr(state, "auth_clock", None)
            )
            state.auth_config = config
            state.auth_runtime = runtime
        return runtime


Runtime = Annotated[AuthRuntime, Depends(auth_runtime)]
RequestAuth = Annotated[RequestAuthorization, Security(request_authorization)]


def _clear_cookie(response: Response, config: AuthConfig) -> Response:
    response.delete_cookie(
        _COOKIE,
        path=_COOKIE_PATH,
        httponly=True,
        samesite="strict",
        secure=config.cookie_secure,
    )
    return response


def _token_response(
    response: Response, grant: SessionCredentials, runtime: AuthRuntime
) -> TokenResponse:
    remaining = floor((grant.absolute_expires_at - runtime.clock()).total_seconds())
    response.set_cookie(
        _COOKIE,
        grant.refresh_token,
        max_age=max(0, remaining),
        path=_COOKIE_PATH,
        httponly=True,
        samesite="strict",
        secure=runtime.config.cookie_secure,
    )
    return TokenResponse(
        access_token=grant.access.access_token,
        session_id=grant.session_id,
        token_type="Bearer",
        expires_in=grant.access.expires_in,
        must_change_password=grant.must_change_password,
    )


@router.post(
    "/login",
    operation_id="login",
    response_model=TokenResponse,
    responses=_errors(401, 403, 413, 422, 429, 503),
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": LoginRequest.model_json_schema()},
            },
        }
    },
)
async def login(
    request: Request, response: Response, runtime: Runtime
) -> TokenResponse | JSONResponse:
    result = await runtime.limiter.handle_login(
        request,
        runtime.login.verify,
        on_rate_limited=runtime.login.audit_rate_limit,
    )
    return (
        result
        if isinstance(result, JSONResponse)
        else _token_response(response, result, runtime)
    )


@router.post(
    "/refresh",
    operation_id="refreshSession",
    response_model=TokenResponse,
    responses=_errors(401, 403, 409, 422, 503),
)
def refresh(
    request: Request,
    response: Response,
    runtime: Runtime,
    cookie: RefreshCookie,
) -> TokenResponse | Response:
    try:
        grant = runtime.sessions.refresh(
            cookie,
            expected_session=request.state.expected_session,
        )
    except SessionError as error:
        denied = auth_error(error.code)
        return (
            _clear_cookie(denied, runtime.config)
            if error.code == "SESSION_UNAVAILABLE"
            else denied
        )
    return _token_response(response, grant, runtime)


@router.post(
    "/logout",
    operation_id="logout",
    status_code=204,
    response_class=Response,
    responses=_errors(403, 409, 422, 503),
    openapi_extra={"security": [{}]},
)
def logout(
    request: Request, runtime: Runtime, credentials: RequestAuth, cookie: RefreshCookie
) -> Response:
    bearer = None
    if credentials.token is not None:
        try:
            bearer = verify_access_token(
                runtime.config, credentials.token, now=runtime.clock()
            )
        except AccessTokenError:
            pass
    try:
        runtime.sessions.logout(
            cookie,
            bearer=bearer,
            expected_session=request.state.expected_session,
        )
    except SessionError as error:
        return auth_error(error.code)
    return _clear_cookie(Response(status_code=204), runtime.config)


@router.get(
    "/me",
    operation_id="getCurrentUser",
    response_model=CurrentUser,
    responses=_errors(401, 403, 503),
)
def me(credentials: RequestAuth) -> CurrentUser:
    actor = credentials.require(Permission.ACCOUNT)
    profile = CurrentUser(
        id=actor.user_id,
        email=actor.email,
        display_name=actor.display_name,
        role=actor.role,
        status="ACTIVE",
        must_change_password=actor.must_change_password,
    )
    credentials.record_successful_activity(Permission.ACCOUNT)
    return profile


@router.post(
    "/change-password",
    operation_id="changeOwnPassword",
    status_code=204,
    response_class=Response,
    responses=_errors(400, 401, 403, 422, 503),
)
def change_password(
    body: ChangePasswordRequest, runtime: Runtime, credentials: RequestAuth
) -> Response:
    try:
        change_own_password(
            credentials,
            runtime.limiter,
            runtime.sessions,
            current_password=body.current_password.get_secret_value(),
            new_password=body.new_password.get_secret_value(),
        )
    except (PasswordChangeError, CredentialValidationError) as error:
        return auth_error(error.code)
    return _clear_cookie(Response(status_code=204), runtime.config)
