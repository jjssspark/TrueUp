from dataclasses import replace
from typing import Any, Literal

from pydantic import Field, model_validator

from trueup.domain.rules import Rule, evaluate_rules
from trueup.domain.status import Outcome, Status
from trueup.probes.base import ProbeConfig, ProbeDeps


class JsonRuleConfig(ProbeConfig):
    url: str
    method: Literal["GET", "POST"] = "POST"
    json_body: dict[str, Any] | None = Field(default=None, alias="json")
    form: dict[str, str] | None = None
    rules: tuple[Rule, ...] = Field(min_length=1)
    slow_ms: int = Field(default=10_000, gt=0)
    timeout: int = Field(default=60, gt=0, le=200)

    @model_validator(mode="after")
    def check_combination(self):
        if self.json_body is not None and self.form is not None:
            raise ValueError("json과 form은 하나만 쓸 수 있습니다")
        for rule in self.rules:
            is_number = isinstance(rule.value, int | float) and not isinstance(rule.value, bool)
            if rule.op in ("gte", "lte") and not is_number:
                raise ValueError(f"{rule.path}: {rule.op}의 기준은 숫자여야 합니다")
        return self


def probe_json_rule(config: JsonRuleConfig, deps: ProbeDeps) -> Outcome:
    # AI 무료 한도를 쓰는 요청이라 실패해도 다시 보내지 않는다
    reply = deps.http.request(
        config.method,
        config.url,
        timeout=config.timeout,
        json=config.json_body,
        form=config.form,
    )
    measured = {"latency_ms": reply.elapsed_ms, "http_status": reply.status_code}
    if reply.status_code == 429:
        return Outcome(Status.UNKNOWN, "요청 한도에 걸림 (429)", **measured)
    if not 200 <= reply.status_code < 300:
        return Outcome(Status.DOWN, f"상태 코드가 {reply.status_code}", **measured)
    try:
        payload = reply.json()
    except (ValueError, RecursionError):
        return Outcome(Status.DOWN, "응답이 JSON이 아님", **measured)
    outcome = replace(evaluate_rules(payload, config.rules), **measured)
    if outcome.status == Status.OK and reply.elapsed_ms > config.slow_ms:
        reason = f"응답이 {reply.elapsed_ms / 1000:.1f}초 걸림 (기준: {config.slow_ms / 1000:g}초)"
        # 통과한 규칙의 값을 남기면 화면이 그 규칙을 장애 원인으로 보여준다
        return replace(outcome, status=Status.DEGRADED, reason=reason, observed=None)
    return outcome
