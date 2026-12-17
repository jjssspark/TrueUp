from trueup.domain.rules import Rule, evaluate_rules
from trueup.domain.status import Status


def rule(op, value=None, path="a", on_fail="degraded"):
    return Rule(path=path, op=op, value=value, on_fail=on_fail)


def status(payload, *rules):
    return evaluate_rules(payload, rules).status


def test_matching_value_is_ok():
    assert status({"narrationDegraded": False}, rule("eq", False, "narrationDegraded")) == Status.OK


def test_violation_uses_on_fail_status_and_explains():
    outcome = evaluate_rules(
        {"narrationDegraded": True}, [rule("eq", False, "narrationDegraded", "degraded")]
    )
    assert outcome.status == Status.DEGRADED
    assert "narrationDegraded" in outcome.reason and "true" in outcome.reason


def test_missing_path_is_down_even_if_on_fail_is_degraded():
    assert status({"b": 1}, rule("eq", 1)) == Status.DOWN
    assert status("not an object", rule("exists")) == Status.DOWN


def test_path_walks_objects_and_lists():
    payload = {"data": {"items": [{"name": "x"}]}}
    assert status(payload, rule("eq", "x", "data.items.0.name")) == Status.OK
    assert status(payload, rule("exists", path="data.items.1.name")) == Status.DOWN


def test_true_and_one_are_not_equal():
    assert status({"a": 1}, rule("eq", True)) == Status.DEGRADED
    assert status({"a": 0}, rule("ne", False)) == Status.OK


def test_not_empty():
    for empty in (None, "", "  ", [], {}):
        assert status({"a": empty}, rule("not_empty")) == Status.DEGRADED
    assert status({"a": 0}, rule("not_empty")) == Status.OK


def test_number_bounds_are_inclusive():
    assert status({"a": 5}, rule("gte", 5), rule("lte", 5)) == Status.OK
    assert status({"a": 4}, rule("gte", 5)) == Status.DEGRADED
    assert status({"a": 6}, rule("lte", 5)) == Status.DEGRADED


def test_gte_on_text_is_violation_not_exception():
    assert status({"a": "many"}, rule("gte", 5)) == Status.DEGRADED


def test_worst_rule_wins():
    assert status({"a": 1}, rule("eq", 2), rule("eq", 2, on_fail="down")) == Status.DOWN


def test_observed_is_cut_to_200_chars():
    outcome = evaluate_rules({"a": "가" * 5000}, [rule("eq", "x")])
    assert len(outcome.observed) == 200
    assert len(outcome.reason) < 400
