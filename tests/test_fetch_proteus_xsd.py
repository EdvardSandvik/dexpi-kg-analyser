"""Tests for scripts/fetch_proteus_xsd.py. No test uses the network: downloads are mocked."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import urllib.error
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "fetch_proteus_xsd.py"
LOCK_IN_REPOSITORY = Path(__file__).resolve().parents[1] / "scripts" / "proteus_xsd.lock.json"
COMMIT = "0123456789abcdef0123456789abcdef01234567"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("fetch_proteus_xsd", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["fetch_proteus_xsd"] = module
    spec.loader.exec_module(module)
    return module


fetch = _load()


def _payload(version: str) -> bytes:
    return f"<schema version='{version}'/>".encode()


class FakeDownloader:
    def __init__(self, payloads: dict[str, bytes] | None = None) -> None:
        self.urls: list[str] = []
        self.payloads = payloads or {}

    def __call__(self, url: str) -> bytes:
        self.urls.append(url)
        for version, name in fetch.SCHEMA_FILES.items():
            if fetch.download_url(COMMIT, name) == url:
                return self.payloads.get(version, _payload(version))
        raise AssertionError(f"unexpected url {url}")


@pytest.fixture
def lock(tmp_path: Path) -> Path:
    path = tmp_path / "lock.json"
    files = {
        version: {"file": name, "sha256": hashlib.sha256(_payload(version)).hexdigest()}
        for version, name in fetch.SCHEMA_FILES.items()
    }
    path.write_text(json.dumps({"repository": "x/y", "commit": COMMIT, "files": files}))
    return path


@pytest.fixture(autouse=True)
def _staged_file_present(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetch, "staged_file_present", lambda path: True)


def test_repository_lock_names_the_three_versions_with_pinned_commit() -> None:
    lock = json.loads(LOCK_IN_REPOSITORY.read_text())
    assert set(lock["files"]) == set(fetch.SCHEMA_FILES)
    assert len(lock["commit"]) == 40
    for entry in lock["files"].values():
        assert len(entry["sha256"]) == 64


def test_download_url_is_pinned_and_quoted() -> None:
    url = fetch.download_url(COMMIT, "ProteusPIDSchema 4.1.xsd")
    assert url == (
        f"https://raw.githubusercontent.com/ProteusXML/proteusxml/{COMMIT}/"
        "ProteusPIDSchema%204.1.xsd"
    )


def test_fetch_downloads_verifies_and_stores(tmp_path: Path, lock: Path) -> None:
    cache = tmp_path / "cache"
    downloader = FakeDownloader()
    assert fetch.main(["--dir", str(cache), "--lock", str(lock)], downloader) == 0
    for version, name in fetch.SCHEMA_FILES.items():
        assert (cache / version / name).read_bytes() == _payload(version)
    assert len(downloader.urls) == 3
    assert not (cache / ".staging").exists()


def test_verified_file_is_not_downloaded_or_overwritten(tmp_path: Path, lock: Path) -> None:
    cache = tmp_path / "cache"
    fetch.fetch_all(cache, lock, FakeDownloader())
    second = FakeDownloader()
    fetch.fetch_all(cache, lock, second)
    assert second.urls == []


def test_existing_file_that_does_not_match_the_lock_is_kept_and_fails(
    tmp_path: Path, lock: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cache = tmp_path / "cache"
    name = fetch.SCHEMA_FILES["4.1"]
    (cache / "4.1").mkdir(parents=True)
    (cache / "4.1" / name).write_bytes(b"edited")
    downloader = FakeDownloader()
    assert fetch.main(["--dir", str(cache), "--lock", str(lock)], downloader) == 1
    assert (cache / "4.1" / name).read_bytes() == b"edited"
    assert downloader.urls == []
    assert "does not match the lock" in capsys.readouterr().err


def test_hash_mismatch_fails_and_stores_nothing(
    tmp_path: Path, lock: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cache = tmp_path / "cache"
    downloader = FakeDownloader({"4.1": b"tampered"})
    assert fetch.main(["--dir", str(cache), "--lock", str(lock)], downloader) == 1
    assert "hash mismatch" in capsys.readouterr().err
    assert not (cache / "4.1").exists()
    assert not (cache / ".staging").exists()


def test_an_unreadable_staged_download_is_refused(
    tmp_path: Path, lock: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(fetch, "staged_file_present", lambda path: False)
    cache = tmp_path / "cache"
    assert fetch.main(["--dir", str(cache), "--lock", str(lock)], FakeDownloader()) == 1
    assert "could not be read back" in capsys.readouterr().err
    assert not (cache / "4.1").exists()


def test_download_failure_exits_3(tmp_path: Path, lock: Path) -> None:
    def failing(url: str) -> bytes:
        raise urllib.error.URLError("offline")

    assert fetch.main(["--dir", str(tmp_path / "c"), "--lock", str(lock)], failing) == 3


@pytest.mark.parametrize("content", ["not json", "{}", '{"commit": 1, "files": []}'])
def test_bad_lock_file_exits_2(tmp_path: Path, content: str) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text(content)
    assert fetch.main(["--dir", str(tmp_path / "c"), "--lock", str(bad)], FakeDownloader()) == 2


def test_missing_lock_file_exits_2(tmp_path: Path) -> None:
    missing = tmp_path / "missing.json"
    assert fetch.main(["--dir", str(tmp_path), "--lock", str(missing)], FakeDownloader()) == 2


def test_lock_with_wrong_versions_exits_2(tmp_path: Path) -> None:
    path = tmp_path / "lock.json"
    path.write_text(json.dumps({"commit": COMMIT, "files": {"4.1": {"sha256": "0" * 64}}}))
    assert fetch.main(["--dir", str(tmp_path / "c"), "--lock", str(path)], FakeDownloader()) == 2


def test_write_lock_records_hashes(tmp_path: Path) -> None:
    path = tmp_path / "lock.json"
    path.write_text(json.dumps({"commit": COMMIT, "files": {}}))
    cache = tmp_path / "cache"
    assert (
        fetch.main(["--dir", str(cache), "--lock", str(path), "--write-lock"], FakeDownloader())
        == 0
    )
    written = json.loads(path.read_text())
    assert written["commit"] == COMMIT
    for version, name in fetch.SCHEMA_FILES.items():
        assert written["files"][version] == {
            "file": name,
            "sha256": hashlib.sha256(_payload(version)).hexdigest(),
        }
    # The new lock now verifies the cache without any download.
    again = FakeDownloader()
    assert fetch.main(["--dir", str(cache), "--lock", str(path)], again) == 0
    assert again.urls == []


def test_staged_file_present_checks_the_file(tmp_path: Path) -> None:
    # Undo the autouse stub by calling the original through a fresh module load.
    real = _load()
    sample = tmp_path / "sample.xsd"
    sample.write_text("<a/>")
    assert real.staged_file_present(sample) is True
    assert real.staged_file_present(tmp_path / "does-not-exist") is False
