import os
import socket
import subprocess
import sys
import time
from datetime import datetime

import httpx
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


@pytest.fixture(scope="session")
def url(tmp_path_factory):
    folder = tmp_path_factory.mktemp("live")
    env = dict(
        os.environ,
        DATABASE_URL=f"sqlite:///{folder}/live.db",
        ENFORCE_OPEN_HOURS="false",
        GEMINI_API_KEY="",
        GROQ_API_KEY="",
    )
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    subprocess.run([sys.executable, "-m", "app.seed"], env=env, check=True)
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "--app-dir",
            "tests",
            "provider_fixture:app",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        env=env,
    )
    try:
        for _ in range(120):
            try:
                if httpx.get(base + "/health", timeout=1, trust_env=False).is_success:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        else:
            pytest.fail("Test server did not start")
        yield base
    finally:
        proc.terminate()
        proc.wait(timeout=10)
