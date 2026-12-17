from datetime import timedelta

import pytest

from factories import NOW
from fakes import make_deps, reply
from trueup.domain.status import Status
from trueup.probes.registry import run_probe
from trueup.probes.safe_http import TargetTimeout

CONFIG = {"repo": "jjssspark/OnQue", "environment": "main - onque-backend"}


def head(*commits):
    """최신 커밋이 맨 앞인 (sha, 나이, 부모들) 목록."""
    body = []
    for index, (sha, age, *parents) in enumerate(commits):
        if not parents:
            parents = [commits[index + 1][0]] if index + 1 < len(commits) else []
        date = (NOW - age).strftime("%Y-%m-%dT%H:%M:%SZ")
        body.append(
            {
                "sha": sha,
                "commit": {"committer": {"date": date}},
                "parents": [{"sha": parent} for parent in parents],
            }
        )
    return reply(body=body)


def deployments(*shas):
    return reply(body=[{"id": i, "sha": sha} for i, sha in enumerate(shas, 1)])


def states(*names):
    return reply(body=[{"state": name} for name in names])


def run(*answers, token=None):
    deps, http, _ = make_deps(*answers, token=token)
    return run_probe("deploy_lag", CONFIG, deps), http


OLDER, OLD, FRESH = timedelta(days=3), timedelta(hours=2), timedelta(minutes=30)


def test_same_commit_is_ok_and_environment_is_filtered():
    outcome, http = run(head(("aaa", OLD)), deployments("aaa"), states("success", "in_progress"))
    assert outcome.status == Status.OK
    assert "environment=main%20-%20onque-backend" in http.calls[1]["url"]
    assert "Authorization" not in http.calls[0]["headers"]


def test_old_head_not_deployed_is_degraded():
    outcome, _ = run(head(("bbb", OLD), ("aaa", OLDER)), deployments("aaa"), states("success"))
    assert outcome.status == Status.DEGRADED
    assert "bbb" in outcome.reason and "aaa" in outcome.reason


def test_head_newer_than_one_hour_is_ok():
    assert (
        run(head(("bbb", FRESH), ("aaa", OLDER)), deployments("aaa"), states("success"))[0].status
        == Status.OK
    )


def test_failed_deployment_is_not_counted():
    outcome, _ = run(
        head(("bbb", OLD), ("aaa", OLDER)),
        deployments("bbb", "aaa"),
        states("failure"),
        states("success"),
    )
    assert outcome.status == Status.DEGRADED


def test_replaced_deployment_still_counts_as_success():
    outcome, _ = run(head(("aaa", OLD)), deployments("aaa"), states("inactive", "success"))
    assert outcome.status == Status.OK


def test_no_deployment_is_unknown():
    assert run(head(("aaa", OLD)), deployments())[0].status == Status.UNKNOWN


@pytest.mark.parametrize(
    "answer", [reply(403), reply(429), reply(404), TargetTimeout("t"), reply(body="<html>")]
)
def test_github_problem_is_unknown(answer):
    assert run(answer)[0].status == Status.UNKNOWN


def test_token_is_sent_only_when_present():
    _, http = run(reply(403), token="secret-token")
    assert http.calls[0]["headers"]["Authorization"] == "Bearer secret-token"


def test_new_push_does_not_hide_a_broken_deploy():
    commits = head(("ccc", FRESH), ("bbb", OLD), ("aaa", OLDER))
    assert run(commits, deployments("aaa"), states("success"))[0].status == Status.DEGRADED


def test_just_merged_old_branch_is_still_waiting():
    commits = head(("mmm", FRESH, "aaa", "old"), ("old", OLD, "aaa"), ("aaa", OLDER))
    assert run(commits, deployments("aaa"), states("success"))[0].status == Status.OK


def test_never_succeeded_deploy_is_degraded():
    commits = head(("bbb", FRESH), ("aaa", OLDER))
    assert run(commits, deployments("bbb"), states("failure"))[0].status == Status.DEGRADED
