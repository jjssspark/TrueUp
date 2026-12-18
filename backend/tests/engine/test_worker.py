import threading
import time
from datetime import UTC, datetime

import pytest
from sqlalchemy import select, update

from factories import make_check, make_service
from fakes import FakeHttp, reply
from trueup.engine.queue import start_tick
from trueup.engine.worker import Worker
from trueup.models import CheckResult, Job, Notification, Tick
from trueup.probes.registry import ProbeDeps


class SlowHttp:
    def __init__(self, delay=0.1):
        self.delay, self.active, self.peak, self.total = delay, 0, 0, 0
        self.lock = threading.Lock()

    def request(self, *args, **kwargs):
        with self.lock:
            self.active += 1
            self.total += 1
            self.peak = max(self.peak, self.active)
        time.sleep(self.delay)
        with self.lock:
            self.active -= 1
        return reply()


class ListSender:
    def __init__(self):
        self.messages = []

    def send(self, message):
        self.messages.append(message)


def now():
    return datetime.now(UTC)


def make_worker(sessions, http, sender=None, refresher=None):
    deps = ProbeDeps(http=http, sleep=lambda s: None, now=now)
    return Worker(sessions, deps, sender, refresher=refresher)


def seed(sessions, services=1, **kw):
    with sessions.begin() as db:
        for i in range(services):
            make_check(db, make_service(db, f"s{i}"), **{"next_run_at": now(), **kw})


def tick(sessions):
    with sessions.begin() as db:
        return start_tick(db, now()).id


def results(sessions):
    with sessions() as db:
        return list(db.scalars(select(CheckResult).order_by(CheckResult.check_id)))


def finished(sessions, tick_id):
    with sessions() as db:
        return db.get(Tick, tick_id).finished_at is not None


def test_at_most_3_probes_run_together_and_tick_finishes(sessions):
    seed(sessions, services=8)
    tick_id, http = tick(sessions), SlowHttp()
    worker = make_worker(sessions, http)
    worker.start()
    assert worker.join(10)
    assert http.peak == 3
    assert len(results(sessions)) == 8
    assert finished(sessions, tick_id)


def test_checks_of_one_service_all_run(sessions):
    with sessions.begin() as db:
        service = make_service(db)
        for i in range(3):
            make_check(db, service, f"c{i}", next_run_at=now())
    tick(sessions)
    http = SlowHttp()
    worker = make_worker(sessions, http)
    worker.start()
    assert worker.join(10)
    assert (http.peak, http.total) == (1, 3)


def test_start_twice_runs_each_job_once(sessions):
    seed(sessions, services=4)
    tick(sessions)
    http = SlowHttp()
    worker = make_worker(sessions, http)
    worker.start()
    worker.start()
    assert worker.join(10)
    assert http.total == 4


def test_tick_arriving_while_stopping_is_not_left_behind(sessions, monkeypatch):
    from trueup.engine import worker as module

    original, late = module.delete_old_records, []

    def add_tick_during_cleanup(db, at):
        original(db, at)
        if not late:
            seed(sessions)
            late.append(tick(sessions))
            worker.start()

    monkeypatch.setattr(module, "delete_old_records", add_tick_during_cleanup)
    worker = make_worker(sessions, SlowHttp(0))
    worker.start()
    assert worker.join(10)
    assert len(results(sessions)) == 1
    assert finished(sessions, late[0])


@pytest.mark.parametrize("config", [{"url": 1}, {}, {"url": "https://e.com", "typo": 1}])
def test_bad_config_is_unknown_and_others_continue(sessions, config):
    with sessions.begin() as db:
        make_check(db, make_service(db, "bad"), config=config, next_run_at=now())
        make_check(db, make_service(db, "good"), next_run_at=now())
    tick(sessions)
    worker = make_worker(sessions, SlowHttp(0))
    worker.start()
    assert worker.join(10)
    assert [r.status for r in results(sessions)] == ["unknown", "ok"]


def test_probe_exception_is_unknown_not_crash(sessions):
    seed(sessions)
    tick_id = tick(sessions)
    worker = make_worker(sessions, FakeHttp(RuntimeError("secret detail")))
    worker.start()
    assert worker.join(10)
    [result] = results(sessions)
    assert result.status == "unknown" and "secret detail" not in result.reason
    assert finished(sessions, tick_id)


def test_job_that_died_three_times_is_not_run_again(sessions):
    seed(sessions)
    tick(sessions)
    with sessions.begin() as db:
        db.execute(update(Job).values(attempt=3))
    http = SlowHttp(0)
    worker = make_worker(sessions, http)
    worker.start()
    assert worker.join(10)
    assert (http.total, results(sessions)[0].status) == (0, "unknown")


def test_worker_can_start_again_after_database_error(sessions, monkeypatch):
    from trueup.engine import worker as module

    seed(sessions)
    tick(sessions)
    original = module.claim_job
    monkeypatch.setattr(module, "claim_job", lambda *a: 1 / 0)
    worker = make_worker(sessions, SlowHttp(0))
    worker.start()
    assert worker.join(10)
    monkeypatch.setattr(module, "claim_job", original)
    worker.start()
    assert worker.join(10)
    assert len(results(sessions)) == 1


def test_alert_is_sent(sessions):
    seed(sessions, interval_seconds=86400)
    tick(sessions)
    sender = ListSender()
    worker = make_worker(sessions, FakeHttp(reply(404)), sender)
    worker.start()
    assert worker.join(10)
    assert len(sender.messages) == 1
    with sessions() as db:
        assert db.scalar(select(Notification.sent_at)) is not None


@pytest.mark.parametrize("name", ["claim_job", "record", "delete_old_records"])
def test_one_database_blip_loses_nothing(sessions, monkeypatch, name):
    from sqlalchemy.exc import OperationalError

    from trueup.engine import worker as module

    seed(sessions, services=4)
    tick_id = tick(sessions)
    original, failures = getattr(module, name), [1]

    def flaky(*args):
        if failures:
            failures.pop()
            raise OperationalError("SELECT 1", None, Exception("connection lost"))
        return original(*args)

    monkeypatch.setattr(module, name, flaky)
    worker = make_worker(sessions, SlowHttp(0))
    worker.start()
    assert worker.join(10)
    assert len(results(sessions)) == 4
    assert finished(sessions, tick_id)


class FakeRefresher:
    def __init__(self, action):
        self.action = action

    def refresh(self):
        self.action()


def test_worker_refreshes_after_the_tick_is_finished(sessions):
    seed(sessions)
    tick_id, seen = tick(sessions), []
    refresher = FakeRefresher(lambda: seen.append(finished(sessions, tick_id)))
    worker = make_worker(sessions, SlowHttp(0), refresher=refresher)
    worker.start()
    assert worker.join(10)
    assert seen == [True]


def test_worker_survives_a_broken_refresher(sessions):
    worker = make_worker(sessions, SlowHttp(0), refresher=FakeRefresher(lambda: 1 / 0))
    for count in (1, 2):
        with sessions.begin() as db:
            make_check(db, make_service(db, f"s{count}"), next_run_at=now())
        tick(sessions)
        worker.start()
        assert worker.join(10)
        assert len(results(sessions)) == count
