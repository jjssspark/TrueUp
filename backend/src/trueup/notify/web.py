import logging
from typing import Protocol

import httpx

logger = logging.getLogger(__name__)
TIMEOUT = 10


class Refresher(Protocol):
    def refresh(self) -> None: ...


class WebRefresher:
    """미리 만들어 둔 공개 화면을 새로 만들게 한다. 실패해도 검사는 성공한 것이다."""

    def __init__(self, web_url: str, token: str):
        self._web_url = web_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"}

    def refresh(self) -> None:
        try:
            with httpx.Client(timeout=TIMEOUT, trust_env=False) as client:
                client.post(
                    f"{self._web_url}/api/revalidate", headers=self._headers
                ).raise_for_status()
                # 갱신 요청은 "오래됐다"는 표시만 한다. 한 번 열어야 새 화면이 만들어지고,
                # 그래야 다음 방문자가 옛 화면을 보지 않는다
                client.get(f"{self._web_url}/").raise_for_status()
        except httpx.HTTPStatusError as error:
            self._warn(f"상태 코드 {error.response.status_code}")
        except (httpx.HTTPError, httpx.InvalidURL) as error:
            self._warn(type(error).__name__)

    def _warn(self, reason: str) -> None:
        logger.warning("화면 갱신 실패: %s", reason, extra={"event": "web.refresh.failed"})
