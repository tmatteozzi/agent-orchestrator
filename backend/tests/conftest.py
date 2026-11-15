import os
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

ENV = Path(__file__).resolve().parent.parent / ".env"


def _test_url() -> str:
    if os.environ.get("TEST_DATABASE_URL"):
        return os.environ["TEST_DATABASE_URL"]
    if ENV.exists():
        m = re.search(r"^TEST_DATABASE_URL=(.+)$", ENV.read_text(), re.M)
        if m:
            return m.group(1).strip()
    return "postgresql+psycopg://app:app@localhost:5432/app_test"


from app.db import Base, get_db  # noqa: E402
from app import models  # noqa: E402,F401
from app.main import app  # noqa: E402

engine = create_engine(_test_url(), pool_pre_ping=True)
TestingSession = sessionmaker(bind=engine, expire_on_commit=False)


@pytest.fixture(scope="session", autouse=True)
def _schema():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield


@pytest.fixture(autouse=True)
def _clean():
    with engine.begin() as c:
        c.execute(text("TRUNCATE users CASCADE"))


def _override():
    db = TestingSession()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def client():
    app.dependency_overrides[get_db] = _override
    yield TestClient(app)
    app.dependency_overrides.clear()
