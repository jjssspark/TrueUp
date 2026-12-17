from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from trueup.config import get_settings


@lru_cache
def session_factory() -> sessionmaker[Session]:
    # Neon은 5분 쉬면 멈추면서 연결을 끊는다. 쓰기 전에 살아 있는지 확인한다
    engine = create_engine(
        get_settings().database_url.get_secret_value(),
        pool_pre_ping=True,
        hide_parameters=True,
        connect_args={"connect_timeout": 15},
    )
    return sessionmaker(engine, expire_on_commit=False)
