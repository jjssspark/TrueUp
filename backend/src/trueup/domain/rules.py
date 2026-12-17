import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from trueup.domain.status import Outcome, Status

OBSERVED_LIMIT = 200
REASON_VALUE_LIMIT = 60
_MISSING = object()
_SEVERITY = {Status.OK: 0, Status.DEGRADED: 1, Status.DOWN: 2}


@dataclass(frozen=True)
class Rule:
    path: str
    op: Literal["eq", "ne", "exists", "not_empty", "gte", "lte"]
    on_fail: Literal["degraded", "down"]
    value: Any = None


def evaluate_rules(payload: Any, rules: Sequence[Rule]) -> Outcome:
    """규칙을 모두 확인해 가장 나쁜 결과 하나를 돌려준다."""
    outcomes = [_evaluate(payload, rule) for rule in rules]
    return max(
        outcomes,
        key=lambda o: _SEVERITY[o.status],
        default=Outcome(Status.OK, "확인할 규칙 없음"),
    )


def _evaluate(payload: Any, rule: Rule) -> Outcome:
    actual = _lookup(payload, rule.path)
    if actual is _MISSING:
        return Outcome(Status.DOWN, f"응답에 {rule.path} 값이 없음")
    shown = _show(actual)
    observed = f"{rule.path}={shown}"[:OBSERVED_LIMIT]
    if _matches(actual, rule):
        return Outcome(Status.OK, "기준을 모두 통과", observed=observed)
    expected = "" if rule.op in ("exists", "not_empty") else f" {_show(rule.value)}"
    reason = f"{rule.path} 값이 {shown[:REASON_VALUE_LIMIT]} (기준: {rule.op}{expected[:61]})"
    return Outcome(Status(rule.on_fail), reason, observed=observed)


def _lookup(payload: Any, path: str) -> Any:
    current = payload
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list) and part.isdecimal() and int(part) < len(current):
            current = current[int(part)]
        else:
            return _MISSING
    return current


def _matches(actual: Any, rule: Rule) -> bool:
    match rule.op:
        case "exists":
            return True
        case "not_empty":
            if isinstance(actual, str):
                return bool(actual.strip())
            return actual is not None and actual != [] and actual != {}
        case "eq":
            return _same(actual, rule.value)
        case "ne":
            return not _same(actual, rule.value)
        case "gte":
            return _is_number(actual) and actual >= rule.value
        case "lte":
            return _is_number(actual) and actual <= rule.value


def _same(left: Any, right: Any) -> bool:
    # 파이썬은 True == 1 이라서 JSON의 true와 1을 따로 구분해야 한다
    return isinstance(left, bool) == isinstance(right, bool) and left == right


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _show(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)
