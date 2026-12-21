from datetime import datetime

import pytest
from sqlalchemy.orm import Session

from app.db import make_engine
from app.domain.hours import IST
from app.seed import seed


@pytest.fixture(scope="session")
def database(tmp_path_factory):
    path = tmp_path_factory.mktemp("db") / "test.db"
    target = make_engine(f"sqlite:///{path}")
    seed(target)
    yield target
    target.dispose()


@pytest.fixture
def db(database):
    with Session(database) as session:
        yield session


@pytest.fixture
def evening():
    # Both shifts are open at 19:00. Tests never depend on the machine clock.
    return datetime(2026, 12, 21, 19, tzinfo=IST)
