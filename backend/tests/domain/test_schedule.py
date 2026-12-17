from datetime import UTC, datetime, timedelta

import pytest

from trueup.domain.schedule import advance, is_due, latest_slot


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


def test_latest_slot_is_the_last_17_minute_mark():
    assert latest_slot(at(10, 40)) == at(10, 17)
    assert latest_slot(at(10, 5)) == at(9, 17)


@pytest.mark.parametrize("deployed_minute", range(0, 60, 6))
def test_hourly_check_runs_every_hour_even_with_late_ticks(deployed_minute):
    next_run_at = latest_slot(at(0, deployed_minute))
    late_minutes = [1, 15, 3, 12, 0, 14, 2, 9, 15, 1, 7, 13]
    runs = 0
    for hour, late in enumerate(late_minutes, 1):
        now = at(hour, 17) + timedelta(minutes=late)
        if is_due(next_run_at, now):
            runs += 1
            next_run_at = advance(next_run_at, 3600, now)
    assert runs == len(late_minutes)
