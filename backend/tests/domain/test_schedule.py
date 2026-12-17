from datetime import UTC, datetime

from trueup.domain.schedule import advance, is_due


def at(hour, minute, second=0):
    return datetime(2026, 12, 17, hour, minute, second, tzinfo=UTC)


def test_tick_arriving_20_seconds_early_is_still_due():
    assert is_due(at(10, 17), at(10, 16, 40))


def test_check_is_not_due_half_an_interval_early():
    assert not is_due(at(10, 17), at(9, 47))


def test_advance_skips_missed_slots_once():
    assert advance(at(10, 17), 3600, at(13, 40)) == at(14, 17)


def test_early_run_moves_to_next_hour():
    assert advance(at(10, 17), 3600, at(10, 16, 40)) == at(11, 17)


def test_advanced_check_is_never_immediately_due():
    now = at(11, 13)
    assert not is_due(advance(at(10, 17), 3600, now), now)
