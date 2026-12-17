import pytest
from sqlalchemy.exc import IntegrityError

from factories import NOW, make_check, make_job
from trueup.models import Incident


def test_same_check_and_time_is_unique(db):
    check = make_check(db)
    make_job(db, check)
    with pytest.raises(IntegrityError, match="uq_jobs_check_id_scheduled_for"):
        make_job(db, check)


def test_only_one_open_incident_per_check(db):
    check = make_check(db)
    first = Incident(check_id=check.id, severity="down", opened_at=NOW)
    db.add(first)
    db.flush()
    with pytest.raises(IntegrityError, match="uq_incidents_open_check_id"), db.begin_nested():
        db.add(Incident(check_id=check.id, severity="down", opened_at=NOW))
        db.flush()
    first.closed_at = NOW
    db.add(Incident(check_id=check.id, severity="down", opened_at=NOW))
    db.flush()
