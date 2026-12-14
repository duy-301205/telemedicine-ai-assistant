import re
from uuid import UUID

from fastapi import APIRouter, Request, Response
from fastapi.concurrency import contextmanager_in_threadpool, run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect

from app.modules.authentication.router import RequestAuth, _errors
from app.modules.cases.router import Document
from app.modules.documents import service
from app.modules.documents.storage import MAX_PDF_BYTES, PrivateStorage
from app.modules.documents.validation import upload_headers, validate_pdf

router = APIRouter(prefix="/api/medical-record/cases")
_BINARY_PDF = {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}
_RANGE_RE = re.compile(r"^bytes=([0-9]*)-([0-9]*)$", re.IGNORECASE)


def _parse_byte_range(header: str, size_bytes: int) -> tuple[int, int] | None:
    if size_bytes <= 0:
        return None
    match = _RANGE_RE.fullmatch(header.strip())
    if match is None:
        return None
    raw_start, raw_end = match.groups()
    if not raw_start and not raw_end:
        return None
    if not raw_start:
        suffix = int(raw_end)
        if suffix <= 0:
            return None
        start = max(0, size_bytes - suffix)
        return start, size_bytes - 1
    start = int(raw_start)
    if start >= size_bytes:
        return None
    if not raw_end:
        return start, size_bytes - 1
    end = int(raw_end)
    if end < start:
        return None
    return start, min(end, size_bytes - 1)


@router.post(
    "/{caseId}/documents",
    operation_id="uploadDocument",
    status_code=201,
    response_model=Document,
    responses={
        **_errors(400, 401, 403, 404, 409, 413, 415, 422, 500, 503),
        201: {
            "headers": {
                "Location": {"schema": {"type": "string", "format": "uri-reference"}}
            }
        },
    },
    openapi_extra={
        "requestBody": {"required": True, "content": _BINARY_PDF},
        "parameters": [
            {
                "name": "X-Original-Filename",
                "in": "header",
                "required": True,
                "schema": {"type": "string", "minLength": 1, "maxLength": 3060},
            }
        ],
    },
)
async def upload_document(
    caseId: UUID, request: Request, response: Response, auth: RequestAuth
):
    await run_in_threadpool(service.require_upload_access, auth, caseId)
    filename = upload_headers(request.headers)
    storage = await run_in_threadpool(PrivateStorage.from_environment)
    async with contextmanager_in_threadpool(storage.stage()) as stage:
        size = 0
        try:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_PDF_BYTES:
                    raise HTTPException(413, detail="PDF_TOO_LARGE")
                if chunk:
                    await run_in_threadpool(storage.append, stage, chunk)
        except ClientDisconnect:
            raise HTTPException(400, detail="VALIDATION_ERROR") from None
        content = await run_in_threadpool(storage.staged_bytes, stage)
        pdf = await run_in_threadpool(validate_pdf, content)
        document = await run_in_threadpool(
            service.save_upload, auth, caseId, filename, storage, stage, pdf
        )
    response.headers["Location"] = (
        f"/api/medical-record/cases/{caseId}/documents/{document['id']}/content"
    )
    return document


@router.get(
    "/{caseId}/documents/{documentId}/content",
    operation_id="readDocumentContent",
    response_class=Response,
    responses={
        **_errors(401, 403, 404, 422, 500, 503),
        200: {
            "content": _BINARY_PDF,
            "headers": {
                "X-Content-Type-Options": {
                    "schema": {"type": "string", "enum": ["nosniff"]}
                }
            },
        },
    },
)
def read_document_content(
    caseId: UUID, documentId: UUID, request: Request, auth: RequestAuth
):
    range_header = request.headers.get("range")
    if range_header is None:
        content = service.read_content(auth, caseId, documentId)
        return Response(
            content,
            media_type="application/pdf",
            headers={
                "X-Content-Type-Options": "nosniff",
                "Accept-Ranges": "bytes",
                "Content-Length": str(len(content)),
                "Content-Disposition": "inline",
                "Cache-Control": "no-store",
            },
        )
    document = service.require_document(auth, caseId, documentId)
    size_bytes = document["size_bytes"]
    parsed = _parse_byte_range(range_header, size_bytes)
    if parsed is None:
        return Response(
            status_code=416,
            headers={
                "Content-Range": f"bytes */{size_bytes}",
                "Accept-Ranges": "bytes",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )
    start, end = parsed
    chunk = service.read_content_range(auth, document, start, end)
    return Response(
        chunk,
        status_code=206,
        media_type="application/pdf",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Accept-Ranges": "bytes",
            "Content-Range": f"bytes {start}-{end}/{size_bytes}",
            "Content-Length": str(len(chunk)),
            "Content-Disposition": "inline",
            "Cache-Control": "no-store",
        },
    )
