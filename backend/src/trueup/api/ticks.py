import hmac
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request
from sqlalchemy import func, select

from trueup.api.responses import ApiError, ok
from trueup.db import session_factory
from trueup.engine.queue import start_tick
from trueup.models import CheckResult, Job, Notification, Tick

MAX_BIGINT = 2**63 - 1


def require_tick_token(request: Request) -> None:
    expected = "Bearer " + request.app.state.settings.tick_token.get_secret_value()
    given = request.headers.get("Authorization", "")
    if not hmac.compare_digest(given.encode(), expected.encode()):
        raise ApiError(401, "AUTH_TOKEN_INVALID", "토큰이 올바르지 않습니다")


router = APIRouter(prefix="/api/v1/ticks", dependencies=[Depends(require_tick_token)])


@router.post("")
def create_tick(request: Request):
    with session_factory().begin() as session:
        tick = start_tick(session, datetime.now(UTC))
    request.app.state.worker.start()
    return ok({"tickId": str(tick.id), "jobCount": tick.job_count}, 202)


@router.get("/{tick_id}")
def read_tick(tick_id: Annotated[int, Path(ge=1)]):
    with session_factory()() as session:
        tick = session.get(Tick, tick_id) if tick_id <= MAX_BIGINT else None
        if tick is None:
            raise ApiError(404, "TICK_NOT_FOUND", "없는 실행 기록입니다")
        remaining = session.scalar(
            select(func.count())
            .select_from(Job)
            .where(Job.tick_id == tick.id, Job.status != "done")
        )
        unknown = session.scalar(
            select(func.count())
            .select_from(CheckResult)
            .join(Job, Job.id == CheckResult.job_id)
            .where(Job.tick_id == tick.id, CheckResult.status == "unknown")
        )
        unsent = session.scalar(
            select(func.count()).select_from(Notification).where(Notification.sent_at.is_(None))
        )
    return ok(
        {
            "tickId": str(tick.id),
            "finished": tick.finished_at is not None,
            "jobCount": tick.job_count,
            "remaining": remaining,
            "unknownCount": unknown,
            "unsentAlertCount": unsent,
        }
    )
