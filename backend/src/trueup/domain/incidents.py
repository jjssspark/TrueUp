from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from trueup.domain.status import Status

DAY_SECONDS = 86400


@dataclass(frozen=True)
class IncidentAction:
    kind: Literal["opened", "worsened", "closed"]
    severity: Status


def threshold_for(interval_seconds: int) -> int:
    # 하루 1번 검사를 2번 기다리면 이틀 뒤에야 알게 된다
    return 1 if interval_seconds >= DAY_SECONDS else 2


def decide(
    open_severity: Status | None, recent: Sequence[Status], threshold: int
) -> IncidentAction | None:
    """recent는 최신 결과가 맨 앞이다."""
    if not recent or recent[0] == Status.UNKNOWN:
        return None
    latest = recent[0]
    if open_severity is not None:
        if latest == Status.OK:
            return IncidentAction("closed", open_severity)
        if latest == Status.DOWN and open_severity == Status.DEGRADED:
            return IncidentAction("worsened", Status.DOWN)
        return None
    known = [status for status in recent if status != Status.UNKNOWN][:threshold]
    if len(known) == threshold and Status.OK not in known:
        return IncidentAction("opened", latest)
    return None
