"""Fetch the vendored JavaScript of the graph viewer from the npm registry (decision record 0010).

The viewer ``graph.html`` inlines Cytoscape.js, the dagre layout extension and the fcose layout
extension with its two base libraries (layout-base and cose-base), so that it works offline
(FR-VIZ-003). This script downloads the packages of the lock file once, checks them, and copies the
files the viewer needs into ``src/dexpi_kg/viz/vendor/``. The analysis itself never uses the
network.

Usage:
    python scripts/fetch_viz_vendor.py [--dir DIR] [--lock FILE] [--write-lock]

Behaviour:
- ``scripts/viz_vendor.lock.json`` pins, per package, the version, the tarball address, the
  registry's ``sha512`` integrity value of the tarball, and for each file taken from it the member
  path, the target name below the vendor folder and its SHA-256.
- Every tarball is first written to a staging folder inside the cache (default
  ``.cache/viz-vendor/.staging``)) and only then opened. An integrity mismatch
  or a file hash mismatch deletes the download and fails the run. Nothing is written to the
  vendor folder before every check passed.
- A vendored file that already matches the lock is not downloaded again.
- After every successful run the script writes ``versions.json`` in the vendor folder (package name
  to version, from the lock file, sorted, two-space indent), which the viewer reads for its licence
  notices. The lock file is the one place to edit by hand.
- ``--write-lock`` records the integrity values and file hashes of the downloads instead of checking
  them. Use it only when a pinned version changes, and review the diff of the lock file.

Exit status: 0 success, 1 a download was refused (hash mismatch), 2 usage or
lock-file error, 3 a download failed.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import shutil
import sys
import tarfile
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DIR = ROOT / ".cache" / "viz-vendor"
DEFAULT_LOCK = Path(__file__).resolve().with_name("viz_vendor.lock.json")
VENDOR_DIRECTORY = ROOT / "src" / "dexpi_kg" / "viz" / "vendor"
STAGING = ".staging"
VERSIONS_FILE = "versions.json"
TIMEOUT_SECONDS = 120

Downloader = Callable[[str], bytes]


class FetchError(Exception):
    """A download was refused or failed; ``code`` is the process exit status."""

    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


def http_download(url: str) -> bytes:  # pragma: no cover - needs the network
    request = urllib.request.Request(url, headers={"User-Agent": "dexpi-kg-analyser-fetch"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return cast(bytes, response.read())


def staged_file_present(path: Path) -> bool:
    """True when the staged download exists and can be checked against the lock."""
    return path.is_file()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def integrity_of(data: bytes) -> str:
    """The npm ``integrity`` value (``sha512-`` and the base64 digest) of a tarball."""
    return "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode("ascii")


def load_lock(path: Path) -> dict[str, Any]:
    try:
        lock = json.loads(path.read_text(encoding="utf-8"))
        packages = lock["packages"]
        for entry in packages:
            for key in ("name", "version", "tarball", "licence", "files"):
                entry[key]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise FetchError(f"cannot read lock file {path}: {exc}", 2) from exc
    if not isinstance(packages, list):
        raise FetchError(f"malformed lock file {path}", 2)
    return cast(dict[str, Any], lock)


def extract_member(tarball: bytes, member: str) -> bytes:
    """The bytes of one member of an npm tarball (members live below ``package/``)."""
    try:
        with tarfile.open(fileobj=io.BytesIO(tarball), mode="r:gz") as archive:
            stream = archive.extractfile(f"package/{member}")
            if stream is None:
                raise FetchError(f"{member} is not a file in the tarball", 1)
            return stream.read()
    except (tarfile.TarError, KeyError, OSError) as exc:
        raise FetchError(f"cannot read {member} from the tarball: {exc}", 1) from exc


def vendored_files_match(vendor_dir: Path, package: dict[str, Any]) -> bool:
    """True when every file of ``package`` is in ``vendor_dir`` with the locked hash."""
    for entry in package["files"]:
        if not entry.get("sha256"):
            return False
        target = vendor_dir / entry["target"]
        if not target.is_file() or sha256_bytes(target.read_bytes()) != entry["sha256"]:
            return False
    return True


def fetch_package(
    package: dict[str, Any],
    vendor_dir: Path,
    staging: Path,
    downloader: Downloader,
    *,
    update_lock: bool,
) -> dict[str, bytes]:
    """Download, check and return ``{target name: bytes}`` for one package.

    In lock-writing mode the ``integrity`` and ``sha256`` values of ``package`` are filled in.
    """
    url = package["tarball"]
    try:
        data = downloader(url)
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        raise FetchError(f"download failed for {url}: {exc}", 3) from exc
    staging.mkdir(parents=True, exist_ok=True)
    staged = staging / f"{package['name'].replace('/', '__')}-{package['version']}.tgz"
    staged.write_bytes(data)
    try:
        if not staged_file_present(staged):
            raise FetchError(
                f"the staged download of {url} could not be read back; it was deleted", 1
            )
        actual = integrity_of(data)
        if update_lock:
            package["integrity"] = actual
        elif actual != package.get("integrity"):
            raise FetchError(
                f"integrity mismatch for {url}: expected {package.get('integrity')}, got {actual}; "
                "download deleted",
                1,
            )
        files: dict[str, bytes] = {}
        for entry in package["files"]:
            content = extract_member(data, entry["member"])
            digest = sha256_bytes(content)
            if update_lock:
                entry["sha256"] = digest
            elif digest != entry.get("sha256"):
                raise FetchError(
                    f"hash mismatch for {entry['member']} of {package['name']}: expected "
                    f"{entry.get('sha256')}, got {digest}; nothing was written",
                    1,
                )
            files[entry["target"]] = content
        return files
    finally:
        staged.unlink(missing_ok=True)


def versions_text(lock: dict[str, Any]) -> str:
    """The text of ``versions.json``: ``{package name: version}`` of the lock file, sorted."""
    versions = {package["name"]: package["version"] for package in lock["packages"]}
    return json.dumps(versions, indent=2, sort_keys=True) + "\n"


def write_versions(lock: dict[str, Any], vendor_dir: Path) -> Path:
    """Write ``versions.json`` into ``vendor_dir`` (only when its text changes); return its path."""
    path = vendor_dir / VERSIONS_FILE
    text = versions_text(lock)
    if not path.is_file() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")
        print(f"versions file written: {path}")
    return path


def fetch_all(
    cache_dir: Path,
    lock_path: Path,
    vendor_dir: Path = VENDOR_DIRECTORY,
    downloader: Downloader = http_download,
    update_lock: bool = False,
) -> dict[str, str]:
    """Fetch every package; return ``{target name: SHA-256}`` of the vendored files."""
    lock = load_lock(lock_path)
    staging = cache_dir / STAGING
    collected: dict[str, bytes] = {}
    try:
        for package in lock["packages"]:
            if not update_lock and vendored_files_match(vendor_dir, package):
                print(f"{package['name']} {package['version']}: already vendored")
                continue
            collected.update(
                fetch_package(package, vendor_dir, staging, downloader, update_lock=update_lock)
            )
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    vendor_dir.mkdir(parents=True, exist_ok=True)
    hashes: dict[str, str] = {}
    for target, content in sorted(collected.items()):
        (vendor_dir / target).write_bytes(content)
        hashes[target] = sha256_bytes(content)
        print(f"{target} ({hashes[target]})")
    write_versions(lock, vendor_dir)
    if update_lock:
        lock_path.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
        print(f"lock file written: {lock_path}")
    return hashes


def main(argv: Sequence[str] | None = None, downloader: Downloader = http_download) -> int:
    parser = argparse.ArgumentParser(
        description="Fetch the vendored JavaScript of the graph viewer from the npm registry."
    )
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="cache directory")
    parser.add_argument("--lock", type=Path, default=DEFAULT_LOCK, help="lock file")
    parser.add_argument(
        "--vendor-dir", type=Path, default=VENDOR_DIRECTORY, help="where the files are copied"
    )
    parser.add_argument(
        "--write-lock", action="store_true", help="record hashes instead of checking them"
    )
    args = parser.parse_args(argv)
    try:
        fetch_all(args.dir, args.lock, args.vendor_dir, downloader, update_lock=args.write_lock)
    except FetchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.code
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
