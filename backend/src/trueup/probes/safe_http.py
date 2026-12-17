import ipaddress
import json as jsonlib
import socket
import ssl
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import httpcore
import httpx

USER_AGENT = "TrueUp-Monitor"
MAX_BODY_BYTES = 2 * 1024 * 1024
MAX_REDIRECTS = 5
# IPv6 주소 안에 IPv4를 숨길 수 있는 대역
_TRANSLATED_NETWORKS = [ipaddress.ip_network(n) for n in ("64:ff9b::/96", "2002::/16")]


class ProbeError(Exception):
    """검사 대상에게서 답을 받지 못함."""


class BlockedTarget(ProbeError):
    pass


class TargetTimeout(ProbeError):
    pass


class TargetUnreachable(ProbeError):
    pass


class ReplyTooLarge(ProbeError):
    pass


class TooManyRedirects(ProbeError):
    pass


@dataclass(frozen=True)
class HttpReply:
    status_code: int
    body: bytes
    elapsed_ms: int
    headers: Mapping[str, str]

    def json(self) -> Any:
        return jsonlib.loads(self.body)


def _resolve(host: str, port: int) -> list[str]:
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(info[4][0] for info in infos))


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        elif any(ip in network for network in _TRANSLATED_NETWORKS):
            return False
    return ip.is_global and not ip.is_multicast


class _DeadlineStream(httpcore.NetworkStream):
    """읽을 때마다 제한 시간이 새로 시작되지 않도록 전체 마감 시각을 지킨다."""

    def __init__(self, inner: httpcore.NetworkStream, deadline: float):
        self._inner = inner
        self._deadline = deadline

    def _remaining(self) -> float:
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            raise httpcore.ReadTimeout("deadline")
        return remaining

    def read(self, max_bytes, timeout=None):
        return self._inner.read(max_bytes, self._remaining())

    def write(self, buffer, timeout=None):
        self._inner.write(buffer, self._remaining())

    def close(self):
        self._inner.close()

    def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        secured = self._inner.start_tls(ssl_context, server_hostname, self._remaining())
        return _DeadlineStream(secured, self._deadline)

    def get_extra_info(self, info):
        return self._inner.get_extra_info(info)


class _CheckedBackend(httpcore.NetworkBackend):
    """이름을 한 번만 풀고, 확인한 그 IP로 연결한다.

    확인과 연결에서 이름을 따로 풀면 그 사이에 DNS 답을 내부 IP로 바꿀 수 있다.
    """

    def __init__(self, allow_private: bool, deadline: float):
        self._inner = httpcore.SyncBackend()
        self._allow_private = allow_private
        self._deadline = deadline

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        try:
            addresses = _resolve(host, port)
        except (OSError, UnicodeError) as error:
            raise httpcore.ConnectError("이름을 찾을 수 없음") from error
        if not self._allow_private and not all(_is_public(a) for a in addresses):
            raise BlockedTarget("내부 주소로는 요청하지 않음")
        failure: Exception = httpcore.ConnectError("주소 없음")
        for address in addresses:
            remaining = self._deadline - time.monotonic()
            if remaining <= 0:
                raise httpcore.ConnectTimeout("deadline")
            try:
                stream = self._inner.connect_tcp(
                    address, port, remaining, local_address, socket_options
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as error:
                failure = error
                continue
            return _DeadlineStream(stream, self._deadline)
        raise failure


class SafeHttpClient:
    def __init__(self, allow_private: bool):
        self._allow_private = allow_private
        self._ssl_context = ssl.create_default_context()

    def request(
        self,
        method: str,
        url: str,
        *,
        timeout: float,
        json: Any = None,
        form: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> HttpReply:
        """timeout은 리다이렉트와 본문 읽기까지 포함한 전체 제한 시간(초)이다."""
        started = time.monotonic()
        transport = httpx.HTTPTransport(trust_env=False)
        transport._pool = httpcore.ConnectionPool(
            ssl_context=self._ssl_context,
            network_backend=_CheckedBackend(self._allow_private, started + timeout),
        )
        default_headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
        try:
            with httpx.Client(
                transport=transport, trust_env=False, timeout=timeout, headers=default_headers
            ) as client:
                request = client.build_request(method, url, json=json, data=form, headers=headers)
                return self._send(client, request, started)
        except (httpx.InvalidURL, httpx.UnsupportedProtocol) as error:
            raise BlockedTarget("http 또는 https 주소가 아님") from error
        except httpx.TimeoutException as error:
            raise TargetTimeout(f"{timeout:g}초 안에 응답이 끝나지 않음") from error
        except httpx.HTTPError as error:
            raise TargetUnreachable(f"연결 실패 ({type(error).__name__})") from error

    def _send(self, client: httpx.Client, request: httpx.Request, started: float) -> HttpReply:
        for _ in range(MAX_REDIRECTS + 1):
            if request.url.scheme not in ("http", "https") or not request.url.host:
                raise BlockedTarget("http 또는 https 주소가 아님")
            response = client.send(request, stream=True, follow_redirects=False)
            try:
                if response.next_request is not None:
                    request = response.next_request
                    continue
                return HttpReply(
                    status_code=response.status_code,
                    body=self._read(response),
                    elapsed_ms=round((time.monotonic() - started) * 1000),
                    headers=dict(response.headers),
                )
            finally:
                response.close()
        raise TooManyRedirects(f"다른 주소로 {MAX_REDIRECTS}번 넘게 넘어감")

    @staticmethod
    def _read(response: httpx.Response) -> bytes:
        body = bytearray()
        for chunk in response.iter_bytes():
            body += chunk
            if len(body) > MAX_BODY_BYTES:
                raise ReplyTooLarge("응답이 2MB를 넘음")
        return bytes(body)
