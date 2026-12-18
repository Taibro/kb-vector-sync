import pytest

from app.config import load_config


def test_load_config_only_requires_api_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("DRY_RUN", raising=False)
    monkeypatch.setenv("API_KEY", "sk-test-123")
    cfg = load_config()
    assert cfg.api_key == "sk-test-123"
    assert cfg.chunk_max_tokens == 800
    assert cfg.chunk_overlap_tokens == 200
    assert cfg.dry_run is False


def test_load_config_accepts_openai_api_key(monkeypatch):
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-456")
    cfg = load_config()
    assert cfg.api_key == "sk-openai-456"


def test_load_config_dry_run_without_key(monkeypatch):
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("DRY_RUN", "true")
    cfg = load_config()
    assert cfg.dry_run is True
    assert cfg.api_key == ""


def test_load_config_rejects_missing_key_when_not_dry_run(monkeypatch):
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("DRY_RUN", "false")
    with pytest.raises(ValueError, match="API_KEY"):
        load_config()


def test_load_config_rejects_invalid_overlap(monkeypatch):
    monkeypatch.setenv("API_KEY", "sk-test")
    monkeypatch.setenv("CHUNK_MAX_TOKENS", "800")
    monkeypatch.setenv("CHUNK_OVERLAP_TOKENS", "401")
    with pytest.raises(ValueError, match="chunk_overlap_tokens"):
        load_config()
