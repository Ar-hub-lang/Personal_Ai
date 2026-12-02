from contextlib import closing
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest

import setup


def test_windows_reuses_ollama_and_pulls_only_the_missing_model(monkeypatch):
    binary = Path("ollama.exe")
    running = Mock()
    pull = Mock()
    monkeypatch.setattr(setup.subprocess, "Popen", running)
    monkeypatch.setattr(setup.subprocess, "run", pull)
    monkeypatch.setattr(setup, "installed_models", Mock(side_effect=[set(setup.MODELS[:-1]), set(setup.MODELS)]))

    setup.ensure_models(binary, True, 11435)

    running.assert_not_called()
    args, = pull.call_args.args
    assert args == [binary, "pull", setup.MODELS[-1]]
    assert pull.call_args.kwargs["env"]["OLLAMA_HOST"] == "127.0.0.1:11435"


def test_mac_stops_only_the_temporary_server_if_a_pull_fails(monkeypatch, tmp_path):
    binary = Path("ollama")
    server = Mock()
    server.poll.return_value = None
    launch = Mock(return_value=server)
    monkeypatch.setattr(setup, "ROOT", tmp_path)
    monkeypatch.setattr(setup, "available_port", lambda: 12345)
    monkeypatch.setattr(setup, "installed_models", lambda _: set())
    monkeypatch.setattr(setup.subprocess, "Popen", launch)
    monkeypatch.setattr(setup.subprocess, "run", Mock(side_effect=OSError("Pull interrupted")))

    with pytest.raises(OSError, match="Pull interrupted"):
        setup.ensure_models(binary, False, 11434)

    assert launch.call_args.args == ([binary, "serve"],)
    assert launch.call_args.kwargs["env"]["OLLAMA_HOST"] == "127.0.0.1:12345"
    assert launch.call_args.kwargs["env"]["OLLAMA_MODELS"] == str(tmp_path / "models")
    server.terminate.assert_called_once()


def test_bad_installer_digest_stops_before_installation(monkeypatch, tmp_path):
    monkeypatch.setattr(setup, "urlopen", lambda *_args, **_kwargs: closing(BytesIO(b"wrong installer")))

    with pytest.raises(RuntimeError, match="checksum"):
        setup.download_asset("OllamaSetup.exe", setup.WINDOWS_SHA256, tmp_path)


def test_windows_setup_uses_pinned_native_installer_when_cli_is_missing(monkeypatch):
    executable = Path("installed") / "ollama.exe"
    monkeypatch.setattr(setup, "windows_ollama", Mock(side_effect=[None, executable]))
    download = Mock(return_value=Path("OllamaSetup.exe"))
    run = Mock()
    monkeypatch.setattr(setup, "download_asset", download)
    monkeypatch.setattr(setup.subprocess, "run", run)

    assert setup.install_windows_ollama() == executable
    assert download.call_args.args[:2] == ("OllamaSetup.exe", setup.WINDOWS_SHA256)
    run.assert_called_once_with([Path("OllamaSetup.exe")], check=True)
