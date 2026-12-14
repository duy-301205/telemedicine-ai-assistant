from pathlib import Path

import pytest
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool, QueuePool

from app.core.extraction_config import load_extraction_config
from app.db.probe import create_database_engine
from app.main import _server_bind


def test_extraction_config_supports_minimal_thinking_level(tmp_path: Path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text('{"version": 1, "documents": []}', encoding="utf-8")
    cfg = load_extraction_config(
        {
            "MEDICAL_RECORD_AI_PROVIDER": "gemini",
            "GEMINI_API_KEY": "test-key",
            "GEMINI_MODEL": "gemini-3.5-flash-lite",
            "GEMINI_THINKING_LEVEL": "minimal",
            "MEDICAL_RECORD_AI_SYNTHETIC_MANIFEST": str(manifest),
        }
    )
    assert cfg.thinking_level == "minimal"
    assert cfg.model == "gemini-3.5-flash-lite"


def test_server_bind_reads_host_and_port(monkeypatch):
    monkeypatch.delenv("HOST", raising=False)
    monkeypatch.delenv("PORT", raising=False)
    assert _server_bind() == ("127.0.0.1", 8000)

    monkeypatch.setenv("HOST", "0.0.0.0")
    monkeypatch.setenv("PORT", "10000")
    assert _server_bind() == ("0.0.0.0", 10000)

    monkeypatch.setenv("PORT", "not-a-port")
    with pytest.raises(ValueError):
        _server_bind()


def test_create_database_engine_pool_modes(monkeypatch):
    url = make_url("postgresql+psycopg://user:pass@localhost/db")
    monkeypatch.delenv("DB_POOL_SIZE", raising=False)
    null_engine = create_database_engine(url)
    assert isinstance(null_engine.pool, NullPool)
    null_engine.dispose()

    monkeypatch.setenv("DB_POOL_SIZE", "3")
    monkeypatch.setenv("DB_CONNECT_TIMEOUT", "10")
    monkeypatch.setenv("DB_STATEMENT_TIMEOUT_MS", "10000")
    queue_engine = create_database_engine(url)
    assert isinstance(queue_engine.pool, QueuePool)
    assert queue_engine.pool.size() == 3
    queue_engine.dispose()
