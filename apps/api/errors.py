from uuid import uuid4

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException


class Failure(BaseModel):
    code: str
    detail: str
    request_id: str
    fields: list[str]


codes = {
    400: "invalid_request",
    401: "authentication_required",
    403: "access_denied",
    404: "not_found",
    409: "conflict",
    412: "stale_version",
    413: "too_large",
    422: "validation_failed",
    503: "unavailable",
}
responses = {422: {"model": Failure}, "default": {"model": Failure}}


def register(app):
    @app.middleware("http")
    async def correlation(request: Request, call_next):
        request.state.request_id = uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Cache-Control"] = "no-store"
        return response

    def failure(request, status, detail, fields, headers=None):
        data = Failure(
            code=codes.get(status, "request_failed"),
            detail=detail,
            fields=fields,
            request_id=request.state.request_id,
        )
        return JSONResponse(data.model_dump(), status_code=status, headers=headers)

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        return failure(request, exc.status_code, str(exc.detail), [], exc.headers)

    @app.exception_handler(RequestValidationError)
    async def validation(request, exc):
        fields = [
            ".".join(str(x) for x in issue["loc"][:3]) for issue in exc.errors()[:20]
        ]
        return failure(request, 422, "Проверьте заполненные поля", fields)
