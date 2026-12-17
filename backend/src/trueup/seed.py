import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from trueup.db import session_factory
from trueup.domain.schedule import latest_slot
from trueup.logging import configure_logging
from trueup.models import Check, Service
from trueup.probes.registry import parse_config

logger = logging.getLogger(__name__)
DEFAULT_PATH = Path(__file__).resolve().parents[2] / "seed" / "services.json"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CheckSeed(_Strict):
    slug: str
    name: str
    kind: Literal["http", "json_rule", "deploy_lag"]
    interval_seconds: int = Field(ge=3600)
    config: dict[str, Any]

    @model_validator(mode="after")
    def config_matches_kind(self):
        parse_config(self.kind, self.config)
        return self


class ServiceSeed(_Strict):
    slug: str
    name: str
    url: str
    repo: str | None = None
    checks: list[CheckSeed]


class SeedFile(_Strict):
    services: list[ServiceSeed]


def load_seed(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def apply_seed(session: Session, data: dict[str, Any], now: datetime) -> None:
    """파일에 있는 검사를 등록하거나 고친다. 파일에서 빠진 검사는 끄고 기록은 남긴다."""
    seed = SeedFile.model_validate(data)
    session.execute(update(Check).values(is_enabled=False))
    for item in seed.services:
        service = session.scalar(select(Service).where(Service.slug == item.slug))
        if service is None:
            service = Service(slug=item.slug)
            session.add(service)
        service.name, service.url, service.repo = item.name, item.url, item.repo
        session.flush()
        for entry in item.checks:
            check = session.scalar(
                select(Check).where(Check.service_id == service.id, Check.slug == entry.slug)
            )
            if check is None:
                check = Check(service_id=service.id, slug=entry.slug, next_run_at=latest_slot(now))
                session.add(check)
            check.name, check.kind, check.config = entry.name, entry.kind, entry.config
            check.interval_seconds, check.is_enabled = entry.interval_seconds, True
            session.flush()


if __name__ == "__main__":
    configure_logging()
    with session_factory().begin() as db:
        apply_seed(db, load_seed(DEFAULT_PATH), datetime.now(UTC))
    logger.info("검사 대상 등록 끝", extra={"event": "seed.finished"})
