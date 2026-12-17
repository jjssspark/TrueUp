import pytest

from fakes import make_deps, reply
from trueup.domain.status import Status
from trueup.probes.registry import run_probe
from trueup.probes.safe_http import BlockedTarget, TargetTimeout, TargetUnreachable

URL = "https://example.com"


def run(*answers, **config):
    deps, http, sleeps = make_deps(*answers)
    return run_probe("http", {"url": URL, **config}, deps), http, sleeps


def test_fast_200_is_ok():
    outcome, http, _ = run(reply(ms=200))
    assert (outcome.status, outcome.latency_ms, outcome.wake_ms) == (Status.OK, 200, None)
    assert len(http.calls) == 1


def test_cold_start_is_measured_again():
    outcome, _, _ = run(reply(ms=51000), reply(ms=300))
    assert (outcome.status, outcome.wake_ms, outcome.latency_ms) == (Status.OK, 51000, 300)


def test_still_slow_after_wake_is_degraded():
    outcome, _, _ = run(reply(ms=51000), reply(ms=12000))
    assert outcome.status == Status.DEGRADED


def test_slow_ms_is_configurable():
    assert run(reply(ms=3000), slow_ms=2000)[0].status == Status.DEGRADED


@pytest.mark.parametrize("failure", [reply(503), TargetTimeout("t"), TargetUnreachable("u")])
def test_temporary_failure_retries_once_after_10_seconds(failure):
    outcome, http, sleeps = run(failure, reply())
    assert outcome.status == Status.OK
    assert sleeps == [10]
    assert len(http.calls) == 2


def test_two_failures_are_down():
    outcome, http, _ = run(TargetTimeout("90초 안에 응답이 끝나지 않음"), reply(503))
    assert (outcome.status, outcome.http_status) == (Status.DOWN, 503)
    assert len(http.calls) == 2


def test_404_is_down_without_retry():
    outcome, http, sleeps = run(reply(404))
    assert (outcome.status, outcome.http_status, sleeps) == (Status.DOWN, 404, [])
    assert "404" in outcome.reason


def test_429_is_unknown():
    assert run(reply(429))[0].status == Status.UNKNOWN


def test_missing_text_is_down():
    assert run(reply(body="<h1>다른 화면</h1>"), must_contain="Zoner")[0].status == Status.DOWN
    assert run(reply(body="<h1>Zoner</h1>"), must_contain="Zoner")[0].status == Status.OK


def test_blocked_target_is_unknown():
    assert run(BlockedTarget("내부 주소"))[0].status == Status.UNKNOWN


def test_worst_case_stays_under_240_seconds():
    _, http, sleeps = run(reply(ms=90000), reply(503), reply(503))
    assert sum(call["timeout"] for call in http.calls) + sum(sleeps) == 160
