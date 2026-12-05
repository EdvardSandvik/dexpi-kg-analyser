"""Settings of the local server (architecture decision record 0012, decision 10)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

__all__ = [
    "BIND_ADDRESS",
    "DEFAULT_MAX_UPLOAD_MB",
    "ServerSettings",
    "ServerStartError",
    "default_work_dir",
]

#: The only address the server binds to (decision 11): the IPv4 loopback address.
BIND_ADDRESS = "127.0.0.1"
#: The default upper limit of one upload, all files of a run together, in megabytes.
DEFAULT_MAX_UPLOAD_MB = 200


class ServerStartError(Exception):
    """The server cannot start: the port is taken, or the working folder cannot be used."""


def default_work_dir() -> Path:
    """The per-user working folder ``~/.dexpi-kg``; never the repository or the current folder."""
    return Path.home() / ".dexpi-kg"


@dataclass(frozen=True, slots=True, kw_only=True)
class ServerSettings:
    """What ``dexpi-kg serve`` was asked to do."""

    work_dir: Path
    port: int = 0
    open_browser: bool = True
    max_upload_bytes: int = DEFAULT_MAX_UPLOAD_MB * 1024 * 1024
