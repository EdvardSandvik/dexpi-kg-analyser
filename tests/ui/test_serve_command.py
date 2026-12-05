"""The ``dexpi-kg serve`` command: options, help, start, stop and start errors."""

from __future__ import annotations

import io
import socket
import time
from pathlib import Path
from typing import Any

import pytest

from dexpi_kg.cli import main
from dexpi_kg.ui import server as server_module
from dexpi_kg.ui.settings import DEFAULT_MAX_UPLOAD_MB, ServerSettings, default_work_dir


def test_help_documents_every_option(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["serve", "--help"])
    assert exit_info.value.code == 0
    text = capsys.readouterr().out
    for option in ("--port", "--work-dir", "--no-browser", "--max-upload-mb"):
        assert option in text, option
    assert "127.0.0.1" in text
    assert "~/.dexpi-kg" in text
    assert str(DEFAULT_MAX_UPLOAD_MB) in text
    for abbreviation in (" KG ", " CLI ", " API ", " UI "):
        assert abbreviation not in text


def test_serve_is_listed_in_the_main_help(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--help"])
    assert "serve" in capsys.readouterr().out


@pytest.mark.parametrize(
    "argv",
    [["serve", "--port", "70000"], ["serve", "--port", "x"], ["serve", "--max-upload-mb", "0"]],
)
def test_bad_option_values_are_usage_errors(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(argv) == 2
    assert "dexpi-kg: error:" in capsys.readouterr().err


def _capture_run(monkeypatch: pytest.MonkeyPatch) -> list[ServerSettings]:
    seen: list[ServerSettings] = []

    def fake_run(settings: ServerSettings, *, stdout: Any = None) -> int:
        seen.append(settings)
        return 0

    monkeypatch.setattr(server_module, "run_server", fake_run)
    return seen


def test_options_reach_the_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    seen = _capture_run(monkeypatch)
    argv = ["serve", "--port", "8123", "--work-dir", str(tmp_path), "--no-browser"]
    assert main([*argv, "--max-upload-mb", "5"]) == 0
    settings = seen[0]
    assert settings.port == 8123
    assert settings.work_dir == tmp_path
    assert settings.open_browser is False
    assert settings.max_upload_bytes == 5 * 1024 * 1024


def test_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    seen = _capture_run(monkeypatch)
    assert main(["serve"]) == 0
    settings = seen[0]
    assert settings.port == 0
    assert settings.work_dir == tmp_path / ".dexpi-kg"
    assert settings.open_browser is True
    assert settings.max_upload_bytes == DEFAULT_MAX_UPLOAD_MB * 1024 * 1024
    assert default_work_dir() == tmp_path / ".dexpi-kg"


def test_run_server_prints_the_address_opens_the_browser_and_stops_on_ctrl_c(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    opened: list[str] = []
    monkeypatch.setattr(server_module.webbrowser, "open", opened.append)

    def interrupt(self: Any, poll_interval: float = 0.5) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(server_module.UiServer, "serve_forever", interrupt)
    out = io.StringIO()
    work = tmp_path / "work"
    code = server_module.run_server(ServerSettings(work_dir=work), stdout=out)
    assert code == 0
    text = out.getvalue()
    assert "http://127.0.0.1:" in text
    assert str(work) in text
    assert "Stopping the server." in text
    assert (work / "runs").is_dir()
    for _ in range(100):
        if opened:
            break
        time.sleep(0.01)
    assert opened
    assert opened[0].startswith("http://127.0.0.1:")


def test_no_browser_opens_nothing(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    opened: list[str] = []
    monkeypatch.setattr(server_module.webbrowser, "open", opened.append)
    monkeypatch.setattr(
        server_module.UiServer,
        "serve_forever",
        lambda self, poll_interval=0.5: (_ for _ in ()).throw(KeyboardInterrupt),
    )
    settings = ServerSettings(work_dir=tmp_path, open_browser=False)
    assert server_module.run_server(settings, stdout=io.StringIO()) == 0
    assert opened == []


def test_a_taken_port_is_a_usage_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen(1)
        port = taken.getsockname()[1]
        code = main(["serve", "--port", str(port), "--work-dir", str(tmp_path), "--no-browser"])
    assert code == 2
    assert "cannot listen on 127.0.0.1" in capsys.readouterr().err


def test_an_unusable_working_folder_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("not a folder", encoding="utf-8")
    code = main(["serve", "--work-dir", str(blocker / "work"), "--no-browser"])
    assert code == 2
    assert "cannot use the working folder" in capsys.readouterr().err
