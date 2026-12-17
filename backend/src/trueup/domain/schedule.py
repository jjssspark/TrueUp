from datetime import datetime, timedelta

# 예약 실행이 몇 초 일찍 와도 그 시간의 검사를 건너뛰지 않게 하는 여유
TOLERANCE = timedelta(minutes=5)


def is_due(next_run_at: datetime, now: datetime) -> bool:
    return next_run_at <= now + TOLERANCE


def advance(next_run_at: datetime, interval_seconds: int, now: datetime) -> datetime:
    """원래 시간표를 지키면서, 밀린 시각은 건너뛰고 다음 시각 하나를 고른다."""
    interval = timedelta(seconds=interval_seconds)
    horizon = now + TOLERANCE
    if next_run_at > horizon:
        return next_run_at
    return next_run_at + interval * ((horizon - next_run_at) // interval + 1)
