import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from sqlalchemy import func, select

from factories import NOW, make_check, make_service
from trueup.engine.queue import claim_job, finish_job, finish_tick_if_done, start_tick
from trueup.models import Check, CheckResult, Job, Tick

HOUR = timedelta(hours=1)
AFTER_LEASE = NOW + timedelta(seconds=301)


def seed(sessions, services=1, checks_each=1, **kw):
    with sessions.begin() as db:
        for s in range(services):
            service = make_service(db, f"s{s}")
            for c in range(checks_each):
                make_check(db, service, f"c{c}", **kw)


def tick(sessions, now=NOW):
    with sessions.begin() as db:
        return start_tick(db, now)


def claim(sessions, now=NOW):
    with sessions.begin() as db:
        return claim_job(db, now)


def finish(sessions, claimed, now=NOW):
    with sessions.begin() as db:
        return finish_job(db, claimed, now)


def count_jobs(sessions):
    with sessions() as db:
        return db.scalar(select(func.count()).select_from(Job))


def test_two_simultaneous_ticks_create_one_job(sessions):
    seed(sessions)
    barrier = Barrier(2)

    def run(_):
        barrier.wait()
        return tick(sessions).job_count

    with ThreadPoolExecutor(2) as pool:
        list(pool.map(run, range(2)))
    assert count_jobs(sessions) == 1


def test_missed_hours_create_one_job(sessions):
    seed(sessions, next_run_at=NOW - 5 * HOUR)
    assert tick(sessions).job_count == 1
    with sessions() as db:
        assert db.scalar(select(Check.next_run_at)) == NOW + HOUR


def test_disabled_check_is_not_queued(sessions):
    seed(sessions, is_enabled=False)
    assert tick(sessions).job_count == 0


def test_two_workers_never_claim_same_job(sessions):
    seed(sessions, services=20)
    tick(sessions)

    def drain(_):
        claimed = []
        while job := claim(sessions):
            claimed.append(job.job_id)
        return claimed

    with ThreadPoolExecutor(4) as pool:
        claimed = [job_id for part in pool.map(drain, range(4)) for job_id in part]
    assert len(claimed) == 20
    assert len(set(claimed)) == 20


def test_same_service_runs_one_at_a_time(sessions):
    seed(sessions, checks_each=2)
    tick(sessions)
    first = claim(sessions)
    assert first and claim(sessions) is None
    finish(sessions, first)
    assert claim(sessions).check_id != first.check_id


def test_same_service_stays_single_with_simultaneous_claims(sessions):
    seed(sessions, checks_each=4)
    tick(sessions)
    barrier = Barrier(4)

    def run(_):
        barrier.wait()
        return claim(sessions)

    with ThreadPoolExecutor(4) as pool:
        assert sum(job is not None for job in pool.map(run, range(4))) == 1


def test_expired_lease_is_claimed_again(sessions):
    seed(sessions)
    tick(sessions)
    first = claim(sessions)
    assert claim(sessions, NOW + timedelta(seconds=299)) is None
    second = claim(sessions, AFTER_LEASE)
    assert (second.job_id, second.attempt) == (first.job_id, 2)


def test_late_worker_cannot_finish_lost_job(sessions):
    seed(sessions)
    tick(sessions)
    lost = claim(sessions)
    current = claim(sessions, AFTER_LEASE)
    assert finish(sessions, lost) is False
    assert finish(sessions, current) is True
    assert finish(sessions, current) is False


def test_new_tick_adopts_unfinished_jobs(sessions):
    seed(sessions)
    old = tick(sessions)
    new = tick(sessions, NOW + timedelta(minutes=20))
    assert new.job_count == 1 and new.finished_at is None
    with sessions.begin() as db:
        assert db.scalar(select(Job.tick_id)) == new.id
        finish_tick_if_done(db, NOW)
    with sessions() as db:
        assert db.get(Tick, old.id).finished_at is not None
        assert db.get(Tick, new.id).finished_at is None


def test_tick_finishes_after_last_job(sessions):
    seed(sessions)
    started = tick(sessions)
    finish(sessions, claim(sessions))
    with sessions.begin() as db:
        assert finish_tick_if_done(db, NOW) is True
    with sessions() as db:
        assert db.get(Tick, started.id).finished_at == NOW


def test_tick_without_due_checks_is_already_finished(sessions):
    seed(sessions, next_run_at=NOW + HOUR)
    started = tick(sessions)
    assert started.job_count == 0 and started.finished_at == NOW


def test_check_with_unfinished_job_does_not_get_another(sessions):
    seed(sessions)
    for hour in range(5):
        tick(sessions, NOW + hour * HOUR)
    assert count_jobs(sessions) == 1
    with sessions() as db:
        assert db.scalar(select(Check.next_run_at)) == NOW + 5 * HOUR


def test_tick_does_not_deadlock_with_a_job_being_saved(sessions):
    seed(sessions, interval_seconds=3600)
    tick(sessions)
    claimed = claim(sessions)
    with ThreadPoolExecutor(1) as pool, sessions.begin() as db:
        assert finish_job(db, claimed, NOW)
        waiting = pool.submit(tick, sessions, NOW + HOUR)
        time.sleep(0.5)
        db.add(
            CheckResult(job_id=claimed.job_id, check_id=claimed.check_id, status="ok", reason="x")
        )
        db.flush()
        db.commit()
        # 방금 결과가 나온 검사라 이번 tick에서는 또 돌리지 않는다
        assert waiting.result(5).job_count == 0
