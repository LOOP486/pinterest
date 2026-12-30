"""Every test uses disposable settings. An external request is a test failure."""

import socket
import pytest


@pytest.fixture(autouse=True)
def offline(tmp_path, monkeypatch):
    from app import config, db

    real_connect = socket.socket.connect

    def blocked(sock, address):
        if isinstance(address, tuple) and address[0] in {"127.0.0.1", "::1"}:
            return real_connect(sock, address)
        pytest.fail("unexpected network connection")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")
    for name, suffix in (
        ("LIBRARY_DIR", "library"),
        ("IMAGE_DIR", "images"),
        ("EXPORT_DIR", "exports"),
        ("DB_PATH", "refboard.db"),
    ):
        monkeypatch.setattr(config, name, config.DATA_DIR / suffix)
    monkeypatch.setattr(db, "DB_PATH", config.DB_PATH)
    for name in (
        "AI_PROVIDER",
        "PINTEREST_SESS",
        "DEEPSEEK_API_KEY",
        "OPENAI_API_KEY",
        "CLAUDE_API_KEY",
        "DEEPSEEK_SKIP",
        "PINTEREST_ENABLED",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("RBF_OUTPUT_ROOT", str(tmp_path / "out"))
    config.reload_runtime_config_from_env()
