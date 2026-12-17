import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "run_tick.sh"
TOKEN = "very-secret-token"


@pytest.fixture
def run():
    servers = []

    def _run(posts, gets=()):
        """posts, gets: (상태 코드, 본문) 목록. 마지막 답은 계속 반복한다."""
        calls = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _answer(self, answers):
                calls.append((self.command, self.path, self.headers["Authorization"]))
                index = sum(c[0] == self.command for c in calls) - 1
                status, body = answers[min(index, len(answers) - 1)]
                raw = body if isinstance(body, str) else json.dumps(body)
                self.send_response(status)
                self.end_headers()
                self.wfile.write(raw.encode())

            def do_POST(self):
                self._answer(posts)

            def do_GET(self):
                self._answer(gets)

        server = HTTPServer(("127.0.0.1", 0), Handler)
        servers.append(server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        env = {
            **os.environ,
            "TRUEUP_URL": f"http://127.0.0.1:{server.server_port}",
            "TICK_TOKEN": TOKEN,
            "WAKE_LIMIT_SECONDS": "3",
            "FINISH_LIMIT_SECONDS": "3",
            "POLL_SECONDS": "1",
        }
        done = subprocess.run(
            ["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=30
        )
        assert TOKEN not in done.stdout + done.stderr
        return done, calls

    yield _run
    for server in servers:
        server.shutdown()


STARTED = (202, {"success": True, "data": {"tickId": "7", "jobCount": 2}, "error": None})


def status(finished, unknown=0, unsent=0):
    data = {"tickId": "7", "finished": finished}
    data |= {"unknownCount": unknown, "unsentAlertCount": unsent}
    return (200, {"success": True, "data": data, "error": None})


def test_retries_until_server_wakes_and_waits_for_finish(run):
    done, calls = run([(503, "waking"), STARTED], [(502, "x"), status(False), status(True)])
    assert done.returncode == 0, done.stdout + done.stderr
    assert [c[0] for c in calls] == ["POST", "POST", "GET", "GET", "GET"]
    assert calls[-1] == ("GET", "/api/v1/ticks/7", f"Bearer {TOKEN}")


def test_401_fails_immediately(run):
    done, calls = run([(401, "{}")])
    assert "::error::" in done.stdout and done.returncode == 1
    assert len(calls) == 1


def test_server_that_never_wakes_fails(run):
    done, _ = run([(503, "x")])
    assert "::error::" in done.stdout and done.returncode == 1


def test_unfinished_tick_fails(run):
    done, _ = run([STARTED], [status(False)])
    assert "::error::" in done.stdout and done.returncode == 1


def test_strange_success_body_fails(run):
    done, _ = run([(202, "<html>loading</html>")])
    assert "::error::" in done.stdout and done.returncode == 1


def test_unsent_alert_fails_so_github_sends_mail(run):
    done, _ = run([STARTED], [status(True, unsent=2)])
    assert "::error::" in done.stdout and done.returncode == 1


def test_unknown_results_only_warn(run):
    done, _ = run([STARTED], [status(True, unknown=3)])
    assert "::warning::" in done.stdout and done.returncode == 0
