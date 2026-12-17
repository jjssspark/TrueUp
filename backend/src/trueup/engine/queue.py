from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import and_, exists, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from trueup.domain.schedule import TOLERANCE, advance
from trueup.models import Check, Job, Tick

LEASE = timedelta(seconds=300)
_CLAIM_LOCK_KEY = 7_301_001


@dataclass(frozen=True)
class ClaimedJob:
    job_id: int
    check_id: int
    attempt: int


def start_tick(session: Session, now: datetime) -> Tick:
    """시간이 된 검사를 큐에 넣는다. 지난 tick이 못 끝낸 작업도 이어받는다."""
    tick = Tick(job_count=0)
    session.add(tick)
    session.flush()
    # 동시에 온 tick은 여기서 기다렸다가, 이미 미뤄진 next_run_at을 보고 건너뛴다
    due = session.scalars(
        select(Check)
        .where(Check.is_enabled, Check.next_run_at <= now + TOLERANCE)
        .order_by(Check.id)
        # 저장 중인 결과가 검사 행을 참조하므로, 참조는 막지 않는 잠금을 써야 서로 기다리지 않는다
        .with_for_update(key_share=True)
    ).all()
    # 못 끝낸 작업이 남은 검사에 또 넣으면, 짧은 장애 한 번이 "2번 연속"으로 잡힌다
    unfinished = set(session.scalars(select(Job.check_id).where(Job.status != "done")))
    for check in due:
        if check.id not in unfinished:
            session.execute(
                insert(Job)
                .values(tick_id=tick.id, check_id=check.id, scheduled_for=check.next_run_at)
                .on_conflict_do_nothing(index_elements=["check_id", "scheduled_for"])
            )
        check.next_run_at = advance(check.next_run_at, check.interval_seconds, now)
    session.execute(update(Job).where(Job.status != "done").values(tick_id=tick.id))
    tick.job_count = session.scalar(
        select(func.count()).select_from(Job).where(Job.tick_id == tick.id)
    )
    if tick.job_count == 0:
        tick.finished_at = now
    session.flush()
    return tick


def claim_job(session: Session, now: datetime) -> ClaimedJob | None:
    # "같은 서비스는 하나씩"은 다른 행을 보고 판단하므로 행 잠금만으로는 지킬 수 없다
    session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _CLAIM_LOCK_KEY})
    busy_job, busy_check = aliased(Job), aliased(Check)
    service_is_busy = exists(
        select(busy_job.id)
        .join(busy_check, busy_check.id == busy_job.check_id)
        .where(
            busy_check.service_id == Check.service_id,
            busy_job.status == "running",
            busy_job.lease_until > now,
        )
    )
    job = session.scalar(
        select(Job)
        .join(Check, Check.id == Job.check_id)
        .where(
            or_(Job.status == "pending", and_(Job.status == "running", Job.lease_until <= now)),
            ~service_is_busy,
        )
        .order_by(Job.scheduled_for, Job.id)
        .limit(1)
        .with_for_update(of=Job, skip_locked=True)
    )
    if job is None:
        return None
    job.status = "running"
    job.attempt += 1
    job.lease_until = now + LEASE
    session.flush()
    return ClaimedJob(job.id, job.check_id, job.attempt)


def finish_job(session: Session, claimed: ClaimedJob, now: datetime) -> bool:
    """점유를 잃은 뒤 늦게 끝난 워커라면 False."""
    result = session.execute(
        update(Job)
        .where(Job.id == claimed.job_id, Job.status == "running", Job.attempt == claimed.attempt)
        .values(status="done", lease_until=None, updated_at=now)
    )
    return result.rowcount == 1


def finish_tick_if_done(session: Session, now: datetime) -> bool:
    unfinished = exists().where(Job.tick_id == Tick.id, Job.status != "done")
    result = session.execute(
        update(Tick)
        .where(Tick.finished_at.is_(None), ~unfinished)
        .values(finished_at=now)
        .execution_options(synchronize_session=False)
    )
    return result.rowcount > 0
