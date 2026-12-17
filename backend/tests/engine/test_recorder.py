from datetime import timedelta

import pytest
from sqlalchemy import func, select

from factories import NOW, make_check, make_job
from trueup.domain.status import Outcome, Status
from trueup.engine.queue import ClaimedJob, claim_job
from trueup.engine.recorder import delete_old_records, record
from trueup.models import CheckResult, Incident, Job, Notification, Tick

HOUR = timedelta(hours=1)


def run(db, check, hour, status, reason="상태 코드가 404"):
    now = NOW + hour * HOUR
    make_job(db, check, now)
    return record(db, claim_job(db, now), Outcome(status, reason), now)


def kinds(db):
    return list(db.scalars(select(Notification.kind).order_by(Notification.id)))


def count(db, model):
    return db.scalar(select(func.count()).select_from(model))


def test_result_incident_and_notification_are_saved_together(db):
    check = make_check(db)
    assert run(db, check, 0, Status.DOWN)
    assert kinds(db) == []
    run(db, check, 1, Status.DOWN)
    incident = db.scalar(select(Incident))
    assert (incident.severity, incident.opened_at) == ("down", NOW + HOUR)
    assert kinds(db) == ["opened"]
    run(db, check, 2, Status.DOWN)
    assert kinds(db) == ["opened"]
    run(db, check, 3, Status.OK)
    assert incident.closed_at == NOW + 3 * HOUR
    assert kinds(db) == ["opened", "closed"]
    assert count(db, CheckResult) == 4


def test_unknown_between_failures_does_not_reset(db):
    check = make_check(db)
    for hour, status in enumerate([Status.DOWN, Status.UNKNOWN, Status.UNKNOWN, Status.DOWN]):
        run(db, check, hour, status)
    assert kinds(db) == ["opened"]


def test_worsened_updates_severity(db):
    check = make_check(db, interval_seconds=86400)
    run(db, check, 0, Status.DEGRADED)
    run(db, check, 1, Status.DOWN)
    assert kinds(db) == ["opened", "worsened"]
    assert db.scalar(select(Incident.severity)) == "down"


def test_lost_lease_saves_nothing(db):
    check = make_check(db)
    make_job(db, check)
    claimed = claim_job(db, NOW)
    lost = ClaimedJob(claimed.job_id, claimed.check_id, claimed.attempt - 1)
    assert record(db, lost, Outcome(Status.DOWN, "x"), NOW) is False
    assert count(db, CheckResult) == 0


def test_message_has_service_check_and_reason_but_no_config(db):
    check = make_check(db, interval_seconds=86400, config={"url": "https://e.com/?key=hidden"})
    run(db, check, 0, Status.DOWN, "상태 코드가 404")
    message = db.scalar(select(Notification.message))
    assert "svc" in message and "home" in message and "상태 코드가 404" in message
    assert "hidden" not in message


@pytest.mark.parametrize("text", ["a\x00b", "a\ud800b"])
def test_text_postgres_cannot_store_is_cleaned(db, text):
    check = make_check(db)
    make_job(db, check)
    assert record(db, claim_job(db, NOW), Outcome(Status.DOWN, text, observed=text), NOW)
    assert db.scalar(select(CheckResult.reason)).startswith("a")


def test_results_older_than_90_days_are_deleted_but_incidents_stay(db):
    check = make_check(db, interval_seconds=86400)
    run(db, check, 0, Status.DOWN)
    run(db, check, 24 * 89, Status.DOWN)
    db.query(Tick).update({"created_at": NOW, "finished_at": NOW})
    delete_old_records(db, NOW + timedelta(days=91))
    assert (count(db, CheckResult), count(db, Job), count(db, Tick)) == (1, 1, 1)
    assert count(db, Incident) == 1
