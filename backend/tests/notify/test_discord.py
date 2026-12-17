import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from sqlalchemy import select

from factories import NOW, make_check
from trueup.models import Incident, Notification
from trueup.notify.discord import DeliveryFailed, DiscordSender, send_pending

SECRET = "webhook-secret"


@pytest.fixture
def webhook():
    class Handler(BaseHTTPRequestHandler):
        status, received = 204, []

        def log_message(self, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            self.received.append(json.loads(body))
            self.send_response(self.status)
            self.end_headers()

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Handler.url = f"http://127.0.0.1:{server.server_port}/{SECRET}"
    yield Handler
    server.shutdown()


def add_notification(db, message="고장"):
    incident = Incident(check_id=make_check(db).id, severity="down", opened_at=NOW)
    db.add(incident)
    db.flush()
    db.add(Notification(incident_id=incident.id, kind="opened", message=message))
    db.flush()


def test_message_is_sent_without_mentions(webhook):
    DiscordSender(webhook.url).send("@everyone " + "가" * 3000)
    sent = webhook.received[-1]
    assert sent["allowed_mentions"] == {"parse": []}
    assert len(sent["content"]) <= 2000


def test_failed_send_is_retried_next_time(db, webhook):
    add_notification(db)
    sender = DiscordSender(webhook.url)
    webhook.status = 500
    assert send_pending(db, sender, NOW) == 0
    note = db.scalar(select(Notification))
    assert (note.failure_count, note.sent_at) == (1, None)
    webhook.status = 204
    assert send_pending(db, sender, NOW) == 1
    assert note.sent_at == NOW
    assert send_pending(db, sender, NOW) == 0


def test_without_webhook_it_warns_and_keeps_message(db, caplog):
    add_notification(db)
    assert send_pending(db, None, NOW) == 0
    assert db.scalar(select(Notification.sent_at)) is None
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_webhook_url_never_appears_in_logs_or_errors(webhook, caplog):
    caplog.set_level(logging.DEBUG)
    DiscordSender(webhook.url).send("x")
    with pytest.raises(DeliveryFailed) as caught:
        DiscordSender(f"http://127.0.0.1:1/{SECRET}").send("x")
    assert SECRET not in caplog.text
    assert SECRET not in str(caught.value)
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
