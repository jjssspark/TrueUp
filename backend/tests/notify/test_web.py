import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from trueup.notify.web import WebRefresher

TOKEN = "w" * 40


@pytest.fixture
def server():
    class Handler(BaseHTTPRequestHandler):
        def _answer(self):
            httpd.requests.append((self.command, self.path, self.headers.get("Authorization")))
            self.send_response(httpd.status)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_GET = do_POST = _answer

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    httpd.requests, httpd.status = [], 200
    httpd.url = f"http://127.0.0.1:{httpd.server_port}"
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


@pytest.mark.parametrize("ending", ["", "/"])
def test_refresh_posts_token_then_opens_the_page(server, ending):
    WebRefresher(server.url + ending, TOKEN).refresh()
    assert server.requests == [
        ("POST", "/api/revalidate", f"Bearer {TOKEN}"),
        ("GET", "/", None),
    ]


def test_rejected_refresh_does_not_open_the_page(server, caplog):
    server.status = 401
    WebRefresher(server.url, TOKEN).refresh()
    assert [method for method, *_ in server.requests] == ["POST"]
    assert "401" in caplog.text


@pytest.mark.parametrize("url", ["http://127.0.0.1:1", "not a url"])
def test_unreachable_web_is_only_logged(caplog, url):
    with caplog.at_level(logging.DEBUG):
        WebRefresher(url, TOKEN).refresh()
    assert "화면 갱신" in caplog.text and TOKEN not in caplog.text


def test_token_that_cannot_be_sent_is_only_logged(server, caplog):
    WebRefresher(server.url, "한글" * 20).refresh()
    assert server.requests == [] and "화면 갱신" in caplog.text and "한글" not in caplog.text
