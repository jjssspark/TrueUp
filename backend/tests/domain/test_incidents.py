from trueup.domain.incidents import IncidentAction, decide, threshold_for
from trueup.domain.status import Status

OK, DEGRADED, DOWN, UNKNOWN = Status.OK, Status.DEGRADED, Status.DOWN, Status.UNKNOWN


def test_one_bad_result_does_not_open():
    assert decide(None, [DOWN, OK], 2) is None
    assert decide(None, [DOWN], 2) is None


def test_two_bad_results_open_with_latest_severity():
    assert decide(None, [DOWN, DEGRADED], 2) == IncidentAction("opened", DOWN)


def test_unknown_neither_counts_nor_resets():
    assert decide(None, [DOWN, UNKNOWN, DOWN], 2) == IncidentAction("opened", DOWN)
    assert decide(None, [DOWN, UNKNOWN], 2) is None


def test_latest_unknown_changes_nothing():
    assert decide(DOWN, [UNKNOWN, OK], 2) is None
    assert decide(None, [UNKNOWN, DOWN, DOWN], 2) is None


def test_worsened_once():
    assert decide(DEGRADED, [DOWN], 2) == IncidentAction("worsened", DOWN)
    assert decide(DOWN, [DOWN], 2) is None


def test_improving_to_degraded_is_silent():
    assert decide(DOWN, [DEGRADED], 2) is None


def test_single_ok_closes():
    assert decide(DOWN, [OK], 2) == IncidentAction("closed", DOWN)
    assert decide(None, [OK], 2) is None


def test_daily_check_opens_on_first_failure():
    assert threshold_for(86400) == 1
    assert threshold_for(21600) == 2
