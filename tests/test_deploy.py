from pathlib import Path

import httpx
import pytest


def test_frontend_build(url):
    """Smoke-test the same relative path used by the container."""
    if not Path("web/dist/index.html").exists():
        pytest.skip("Build the React client first")
    home = httpx.get(url + "/", trust_env=False)
    assert home.status_code == 200
    assert 'id="root"' in home.text
    import re

    assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', home.text)
    assert assets and all(httpx.get(url + path, trust_env=False).is_success for path in assets)
    assert httpx.get(url + "/health", trust_env=False).json() == {"status": "ok"}


def test_discovery(url):
    with httpx.Client(base_url=url, trust_env=False) as client:
        for path in [
            "/.well-known/oauth-authorization-server",
            "/.well-known/oauth-protected-resource/mcp",
            "/api/nope",
        ]:
            assert client.get(path).status_code == 404
        for path in ["/mcp", "/mcp/"]:
            assert client.post(path).status_code == 401
