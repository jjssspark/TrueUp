from dataclasses import dataclass
from enum import StrEnum


class Status(StrEnum):
    OK = "ok"
    DEGRADED = "degraded"
    DOWN = "down"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Outcome:
    status: Status
    reason: str
    latency_ms: int | None = None
    wake_ms: int | None = None
    http_status: int | None = None
    observed: str | None = None
