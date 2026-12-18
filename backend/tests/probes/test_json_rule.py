import pytest
from pydantic import ValidationError

from fakes import make_deps, reply
from trueup.domain.status import Status
from trueup.probes.registry import parse_config, run_probe
from trueup.probes.safe_http import TargetTimeout

CONFIG = {
    "url": "https://example.com/api/generate-plan",
    "json": {"destination": "부산"},
    "slow_ms": 30000,
    "rules": [
        {"path": "planContent", "op": "not_empty", "on_fail": "down"},
        {"path": "narrationDegraded", "op": "eq", "value": False, "on_fail": "degraded"},
    ],
}
GOOD = {"planContent": [1], "narrationDegraded": False}


def run(*answers):
    deps, http, sleeps = make_deps(*answers)
    return run_probe("json_rule", CONFIG, deps), http, sleeps


def test_good_answer_is_ok_and_body_is_sent():
    outcome, http, _ = run(reply(body=GOOD, ms=9000))
    assert (outcome.status, outcome.latency_ms) == (Status.OK, 9000)
    assert http.calls[0]["json"] == {"destination": "부산"}
    assert (http.calls[0]["method"], http.calls[0]["timeout"]) == ("POST", 60)


def test_degraded_flag_is_degraded():
    outcome, _, _ = run(reply(body={**GOOD, "narrationDegraded": True}))
    assert outcome.status == Status.DEGRADED
    assert "narrationDegraded" in outcome.reason


def test_slow_answer_is_degraded():
    assert run(reply(body=GOOD, ms=31000))[0].status == Status.DEGRADED


def test_429_is_unknown():
    assert run(reply(429))[0].status == Status.UNKNOWN


@pytest.mark.parametrize("answer", [reply(500), TargetTimeout("60초 안에 응답이 끝나지 않음")])
def test_failure_is_down_without_retry(answer):
    outcome, http, sleeps = run(answer)
    assert (outcome.status, len(http.calls), sleeps) == (Status.DOWN, 1, [])


@pytest.mark.parametrize("body", ["<html></html>", "", "[" * 100_000])
def test_200_with_broken_body_is_down(body):
    assert run(reply(body=body))[0].status == Status.DOWN


@pytest.mark.parametrize(
    "broken",
    [
        {"rules": []},
        {"form": {"a": "b"}},
        {"rules": [{"path": "a", "op": "gte", "value": "many", "on_fail": "down"}]},
        {"typo": 1},
        {"timeout": 500},
    ],
)
def test_wrong_config_is_rejected(broken):
    with pytest.raises(ValidationError):
        parse_config("json_rule", {**CONFIG, **broken})


def test_slow_answer_does_not_blame_a_rule_that_passed():
    rules = [{"path": "plan", "op": "not_empty", "on_fail": "down"}]
    deps, *_ = make_deps(reply(body={"plan": "1일차"}, ms=35_000))
    outcome = run_probe("json_rule", {**CONFIG, "rules": rules}, deps)
    assert outcome.status == Status.DEGRADED and "35.0초" in outcome.reason
    assert outcome.observed is None
