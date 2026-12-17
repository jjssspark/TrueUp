import copy

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from factories import NOW
from trueup.models import Check, Service
from trueup.seed import DEFAULT_PATH, apply_seed, load_seed

DATA = {
    "services": [
        {
            "slug": "a",
            "name": "A",
            "url": "https://a.com",
            "checks": [
                {
                    "slug": "home",
                    "name": "첫 화면",
                    "kind": "http",
                    "interval_seconds": 3600,
                    "config": {"url": "https://a.com"},
                }
            ],
        }
    ]
}


def test_seed_twice_keeps_next_run_at_and_updates_config(db):
    apply_seed(db, DATA, NOW)
    check = db.scalar(select(Check))
    assert check.next_run_at == NOW
    changed = copy.deepcopy(DATA)
    changed["services"][0]["checks"][0]["config"]["slow_ms"] = 5000
    apply_seed(db, changed, NOW.replace(hour=20))
    db.refresh(check)
    assert db.scalar(select(func.count()).select_from(Check)) == 1
    assert check.next_run_at == NOW
    assert check.config["slow_ms"] == 5000


def test_seed_rejects_invalid_config_and_saves_nothing(db):
    broken = copy.deepcopy(DATA)
    broken["services"].append({**broken["services"][0], "slug": "b"})
    broken["services"][1]["checks"] = [
        {**DATA["services"][0]["checks"][0], "config": {"url": "https://a.com", "typo": 1}}
    ]
    with pytest.raises(ValidationError):
        apply_seed(db, broken, NOW)
    assert db.scalar(select(func.count()).select_from(Service)) == 0


def test_removed_check_is_disabled_not_deleted_and_can_return(db):
    apply_seed(db, DATA, NOW)
    apply_seed(db, {"services": []}, NOW)
    check = db.scalar(select(Check))
    assert check.is_enabled is False
    apply_seed(db, DATA, NOW)
    db.refresh(check)
    assert check.is_enabled is True


def test_real_seed_file_is_valid(db):
    apply_seed(db, load_seed(DEFAULT_PATH), NOW)
    kinds = list(db.scalars(select(Check.kind)))
    assert kinds.count("deploy_lag") == 3
    assert kinds.count("json_rule") == 1


def test_new_check_is_aligned_to_tick_time(db):
    apply_seed(db, DATA, NOW.replace(minute=48))
    assert db.scalar(select(Check.next_run_at)) == NOW
