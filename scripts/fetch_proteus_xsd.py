"""Fetch the Proteus XML schemas (XSD files) into a git-ignored cache.

The Proteus schemas have no stated licence, so they are not stored in the repository (user decision
of 2026-10-08). This script downloads the three versions the analyser reads (4.1, 4.1.1 release
candidate 1 and 4.2) from pinned commit URLs of https://github.com/ProteusXML/proteusxml and
checks each file against the SHA-256 recorded in `scripts/proteus_xsd.lock.json`.

Usage:
    python scripts/fetch_proteus_xsd.py [--dir DIR] [--lock FILE] [--write-lock]

Behaviour:
- Files go to `DIR/<version>/<file name>` (default `.cache/proteus-xsd/`).
- A file that already exists and matches the lock is never overwritten or downloaded again.
- Every download is first written to a staging directory inside `DIR`, checked
  against the lock, and only then moved into place.
  A read problem or a hash mismatch deletes the download and fails the run.
- `--write-lock` records the hashes of the downloads instead of checking them. Use it only when the
  pinned commit changes, and review the resulting diff of the lock file.

Exit status: 0 success, 1 a download was refused (hash mismatch, existing file does
not match the lock), 2 usage or lock-file error, 3 a download failed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DIR = ROOT / ".cache" / "proteus-xsd"
DEFAULT_LOCK = Path(__file__).resolve().with_name("proteus_xsd.lock.json")
REPOSITORY = "ProteusXML/proteusxml"
# Version label -> file name in the repository at the pinned commit.
SCHEMA_FILES = {
    "4.1": "ProteusPIDSchema 4.1.xsd",
    "4.1.1": "ProteusPIDSchema 4.1.1 release candidate 1.xsd",
    "4.2": "ProteusPIDSchema 4.2.xsd",
}
STAGING = ".staging"
TIMEOUT_SECONDS = 60

Downloader = Callable[[str], bytes]


class FetchError(Exception):
    """A download was refused or failed; `code` is the process exit status."""

    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


def download_url(commit: str, file_name: str) -> str:
    quoted = urllib.parse.quote(file_name)
    return f"https://raw.githubusercontent.com/{REPOSITORY}/{commit}/{quoted}"


def http_download(url: str) -> bytes:  # pragma: no cover - needs the network
    request = urllib.request.Request(url, headers={"User-Agent": "dexpi-kg-analyser-fetch"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return cast(bytes, response.read())


def staged_file_present(path: Path) -> bool:
    """True when the staged download exists and can be checked against the lock."""
    return path.is_file()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_lock(path: Path) -> dict[str, Any]:
    try:
        lock = json.loads(path.read_text(encoding="utf-8"))
        commit = lock["commit"]
        files = lock["files"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise FetchError(f"cannot read lock file {path}: {exc}", 2) from exc
    if not isinstance(commit, str) or not isinstance(files, dict):
        raise FetchError(f"malformed lock file {path}", 2)
    return cast(dict[str, Any], lock)


def write_lock(path: Path, commit: str, hashes: dict[str, str]) -> None:
    files = {
        version: {"file": SCHEMA_FILES[version], "sha256": hashes[version]}
        for version in SCHEMA_FILES
    }
    lock = {"repository": REPOSITORY, "commit": commit, "files": files}
    path.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")


def fetch_one(
    version: str,
    file_name: str,
    commit: str,
    expected: str | None,
    target_dir: Path,
    downloader: Downloader,
    staging: Path,
) -> str:
    """Make `target_dir/<version>/<file_name>` exist and verified; return its SHA-256.

    With `expected` None (lock writing) the hash is not checked, but the staged file is still
    checked.
    """
    target = target_dir / version / file_name
    if target.is_file():
        actual = sha256_bytes(target.read_bytes())
        if expected is not None and actual != expected:
            raise FetchError(
                f"{target} exists but does not match the lock (found {actual}); "
                "delete it or fix the lock, it is not overwritten",
                1,
            )
        if expected is not None:
            return actual
    url = download_url(commit, file_name)
    try:
        data = downloader(url)
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise FetchError(f"download failed for {url}: {exc}", 3) from exc
    staging.mkdir(parents=True, exist_ok=True)
    staged = staging / f"{version}.xsd"
    staged.write_bytes(data)
    try:
        if not staged_file_present(staged):
            raise FetchError(
                f"the staged download of {url} could not be read back; it was deleted", 1
            )
        actual = sha256_bytes(data)
        if expected is not None and actual != expected:
            raise FetchError(
                f"hash mismatch for {url}: expected {expected}, got {actual}; download deleted", 1
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(staged), target)
    finally:
        staged.unlink(missing_ok=True)
    return actual


def fetch_all(
    target_dir: Path,
    lock_path: Path,
    downloader: Downloader = http_download,
    update_lock: bool = False,
) -> dict[str, str]:
    lock = load_lock(lock_path)
    commit = lock["commit"]
    files: dict[str, Any] = lock["files"]
    if not update_lock and set(files) != set(SCHEMA_FILES):
        raise FetchError(f"lock file {lock_path} does not list exactly {sorted(SCHEMA_FILES)}", 2)
    staging = target_dir / STAGING
    hashes: dict[str, str] = {}
    try:
        for version, file_name in SCHEMA_FILES.items():
            expected = None if update_lock else str(files[version]["sha256"])
            hashes[version] = fetch_one(
                version, file_name, commit, expected, target_dir, downloader, staging
            )
            print(f"{version}: {target_dir / version / file_name} ({hashes[version]})")
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    if update_lock:
        write_lock(lock_path, commit, hashes)
        print(f"lock file written: {lock_path}")
    return hashes


def main(argv: Sequence[str] | None = None, downloader: Downloader = http_download) -> int:
    parser = argparse.ArgumentParser(description="Fetch the Proteus XML schemas into a cache.")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="cache directory")
    parser.add_argument("--lock", type=Path, default=DEFAULT_LOCK, help="lock file")
    parser.add_argument(
        "--write-lock", action="store_true", help="record hashes instead of checking them"
    )
    args = parser.parse_args(argv)
    try:
        fetch_all(args.dir, args.lock, downloader, update_lock=args.write_lock)
    except FetchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
