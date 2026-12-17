import pytest
from pydantic import ValidationError

from trueup.config import Settings

REQUIRED = {"database_url": "postgresql+psycopg://u:p@h/db", "tick_token": "x" * 32}


def test_production_refuses_private_targets():
    with pytest.raises(ValidationError, match="allow_private_targets"):
        Settings(environment="production", allow_private_targets=True, **REQUIRED)


def test_tick_token_must_be_at_least_32_chars():
    with pytest.raises(ValidationError, match="tick_token"):
        Settings(**{**REQUIRED, "tick_token": "short"})


def test_production_requires_alert_address():
    with pytest.raises(ValidationError, match="discord_webhook_url"):
        Settings(environment="production", **REQUIRED)
    Settings(environment="production", discord_webhook_url="https://example.com/x", **REQUIRED)


def test_empty_optional_secret_is_none():
    assert Settings(discord_webhook_url="", **REQUIRED).discord_webhook_url is None


def test_plain_postgres_url_uses_psycopg_driver():
    settings = Settings(**{**REQUIRED, "database_url": "postgresql://u:p@h/db?sslmode=require"})
    assert settings.database_url.get_secret_value().startswith("postgresql+psycopg://u:p@h/db")


def test_secrets_are_not_in_repr():
    assert "x" * 32 not in repr(Settings(**REQUIRED))


def test_web_token_is_optional_but_not_short(monkeypatch):
    monkeypatch.delenv("WEB_TOKEN")
    assert Settings(web_token="", **REQUIRED).web_token is None
    with pytest.raises(ValidationError, match="web_token"):
        Settings(web_token="short", **REQUIRED)


def test_refresher_needs_both_address_and_token():
    from trueup.api.app import build_refresher

    both = {"web_url": "https://example.com", "web_token": "w" * 32}
    assert build_refresher(Settings(**both, **REQUIRED)) is not None
    for missing in both:
        assert build_refresher(Settings(**{**both, missing: ""}, **REQUIRED)) is None
