"""The local server of ``dexpi-kg serve`` (architecture decision record 0012, decisions 3, 10, 11).

A :class:`http.server.ThreadingHTTPServer` from the standard library, bound to ``127.0.0.1``
only. Routes:

=========================================  ==================================================
``GET /``                                  the home screen (hands out the session token)
``GET /api/runs``                          every run, newest first, as JSON
``GET /api/runs/<run>``                    one run record as JSON (polled during an analysis)
``POST /api/runs``                         upload the files of a new run and start its analysis
``DELETE /api/runs/<run>``                 delete a run folder
``GET /runs/<run>/``                       the run page
``GET /runs/<run>/out/<path>``             a file the analysis wrote, from inside ``out/`` only
=========================================  ==================================================

The upload body is the bytes of the chosen files one after the other; the header
``X-Dexpi-Files`` holds the URL-encoded JSON list ``[{"name": ..., "size": ...}, ...]`` that
splits it, and ``X-Dexpi-Pack`` the rule pack. Every request is first checked with the security
functions of :mod:`dexpi_kg.ui.security`.

Source: Python documentation of ``http.server``, "Security considerations"
(https://docs.python.org/3/library/http.server.html).
"""

from __future__ import annotations

import json
import secrets
import sys
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, TextIO
from urllib.parse import unquote

from dexpi_kg import __version__
from dexpi_kg.ui.pages import error_page, home_page, run_page
from dexpi_kg.ui.runs import (
    Analyst,
    BusyError,
    RunNotFoundError,
    RunStore,
    UploadError,
)
from dexpi_kg.ui.security import (
    UnsafeRequestPathError,
    content_security_policy,
    host_allowed,
    inline_script_hashes,
    origin_allowed,
    resolve_inside,
    split_request_path,
    token_matches,
)
from dexpi_kg.ui.settings import BIND_ADDRESS, ServerSettings, ServerStartError

__all__ = ["CONTENT_TYPES", "UiServer", "create_server", "run_server"]

TOKEN_HEADER = "X-Dexpi-Token"
FILES_HEADER = "X-Dexpi-Files"
PACK_HEADER = "X-Dexpi-Pack"
_CHUNK = 1024 * 1024

#: Content types of the files the analyser writes (decision record 0009); anything else is sent
#: as a download.
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".json": "application/json",
    ".jsonld": "application/ld+json",
    ".ttl": "text/turtle; charset=utf-8",
    ".nt": "application/n-triples",
    ".csv": "text/csv; charset=utf-8",
    ".graphml": "application/xml",
    ".xml": "application/xml",
    ".cypher": "text/plain; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
    ".sh": "text/plain; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
}
_DOWNLOAD = "application/octet-stream"
#: The policy of every response that is not a page: nothing may run or load.
_STRICT_POLICY = content_security_policy(style_hashes=(), frame_ancestors="'self'").replace(
    "script-src 'self'", "script-src 'none'"
)


class UiServer(ThreadingHTTPServer):
    """The server, holding the settings, the session token, the runs and the analysis slot."""

    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, settings: ServerSettings) -> None:
        self.settings = settings
        self.token = secrets.token_urlsafe(32)
        self.store = RunStore(settings.work_dir)
        self.analyst = Analyst(self.store)
        super().__init__((BIND_ADDRESS, settings.port), RequestHandler)

    @property
    def port(self) -> int:
        return int(self.server_address[1])

    @property
    def url(self) -> str:
        return f"http://{BIND_ADDRESS}:{self.port}/"


def create_server(settings: ServerSettings) -> UiServer:
    """Create the working folder and bind the server; raises :class:`ServerStartError`."""
    try:
        settings.work_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    except OSError as error:
        raise ServerStartError(
            f"cannot use the working folder {settings.work_dir}: {error}"
        ) from error
    try:
        return UiServer(settings)
    except OSError as error:
        raise ServerStartError(
            f"cannot listen on {BIND_ADDRESS} port {settings.port}: {error}"
        ) from error


def run_server(settings: ServerSettings, *, stdout: TextIO | None = None) -> int:
    """Start the server, print its address, open the browser, and serve until Ctrl+C."""
    out = sys.stdout if stdout is None else stdout
    server = create_server(settings)
    print(
        f"DEXPI knowledge graph analyser {__version__}: local user interface at {server.url}\n"
        f"Working folder: {settings.work_dir}\nStop the server with Ctrl+C.",
        file=out,
        flush=True,
    )
    if settings.open_browser:
        threading.Thread(target=webbrowser.open, args=(server.url,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping the server.", file=out, flush=True)
    finally:
        server.server_close()
        server.analyst.wait(timeout=5)
    return 0


class RequestHandler(BaseHTTPRequestHandler):
    """Handles one request; every request passes the host check first."""

    server: UiServer
    server_version = "dexpi-kg"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------------ responses

    def log_message(self, format: str, *args: Any) -> None:
        """Keep the terminal quiet: the server logs nothing per request."""

    def _send(
        self,
        status: int,
        body: bytes,
        content_type: str,
        *,
        policy: str = _STRICT_POLICY,
        extra: dict[str, str] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", policy)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        if self.close_connection:
            self.send_header("Connection", "close")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_json(self, status: int, data: Any) -> None:
        body = (json.dumps(data, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
        self._send(status, body, "application/json")

    def _send_page(self, status: int, page: tuple[str, str]) -> None:
        markup, policy = page
        self._send(status, markup.encode("utf-8"), CONTENT_TYPES[".html"], policy=policy)

    def _fail(self, status: int, message: str) -> None:
        """An error as JSON for the programming interface, as a page for everything else."""
        if self.path.startswith("/api/"):
            self._send_json(status, {"error": message})
        else:
            self._send_page(status, error_page(status, message))

    def _redirect(self, location: str) -> None:
        self._send(
            HTTPStatus.MOVED_PERMANENTLY,
            b"",
            "text/plain; charset=utf-8",
            extra={"Location": location},
        )

    # ------------------------------------------------------------------ checks

    def _host_checked(self) -> bool:
        if host_allowed(self.headers.get("Host"), self.server.port):
            return True
        self.close_connection = True
        self._fail(HTTPStatus.FORBIDDEN, "This server answers only at 127.0.0.1 or localhost.")
        return False

    def _may_change_state(self) -> bool:
        host = self.headers.get("Host", "")
        if not origin_allowed(self.headers.get("Origin"), host):
            self.close_connection = True
            self._fail(HTTPStatus.FORBIDDEN, "The request comes from another site.")
            return False
        if not token_matches(self.headers.get(TOKEN_HEADER), self.server.token):
            self.close_connection = True
            self._fail(
                HTTPStatus.FORBIDDEN,
                "The session token is missing or wrong; reload the home screen and try again.",
            )
            return False
        return True

    def _parts(self) -> tuple[str, ...] | None:
        try:
            return split_request_path(self.path)
        except UnsafeRequestPathError:
            self._fail(HTTPStatus.BAD_REQUEST, "The requested path is not allowed.")
            return None

    # ------------------------------------------------------------------ methods

    def do_GET(self) -> None:
        if not self._host_checked():
            return
        parts = self._parts()
        if parts is None:
            return
        if parts == ():
            self._send_page(
                HTTPStatus.OK, home_page(self.server.token, self.server.settings.max_upload_bytes)
            )
        elif parts == ("favicon.ico",):
            self._send(HTTPStatus.NO_CONTENT, b"", "image/x-icon")
        elif parts == ("api", "runs"):
            self._send_json(
                HTTPStatus.OK, {"runs": self.server.store.all_runs(self.server.analyst.active)}
            )
        elif len(parts) == 3 and parts[:2] == ("api", "runs"):
            self._get_run_record(parts[2])
        elif len(parts) == 2 and parts[0] == "runs":
            if self.path.split("?", 1)[0].endswith("/"):
                self._get_run_page(parts[1])
            else:
                self._redirect(f"/runs/{parts[1]}/")
        elif len(parts) >= 4 and parts[0] == "runs" and parts[2] == "out":
            self._get_output(parts[1], parts[3:])
        else:
            self._fail(HTTPStatus.NOT_FOUND, "There is no such page.")

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_POST(self) -> None:
        if not self._host_checked():
            return
        parts = self._parts()
        if parts is None:
            return
        if parts != ("api", "runs"):
            self.close_connection = True
            self._fail(HTTPStatus.NOT_FOUND, "There is no such address.")
            return
        if not self._may_change_state():
            return
        self._upload()

    def do_DELETE(self) -> None:
        if not self._host_checked():
            return
        parts = self._parts()
        if parts is None:
            return
        if len(parts) != 3 or parts[:2] != ("api", "runs"):
            self._fail(HTTPStatus.NOT_FOUND, "There is no such address.")
            return
        if not self._may_change_state():
            return
        run_id = parts[2]
        try:
            with self.server.analyst.unless_active(run_id) as active:
                if not active:
                    self.server.store.delete(run_id)
        except RunNotFoundError:
            self._fail(HTTPStatus.NOT_FOUND, "There is no such run.")
            return
        except OSError as error:
            self._fail(HTTPStatus.INTERNAL_SERVER_ERROR, f"The run could not be deleted: {error}")
            return
        if active:
            self._fail(
                HTTPStatus.CONFLICT, "The run is being uploaded or analysed; delete it afterwards."
            )
            return
        self._send_json(HTTPStatus.OK, {"deleted": run_id})

    def do_PUT(self) -> None:
        self._not_allowed()

    def do_PATCH(self) -> None:
        self._not_allowed()

    def _not_allowed(self) -> None:
        if not self._host_checked():
            return
        self.close_connection = True
        self._fail(HTTPStatus.METHOD_NOT_ALLOWED, "This method is not supported.")

    # ------------------------------------------------------------------ reading

    def _get_run_record(self, run_id: str) -> None:
        try:
            record = self.server.store.read(run_id)
        except RunNotFoundError:
            self._fail(HTTPStatus.NOT_FOUND, "There is no such run.")
            return
        self._send_json(HTTPStatus.OK, record)

    def _get_run_page(self, run_id: str) -> None:
        try:
            record = self.server.store.read(run_id)
        except RunNotFoundError:
            self._fail(HTTPStatus.NOT_FOUND, "There is no such run.")
            return
        self._send_page(HTTPStatus.OK, run_page(record))

    def _get_output(self, run_id: str, parts: tuple[str, ...]) -> None:
        try:
            folder = self.server.store.run_dir(run_id)
            path = resolve_inside(folder / "out", parts)
        except (RunNotFoundError, FileNotFoundError):
            self._fail(HTTPStatus.NOT_FOUND, "There is no such file in this run.")
            return
        except UnsafeRequestPathError:
            self._fail(HTTPStatus.BAD_REQUEST, "The requested path is not allowed.")
            return
        try:
            body = path.read_bytes()
        except OSError:
            self._fail(HTTPStatus.NOT_FOUND, "There is no such file in this run.")
            return
        suffix = path.suffix.lower()
        content_type = CONTENT_TYPES.get(suffix, _DOWNLOAD)
        extra: dict[str, str] = {}
        if suffix == ".html":
            policy = content_security_policy(
                inline_script_hashes(body.decode("utf-8", errors="replace"))
            )
        else:
            policy = _STRICT_POLICY
        if content_type == _DOWNLOAD:
            extra["Content-Disposition"] = "attachment"
        self._send(HTTPStatus.OK, body, content_type, policy=policy, extra=extra)

    # ------------------------------------------------------------------ uploading

    def _upload(self) -> None:
        """Store the uploaded files in a new run folder and start the analysis."""
        limit = self.server.settings.max_upload_bytes
        length_text = self.headers.get("Content-Length")
        if self.headers.get("Transfer-Encoding") or length_text is None:
            self.close_connection = True
            self._fail(HTTPStatus.LENGTH_REQUIRED, "The upload must state its length.")
            return
        try:
            length = int(length_text)
        except ValueError:
            length = -1
        if length < 0:
            self.close_connection = True
            self._fail(HTTPStatus.BAD_REQUEST, "The upload length is not a number.")
            return
        if length > limit:
            self.close_connection = True
            self._fail(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                f"The files are larger than the upload limit of {limit // (1024 * 1024)} MB "
                "together. Start the server with a larger --max-upload-mb to analyse them.",
            )
            return
        try:
            described = _described_files(self.headers.get(FILES_HEADER), length)
        except UploadError as error:
            self.close_connection = True
            self._fail(HTTPStatus.BAD_REQUEST, str(error))
            return
        try:
            self.server.analyst.reserve()
        except BusyError as error:
            self.close_connection = True
            self._fail(HTTPStatus.CONFLICT, str(error))
            return
        run_id: str | None = None
        try:
            pack = self.headers.get(PACK_HEADER, "default")
            run_id, stored = self.server.store.create(
                [name for name, _ in described], pack, before_create=self.server.analyst.claim
            )
            self._store_files(run_id, stored, [size for _, size in described])
        except (UploadError, OSError, ConnectionError) as error:
            self.server.analyst.release()
            if run_id is not None:
                self._mark_failed(run_id, str(error))
            self.close_connection = True
            status = (
                HTTPStatus.BAD_REQUEST
                if isinstance(error, UploadError)
                else HTTPStatus.INTERNAL_SERVER_ERROR
            )
            self._fail(status, f"The upload failed: {error}")
            return
        self.server.analyst.start(run_id)
        self._send_json(HTTPStatus.ACCEPTED, {"id": run_id, "files": stored})

    def _store_files(self, run_id: str, names: list[str], sizes: list[int]) -> None:
        folder = self.server.store.run_dir(run_id) / "input"
        for name, size in zip(names, sizes, strict=True):
            remaining = size
            with (folder / name).open("xb") as target:
                while remaining:
                    chunk = self.rfile.read(min(_CHUNK, remaining))
                    if not chunk:
                        raise ConnectionError("the browser stopped sending the files")
                    target.write(chunk)
                    remaining -= len(chunk)

    def _mark_failed(self, run_id: str, message: str) -> None:
        try:
            record = self.server.store.read(run_id)
            record.update(status="failed", errors=message)
            self.server.store.write(run_id, record)
        except (RunNotFoundError, OSError):
            pass


def _described_files(header: str | None, length: int) -> list[tuple[str, int]]:
    """The ``(name, size)`` list of the ``X-Dexpi-Files`` header; the sizes must add up."""
    if not header:
        raise UploadError("the upload does not say which files it holds")
    try:
        data = json.loads(unquote(header, errors="strict"))
    except (ValueError, UnicodeDecodeError) as error:
        raise UploadError("the list of uploaded files is not readable") from error
    if not isinstance(data, list) or not data:
        raise UploadError("no file chosen")
    described: list[tuple[str, int]] = []
    for item in data:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("name"), str)
            or not isinstance(item.get("size"), int)
            or isinstance(item.get("size"), bool)
            or item["size"] < 0
        ):
            raise UploadError("the list of uploaded files is not readable")
        described.append((item["name"], item["size"]))
    if sum(size for _, size in described) != length:
        raise UploadError("the file sizes do not add up to the length of the upload")
    return described
