from typing import Any

from fastapi.responses import JSONResponse

from trueup.logging import trace_id


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def ok(data: Any, status: int = 200) -> JSONResponse:
    return JSONResponse({"success": True, "data": data, "error": None}, status)


def fail(status: int, code: str, message: str) -> JSONResponse:
    error = {"code": code, "message": message, "field": None, "traceId": trace_id.get()}
    return JSONResponse({"success": False, "data": None, "error": error}, status)
