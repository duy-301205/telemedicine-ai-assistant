from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from app.modules.readiness.service import NOT_READY, READY, read_status

router = APIRouter()
CACHE_CONTROL = "no-store"


def describe_response(description: str, payload: dict[str, str]) -> dict:
    return {
        "description": description,
        "headers": {
            "Cache-Control": {
                "required": True,
                "schema": {"type": "string", "const": CACHE_CONTROL},
            }
        },
        "content": {
            "application/json": {
                "schema": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": list(payload),
                    "properties": {
                        key: {"const": value} for key, value in payload.items()
                    },
                },
                "example": payload,
            }
        },
    }


@router.get(
    "/api/health/ready",
    operation_id="checkReadiness",
    summary="Kiểm tra khả năng truy vấn PostgreSQL",
    responses={
        200: describe_response("Truy vấn kiểm tra thành công", READY),
        503: describe_response(
            "Không thể kết nối hoặc thực thi truy vấn kiểm tra", NOT_READY
        ),
    },
)
def check_readiness(request: Request) -> JSONResponse:
    payload = read_status(request.app.state.database_engine)
    return JSONResponse(
        content=payload,
        status_code=200 if payload["status"] == READY["status"] else 503,
        headers={"Cache-Control": CACHE_CONTROL},
    )


@router.head(
    "/api/health/ready",
    include_in_schema=False,
)
def check_readiness_head(request: Request) -> Response:
    payload = read_status(request.app.state.database_engine)
    return Response(
        status_code=200 if payload["status"] == READY["status"] else 503,
        media_type="application/json",
        headers={"Cache-Control": CACHE_CONTROL},
    )
