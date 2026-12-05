"""Tests for scripts/fetch_viz_vendor.py. No test uses the network: downloads are mocked."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import io
import json
import sys
import tarfile
import urllib.error
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "fetch_viz_vendor.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("fetch_viz_vendor", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["fetch_viz_vendor"] = module
    spec.loader.exec_module(module)
    return module


fetch = _load()


def tarball(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, content in files.items():
            info = tarfile.TarInfo(f"package/{name}")
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


PAYLOAD = tarball({"dist/a.min.js": b"var a=1;", "LICENSE": b"MIT text"})
INTEGRITY = "sha512-" + base64.b64encode(hashlib.sha512(PAYLOAD).digest()).decode()


class FakeDownloader:
    def __init__(self, payload: bytes = PAYLOAD) -> None:
        self.urls: list[str] = []
        self.payload = payload

    def __call__(self, url: str) -> bytes:
        self.urls.append(url)
        return self.payload


@pytest.fixture
def lock(tmp_path: Path) -> Path:
    path = tmp_path / "lock.json"
    path.write_text(
        json.dumps(
            {
                "packages": [
                    {
                        "name": "demo",
                        "version": "1.0.0",
                        "licence": "MIT",
                        "tarball": "https://registry.npmjs.org/demo/-/demo-1.0.0.tgz",
                        "integrity": INTEGRITY,
                        "files": [
                            {
                                "member": "dist/a.min.js",
                                "target": "a.min.js",
                                "sha256": hashlib.sha256(b"var a=1;").hexdigest(),
                            },
                            {
                                "member": "LICENSE",
                                "target": "a.LICENSE",
                                "sha256": hashlib.sha256(b"MIT text").hexdigest(),
                            },
                        ],
                    }
                ]
            }
        )
    )
    return path


@pytest.fixture(autouse=True)
def staged_file_present(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetch, "staged_file_present", lambda path: True)


def run(tmp_path: Path, lock: Path, downloader: FakeDownloader, *extra: str) -> int:
    return int(
        fetch.main(
            [
                "--dir",
                str(tmp_path / "cache"),
                "--lock",
                str(lock),
                "--vendor-dir",
                str(tmp_path / "v"),
                *extra,
            ],
            downloader,
        )
    )


def test_fetch_writes_the_verified_files(tmp_path: Path, lock: Path) -> None:
    downloader = FakeDownloader()
    assert run(tmp_path, lock, downloader) == 0
    assert (tmp_path / "v" / "a.min.js").read_bytes() == b"var a=1;"
    assert (tmp_path / "v" / "a.LICENSE").read_bytes() == b"MIT text"
    assert not (tmp_path / "cache" / ".staging").exists()


def test_a_matching_vendor_folder_is_not_downloaded_again(tmp_path: Path, lock: Path) -> None:
    run(tmp_path, lock, FakeDownloader())
    again = FakeDownloader()
    assert run(tmp_path, lock, again) == 0
    assert again.urls == []


def test_integrity_mismatch_writes_nothing(
    tmp_path: Path, lock: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        run(tmp_path, lock, FakeDownloader(tarball({"LICENSE": b"x", "dist/a.min.js": b"y"}))) == 1
    )
    assert "integrity mismatch" in capsys.readouterr().err
    assert not (tmp_path / "v").exists()


def test_an_unreadable_staged_download_is_refused(
    tmp_path: Path, lock: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(fetch, "staged_file_present", lambda path: False)
    assert run(tmp_path, lock, FakeDownloader()) == 1
    assert "could not be read back" in capsys.readouterr().err
    assert not (tmp_path / "v").exists()


def test_a_download_failure_exits_3(tmp_path: Path, lock: Path) -> None:
    def failing(url: str) -> bytes:
        raise urllib.error.URLError("offline")

    assert (
        fetch.main(
            ["--dir", str(tmp_path), "--lock", str(lock), "--vendor-dir", str(tmp_path / "v")],
            failing,
        )
        == 3
    )


@pytest.mark.parametrize("content", ["not json", "{}", '{"packages": [{"name": "x"}]}'])
def test_a_bad_lock_file_exits_2(tmp_path: Path, content: str) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text(content)
    assert run(tmp_path, bad, FakeDownloader()) == 2


def test_write_lock_records_integrity_and_hashes(tmp_path: Path, lock: Path) -> None:
    data = json.loads(lock.read_text())
    data["packages"][0]["integrity"] = ""
    for entry in data["packages"][0]["files"]:
        entry["sha256"] = ""
    lock.write_text(json.dumps(data))
    assert run(tmp_path, lock, FakeDownloader(), "--write-lock") == 0
    written = json.loads(lock.read_text())["packages"][0]
    assert written["integrity"] == INTEGRITY
    assert [f["sha256"] for f in written["files"]] == [
        hashlib.sha256(b"var a=1;").hexdigest(),
        hashlib.sha256(b"MIT text").hexdigest(),
    ]


def test_the_repository_lock_pins_six_packages() -> None:
    lock = json.loads((SCRIPT.with_name("viz_vendor.lock.json")).read_text())
    assert [p["name"] for p in lock["packages"]] == [
        "cytoscape",
        "cytoscape-dagre",
        "@dagrejs/dagre",
        "cytoscape-fcose",
        "cose-base",
        "layout-base",
    ]


def test_fetch_writes_the_versions_file_from_the_lock(tmp_path: Path, lock: Path) -> None:
    assert run(tmp_path, lock, FakeDownloader()) == 0
    written = tmp_path / "v" / "versions.json"
    assert json.loads(written.read_text(encoding="utf-8")) == {"demo": "1.0.0"}
    assert written.read_text(encoding="utf-8").endswith("}\n")


def test_the_versions_file_follows_a_changed_lock_without_a_download(
    tmp_path: Path, lock: Path
) -> None:
    run(tmp_path, lock, FakeDownloader())
    stale = tmp_path / "v" / "versions.json"
    stale.write_text('{"demo": "0.9.0"}\n', encoding="utf-8")
    again = FakeDownloader()
    assert run(tmp_path, lock, again) == 0
    assert again.urls == []
    assert json.loads(stale.read_text(encoding="utf-8")) == {"demo": "1.0.0"}


def test_a_refused_download_writes_no_versions_file(
    tmp_path: Path, lock: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fetch, "staged_file_present", lambda path: False)
    assert run(tmp_path, lock, FakeDownloader()) == 1
    assert not (tmp_path / "v" / "versions.json").exists()


def test_the_repository_versions_file_is_the_one_the_script_writes() -> None:
    """The committed file is byte-identical to what the script writes from the committed lock."""
    lock = fetch.load_lock(SCRIPT.with_name("viz_vendor.lock.json"))
    committed = fetch.VENDOR_DIRECTORY / "versions.json"
    assert committed.read_text(encoding="utf-8") == fetch.versions_text(lock)
