import logging
from datetime import datetime
from typing import Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from trueup.models import Notification

logger = logging.getLogger(__name__)
# 이 라이브러리들은 요청 주소를 로그로 남기는데, 디스코드 주소는 그 자체가 비밀값이다
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)

MAX_CONTENT = 2000
BATCH = 20


class DeliveryFailed(Exception):
    pass


class Sender(Protocol):
    def send(self, message: str) -> None: ...


class DiscordSender:
    def __init__(self, webhook_url: str):
        self._webhook_url = webhook_url

    def send(self, message: str) -> None:
        payload = {"content": message[:MAX_CONTENT], "allowed_mentions": {"parse": []}}
        try:
            response = httpx.post(self._webhook_url, json=payload, timeout=10, trust_env=False)
        except (httpx.HTTPError, httpx.InvalidURL) as error:
            raise DeliveryFailed(type(error).__name__) from None
        if not response.is_success:
            raise DeliveryFailed(f"상태 코드 {response.status_code}")


def send_pending(session: Session, sender: Sender | None, now: datetime) -> int:
    pending = session.scalars(
        select(Notification)
        .where(Notification.sent_at.is_(None))
        .order_by(Notification.id)
        .limit(BATCH)
    ).all()
    if pending and sender is None:
        logger.warning("디스코드 주소가 없어 알림을 보내지 못함", extra={"event": "alert.skipped"})
        return 0
    sent = 0
    for notification in pending:
        try:
            sender.send(notification.message)
        except DeliveryFailed as error:
            notification.failure_count += 1
            session.commit()
            logger.warning("알림 전송 실패: %s", error, extra={"event": "alert.send.failed"})
            break
        notification.sent_at = now
        # 하나씩 저장해야 중간에 실패해도 이미 보낸 알림을 다시 보내지 않는다
        session.commit()
        sent += 1
    return sent
