import httpx
import pytest
from pathlib import Path


def test_frontend_build(url):
    """Smoke-test the same relative path used by the container."""
    if not Path("web/dist/index.html").exists():
        pytest.skip("Build the React client first")
    home = httpx.get(url + "/", trust_env=False)
    assert home.status_code == 200
    assert 'id="root"' in home.text
    assert httpx.get(url + "/health", trust_env=False).json() == {"status": "ok"}
