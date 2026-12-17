import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from trueup.probes import safe_http
from trueup.probes.safe_http import (
    BlockedTarget,
    ReplyTooLarge,
    SafeHttpClient,
    TargetTimeout,
    TargetUnreachable,
    TooManyRedirects,
)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _reply(self, body=b"", status=200, headers=()):
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        match self.path:
            case "/loop":
                self._reply(status=302, headers=[("Location", "/loop")])
            case "/to-private":
                self._reply(status=302, headers=[("Location", "http://10.0.0.1/")])
            case "/moved":
                self._reply(status=302, headers=[("Location", "/echo")])
            case "/big":
                self._reply(b"x" * (3 * 1024 * 1024))
            case "/drip-body" | "/drip-header":
                try:
                    self.wfile.write(b"HTTP/1.1 200 OK\r\n")
                    if self.path == "/drip-body":
                        self.wfile.write(b"Content-Length: 1000\r\n\r\n")
                    for _ in range(40):
                        self.wfile.write(b"x")
                        self.wfile.flush()
                        time.sleep(0.2)
                except OSError:
                    pass
                self.close_connection = True
            case _:
                self._echo()

    def do_POST(self):
        self._echo()

    def _echo(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        info = {
            "method": self.command,
            "agent": self.headers["User-Agent"],
            "host": self.headers["Host"],
            "type": self.headers["Content-Type"],
            "body": body.decode(),
        }
        self._reply(json.dumps(info).encode())


@pytest.fixture(scope="module")
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()


local = SafeHttpClient(allow_private=True)
strict = SafeHttpClient(allow_private=False)


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://10.0.0.1/",
        "http://169.254.169.254/",
        "http://100.64.0.1/",
        "http://0.0.0.0/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[64:ff9b::7f00:1]/",
        "http://localhost/",
        "http://2130706433/",
    ],
)
def test_private_address_is_blocked(url):
    with pytest.raises(BlockedTarget):
        strict.request("GET", url, timeout=2)


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/", "not a url", ""])
def test_non_http_url_is_blocked(url):
    with pytest.raises(BlockedTarget):
        strict.request("GET", url, timeout=2)


def test_host_with_one_private_address_is_blocked(monkeypatch):
    monkeypatch.setattr(safe_http, "_resolve", lambda host, port: ["93.184.216.34", "10.0.0.1"])
    with pytest.raises(BlockedTarget):
        strict.request("GET", "http://mixed.example/", timeout=2)


def test_connection_uses_the_address_that_was_checked(monkeypatch, server):
    calls = []

    def resolve(host, port):
        calls.append(host)
        return ["127.0.0.1"]

    monkeypatch.setattr(safe_http, "_resolve", resolve)
    port = server.rsplit(":", 1)[1]
    reply = local.request("GET", f"http://only-in-test.example:{port}/echo", timeout=2)
    assert reply.json()["host"] == f"only-in-test.example:{port}"
    assert calls == ["only-in-test.example"]


def test_redirect_to_private_is_blocked(monkeypatch, server):
    monkeypatch.setattr(safe_http, "_is_public", lambda address: address == "127.0.0.1")
    with pytest.raises(BlockedTarget):
        strict.request("GET", f"{server}/to-private", timeout=2)


def test_redirect_is_followed(server):
    assert local.request("GET", f"{server}/moved", timeout=2).json()["method"] == "GET"


def test_more_than_5_redirects_fails(server):
    with pytest.raises(TooManyRedirects):
        local.request("GET", f"{server}/loop", timeout=2)


def test_body_over_2mb_stops_reading(server):
    with pytest.raises(ReplyTooLarge):
        local.request("GET", f"{server}/big", timeout=5)


@pytest.mark.parametrize("path", ["/drip-body", "/drip-header"])
def test_slow_drip_is_cut_by_total_deadline(server, path):
    started = time.monotonic()
    with pytest.raises(TargetTimeout):
        local.request("GET", f"{server}{path}", timeout=1)
    assert time.monotonic() - started < 2


def test_closed_port_is_unreachable():
    with pytest.raises(TargetUnreachable):
        local.request("GET", "http://127.0.0.1:1/", timeout=2)


def test_user_agent_and_json_body(server):
    sent = local.request("POST", f"{server}/echo", timeout=2, json={"a": 1}).json()
    assert sent["agent"] == "TrueUp-Monitor"
    assert json.loads(sent["body"]) == {"a": 1}


def test_form_body(server):
    sent = local.request("POST", f"{server}/echo", timeout=2, form={"text": "x"}).json()
    assert sent["type"] == "application/x-www-form-urlencoded"
    assert sent["body"] == "text=x"


def test_proxy_environment_is_ignored(monkeypatch, server):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    assert local.request("GET", f"{server}/echo", timeout=2).status_code == 200
