import hashlib
from contextlib import asynccontextmanager
from threading import BoundedSemaphore
from uuid import UUID

from anyio import CancelScope
from fastapi import APIRouter, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect

from app.modules.authentication.router import RequestAuth, _errors
from app.modules.authorization.dependencies import Permission
from app.modules.xray import analysis, images
from app.modules.xray.config import MAX_CONCURRENT_STAGING, MAX_SOURCE_BYTES
from app.modules.xray.schemas import (
    IMAGE_CONTENT_HEADERS,
    Analysis,
    AnalysisRequest,
    CurrentImageResponse,
    ImageResponse,
)
from app.modules.xray.storage import XrayStorage
from app.modules.xray.validation import normalize, upload_headers

router = APIRouter(prefix="/api/medical-record/cases")
_SLOTS = BoundedSemaphore(MAX_CONCURRENT_STAGING)
_PATH = "/{caseId}/xray"
_READ_ERRORS = _errors(401, 403, 404, 422, 500, 503)
_WRITE_ERRORS = _errors(400, 401, 403, 404, 409, 413, 415, 422, 500, 503)
_LOCATION = {
    "headers": {"Location": {"schema": {"type": "string", "format": "uri-reference"}}}
}
_UPLOAD = {
    "requestBody": {
        "required": True,
        "content": {
            "application/octet-stream": {
                "schema": {"type": "string", "format": "binary"}
            },
        },
    },
    "parameters": [
        {
            "name": "X-Xray-PA",
            "in": "header",
            "required": True,
            "schema": {"type": "string", "enum": ["true"]},
        }
    ],
}


@asynccontextmanager
async def _stage(storage: XrayStorage):
    manager = storage.stage()
    with CancelScope(shield=True):
        stage = await run_in_threadpool(manager.__enter__)
    try:
        yield stage
    finally:
        with CancelScope(shield=True):
            await run_in_threadpool(manager.__exit__, None, None, None)


def _normalize_staged(storage, source, destination, digest):
    data = storage.staged_bytes(source)
    if hashlib.sha256(data).hexdigest() != digest:
        raise HTTPException(503, "STORAGE_UNAVAILABLE")
    with storage.output(destination) as target:
        return normalize(data, digest, target)


async def _write_image(case_id, image_id, request, response, auth):
    action = "XRAY_UPLOAD" if image_id is None else "XRAY_REPLACE"
    try:
        await run_in_threadpool(images.require_upload_access, auth, case_id, image_id)
        upload_headers(request.headers)
        if not _SLOTS.acquire(blocking=False):
            raise HTTPException(503, "SERVICE_UNAVAILABLE")
        try:
            storage = await run_in_threadpool(XrayStorage.from_environment)
            async with _stage(storage) as output:
                async with _stage(storage) as source:
                    size = 0
                    digest = hashlib.sha256()
                    try:
                        async for chunk in request.stream():
                            size += len(chunk)
                            if size > MAX_SOURCE_BYTES:
                                raise HTTPException(413, "XRAY_BODY_TOO_LARGE")
                            if chunk:
                                digest.update(chunk)
                                await run_in_threadpool(storage.append, source, chunk)
                    except ClientDisconnect:
                        raise HTTPException(
                            400, "INVALID_XRAY_UPLOAD_REQUEST"
                        ) from None
                    data = await run_in_threadpool(
                        _normalize_staged, storage, source, output, digest.hexdigest()
                    )
                image = await run_in_threadpool(
                    images.save_image, auth, case_id, image_id, storage, output, data
                )
        finally:
            _SLOTS.release()
    except Exception as error:
        await run_in_threadpool(images.audit_error, auth, action, error)
        raise
    response.headers["Location"] = (
        f"/api/medical-record/cases/{case_id}/xray/{image.imageId}/content"
    )
    return ImageResponse(image=image)


@router.get(_PATH, operation_id="getCurrentXrayImage", responses=_READ_ERRORS)
def get_current_image(caseId: UUID, auth: RequestAuth) -> CurrentImageResponse:
    return CurrentImageResponse(image=images.current_image(auth, caseId))


@router.post(
    _PATH,
    operation_id="uploadXrayImage",
    status_code=201,
    responses={**_WRITE_ERRORS, 201: _LOCATION},
    openapi_extra=_UPLOAD,
)
async def upload_image(
    caseId: UUID, request: Request, response: Response, auth: RequestAuth
) -> ImageResponse:
    return await _write_image(caseId, None, request, response, auth)


@router.put(
    _PATH + "/{imageId}",
    operation_id="replaceCurrentXrayImage",
    responses={**_WRITE_ERRORS, 200: _LOCATION},
    openapi_extra=_UPLOAD,
)
async def replace_image(
    caseId: UUID, imageId: UUID, request: Request, response: Response, auth: RequestAuth
) -> ImageResponse:
    return await _write_image(caseId, imageId, request, response, auth)


@router.get(
    _PATH + "/{imageId}/content",
    operation_id="readXrayImageContent",
    response_class=Response,
    responses={
        **_READ_ERRORS,
        200: {
            "headers": {
                "X-Content-Type-Options": {
                    "schema": {"type": "string", "enum": ["nosniff"]}
                }
            },
            "content": {
                "image/png": {"schema": {"type": "string", "format": "binary"}}
            },
        },
    },
)
def read_content(caseId: UUID, imageId: UUID, auth: RequestAuth) -> Response:
    try:
        content = images.read_content(auth, caseId, imageId)
    except Exception as error:
        images.audit_error(auth, "XRAY_CONTENT_READ", error)
        raise
    return Response(content, media_type="image/png", headers=IMAGE_CONTENT_HEADERS)


_ANALYSIS_PATH = _PATH + "/{imageId}/analysis"


@router.get(_ANALYSIS_PATH, operation_id="readXrayAnalysis", responses=_READ_ERRORS)
def read_analysis(caseId: UUID, imageId: UUID, auth: RequestAuth) -> Analysis:
    return analysis.read_analysis(auth, caseId, imageId)


@router.post(
    _ANALYSIS_PATH,
    operation_id="processXrayAnalysis",
    responses=_errors(401, 403, 404, 409, 415, 422, 500, 503),
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": AnalysisRequest.model_json_schema()},
            },
        }
    },
)
async def process_analysis(
    caseId: UUID, imageId: UUID, request: Request, auth: RequestAuth
) -> Analysis:
    action = "XRAY_ANALYZE"
    try:
        await run_in_threadpool(auth.require, Permission.ACCOUNT)
        content_type = (
            request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        )
        if content_type != "application/json":
            raise HTTPException(415, "UNSUPPORTED_MEDIA_TYPE")
        try:
            operation = AnalysisRequest.model_validate_json(await request.body())
        except ValidationError:
            raise HTTPException(422, "VALIDATION_ERROR") from None
        if operation.intent == "retry":
            action = "XRAY_RETRY"
        return await run_in_threadpool(
            analysis.process_analysis, auth, caseId, imageId, operation.intent
        )
    except analysis.AnalysisStorageUnavailable:
        raise
    except Exception as error:
        await run_in_threadpool(images.audit_error, auth, action, error)
        raise
