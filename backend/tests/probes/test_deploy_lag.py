from datetime import timedelta

import pytest

from factories import NOW
from fakes import make_deps, reply
from trueup.domain.status import Status
from trueup.probes.registry import run_probe
from trueup.probes.safe_http import TargetTimeout

CONFIG = {"repo": "jjssspark/OnQue", "environment": "main - onque-backend"}


def head(sha, age):
    date = (NOW - age).strftime("%Y-%m-%dT%H:%M:%SZ")
    return reply(body={"sha": sha, "commit": {"committer": {"date": date}}})


def deployments(*shas):
    return reply(body=[{"id": i, "sha": sha} for i, sha in enumerate(shas, 1)])


def states(*names):
    return reply(body=[{"state": name} for name in names])


def run(*answers, token=None):
    deps, http, _ = make_deps(*answers, token=token)
    return run_probe("deploy_lag", CONFIG, deps), http


OLD, FRESH = timedelta(hours=2), timedelta(minutes=30)


def test_same_commit_is_ok_and_environment_is_filtered():
    outcome, http = run(head("aaa", OLD), deployments("aaa"), states("success", "in_progress"))
    assert outcome.status == Status.OK
    assert "environment=main%20-%20onque-backend" in http.calls[1]["url"]
    assert "Authorization" not in http.calls[0]["headers"]


def test_old_head_not_deployed_is_degraded():
    outcome, _ = run(head("bbb", OLD), deployments("aaa"), states("success"))
    assert outcome.status == Status.DEGRADED
    assert "bbb" in outcome.reason and "aaa" in outcome.reason


def test_head_newer_than_one_hour_is_ok():
    assert run(head("bbb", FRESH), deployments("aaa"), states("success"))[0].status == Status.OK


def test_failed_deployment_is_not_counted():
    outcome, _ = run(
        head("bbb", OLD), deployments("bbb", "aaa"), states("failure"), states("success")
    )
    assert outcome.status == Status.DEGRADED


def test_replaced_deployment_still_counts_as_success():
    outcome, _ = run(head("aaa", OLD), deployments("aaa"), states("inactive", "success"))
    assert outcome.status == Status.OK


def test_no_deployment_is_unknown():
    assert run(head("aaa", OLD), deployments())[0].status == Status.UNKNOWN


@pytest.mark.parametrize(
    "answer", [reply(403), reply(429), reply(404), TargetTimeout("t"), reply(body="<html>")]
)
def test_github_problem_is_unknown(answer):
    assert run(answer)[0].status == Status.UNKNOWN


def test_token_is_sent_only_when_present():
    _, http = run(reply(403), token="secret-token")
    assert http.calls[0]["headers"]["Authorization"] == "Bearer secret-token"
