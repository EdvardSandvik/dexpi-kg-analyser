"""Every security point of architecture decision record 0012, decision 11, tested on a
live server and, where useful, on the pure check functions."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import pytest

from dexpi_kg.ui.security import (
    UnsafeRequestPathError,
    host_allowed,
    inline_script_hashes,
    origin_allowed,
    resolve_inside,
    split_request_path,
    token_matches,
)
from dexpi_kg.ui.settings import BIND_ADDRESS, ServerSettings

PUBLIC_FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "public"
    / "dexpi-1.3"
    / "E09V01-VER.EX01.xml"
)
SMALL = PUBLIC_FIXTURE.read_bytes()

# ------------------------------------------------------------------------------ bind address


def test_the_server_binds_to_the_loopback_address_only(client: Any) -> None:
    assert BIND_ADDRESS == "127.0.0.1"
    assert client.server.server_address[0] == "127.0.0.1"
    assert client.server.url.startswith("http://127.0.0.1:")


def test_settings_have_no_bind_address_option() -> None:
    fields = ServerSettings.__dataclass_fields__
    assert not any("host" in name or "bind" in name or "address" in name for name in fields)


# ------------------------------------------------------------------------------ host check


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("127.0.0.1:{port}", True),
        ("localhost:{port}", True),
        ("LocalHost:{port}", True),
        ("evil.example:{port}", False),
        ("127.0.0.1", False),
        ("localhost", False),
        ("127.0.0.1:1{port}", False),
        ("0.0.0.0:{port}", False),
        ("[::1]:{port}", False),
        ("127.0.0.1.evil.example:{port}", False),
        ("", False),
    ],
)
def test_host_header_must_name_the_server(client: Any, host: str, expected: bool) -> None:
    port = client.server.port
    assert host_allowed(host.format(port=port), port) is expected
    reply = client.get("/", host=host.format(port=port))
    assert (reply.status == 200) is expected, reply.status
    if not expected:
        assert reply.status == 403
        assert client.token not in reply.text


def test_missing_host_header_is_refused(client: Any) -> None:
    reply = client.get("/api/runs", host=None)
    assert reply.status == 403


def test_host_check_applies_to_every_method(client: Any) -> None:
    for method in ("GET", "POST", "DELETE", "PUT"):
        reply = client.request(method, "/api/runs", host="rebound.example", body=b"")
        assert reply.status == 403, method


def test_rebound_host_cannot_upload_even_with_the_token(client: Any) -> None:
    reply = client.request(
        "POST",
        "/api/runs",
        body=b"",
        host=f"rebound.example:{client.server.port}",
        headers={"X-Dexpi-Token": client.token},
    )
    assert reply.status == 403
    assert not any((client.server.store.runs_dir).iterdir())


# ------------------------------------------------------------------------------ token and origin


def test_token_comparison() -> None:
    assert token_matches("abc", "abc")
    assert not token_matches("abd", "abc")
    assert not token_matches(None, "abc")
    assert not token_matches("", "abc")


def test_origin_comparison() -> None:
    assert origin_allowed(None, "127.0.0.1:8000")
    assert origin_allowed("http://127.0.0.1:8000", "127.0.0.1:8000")
    assert not origin_allowed("http://evil.example", "127.0.0.1:8000")
    assert not origin_allowed("null", "127.0.0.1:8000")
    assert not origin_allowed("https://127.0.0.1:8000", "127.0.0.1:8000")
    assert not origin_allowed("http://localhost:8000", "127.0.0.1:8000")


def test_the_token_is_random_per_server(make_client: Any) -> None:
    first, second = make_client(), make_client()
    assert first.token != second.token
    assert len(first.token) >= 32


def test_the_home_page_hands_out_the_token(client: Any) -> None:
    assert f"<meta name='dexpi-token' content='{client.token}'>" in client.get("/").text


@pytest.mark.parametrize("token", [None, "", "wrong-token"])
def test_upload_without_the_right_token_is_refused(client: Any, token: str | None) -> None:
    reply = client.upload([("plant.xml", SMALL)], token=token)
    assert reply.status == 403
    assert "token" in reply.json()["error"]
    assert not any(client.server.store.runs_dir.iterdir())


@pytest.mark.parametrize("origin", ["http://evil.example", "null", "http://localhost:1"])
def test_upload_from_another_origin_is_refused(client: Any, origin: str) -> None:
    reply = client.upload([("plant.xml", SMALL)], origin=origin)
    assert reply.status == 403
    assert not any(client.server.store.runs_dir.iterdir())


def test_upload_with_token_and_own_origin_is_accepted(client: Any) -> None:
    reply = client.upload([("plant.xml", SMALL)], origin=f"http://{client.host}")
    assert reply.status == 202, reply.text
    client.wait_for(reply.json()["id"])


def test_delete_needs_the_token_and_own_origin(client: Any) -> None:
    run_id = client.analyse(PUBLIC_FIXTURE)["id"]
    path = f"/api/runs/{run_id}"
    assert client.request("DELETE", path).status == 403
    wrong = {"X-Dexpi-Token": "wrong"}
    assert client.request("DELETE", path, headers=wrong).status == 403
    foreign = {"X-Dexpi-Token": client.token, "Origin": "http://evil.example"}
    assert client.request("DELETE", path, headers=foreign).status == 403
    assert (client.server.store.runs_dir / run_id).is_dir()
    own = {"X-Dexpi-Token": client.token, "Origin": f"http://{client.host}"}
    assert client.request("DELETE", path, headers=own).status == 200
    assert not (client.server.store.runs_dir / run_id).exists()


def test_other_methods_are_refused(client: Any) -> None:
    for method in ("PUT", "PATCH"):
        reply = client.request(method, "/api/runs", body=b"")
        assert reply.status == 405


# ------------------------------------------------------------------------------ path traversal

TRAVERSALS = [
    "/runs/{run}/out/../run.json",
    "/runs/{run}/out/./../run.json",
    "/runs/{run}/out/%2e%2e/run.json",
    "/runs/{run}/out/%2E%2E/run.json",
    "/runs/{run}/out/..%2frun.json",
    "/runs/{run}/out/%2e%2e%2frun.json",
    "/runs/{run}/out/%252e%252e/run.json",
    "/runs/{run}/out/%252e%252e%252frun.json",
    "/runs/{run}/out/..%5crun.json",
    "/runs/{run}/out/..\\run.json",
    "/runs/{run}/out/%c0%ae%c0%ae/run.json",
    "/runs/{run}/out/report.html%00.json",
    "/runs/{run}/out//etc/passwd",
    "/runs/{run}/out/%2fetc%2fpasswd",
    "/runs/{run}/out/.hidden",
    "/runs/{run}/input/E09V01-VER.EX01.xml",
    "/runs/../runs/{run}/run.json",
    "/runs/%2e%2e/{run}/run.json",
    "/runs/{run}/run.json",
    "/../../etc/passwd",
    "/%2e%2e/%2e%2e/etc/passwd",
]


@pytest.mark.parametrize("template", TRAVERSALS)
def test_path_traversal_is_refused(finished_run: tuple[Any, str], template: str) -> None:
    shared, run_id = finished_run
    reply = shared.get(template.format(run=run_id))
    assert reply.status in (400, 404), (template, reply.status)
    assert "analyserVersion" not in reply.text
    assert "root:" not in reply.text


def test_split_request_path_refuses_encoded_variants() -> None:
    for path in ("/a/%2e%2e/b", "/a/%252e/b", "/a/..%5cb", "/a//b", "/a/%00", "/a/.b", "a/b"):
        with pytest.raises(UnsafeRequestPathError):
            split_request_path(path)
    assert split_request_path("/runs/x/out/report.html?x=1") == ("runs", "x", "out", "report.html")
    assert split_request_path("/") == ()


def test_resolve_inside_refuses_a_symbolic_link_that_leaves(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    (root / "link.txt").symlink_to(outside)
    (root / "folder").symlink_to(tmp_path)
    (root / "inside.txt").write_text("fine", encoding="utf-8")
    (root / "near.txt").symlink_to(root / "inside.txt")
    with pytest.raises(UnsafeRequestPathError):
        resolve_inside(root, ("link.txt",))
    with pytest.raises(UnsafeRequestPathError):
        resolve_inside(root, ("folder", "secret.txt"))
    with pytest.raises(UnsafeRequestPathError):
        resolve_inside(root, ("..", "secret.txt"))
    with pytest.raises(FileNotFoundError):
        resolve_inside(root, ("missing.txt",))
    assert resolve_inside(root, ("near.txt",)) == (root / "inside.txt").resolve()


def test_a_symbolic_link_in_a_run_folder_is_not_followed_out(client: Any, tmp_path: Path) -> None:
    run_id = client.analyse(PUBLIC_FIXTURE)["id"]
    outside = tmp_path / "outside-secret.txt"
    outside.write_text("the secret outside the working folder", encoding="utf-8")
    out = client.server.store.runs_dir / run_id / "out"
    (out / "leak.txt").symlink_to(outside)
    (out / "leakdir").symlink_to(tmp_path)
    for path in (f"/runs/{run_id}/out/leak.txt", f"/runs/{run_id}/out/leakdir/outside-secret.txt"):
        reply = client.get(path)
        assert reply.status in (400, 404), path
        assert "secret" not in reply.text


def test_a_run_folder_that_is_a_symbolic_link_is_not_served(client: Any, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / "out").mkdir(parents=True)
    (elsewhere / "out" / "report.html").write_text("secret page", encoding="utf-8")
    fake = "20260101-000000-abcdef12"
    (client.server.store.runs_dir / fake).symlink_to(elsewhere)
    reply = client.get(f"/runs/{fake}/out/report.html")
    assert reply.status == 404
    assert "secret page" not in reply.text
    assert client.get(f"/api/runs/{fake}").status == 404


@pytest.mark.parametrize(
    "name", ["../evil.xml", "/etc/evil.xml", "..\\evil.xml", "a/../../evil.xml", "%2e%2e/evil.xml"]
)
def test_upload_names_cannot_leave_the_input_folder(client: Any, name: str) -> None:
    reply = client.upload([(name, SMALL)])
    if reply.status == 202:
        run_id = reply.json()["id"]
        client.wait_for(run_id)
        stored = list((client.server.store.runs_dir / run_id / "input").iterdir())
        assert len(stored) == 1
        assert ".." not in stored[0].name
        assert "/" not in stored[0].name
    else:
        assert reply.status == 400
    assert not (client.server.store.work_dir / "evil.xml").exists()
    assert not (client.server.store.runs_dir / "evil.xml").exists()


def test_upload_of_a_non_xml_name_is_refused(client: Any) -> None:
    reply = client.upload([("notes.txt", b"hello")])
    assert reply.status == 400
    assert ".xml" in reply.json()["error"]
    assert not any(client.server.store.runs_dir.iterdir())


# ------------------------------------------------------------------------------ upload limit


def test_upload_over_the_limit_is_refused_with_a_clear_message(make_client: Any) -> None:
    small = make_client(max_upload_bytes=len(SMALL) - 1)
    reply = small.upload([("plant.xml", SMALL)])
    assert reply.status == 413
    message = reply.json()["error"]
    assert "upload limit" in message
    assert "--max-upload-mb" in message
    assert not any(small.server.store.runs_dir.iterdir())
    assert small.get("/").status == 200  # the server keeps running


def test_upload_limit_is_checked_before_the_body_is_read(make_client: Any) -> None:
    small = make_client(max_upload_bytes=1024)
    reply = small.request(
        "POST",
        "/api/runs",
        body=b"x" * 10,
        headers={"X-Dexpi-Token": small.token, "Content-Length": str(10**12)},
    )
    assert reply.status == 413


def test_upload_at_the_limit_is_accepted(make_client: Any) -> None:
    exact = make_client(max_upload_bytes=len(SMALL))
    reply = exact.upload([("plant.xml", SMALL)])
    assert reply.status == 202, reply.text
    exact.wait_for(reply.json()["id"])


def test_upload_without_length_or_with_wrong_sizes_is_refused(client: Any) -> None:
    no_length = client.request(
        "POST",
        "/api/runs",
        headers={"X-Dexpi-Token": client.token, "Transfer-Encoding": "chunked"},
        body=b"0\r\n\r\n",
    )
    assert no_length.status == 411
    wrong = client.request(
        "POST",
        "/api/runs",
        body=SMALL,
        headers={
            "X-Dexpi-Token": client.token,
            "X-Dexpi-Files": '[{"name":"a.xml","size":1}]',
        },
    )
    assert wrong.status == 400
    assert not any(client.server.store.runs_dir.iterdir())


# ------------------------------------------------------------------------------ headers and types


def _policy_directives(policy: str) -> dict[str, list[str]]:
    directives = {}
    for item in policy.split(";"):
        words = item.split()
        if words:
            directives[words[0]] = words[1:]
    return directives


def _check_common_headers(reply: Any) -> dict[str, list[str]]:
    assert reply.headers["x-content-type-options"] == "nosniff"
    policy = _policy_directives(reply.headers["content-security-policy"])
    assert policy["default-src"] == ["'none'"]
    assert "'unsafe-eval'" not in policy["script-src"]
    assert "'unsafe-inline'" not in policy["script-src"]
    for directive in ("connect-src", "img-src", "frame-src", "script-src"):
        assert not any(source.startswith(("http", "*")) for source in policy[directive])
    return policy


def test_home_page_headers(client: Any) -> None:
    reply = client.get("/")
    assert reply.status == 200
    assert reply.headers["content-type"] == "text/html; charset=utf-8"
    policy = _check_common_headers(reply)
    assert set(inline_script_hashes(reply.text)) <= set(policy["script-src"])
    assert policy["frame-ancestors"] == ["'none'"]
    assert "'unsafe-inline'" not in policy["style-src"]


def test_home_page_loads_nothing_from_the_network(client: Any) -> None:
    page = client.get("/").text
    assert not re.search(r"""(?:src|href|action)\s*=\s*['"]?(?:https?:)?//""", page, re.I)
    assert "@import" not in page
    assert "url(" not in page
    assert not re.search(r"<(?:link|img|iframe)\b", page, re.I)


def test_output_files_have_correct_types_and_headers(finished_run: tuple[Any, str]) -> None:
    shared, run_id = finished_run
    expected = {
        "report.html": "text/html; charset=utf-8",
        "graph.html": "text/html; charset=utf-8",
        "findings.json": "application/json",
        "kg.ttl": "text/turtle; charset=utf-8",
        "kg.graphml": "application/xml",
    }
    for name, content_type in expected.items():
        reply = shared.get(f"/runs/{run_id}/out/{name}")
        assert reply.status == 200, name
        assert reply.headers["content-type"] == content_type, name
        policy = _check_common_headers(reply)
        if name.endswith(".html"):
            assert set(inline_script_hashes(reply.text)) <= set(policy["script-src"])
            assert policy["frame-ancestors"] == ["'self'"]
        else:
            assert policy["script-src"] == ["'none'"]


def test_the_policy_checked_in_the_browser_is_kept(finished_run: tuple[Any, str]) -> None:
    """The headers under which the pages were opened in headless Chrome without a single
    policy violation: every executable inline script of ``graph.html`` and
    ``report.html`` is allowed by its hash, nothing needs ``eval`` or a worker, the run page may
    frame the output pages, and the output pages may be framed only by the server itself.
    """
    shared, run_id = finished_run
    for name in ("graph.html", "report.html"):
        reply = shared.get(f"/runs/{run_id}/out/{name}")
        policy = _check_common_headers(reply)
        executable = [
            match.group(0)
            for match in re.finditer(r"<script(?:\s[^>]*)?>", reply.text, re.I)
            if "application/json" not in match.group(0) and "src=" not in match.group(0)
        ]
        hashes = [s for s in policy["script-src"] if s.startswith("'sha256-")]
        assert set(inline_script_hashes(reply.text)) <= set(hashes), name
        assert bool(hashes) == bool(executable), name
        assert policy["script-src"][0] == "'self'"
        assert "worker-src" not in policy
        assert policy["frame-ancestors"] == ["'self'"]
        assert policy["style-src"] == ["'self'", "'unsafe-inline'"]
        assert policy["img-src"] == ["'self'", "data:", "blob:"]
    run_page = _check_common_headers(shared.get(f"/runs/{run_id}/"))
    assert run_page["frame-src"] == ["'self'"]
    assert run_page["frame-ancestors"] == ["'none'"]


def test_api_and_error_responses_have_headers(finished_run: tuple[Any, str]) -> None:
    shared, run_id = finished_run
    runs = shared.get("/api/runs")
    assert runs.headers["content-type"] == "application/json"
    _check_common_headers(runs)
    missing = shared.get("/no/such/page")
    assert missing.status == 404
    assert missing.headers["content-type"] == "text/html; charset=utf-8"
    _check_common_headers(missing)
    run_page = shared.get(f"/runs/{run_id}/")
    assert run_page.status == 200
    _check_common_headers(run_page)
    assert shared.get(f"/runs/{run_id}").headers["location"] == f"/runs/{run_id}/"


def test_unknown_output_types_are_downloads(finished_run: tuple[Any, str]) -> None:
    shared, run_id = finished_run
    out = shared.server.store.runs_dir / run_id / "out"
    (out / "odd.bin").write_bytes(b"<script>alert(1)</script>")
    reply = shared.get(f"/runs/{run_id}/out/odd.bin")
    assert reply.headers["content-type"] == "application/octet-stream"
    assert reply.headers["content-disposition"] == "attachment"
    os.remove(out / "odd.bin")


def test_the_server_names_no_python_version(client: Any) -> None:
    assert "Python" not in client.get("/").headers.get("server", "")
