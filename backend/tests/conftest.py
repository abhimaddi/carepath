import os, sys
from pathlib import Path

os.environ.update(
    DATABASE_URL=os.environ.get("TEST_DATABASE_URL", "sqlite://"),
    WORKER_ENABLED="false",
    ADVOCATE_PROVIDER="deterministic",
    STAFF_TOKEN="test-staff",
    SESSION_SECRET="test-signing-secret",
    WEBHOOK_SECRET="test-hook",
)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app import db, main, worker, network


@pytest.fixture
def database(monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        from sqlalchemy import text
        from uuid import uuid4

        schema = "carepath_test_" + uuid4().hex
        admin = create_engine(url)
        with admin.begin() as connection:
            connection.execute(text(f"CREATE SCHEMA {schema}"))
        engine = create_engine(url, connect_args={"options": f"-csearch_path={schema}"})
    else:
        engine = create_engine(
            "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
    db.Base.metadata.create_all(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    for module in (db, main, worker, network):
        monkeypatch.setattr(module, "Session", factory)
    yield factory
    engine.dispose()
    if url:
        with admin.begin() as connection:
            connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()
