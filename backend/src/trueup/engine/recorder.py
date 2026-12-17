from datetime import datetime, timedelta

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session

from trueup.domain.incidents import IncidentAction, decide, threshold_for
from trueup.domain.status import Outcome, Status
from trueup.engine.queue import ClaimedJob, finish_job
from trueup.models import Check, CheckResult, Incident, Job, Notification, Service, Tick

RETENTION = timedelta(days=90)
_SEVERITY_NAME = {Status.DOWN: "고장", Status.DEGRADED: "주의"}


def record(session: Session, claimed: ClaimedJob, outcome: Outcome, now: datetime) -> bool:
    """결과, 장애, 알림을 한 트랜잭션에 담는다. 점유를 잃었으면 아무것도 저장하지 않는다."""
    if not finish_job(session, claimed, now):
        return False
    reason = _storable(outcome.reason)
    session.add(
        CheckResult(
            job_id=claimed.job_id,
            check_id=claimed.check_id,
            status=outcome.status,
            reason=reason,
            latency_ms=outcome.latency_ms,
            wake_ms=outcome.wake_ms,
            http_status=outcome.http_status,
            observed=None if outcome.observed is None else _storable(outcome.observed)[:200],
            created_at=now,
        )
    )
    session.flush()
    if outcome.status != Status.UNKNOWN:
        _update_incident(session, claimed.check_id, reason, now)
    return True


def _update_incident(session: Session, check_id: int, reason: str, now: datetime) -> None:
    check = session.get_one(Check, check_id)
    incident = session.scalar(
        select(Incident).where(Incident.check_id == check_id, Incident.closed_at.is_(None))
    )
    threshold = threshold_for(check.interval_seconds)
    recent = session.scalars(
        select(CheckResult.status)
        .where(CheckResult.check_id == check_id, CheckResult.status != Status.UNKNOWN)
        .order_by(CheckResult.created_at.desc(), CheckResult.id.desc())
        .limit(threshold)
    )
    action = decide(
        Status(incident.severity) if incident else None, [Status(s) for s in recent], threshold
    )
    if action is None:
        return
    if incident is None:
        incident = Incident(check_id=check_id, severity=action.severity, opened_at=now)
        session.add(incident)
    elif action.kind == "worsened":
        incident.severity = action.severity
    else:
        incident.closed_at = now
    session.flush()
    service = session.get_one(Service, check.service_id)
    message = _message(action, f"{service.name} / {check.name}", reason, now - incident.opened_at)
    session.add(Notification(incident_id=incident.id, kind=action.kind, message=message))
    session.flush()


def _message(action: IncidentAction, target: str, reason: str, lasted: timedelta) -> str:
    if action.kind == "closed":
        return f"[복구] {target}\n약 {max(1, round(lasted.total_seconds() / 60))}분 만에 정상"
    prefix = "더 나빠짐: " if action.kind == "worsened" else ""
    return f"[{prefix}{_SEVERITY_NAME[action.severity]}] {target}\n{reason}"


def _storable(value: str) -> str:
    # Postgres TEXT는 NUL 문자와 짝이 깨진 유니코드를 받지 않는다
    return value.replace("\x00", "").encode("utf-8", "replace").decode("utf-8")


def delete_old_records(session: Session, now: datetime) -> None:
    cutoff = now - RETENTION
    options = {"synchronize_session": False}
    session.execute(
        delete(CheckResult).where(CheckResult.created_at < cutoff), execution_options=options
    )
    has_result = exists().where(CheckResult.job_id == Job.id)
    session.execute(
        delete(Job).where(Job.status == "done", Job.scheduled_for < cutoff, ~has_result),
        execution_options=options,
    )
    has_job = exists().where(Job.tick_id == Tick.id)
    session.execute(
        delete(Tick).where(Tick.finished_at < cutoff, ~has_job), execution_options=options
    )
