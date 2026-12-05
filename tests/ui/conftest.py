"""Shared fixtures of the local user interface tests: a live server on a free port.

Every server works in a temporary folder of ``tmp_path``; no test touches ``~/.dexpi-kg``.
Requests go through :mod:`http.client`, so that the tests can send any ``Host`` header and any
raw path, as an attacker would.
"""

from __future__ import annotations

import http.client
import json
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from dexpi_kg.ui.server import UiServer, create_server
from dexpi_kg.ui.settings import ServerSettings

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
#: A small public DEXPI 1.3 example (DEXPI TrainingTestCases, CC BY 4.0).
PUBLIC_FIXTURE = FIXTURES / "public" / "dexpi-1.3" / "E09V01-VER.EX01.xml"
#: A file that is not XML at all.
BROKEN_FIXTURE = FIXTURES / "broken" / "not-xml.xml"


@dataclass
class Response:
    status: int
    headers: dict[str, str]
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.body)


@dataclass
class Client:
    """Talks to one live server."""

    server: UiServer
    host: str = field(init=False)

    def __post_init__(self) -> None:
        self.host = f"127.0.0.1:{self.server.port}"

    @property
    def token(self) -> str:
        return self.server.token

    def request(
        self,
        method: str,
        path: str,
        *,
        body: bytes | None = None,
        headers: Mapping[str, str] | None = None,
        host: str | None = "default",
    ) -> Response:
        connection = http.client.HTTPConnection("127.0.0.1", self.server.port, timeout=30)
        try:
            connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            if host is not None:
                connection.putheader("Host", self.host if host == "default" else host)
            for name, value in (headers or {}).items():
                connection.putheader(name, value)
            if body is not None and "Content-Length" not in (headers or {}):
                connection.putheader("Content-Length", str(len(body)))
            connection.endheaders(body)
            reply = connection.getresponse()
            return Response(
                reply.status, {k.lower(): v for k, v in reply.getheaders()}, reply.read()
            )
        finally:
            connection.close()

    def get(self, path: str, **kwargs: Any) -> Response:
        return self.request("GET", path, **kwargs)

    def upload(
        self,
        files: list[tuple[str, bytes]],
        *,
        pack: str = "default",
        token: str | None = "default",
        origin: str | None = None,
    ) -> Response:
        described = [{"name": name, "size": len(data)} for name, data in files]
        headers = {
            "Content-Type": "application/octet-stream",
            "X-Dexpi-Pack": pack,
            "X-Dexpi-Files": quote(json.dumps(described)),
        }
        if token is not None:
            headers["X-Dexpi-Token"] = self.token if token == "default" else token
        if origin is not None:
            headers["Origin"] = origin
        return self.request(
            "POST", "/api/runs", body=b"".join(data for _, data in files), headers=headers
        )

    def wait_for(self, run_id: str, timeout: float = 120.0) -> dict[str, Any]:
        """Poll the run record until the analysis has finished."""
        deadline = time.monotonic() + timeout
        while True:
            record: dict[str, Any] = self.get(f"/api/runs/{run_id}").json()
            if record["status"] not in ("uploading", "running"):
                return record
            if time.monotonic() > deadline:
                raise AssertionError(f"the analysis of {run_id} did not finish")
            time.sleep(0.05)

    def analyse(self, path: Path, *, pack: str = "default") -> dict[str, Any]:
        reply = self.upload([(path.name, path.read_bytes())], pack=pack)
        assert reply.status == 202, reply.text
        return self.wait_for(reply.json()["id"])


ServerFactory = Callable[..., Client]


@pytest.fixture
def make_client(tmp_path: Path) -> Iterator[ServerFactory]:
    """Start servers in threads; each is shut down after the test."""
    servers: list[tuple[UiServer, threading.Thread]] = []

    def start(**settings: Any) -> Client:
        settings.setdefault("work_dir", tmp_path / f"work-{len(servers)}")
        settings.setdefault("open_browser", False)
        server = create_server(ServerSettings(**settings))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        servers.append((server, thread))
        return Client(server)

    yield start
    for server, thread in servers:
        server.shutdown()
        server.server_close()
        server.analyst.wait(timeout=60)
        thread.join(timeout=10)


@pytest.fixture
def client(make_client: ServerFactory) -> Client:
    return make_client()


@pytest.fixture(scope="module")
def finished_run(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Client, str]]:
    """One server with one finished analysis of the public fixture, shared by a test module."""
    work = tmp_path_factory.mktemp("ui-shared")
    server = create_server(ServerSettings(work_dir=work, open_browser=False))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    shared = Client(server)
    record = shared.analyse(PUBLIC_FIXTURE)
    assert record["status"] == "finished", record
    try:
        yield shared, record["id"]
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=10)
