from dataclasses import replace

from pydantic import Field

from trueup.domain.status import Outcome, Status
from trueup.probes.base import ProbeConfig, ProbeDeps
from trueup.probes.safe_http import HttpReply, ProbeError, TargetTimeout, TargetUnreachable

WAKE_TIMEOUT = 90
MEASURE_TIMEOUT = 30
RETRY_DELAY = 10
COLD_START_MS = 10_000


class HttpConfig(ProbeConfig):
    url: str
    expected_status: int = 200
    must_contain: str | None = None
    slow_ms: int = Field(default=10_000, gt=0)


def probe_http(config: HttpConfig, deps: ProbeDeps) -> Outcome:
    wake_ms = None
    answer = _get(config, deps, WAKE_TIMEOUT)
    if _is_cold_start(answer):
        wake_ms = answer.elapsed_ms
        answer = _get(config, deps, MEASURE_TIMEOUT)
    if _is_temporary_failure(answer):
        deps.sleep(RETRY_DELAY)
        answer = _get(config, deps, MEASURE_TIMEOUT)
    return replace(_judge(config, answer), wake_ms=wake_ms)


def _get(config: HttpConfig, deps: ProbeDeps, timeout: float) -> HttpReply | ProbeError:
    try:
        return deps.http.request("GET", config.url, timeout=timeout)
    except ProbeError as error:
        return error


def _is_cold_start(answer: HttpReply | ProbeError) -> bool:
    return (
        isinstance(answer, HttpReply)
        and answer.status_code < 500
        and answer.elapsed_ms > COLD_START_MS
    )


def _is_temporary_failure(answer: HttpReply | ProbeError) -> bool:
    if isinstance(answer, HttpReply):
        return answer.status_code >= 500
    return isinstance(answer, TargetTimeout | TargetUnreachable)


def _judge(config: HttpConfig, answer: HttpReply | ProbeError) -> Outcome:
    if isinstance(answer, ProbeError):
        raise answer
    outcome = Outcome(
        Status.OK,
        "기준을 모두 통과",
        latency_ms=answer.elapsed_ms,
        http_status=answer.status_code,
    )
    if answer.status_code == 429:
        return replace(outcome, status=Status.UNKNOWN, reason="요청 한도에 걸림 (429)")
    if answer.status_code != config.expected_status:
        reason = f"상태 코드가 {answer.status_code} (기준: {config.expected_status})"
        return replace(outcome, status=Status.DOWN, reason=reason)
    if config.must_contain and config.must_contain not in answer.body.decode(errors="replace"):
        reason = f"화면에 '{config.must_contain}' 글자가 없음"
        return replace(outcome, status=Status.DOWN, reason=reason)
    if answer.elapsed_ms > config.slow_ms:
        reason = f"응답이 {answer.elapsed_ms / 1000:.1f}초 걸림 (기준: {config.slow_ms / 1000:g}초)"
        return replace(outcome, status=Status.DEGRADED, reason=reason)
    return outcome
