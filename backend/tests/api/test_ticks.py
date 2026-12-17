import json
import logging
import threading
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from factories import NOW, make_check
from fakes import reply
from trueup.api.app import create_app
from trueup.config import get_settings
from trueup.engine.worker import Worker
from trueup.models import CheckResult, Incident, Job, Notification
from trueup.probes.registry import ProbeDeps

AUTH = {"Authorization": "Bearer " + "t" * 40}


class GatedHttp:
    def __init__(self):
        self.gate = threading.Event()

    def request(self, *args, **kwargs):
        assert self.gate.wait(10)
        return reply()


@pytest.fixture
def http():
    gated = GatedHttp()
    yield gated
    gated.gate.set()


@pytest.fixture
def worker(sessions, http):
    now = lambda: datetime.now(UTC)  # noqa: E731
    return Worker(sessions, ProbeDeps(http=http, sleep=lambda s: None, now=now), None)


@pytest.fixture
def client(worker):
    app = create_app(get_settings(), worker)
    return TestClient(app, raise_server_exceptions=False)


def seed(sessions):
    with sessions.begin() as db:
        make_check(db, next_run_at=datetime.now(UTC))


@pytest.mark.parametrize(
    "headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "Bearer 한글".encode()}]
)
def test_tick_without_valid_token_is_401(client, sessions, headers):
    seed(sessions)
    response = client.post("/api/v1/ticks", headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_TOKEN_INVALID"
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Job)) == 0


def test_tick_returns_before_probes_finish_and_then_finishes(client, sessions, http, worker):
    seed(sessions)
    response = client.post("/api/v1/ticks", headers=AUTH)
    assert response.status_code == 202
    data = response.json()["data"]
    assert data["jobCount"] == 1
    url = f"/api/v1/ticks/{data['tickId']}"
    status = client.get(url, headers=AUTH).json()["data"]
    assert (status["finished"], status["remaining"]) == (False, 1)
    http.gate.set()
    assert worker.join(10)
    status = client.get(url, headers=AUTH).json()["data"]
    assert (status["finished"], status["remaining"]) == (True, 0)


def test_unknown_tick_is_404_envelope(client):
    for tick_id in (999, 10**30):
        response = client.get(f"/api/v1/ticks/{tick_id}", headers=AUTH)
        assert response.status_code == 404
    body = client.get("/api/v1/ticks/999", headers=AUTH).json()
    assert body["success"] is False and body["data"] is None
    assert body["error"]["code"] == "TICK_NOT_FOUND"


def test_tick_status_needs_token(client):
    assert client.get("/api/v1/ticks/1").status_code == 401


def test_unknown_path_and_bad_input_use_envelope(client):
    assert client.get("/nope").json()["error"]["code"] == "NOT_FOUND"
    bad = client.get("/api/v1/ticks/abc", headers=AUTH)
    assert (bad.status_code, bad.json()["error"]["code"]) == (400, "VALIDATION_FAILED")


def test_unexpected_error_hides_detail_and_gives_trace_id(client, monkeypatch):
    from trueup.api import ticks

    def broken(*args):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(ticks, "start_tick", broken)
    response = client.post("/api/v1/ticks", headers=AUTH)
    assert response.status_code == 500
    assert "secret detail" not in response.text
    assert response.json()["error"]["traceId"] == response.headers["X-Request-Id"]


def test_health_does_not_touch_db_but_ready_does(client, monkeypatch):
    from trueup.api import app as module

    monkeypatch.setattr(module, "session_factory", lambda: 1 / 0)
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 503


def test_ready_is_200_when_db_works(client, sessions):
    assert client.get("/ready").status_code == 200


def test_log_line_is_json_with_trace_id():
    from trueup.logging import JsonFormatter, trace_id

    token = trace_id.set("abc")
    record = logging.LogRecord("trueup.x", logging.INFO, "", 0, "끝", (), None)
    record.event = "check.finished"
    line = json.loads(JsonFormatter().format(record))
    trace_id.reset(token)
    assert line["traceId"] == "abc" and line["event"] == "check.finished"
    assert line["message"] == "끝" and line["service"] == "trueup-api"
    assert line["timestamp"].endswith("Z")


def test_tick_status_reports_unknown_results_and_unsent_alerts(client, sessions, worker, http):
    http.gate.set()
    with sessions.begin() as db:
        check = make_check(db, config={"typo": 1}, next_run_at=datetime.now(UTC))
        incident = Incident(check_id=check.id, severity="down", opened_at=NOW)
        db.add(incident)
        db.flush()
        db.add(Notification(incident_id=incident.id, kind="opened", message="x"))
    tick_id = client.post("/api/v1/ticks", headers=AUTH).json()["data"]["tickId"]
    assert worker.join(10)
    with sessions() as db:
        assert db.scalar(select(CheckResult.status)) == "unknown"
    data = client.get(f"/api/v1/ticks/{tick_id}", headers=AUTH).json()["data"]
    assert (data["unknownCount"], data["unsentAlertCount"]) == (1, 1)
