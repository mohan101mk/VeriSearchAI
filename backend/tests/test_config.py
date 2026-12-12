"""Settings: what an operator's .env turns into."""

from __future__ import annotations

from pathlib import Path

from app.config import Settings


def test_blank_keys_from_env_example_mean_mock_mode(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text("GOOGLE_API_KEY=\nTAVILY_API_KEY=   \n", encoding="utf-8")
    settings = Settings(_env_file=env)  # type: ignore[call-arg]
    assert settings.google_api_key is None and settings.tavily_api_key is None
    assert settings.mock_mode


def test_env_example_lists_every_setting_and_parses() -> None:
    example = Path(__file__).resolve().parents[2] / ".env.example"
    keys = {
        line.split("=", 1)[0]
        for line in example.read_text(encoding="utf-8").splitlines()
        if line and line[0].isupper() and "=" in line
    }
    assert {name.upper() for name in Settings.model_fields} <= keys
    Settings(_env_file=example)  # type: ignore[call-arg]
