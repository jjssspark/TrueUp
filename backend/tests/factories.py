from datetime import UTC, datetime

from trueup.models import Check, Job, Service, Tick

NOW = datetime(2026, 12, 17, 10, 17, tzinfo=UTC)


def make_service(db, slug="svc"):
    service = Service(slug=slug, name=slug, url="https://example.com")
    db.add(service)
    db.flush()
    return service


def make_check(db, service=None, slug="home", **kw):
    service = service or make_service(db)
    values = {
        "name": slug,
        "kind": "http",
        "config": {"url": "https://example.com"},
        "interval_seconds": 3600,
        "next_run_at": NOW,
        **kw,
    }
    check = Check(service_id=service.id, slug=slug, **values)
    db.add(check)
    db.flush()
    return check


def make_job(db, check, scheduled_for=NOW, **kw):
    tick = Tick(job_count=1)
    db.add(tick)
    db.flush()
    job = Job(tick_id=tick.id, check_id=check.id, scheduled_for=scheduled_for, **kw)
    db.add(job)
    db.flush()
    return job
