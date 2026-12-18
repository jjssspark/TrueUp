import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+psycopg://trueup:trueup-local-only@localhost:5455/trueup_test"
)
os.environ["ENVIRONMENT"] = "test"
os.environ["TICK_TOKEN"] = "t" * 40
os.environ["WEB_TOKEN"] = "w" * 40

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, make_url, text

BACKEND = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def migrated():
    url = make_url(os.environ["DATABASE_URL"])
    assert url.database.endswith("_test"), "테스트는 _test로 끝나는 DB에서만 돌린다"
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{url.database}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()
    command.upgrade(Config(str(BACKEND / "alembic.ini")), "head")


@pytest.fixture
def sessions(migrated):
    from trueup.db import session_factory
    from trueup.models import Base

    factory = session_factory()
    with factory.begin() as session:
        tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
        session.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    return factory


@pytest.fixture
def db(sessions):
    with sessions() as session:
        yield session
