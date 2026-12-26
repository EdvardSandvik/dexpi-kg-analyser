"""The Rules page: only valid files are kept, and only the page may change them."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from dexpi_kg.ownrules import starter_text

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
PUBLIC_FIXTURE = FIXTURES / "public" / "dexpi-1.3" / "E09V01-VER.EX01.xml"
BROKEN_FIXTURE = FIXTURES / "broken" / "not-xml.xml"
STARTER = starter_text().encode()


def send(
    client: Any, path: str, name: str, body: bytes, *, token: str | None = None, **headers: str
) -> Any:
    described = quote(json.dumps([{"name": name, "size": len(body)}]))
    base = {"X-Dexpi-Files": described, "X-Dexpi-Token": token or client.token}
    return client.request("POST", path, body=body, headers=base | headers)


def active(client: Any) -> Any:
    return client.get("/api/rules").json()["active"]


def test_the_page_is_served_with_a_strict_policy(client: Any) -> None:
    page = client.get("/rules")
    assert page.status == 200
    assert client.token in page.text
    assert "unsafe-inline" not in page.headers["content-security-policy"]
    assert client.get("/api/rules/starter").json()["text"] == starter_text()
    assert "Nozzle" in client.get("/api/rules/names").json()["classes"]
    assert client.get("/api/rules/other").status == 404


def test_a_file_is_kept_shown_and_removed(client: Any) -> None:
    assert active(client) is None
    assert "Add your own rules" in client.get("/").text
    reply = send(client, "/api/rules", "../my rules.yaml", STARTER)
    assert reply.status == 200, reply.text
    kept = active(client)
    assert kept["file"] == "my rules.yaml"
    assert [r["id"] for r in kept["rules"]] == ["MYCO-001", "MYCO-002", "MYCO-003"]
    assert "my rules.yaml" in client.get("/").text
    assert client.request(
        "DELETE", "/api/rules", headers={"X-Dexpi-Token": client.token}
    ).status == 200  # fmt: skip
    assert active(client) is None


def test_a_file_with_mistakes_is_refused_and_the_earlier_one_stays(client: Any) -> None:
    send(client, "/api/rules", "good.yaml", STARTER)
    reply = send(client, "/api/rules", "bad.yaml", STARTER.replace(b"Nozzle\n", b"Nozle\n"))
    assert reply.status == 422
    assert "did you mean 'Nozzle'" in reply.json()["problems"][0]
    assert active(client)["file"] == "good.yaml"


@pytest.mark.parametrize("name", ["rules.txt", ".yaml", "a.xml"])
def test_other_file_names_are_refused(client: Any, name: str) -> None:
    assert send(client, "/api/rules", name, STARTER).status == 400


def test_a_large_file_is_refused(client: Any) -> None:
    assert send(client, "/api/rules", "a.yaml", b"#" * (256 * 1024 + 1)).status == 413


@pytest.mark.parametrize("path", ["/api/rules", "/api/rules/try"])
def test_changes_need_the_token_and_the_origin(client: Any, path: str) -> None:
    assert send(client, path, "a.yaml", STARTER, token="wrong").status == 403
    assert send(client, path, "a.yaml", STARTER, Origin="http://evil.example").status == 403
    assert client.request("DELETE", "/api/rules").status == 403
    assert active(client) is None


def test_the_rules_are_tried_on_a_drawing_and_nothing_is_kept(client: Any) -> None:
    drawing = PUBLIC_FIXTURE.read_bytes()
    assert send(client, "/api/rules/try", "a.xml", drawing).status == 400  # no rule file yet
    send(client, "/api/rules", "r.yaml", STARTER)
    before = sorted(client.server.settings.work_dir.rglob("*"))
    reply = send(client, "/api/rules/try", "a.xml", drawing)
    assert reply.status == 200, reply.text
    assert reply.json()["file"] == "a.xml"
    assert [r["id"] for r in reply.json()["rules"]] == ["MYCO-001", "MYCO-002", "MYCO-003"]
    broken = send(client, "/api/rules/try", "b.xml", BROKEN_FIXTURE.read_bytes())
    assert "could not be read" in broken.json()["problem"]
    assert send(client, "/api/rules/try", "b.txt", drawing).status == 400
    assert sorted(client.server.settings.work_dir.rglob("*")) == before
    client.server.analyst.reserve()  # the slot is free again after every try
    assert send(client, "/api/rules/try", "a.xml", drawing).status == 409
    client.server.analyst.release()


def test_a_run_keeps_its_own_copy_of_the_rules(client: Any) -> None:
    drawing = PUBLIC_FIXTURE.read_bytes()
    use = {"X-Dexpi-My-Rules": "yes"}
    assert send(client, "/api/runs", "a.xml", drawing, **use).status == 400
    send(client, "/api/rules", "r.yaml", STARTER)
    run_id = send(client, "/api/runs", "a.xml", drawing, **use).json()["id"]
    record = client.wait_for(run_id)
    assert (record["exitCode"], record["myRules"]) == (0, "r.yaml")
    folder: Path = client.server.store.run_dir(run_id)
    assert (folder / "rules" / "r.yaml").read_bytes() == STARTER
    findings = json.loads((folder / "out" / "findings.json").read_text(encoding="utf-8"))
    assert findings["configuration"]["rules"]["ownRules"]["file"] == "r.yaml"
    assert "r.yaml" in client.get(f"/runs/{run_id}/").text
    without = client.wait_for(send(client, "/api/runs", "a.xml", drawing).json()["id"])
    assert "myRules" not in without


def test_a_damaged_store_counts_as_no_file(client: Any) -> None:
    folder = client.server.settings.work_dir / "rules"
    folder.mkdir()
    (folder / "active.json").write_text("{")
    assert active(client) is None
    (folder / "active.json").write_text(json.dumps({"name": "r.yaml", "text": "version: 9"}))
    assert active(client)["problems"]
