from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from factories import make_check, make_job, make_service
from trueup.api.app import create_app
from trueup.config import get_settings
from trueup.engine.worker import Worker
from trueup.models import CheckResult, Incident, Tick
from trueup.queries.status import read_status

AUTH = {"Authorization": "Bearer " + "w" * 40}
NOW = datetime(2026, 12, 17, 6, 30, tzinfo=UTC)
JSON_CONFIG = {
    "url": "https://example.com",
    "json": {"secret": "do-not-leak"},
    "rules": [
        {"path": "plan", "op": "not_empty", "on_fail": "down"},
        {"path": "narrationDegraded", "op": "eq", "value": False, "on_fail": "degraded"},
        {"path": "count", "op": "gte", "value": 3, "on_fail": "down"},
    ],
}


def make_client(settings):
    return TestClient(create_app(settings, Worker(None, None, None)))


@pytest.fixture
def client(sessions):
    return make_client(get_settings())


def utc(text):
    return datetime.fromisoformat(f"2026-12-17T{text}+00:00")


def add_result(db, check, tick_at, status="ok", after=timedelta(minutes=1), **kw):
    job = make_job(db, check, scheduled_for=tick_at, status="done")
    tick = db.get(Tick, job.tick_id)
    tick.created_at, tick.finished_at = tick_at, tick_at + after
    values = {"reason": status, "http_status": 200, **kw}
    result = CheckResult(
        job_id=job.id, check_id=check.id, status=status, created_at=tick_at + after, **values
    )
    db.add(result)
    db.flush()
    return result


def open_incident(db, check, severity):
    db.add(Incident(check_id=check.id, severity=severity, opened_at=NOW))
    db.flush()


def only_check(db):
    [service] = read_status(db, NOW)["services"]
    [check] = service["checks"]
    return check


@pytest.mark.parametrize(
    "headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "Bearer " + "t" * 40}]
)
def test_status_needs_web_token(client, headers):
    response = client.get("/api/v1/status", headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_TOKEN_INVALID"


def test_status_is_401_when_web_token_is_not_set():
    client = make_client(get_settings().model_copy(update={"web_token": None}))
    for value in ("Bearer ", "Bearer None", "Bearer " + "w" * 40):
        response = client.get("/api/v1/status", headers={"Authorization": value})
        assert response.status_code == 401


def test_empty_db_returns_nulls(client):
    data = client.get("/api/v1/status", headers=AUTH).json()["data"]
    assert data["services"] == []
    assert data["startedSlotAt"] is data["lastCheckedAt"] is data["lastRun"] is None


def test_slow_job_stays_in_its_own_slot(db):
    add_result(db, make_check(db), utc("06:10:00"), after=timedelta(minutes=10))
    [point] = only_check(db)["points"]
    assert point["slotAt"] == "2026-12-17T05:17:00Z"
    assert point["checkedAt"] == "2026-12-17T06:20:00Z"


def test_tick_a_few_seconds_early_counts_as_next_slot(db):
    add_result(db, make_check(db), utc("06:16:50"))
    assert only_check(db)["points"][0]["slotAt"] == "2026-12-17T06:17:00Z"


def test_last_result_in_a_slot_wins(db):
    check = make_check(db)
    add_result(db, check, utc("05:18:00"), "down")
    add_result(db, check, utc("05:40:00"), "ok")
    points = only_check(db)["points"]
    assert [p["status"] for p in points] == ["ok"]


def test_points_are_oldest_first(db):
    check = make_check(db)
    for hour in ("05", "03", "04"):
        add_result(db, check, utc(f"{hour}:17:30"))
    assert [p["slotAt"][11:13] for p in only_check(db)["points"]] == ["03", "04", "05"]


def test_results_older_than_25_hours_are_only_in_latest(db):
    add_result(db, make_check(db), NOW - timedelta(hours=26))
    check = only_check(db)
    assert check["points"] == [] and check["latest"]["status"] == "ok"


def test_check_without_result_has_null_latest(db):
    make_check(db)
    check = only_check(db)
    assert (check["latest"], check["points"], check["incident"]) == (None, [], None)


def test_disabled_check_is_hidden(db):
    add_result(db, make_check(db, is_enabled=False), utc("05:17:30"))
    data = read_status(db, NOW)
    assert data["services"] == [] and data["lastCheckedAt"] is None


def test_summary_times_come_from_real_runs(db):
    check = make_check(db)
    add_result(db, check, utc("03:17:30"))
    add_result(db, check, utc("05:17:30"))
    db.add(Tick(job_count=0, created_at=utc("06:20:00"), finished_at=utc("06:20:00")))
    db.flush()
    data = read_status(db, NOW)
    assert data["startedSlotAt"] == "2026-12-17T03:17:00Z"
    assert data["currentSlotAt"] == "2026-12-17T06:17:00Z"
    assert data["lastCheckedAt"] == "2026-12-17T05:18:30Z"
    assert data["lastRun"] == {
        "startedAt": "2026-12-17T05:17:30Z",
        "finishedAt": "2026-12-17T05:18:30Z",
        "jobCount": 1,
    }


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        (["unknown", "unknown"], False),
        (["ok", "unknown", "unknown"], False),
        (["ok", "unknown", "unknown", "unknown"], True),
        (["unknown", "unknown", "unknown", "ok"], False),
    ],
)
def test_three_unknowns_in_a_row_are_flagged(db, statuses, expected):
    check = make_check(db)
    for hour, status in enumerate(statuses, start=1):
        add_result(db, check, utc(f"0{hour}:17:30"), status)
    assert only_check(db)["isUnknownStreak"] is expected


def test_http_incident_has_evidence(db):
    check = make_check(db)
    add_result(db, check, utc("05:17:30"), "down", http_status=404)
    open_incident(db, check, "down")
    incident = only_check(db)["incident"]
    assert incident["severity"] == "down" and incident["openedAt"] == "2026-12-17T06:30:00Z"
    assert incident["evidence"] == {"name": "status_code", "expected": "200", "actual": "404"}


@pytest.mark.parametrize(
    ("observed", "evidence"),
    [
        ("narrationDegraded=true", ("narrationDegraded", "false", "true")),
        ('plan=""', ("plan", "비어 있지 않음", '""')),
        ("count=1", ("count", "3 이상", "1")),
        ("other=1", None),
        (None, None),
    ],
)
def test_json_rule_incident_has_evidence(db, observed, evidence):
    check = make_check(db, kind="json_rule", config=JSON_CONFIG)
    add_result(db, check, utc("05:17:30"), "degraded", observed=observed)
    open_incident(db, check, "degraded")
    expected = evidence and dict(zip(("name", "expected", "actual"), evidence, strict=True))
    assert only_check(db)["incident"]["evidence"] == expected


def test_slow_incident_has_only_a_reason(db):
    check = make_check(db)
    add_result(db, check, utc("05:17:30"), "degraded", reason="응답이 12.0초 걸림 (기준: 10초)")
    open_incident(db, check, "degraded")
    incident = only_check(db)["incident"]
    assert incident["evidence"] is None and incident["reason"].startswith("응답이 12.0초")


def test_incident_keeps_bad_reason_after_unknown(db):
    check = make_check(db)
    add_result(db, check, utc("01:17:30"), "down", reason="진짜 이유", http_status=404)
    for hour in range(2, 6):
        add_result(db, check, utc(f"0{hour}:17:30"), "unknown", reason="한도")
    open_incident(db, check, "down")
    assert only_check(db)["incident"]["reason"] == "진짜 이유"


def test_broken_config_does_not_hide_the_page(db):
    check = make_check(db, config={"typo": 1})
    add_result(db, check, utc("05:17:30"), "down", http_status=404)
    open_incident(db, check, "down")
    assert only_check(db)["incident"]["evidence"] is None


def test_config_never_leaks(client, sessions):
    with sessions.begin() as db:
        check = make_check(db, make_service(db), kind="json_rule", config=JSON_CONFIG)
        add_result(db, check, datetime.now(UTC), "degraded", observed="narrationDegraded=true")
        open_incident(db, check, "degraded")
    response = client.get("/api/v1/status", headers=AUTH)
    assert response.status_code == 200 and "narrationDegraded" in response.text
    assert "do-not-leak" not in response.text and "config" not in response.text


@pytest.mark.parametrize(
    ("kind", "status", "observed", "expected"),
    [
        ("deploy_lag", "ok", "main=aaaaaaa deployed=bbbbbbb", True),
        ("deploy_lag", "ok", "main=aaaaaaa deployed=none", True),
        ("deploy_lag", "ok", "main=aaaaaaa deployed=aaaaaaa", False),
        ("deploy_lag", "degraded", "main=aaaaaaa deployed=bbbbbbb", False),
        ("deploy_lag", "ok", None, False),
        ("json_rule", "ok", "main=aaaaaaa deployed=bbbbbbb", False),
    ],
)
def test_waiting_for_deploy_is_not_shown_as_latest(db, kind, status, observed, expected):
    check = make_check(db, kind=kind)
    add_result(db, check, utc("05:17:30"), status, observed=observed)
    assert only_check(db)["latest"]["isDeployPending"] is expected
