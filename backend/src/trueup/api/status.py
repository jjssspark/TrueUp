from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Request

from trueup.api.auth import require_bearer
from trueup.api.responses import ok
from trueup.db import session_factory
from trueup.queries.status import read_status


def require_web_token(request: Request) -> None:
    # 아무나 부르면 잠들어야 할 서버와 DB가 계속 깨어 있어 무료 한도를 넘길 수 있다
    require_bearer(request, request.app.state.settings.web_token)


router = APIRouter(prefix="/api/v1/status", dependencies=[Depends(require_web_token)])


@router.get("")
def get_status():
    with session_factory()() as session:
        return ok(read_status(session, datetime.now(UTC)))
