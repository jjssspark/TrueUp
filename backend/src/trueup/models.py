from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    MetaData,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING = {
    "pk": "pk_%(table_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)
    type_annotation_map = {str: Text, datetime: DateTime(timezone=True), dict[str, Any]: JSONB}

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Service(Base):
    __tablename__ = "services"

    slug: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]
    url: Mapped[str]
    repo: Mapped[str | None]


class Check(Base):
    __tablename__ = "checks"
    __table_args__ = (
        UniqueConstraint("service_id", "slug"),
        CheckConstraint("kind IN ('http', 'json_rule', 'deploy_lag')", name="kind"),
        CheckConstraint("interval_seconds > 0", name="interval_positive"),
    )

    service_id: Mapped[int] = mapped_column(ForeignKey("services.id", ondelete="RESTRICT"))
    slug: Mapped[str]
    name: Mapped[str]
    kind: Mapped[str]
    config: Mapped[dict[str, Any]]
    interval_seconds: Mapped[int]
    next_run_at: Mapped[datetime]
    is_enabled: Mapped[bool] = mapped_column(server_default=text("true"), default=True)


class Tick(Base):
    __tablename__ = "ticks"

    finished_at: Mapped[datetime | None]
    job_count: Mapped[int]


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        UniqueConstraint("check_id", "scheduled_for"),
        CheckConstraint("status IN ('pending', 'running', 'done')", name="status"),
        Index("idx_jobs_unfinished", "scheduled_for", postgresql_where=text("status <> 'done'")),
        Index("idx_jobs_tick_id", "tick_id"),
    )

    tick_id: Mapped[int] = mapped_column(ForeignKey("ticks.id", ondelete="RESTRICT"))
    check_id: Mapped[int] = mapped_column(ForeignKey("checks.id", ondelete="RESTRICT"))
    scheduled_for: Mapped[datetime]
    status: Mapped[str] = mapped_column(server_default="pending", default="pending")
    attempt: Mapped[int] = mapped_column(server_default="0", default=0)
    lease_until: Mapped[datetime | None]


class CheckResult(Base):
    __tablename__ = "check_results"
    __table_args__ = (
        CheckConstraint("status IN ('ok', 'degraded', 'down', 'unknown')", name="status"),
        Index("idx_check_results_check_id_created_at", "check_id", "created_at"),
        Index("idx_check_results_created_at", "created_at"),
    )

    job_id: Mapped[int] = mapped_column(ForeignKey("jobs.id", ondelete="RESTRICT"), unique=True)
    check_id: Mapped[int] = mapped_column(ForeignKey("checks.id", ondelete="RESTRICT"))
    status: Mapped[str]
    reason: Mapped[str]
    latency_ms: Mapped[int | None]
    wake_ms: Mapped[int | None]
    http_status: Mapped[int | None]
    observed: Mapped[str | None]


class Incident(Base):
    __tablename__ = "incidents"
    __table_args__ = (
        CheckConstraint("severity IN ('degraded', 'down')", name="severity"),
        Index(
            "uq_incidents_open_check_id",
            "check_id",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
        Index("idx_incidents_check_id_opened_at", "check_id", "opened_at"),
    )

    check_id: Mapped[int] = mapped_column(ForeignKey("checks.id", ondelete="RESTRICT"))
    severity: Mapped[str]
    opened_at: Mapped[datetime]
    closed_at: Mapped[datetime | None]


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint("kind IN ('opened', 'worsened', 'closed')", name="kind"),
        Index("idx_notifications_unsent", "id", postgresql_where=text("sent_at IS NULL")),
        Index("idx_notifications_incident_id", "incident_id"),
    )

    incident_id: Mapped[int] = mapped_column(ForeignKey("incidents.id", ondelete="RESTRICT"))
    kind: Mapped[str]
    message: Mapped[str]
    sent_at: Mapped[datetime | None]
    failure_count: Mapped[int] = mapped_column(server_default="0", default=0)
