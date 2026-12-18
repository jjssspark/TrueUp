import logging
import time
import uuid
from datetime import UTC, datetime

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from sqlalchemy import text
from starlette.exceptions import HTTPException

from trueup.api import status, ticks
from trueup.api.responses import ApiError, fail, ok
from trueup.config import Settings, get_settings
from trueup.db import session_factory
from trueup.engine.worker import Worker
from trueup.logging import trace_id
from trueup.notify.discord import DiscordSender
from trueup.notify.web import Refresher, WebRefresher
from trueup.probes.registry import ProbeDeps
from trueup.probes.safe_http import SafeHttpClient

logger = logging.getLogger(__name__)


def build_worker(settings: Settings) -> Worker:
    webhook, token = settings.discord_webhook_url, settings.github_token
    deps = ProbeDeps(
        http=SafeHttpClient(settings.allow_private_targets),
        sleep=time.sleep,
        now=lambda: datetime.now(UTC),
        github_token=token.get_secret_value() if token else None,
    )
    sender = DiscordSender(webhook.get_secret_value()) if webhook else None
    return Worker(session_factory(), deps, sender, refresher=build_refresher(settings))


def build_refresher(settings: Settings) -> Refresher | None:
    if settings.web_url is None or settings.web_token is None:
        return None
    return WebRefresher(settings.web_url, settings.web_token.get_secret_value())


def create_app(settings: Settings | None = None, worker: Worker | None = None) -> FastAPI:
    settings = settings or get_settings()
    is_production = settings.environment == "production"
    app = FastAPI(title="TrueUp", openapi_url=None if is_production else "/openapi.json")
    app.state.settings = settings
    app.state.worker = worker or build_worker(settings)
    app.include_router(ticks.router)
    app.include_router(status.router)
    app.add_api_route("/health", lambda: ok({"status": "ok"}), methods=["GET", "HEAD"])
    app.add_api_route("/ready", _ready, methods=["GET"])
    app.middleware("http")(_trace_and_log)
    app.add_exception_handler(ApiError, lambda _, e: fail(e.status, e.code, e.message))
    app.add_exception_handler(HTTPException, _http_error)
    app.add_exception_handler(
        RequestValidationError,
        lambda *_: fail(400, "VALIDATION_FAILED", "입력값을 확인해주세요"),
    )
    return app


def _ready():
    try:
        with session_factory()() as session:
            session.execute(text("SELECT 1"))
    except Exception:
        logger.exception("DB 연결 확인 실패", extra={"event": "ready.failed"})
        return fail(503, "DATABASE_UNAVAILABLE", "DB에 연결할 수 없습니다")
    return ok({"status": "ready"})


def _http_error(_: Request, error: HTTPException):
    code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(error.status_code, "REQUEST_FAILED")
    return fail(error.status_code, code, "요청을 처리할 수 없습니다")


async def _trace_and_log(request: Request, call_next):
    current = uuid.uuid4().hex
    token = trace_id.set(current)
    started = time.monotonic()
    try:
        try:
            response = await call_next(request)
        except Exception:
            logger.exception("처리하지 못한 오류", extra={"event": "request.crashed"})
            response = fail(500, "INTERNAL_ERROR", "서버 오류가 발생했습니다")
        response.headers["X-Request-Id"] = current
        logger.info(
            "요청 처리",
            extra={
                "event": "request.finished",
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "durationMs": round((time.monotonic() - started) * 1000),
            },
        )
        return response
    finally:
        trace_id.reset(token)
