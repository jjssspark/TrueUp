from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

from pydantic import Field

from trueup.domain.status import Outcome, Status
from trueup.probes.base import ProbeConfig, ProbeDeps
from trueup.probes.safe_http import ProbeError

GITHUB_API = "https://api.github.com"
GITHUB_TIMEOUT = 10
RECENT_DEPLOYMENTS = 10


class DeployLagConfig(ProbeConfig):
    repo: str = Field(pattern=r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$")
    environment: str
    branch: str = "main"
    grace_seconds: int = Field(default=3600, ge=0)


class _GitHubUnavailable(Exception):
    pass


def probe_deploy_lag(config: DeployLagConfig, deps: ProbeDeps) -> Outcome:
    try:
        return _compare(config, deps)
    except _GitHubUnavailable as error:
        return Outcome(Status.UNKNOWN, f"GitHub에서 확인하지 못함 ({error})")


def _compare(config: DeployLagConfig, deps: ProbeDeps) -> Outcome:
    repo = f"/repos/{config.repo}"
    try:
        head = _get(deps, f"{repo}/commits/{quote(config.branch, safe='')}")
        head_sha = head["sha"]
        head_date = datetime.fromisoformat(head["commit"]["committer"]["date"])
        query = f"environment={quote(config.environment, safe='')}&per_page={RECENT_DEPLOYMENTS}"
        deployments = _get(deps, f"{repo}/deployments?{query}")
        if not deployments:
            return Outcome(Status.UNKNOWN, f"'{config.environment}' 배포 기록이 없음")
        deployed_sha = _latest_success(deps, repo, deployments)
    except (KeyError, TypeError, ValueError) as error:
        raise _GitHubUnavailable("예상과 다른 응답") from error

    observed = f"main={head_sha[:7]} deployed={(deployed_sha or 'none')[:7]}"
    if deployed_sha == head_sha:
        return Outcome(Status.OK, "최신 커밋이 배포됨", observed=observed)
    if deps.now() - head_date <= timedelta(seconds=config.grace_seconds):
        return Outcome(Status.OK, "새 커밋이 배포되기를 기다리는 중", observed=observed)
    shown = deployed_sha[:7] if deployed_sha else "성공한 배포 없음"
    reason = f"최신 커밋 {head_sha[:7]}이 아직 배포되지 않음 (배포된 것: {shown})"
    return Outcome(Status.DEGRADED, reason, observed=observed)


def _latest_success(deps: ProbeDeps, repo: str, deployments: list[dict]) -> str | None:
    for deployment in deployments:
        statuses = _get(deps, f"{repo}/deployments/{int(deployment['id'])}/statuses")
        # 새 배포가 나오면 옛 배포는 inactive로 바뀌므로 기록 전체를 본다
        if any(status["state"] == "success" for status in statuses):
            return deployment["sha"]
    return None


def _get(deps: ProbeDeps, path: str) -> Any:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if deps.github_token:
        headers["Authorization"] = f"Bearer {deps.github_token}"
    try:
        reply = deps.http.request("GET", GITHUB_API + path, timeout=GITHUB_TIMEOUT, headers=headers)
    except ProbeError as error:
        raise _GitHubUnavailable(str(error)) from error
    if reply.status_code != 200:
        raise _GitHubUnavailable(f"상태 코드 {reply.status_code}")
    return reply.json()
