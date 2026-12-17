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
RECENT_COMMITS = 50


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
        branch = quote(config.branch, safe="")
        commits = _get(deps, f"{repo}/commits?sha={branch}&per_page={RECENT_COMMITS}")
        head_sha = commits[0]["sha"]
        query = f"environment={quote(config.environment, safe='')}&per_page={RECENT_DEPLOYMENTS}"
        deployments = _get(deps, f"{repo}/deployments?{query}")
        if not deployments:
            return Outcome(Status.UNKNOWN, f"'{config.environment}' 배포 기록이 없음")
        deployed_sha = _latest_success(deps, repo, deployments)
        waiting_since = _oldest_undeployed_date(commits, deployed_sha)
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise _GitHubUnavailable("예상과 다른 응답") from error

    observed = f"main={head_sha[:7]} deployed={(deployed_sha or 'none')[:7]}"
    if waiting_since is None:
        return Outcome(Status.OK, "최신 커밋이 배포됨", observed=observed)
    if deps.now() - waiting_since <= timedelta(seconds=config.grace_seconds):
        return Outcome(Status.OK, "새 커밋이 배포되기를 기다리는 중", observed=observed)
    shown = deployed_sha[:7] if deployed_sha else "성공한 배포 없음"
    reason = f"최신 커밋 {head_sha[:7]}이 아직 배포되지 않음 (배포된 것: {shown})"
    return Outcome(Status.DEGRADED, reason, observed=observed)


def _oldest_undeployed_date(commits: list[dict], deployed_sha: str | None) -> datetime | None:
    """배포 안 된 커밋 중 가장 먼저 main에 들어온 것의 시각.

    최신 커밋 시각으로 재면, 배포가 깨져 있어도 새로 push할 때마다 정상으로 보인다.
    첫 번째 부모만 따라가야 방금 합친 브랜치의 옛 커밋을 오래 밀린 것으로 세지 않는다.
    """
    by_sha = {commit["sha"]: commit for commit in commits}
    current, oldest = commits[0], None
    while current is not None and current["sha"] != deployed_sha:
        oldest = datetime.fromisoformat(current["commit"]["committer"]["date"])
        parents = current["parents"]
        current = by_sha.get(parents[0]["sha"]) if parents else None
    return oldest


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
