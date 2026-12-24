import os
import tempfile

# Must be set before the app is imported.
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"

import pytest

from app import services
from app.db import session_scope
from app.seed import seed


@pytest.fixture(scope="session", autouse=True)
def database():
    seed()


@pytest.fixture
def open_all_day(monkeypatch):
    """Tests must not depend on the time of day; is_open=false still applies."""
    monkeypatch.setattr(services.rules, "is_open_now", lambda rest, now: rest.is_open)


@pytest.fixture
def db():
    with session_scope() as session:
        yield session
