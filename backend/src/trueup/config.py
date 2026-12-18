from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file="../.env", extra="ignore", hide_input_in_errors=True)

    environment: Literal["development", "test", "production"] = "development"
    database_url: SecretStr
    tick_token: SecretStr = Field(min_length=32)
    discord_webhook_url: SecretStr | None = None
    github_token: SecretStr | None = None
    web_url: str | None = None
    web_token: SecretStr | None = Field(default=None, min_length=32)
    allow_private_targets: bool = False

    @field_validator("discord_webhook_url", "github_token", "web_url", "web_token", mode="before")
    @classmethod
    def empty_is_none(cls, value):
        return value or None

    @field_validator("database_url", mode="before")
    @classmethod
    def use_psycopg_driver(cls, value):
        # Neon이 주는 주소는 postgresql://로 시작하는데, SQLAlchemy는 이걸 psycopg2로 해석한다
        if isinstance(value, str) and value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+psycopg://", 1)
        return value

    @model_validator(mode="after")
    def check_production(self):
        if self.environment == "production" and self.allow_private_targets:
            raise ValueError("allow_private_targets는 production에서 켤 수 없습니다")
        if self.environment == "production" and self.discord_webhook_url is None:
            raise ValueError("production에는 discord_webhook_url이 있어야 합니다")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
