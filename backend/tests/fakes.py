import json

from factories import NOW
from trueup.probes.registry import ProbeDeps
from trueup.probes.safe_http import HttpReply


def reply(status=200, body="", ms=100):
    raw = body if isinstance(body, str) else json.dumps(body)
    return HttpReply(status_code=status, body=raw.encode(), elapsed_ms=ms, headers={})


class FakeHttp:
    """정해 둔 답을 순서대로 준다. 예외를 넣으면 그 예외를 던진다."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def request(self, method, url, *, timeout, **kwargs):
        self.calls.append({"method": method, "url": url, "timeout": timeout, **kwargs})
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def make_deps(*answers, now=NOW, token=None):
    http, sleeps = FakeHttp(*answers), []
    deps = ProbeDeps(http=http, sleep=sleeps.append, now=lambda: now, github_token=token)
    return deps, http, sleeps
