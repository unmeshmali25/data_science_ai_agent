"""Smoke tests for ds_agent.config and CLI."""

from __future__ import annotations

from pathlib import Path

import pytest
from typer.testing import CliRunner

from ds_agent import config
from ds_agent.cli import app


def test_load_env_does_not_leak_parent_env(tmp_path: Path) -> None:
    missing = tmp_path / "does_not_exist.env"
    assert config.load_env(missing) is None


def test_openrouter_key_validation(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("OPENROUTER_API_KEY=sk-or-replace-me\n", encoding="utf-8")
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)

    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        config.get_openrouter_api_key()


def test_default_model_slugs(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config, "PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("DS_AGENT_MODEL", raising=False)
    monkeypatch.delenv("DS_JUDGE_MODEL", raising=False)

    assert config.get_agent_model_slug() == config.DEFAULT_AGENT_MODEL
    assert config.get_judge_model_slug() == config.DEFAULT_JUDGE_MODEL


def test_cli_version_and_doctor() -> None:
    runner = CliRunner()
    res_ver = runner.invoke(app, ["version"])
    assert res_ver.exit_code == 0
    assert "ds-agent 0.1.0" in res_ver.stdout

    res_doc = runner.invoke(app, ["doctor"])
    assert res_doc.exit_code == 0
    assert "ds-agent doctor" in res_doc.stdout
