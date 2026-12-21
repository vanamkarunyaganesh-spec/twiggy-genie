from pathlib import Path

from app.config import Settings


def test_documented_contract_and_settings():
    readme = Path("README.md").read_text()
    assert "/api/eval/token" in readme and "/mcp" in readme
    assert "ENFORCE_OPEN_HOURS" not in readme
    assert Path("ARCHITECTURE.md").is_file()
    keys = {
        line.split("=", 1)[0].lower()
        for line in Path(".env.example").read_text().splitlines()
        if "=" in line and not line.startswith("#")
    }
    assert keys == set(Settings.model_fields)
