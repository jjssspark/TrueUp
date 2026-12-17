import json
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from trueup.domain.rules import Rule
from trueup.domain.schedule import TOLERANCE, latest_slot
from trueup.domain.status import Status
from trueup.models import Check, CheckResult, Incident, Job, Service, Tick
from trueup.probes.registry import parse_config

# 화면은 24칸을 그린다. 이번 시간 검사가 아직 안 왔을 때를 위해 한 칸 더 준다
WINDOW = timedelta(hours=25)
UNKNOWN_STREAK = 3


def read_status(session: Session, now: datetime) -> dict[str, Any]:
    """공개해도 되는 값만 고른다. 검사 설정 원문은 넣지 않는다."""
    rows = session.execute(
        select(Check, Service)
        .join(Service, Service.id == Check.service_id)
        .where(Check.is_enabled)
        .order_by(Service.id, Check.id)
    ).all()
    ids = [check.id for check, _ in rows]
    recent = _recent_results(session, ids)
    points = _points(session, ids, now)
    incidents = _open_incidents(session, ids)
    services: dict[int, dict[str, Any]] = {}
    for check, service in rows:
        view = services.setdefault(
            service.id, {"slug": service.slug, "name": service.name, "checks": []}
        )
        results = recent[check.id]
        incident = incidents.get(check.id)
        view["checks"].append(
            {
                "slug": check.slug,
                "name": check.name,
                "kind": check.kind,
                "intervalSeconds": check.interval_seconds,
                "latest": _latest(check, results[0]) if results else None,
                "isUnknownStreak": len(results) == UNKNOWN_STREAK
                and all(r.status == Status.UNKNOWN for r in results),
                "points": points[check.id],
                "incident": _incident(session, check, incident) if incident else None,
            }
        )
    started = session.scalar(select(func.min(Tick.created_at)))
    last_checked = max((r[0].created_at for r in recent.values() if r), default=None)
    return {
        "generatedAt": _iso(now),
        "currentSlotAt": _iso(latest_slot(now.astimezone(UTC))),
        "startedSlotAt": _iso(_slot(started) if started else None),
        "lastCheckedAt": _iso(last_checked),
        "lastRun": _last_run(session),
        "services": list(services.values()),
    }


def _recent_results(session: Session, ids: list[int]) -> dict[int, list[CheckResult]]:
    newest_first = (CheckResult.created_at.desc(), CheckResult.id.desc())
    rank = func.row_number().over(partition_by=CheckResult.check_id, order_by=newest_first)
    ranked = select(CheckResult, rank.label("rank")).where(CheckResult.check_id.in_(ids)).subquery()
    result = aliased(CheckResult, ranked)
    found = defaultdict(list)
    for row in session.scalars(
        select(result).where(ranked.c.rank <= UNKNOWN_STREAK).order_by(ranked.c.rank)
    ):
        found[row.check_id].append(row)
    return found


def _points(session: Session, ids: list[int], now: datetime) -> dict[int, list[dict[str, Any]]]:
    rows = session.execute(
        select(CheckResult, Tick.created_at)
        .join(Job, Job.id == CheckResult.job_id)
        .join(Tick, Tick.id == Job.tick_id)
        .where(CheckResult.check_id.in_(ids), Tick.created_at >= now - WINDOW)
        .order_by(CheckResult.created_at, CheckResult.id)
    )
    by_slot: dict[int, dict[datetime, dict[str, Any]]] = defaultdict(dict)
    for result, tick_at in rows:
        # 결과 시각으로 칸을 정하면 오래 걸린 검사가 다음 시간으로 넘어간다
        slot = _slot(tick_at)
        by_slot[result.check_id][slot] = {
            "slotAt": _iso(slot),
            "status": result.status,
            "latencyMs": result.latency_ms,
            "wakeMs": result.wake_ms,
            "checkedAt": _iso(result.created_at),
        }
    return defaultdict(
        list, {key: [slots[at] for at in sorted(slots)] for key, slots in by_slot.items()}
    )


def _slot(tick_at: datetime) -> datetime:
    return latest_slot(tick_at.astimezone(UTC) + TOLERANCE)


def _open_incidents(session: Session, ids: list[int]) -> dict[int, Incident]:
    found = session.scalars(
        select(Incident).where(Incident.check_id.in_(ids), Incident.closed_at.is_(None))
    )
    return {incident.check_id: incident for incident in found}


def _incident(session: Session, check: Check, incident: Incident) -> dict[str, Any]:
    result = session.scalar(
        select(CheckResult)
        .where(
            CheckResult.check_id == check.id,
            CheckResult.status.in_([Status.DEGRADED, Status.DOWN]),
        )
        .order_by(CheckResult.created_at.desc(), CheckResult.id.desc())
        .limit(1)
    )
    return {
        "severity": incident.severity,
        "openedAt": _iso(incident.opened_at),
        "reason": result.reason if result else "",
        "evidence": _evidence(check, result) if result else None,
    }


def _evidence(check: Check, result: CheckResult) -> dict[str, str] | None:
    try:
        config = parse_config(check.kind, check.config)
    except ValidationError:
        return None
    if check.kind == "http" and result.http_status not in (None, config.expected_status):
        return {
            "name": "status_code",
            "expected": str(config.expected_status),
            "actual": str(result.http_status),
        }
    if check.kind == "json_rule" and result.observed:
        for rule in config.rules:
            if result.observed.startswith(f"{rule.path}="):
                actual = result.observed.removeprefix(f"{rule.path}=")
                return {"name": rule.path, "expected": _expected(rule), "actual": actual}
    return None


def _expected(rule: Rule) -> str:
    value = json.dumps(rule.value, ensure_ascii=False)
    return {
        "eq": value,
        "ne": f"{value} 아님",
        "gte": f"{value} 이상",
        "lte": f"{value} 이하",
        "not_empty": "비어 있지 않음",
        "exists": "있음",
    }[rule.op]


def _latest(check: Check, result: CheckResult) -> dict[str, Any]:
    return {
        "status": result.status,
        "reason": result.reason,
        "latencyMs": result.latency_ms,
        "wakeMs": result.wake_ms,
        "httpStatus": result.http_status,
        "isDeployPending": _is_deploy_pending(check, result),
        "checkedAt": _iso(result.created_at),
    }


def _is_deploy_pending(check: Check, result: CheckResult) -> bool:
    """정상이지만 최신 커밋은 아직 배포 전. observed는 "main=abc deployed=def" 모양이다."""
    if check.kind != "deploy_lag" or result.status != Status.OK or not result.observed:
        return False
    head, _, deployed = result.observed.partition(" deployed=")
    return head.removeprefix("main=") != deployed


def _last_run(session: Session) -> dict[str, Any] | None:
    tick = session.scalar(
        select(Tick)
        .where(Tick.finished_at.is_not(None), Tick.job_count > 0)
        .order_by(Tick.created_at.desc(), Tick.id.desc())
        .limit(1)
    )
    if tick is None:
        return None
    return {
        "startedAt": _iso(tick.created_at),
        "finishedAt": _iso(tick.finished_at),
        "jobCount": tick.job_count,
    }


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
