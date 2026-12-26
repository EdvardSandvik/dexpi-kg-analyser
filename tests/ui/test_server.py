"""The local server end to end: home page, upload, analysis, run record, run page, runs list."""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

import pytest

from dexpi_kg import __version__
from dexpi_kg.ui.runs import BusyError, RunStore, output_pages, safe_upload_name

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
PUBLIC_FIXTURE = FIXTURES / "public" / "dexpi-1.3" / "E09V01-VER.EX01.xml"
BROKEN_FIXTURE = FIXTURES / "broken" / "not-xml.xml"


def test_home_page_is_served(client: Any) -> None:
    reply = client.get("/")
    assert reply.status == 200
    assert "DEXPI knowledge graph analyser" in reply.text
    assert "id='picker'" in reply.text
    assert "accept='.xml,.XML'" in reply.text
    assert "<option value='default'>" in reply.text
    assert "<option value='full'>" in reply.text


def test_upload_and_analysis_end_to_end(client: Any) -> None:
    reply = client.upload([(PUBLIC_FIXTURE.name, PUBLIC_FIXTURE.read_bytes())])
    assert reply.status == 202, reply.text
    run_id = reply.json()["id"]
    record = client.wait_for(run_id)
    assert record["status"] == "finished"
    assert record["exitCode"] == 0
    assert record["files"] == [PUBLIC_FIXTURE.name]
    assert record["pack"] == "default"
    assert record["analyserVersion"] == __version__
    assert record["counts"]["total"] >= 0
    assert set(record["counts"]) >= {"total", "critical", "important", "minor"}
    assert record["pages"][:5] == [
        "report.html",
        "view.html",
        "drawing.html",
        "graph.html",
        "source.html",
    ]
    assert "Analysed 1 file(s)" in record["messages"]

    folder = client.server.store.runs_dir / run_id
    assert (folder / "input" / PUBLIC_FIXTURE.name).read_bytes() == PUBLIC_FIXTURE.read_bytes()
    stored = json.loads((folder / "run.json").read_text(encoding="utf-8"))
    for key in ("files", "pack", "started", "finished", "analyserVersion", "exitCode", "counts"):
        assert key in stored, key
    assert "pages" not in stored

    report = client.get(f"/runs/{run_id}/out/report.html")
    assert report.status == 200
    assert "<html" in report.text.lower()
    assert PUBLIC_FIXTURE.name in report.text
    graph = client.get(f"/runs/{run_id}/out/graph.html")
    assert graph.status == 200

    page = client.get(f"/runs/{run_id}/")
    assert page.status == 200
    assert "href='out/report.html'" in page.text
    assert "href='out/graph.html'" in page.text
    assert "finished with exit status 0" in page.text


def test_full_pack_is_recorded(client: Any) -> None:
    record = client.analyse(PUBLIC_FIXTURE, pack="full")
    assert record["pack"] == "full"
    assert record["status"] == "finished"


def test_unknown_pack_is_refused(client: Any) -> None:
    reply = client.upload([("plant.xml", b"<x/>")], pack="nonsense")
    assert reply.status == 400
    assert "rule pack" in reply.json()["error"]
    assert not any(client.server.store.runs_dir.iterdir())


def test_several_files_in_one_run(client: Any) -> None:
    data = PUBLIC_FIXTURE.read_bytes()
    reply = client.upload([("a.xml", data), ("b.XML", data), ("a.xml", data)])
    assert reply.status == 202, reply.text
    record = client.wait_for(reply.json()["id"])
    assert record["files"] == ["a.xml", "b.XML", "a-2.xml"]
    assert record["status"] == "finished"
    assert any(page.endswith("graph.html") for page in record["pages"])


def test_broken_file_shows_the_analyser_error_and_the_server_keeps_running(client: Any) -> None:
    record = client.analyse(BROKEN_FIXTURE)
    assert record["status"] == "finished"
    assert isinstance(record["exitCode"], int)
    assert record["counts"]["critical"] >= 1
    page = client.get(f"/runs/{record['id']}/")
    assert page.status == 200
    assert f"finished with exit status {record['exitCode']}" in page.text
    assert "<summary>Messages of the analyser</summary>" in page.text
    assert client.get("/").status == 200
    assert client.analyse(PUBLIC_FIXTURE)["exitCode"] == 0


def test_earlier_runs_are_listed_newest_first(client: Any) -> None:
    first = client.analyse(PUBLIC_FIXTURE)["id"]
    second = client.analyse(BROKEN_FIXTURE)["id"]
    runs = client.get("/api/runs").json()["runs"]
    assert [run["id"] for run in runs] == sorted([first, second], reverse=True)
    assert all("counts" in run and "files" in run for run in runs)


def test_runs_of_an_earlier_server_survive_and_unfinished_ones_are_interrupted(
    make_client: Any, tmp_path: Path
) -> None:
    work = tmp_path / "shared-work"
    first = make_client(work_dir=work)
    run_id = first.analyse(PUBLIC_FIXTURE)["id"]
    store = RunStore(work)
    stale, _ = store.create(["late.xml"], "default")
    second = make_client(work_dir=work)
    runs = {run["id"]: run for run in second.get("/api/runs").json()["runs"]}
    assert runs[run_id]["status"] == "finished"
    assert runs[stale]["status"] == "interrupted"


def test_delete_removes_the_run(client: Any) -> None:
    run_id = client.analyse(PUBLIC_FIXTURE)["id"]
    headers = {"X-Dexpi-Token": client.token}
    assert client.request("DELETE", f"/api/runs/{run_id}", headers=headers).status == 200
    assert client.get(f"/api/runs/{run_id}").status == 404
    assert client.get(f"/runs/{run_id}/").status == 404
    assert client.request("DELETE", f"/api/runs/{run_id}", headers=headers).status == 404
    assert client.get("/api/runs").json()["runs"] == []


def test_a_run_is_deletable_as_soon_as_its_record_says_finished(
    client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression: the worker wrote ``finished`` and only then freed the slot, so a DELETE sent
    in between was refused with 409. The worker is held right after that write here.
    """
    store = client.server.store
    written, resume = threading.Event(), threading.Event()
    write = store.write

    def held_write(run_id: str, record: dict[str, Any]) -> None:
        write(run_id, record)
        if record.get("status") == "finished":
            written.set()
            assert resume.wait(timeout=30), "the test did not let the worker go on"

    monkeypatch.setattr(store, "write", held_write)
    reply = client.upload([(PUBLIC_FIXTURE.name, PUBLIC_FIXTURE.read_bytes())])
    assert reply.status == 202, reply.text
    run_id = reply.json()["id"]
    try:
        assert written.wait(timeout=120), "the analysis did not finish"
        # The window: the record says finished while the worker still holds the slot.
        assert client.get(f"/api/runs/{run_id}").json()["status"] == "finished"
        assert client.server.analyst.is_active(run_id)
        replies: list[Any] = []
        deleting = threading.Thread(
            target=lambda: replies.append(
                client.request(
                    "DELETE", f"/api/runs/{run_id}", headers={"X-Dexpi-Token": client.token}
                )
            )
        )
        deleting.start()
        # Before the fix the DELETE is answered at once with 409; after it, the DELETE waits
        # for the worker to end the run.
        deleting.join(timeout=1.0)
    finally:
        resume.set()
    deleting.join(timeout=30)
    assert [r.status for r in replies] == [200], [r.text for r in replies]
    assert client.get(f"/api/runs/{run_id}").status == 404
    client.server.analyst.wait(timeout=30)
    assert not client.server.analyst.is_active(run_id)
    assert client.upload([(PUBLIC_FIXTURE.name, PUBLIC_FIXTURE.read_bytes())]).status == 202


def test_only_one_analysis_at_a_time(client: Any) -> None:
    client.server.analyst.reserve()
    try:
        reply = client.upload([("plant.xml", PUBLIC_FIXTURE.read_bytes())])
        assert reply.status == 409
        assert "another analysis" in reply.json()["error"]
    finally:
        client.server.analyst.release()
    assert not any(client.server.store.runs_dir.iterdir())


def test_busy_error_is_raised_by_the_slot(tmp_path: Path) -> None:
    from dexpi_kg.ui.runs import Analyst

    analyst = Analyst(RunStore(tmp_path))
    analyst.reserve()
    try:
        try:
            analyst.reserve()
        except BusyError:
            pass
        else:
            raise AssertionError("a second analysis was allowed")
    finally:
        analyst.release()


def test_unknown_run_and_unknown_file(client: Any) -> None:
    assert client.get("/api/runs/20260101-000000-00000000").status == 404
    assert client.get("/api/runs/not-a-run").status == 404
    assert client.get("/runs/20260101-000000-00000000/").status == 404
    assert client.get("/runs/20260101-000000-00000000/out/report.html").status == 404


def test_run_page_opens_the_messages_when_the_run_failed() -> None:
    from dexpi_kg.ui.pages import run_page

    base = {"id": "20260101-000000-00000000", "status": "finished", "messages": "done"}
    good, _ = run_page({**base, "exitCode": 0, "pages": ["report.html"]})
    assert "<details><summary>Messages of the analyser</summary>" in good
    for failed in (
        {"exitCode": 2, "pages": ["report.html"]},
        {"exitCode": 0, "pages": [], "errors": "dexpi-kg: error: <bad>"},
    ):
        page, _ = run_page({**base, **failed})
        assert "<details open><summary>Messages of the analyser</summary>" in page
    assert "&lt;bad&gt;" in page
    assert "<bad>" not in page


def test_favicon_request_is_answered_without_content(client: Any) -> None:
    reply = client.get("/favicon.ico")
    assert reply.status == 204
    assert reply.body == b""
    assert reply.headers["x-content-type-options"] == "nosniff"


def test_head_request(client: Any) -> None:
    reply = client.request("HEAD", "/")
    assert reply.status == 200
    assert reply.body == b""


def test_safe_upload_name() -> None:
    assert safe_upload_name("C:\\Users\\me\\plant.XML") == "plant.XML"
    assert safe_upload_name("my plant (1).xml") == "my plant (1).xml"
    assert safe_upload_name("pl<a>nt.xml") == "pl_a_nt.xml"


def test_output_pages_order_and_skips(tmp_path: Path) -> None:
    out = tmp_path / "out"
    (out / "graphs" / "a.xml").mkdir(parents=True)
    for name in (
        "source.html",
        "view.html",
        "graph.html",
        "report.html",
        "drawing.html",
        "extra.html",
    ):
        (out / name).write_text("x", encoding="utf-8")
    (out / "graphs" / "a.xml" / "graph.html").write_text("x", encoding="utf-8")
    (out / ".hidden.html").write_text("x", encoding="utf-8")
    assert output_pages(out) == [
        "report.html",
        "view.html",
        "drawing.html",
        "graph.html",
        "source.html",
        "extra.html",
        "graphs/a.xml/graph.html",
    ]


def test_a_run_cannot_be_deleted_while_it_is_uploaded_or_analysed(client: Any) -> None:
    """The run is marked busy as soon as the analysis slot is taken and its folder exists, so a
    delete during the upload (before the analysis starts) is refused with 409.
    """
    import http.client
    import time
    from urllib.parse import quote

    data = PUBLIC_FIXTURE.read_bytes()
    half = len(data) // 2
    connection = http.client.HTTPConnection("127.0.0.1", client.server.port, timeout=30)
    try:
        connection.putrequest("POST", "/api/runs", skip_host=True, skip_accept_encoding=True)
        connection.putheader("Host", client.host)
        connection.putheader("X-Dexpi-Token", client.token)
        connection.putheader("X-Dexpi-Pack", "default")
        connection.putheader(
            "X-Dexpi-Files", quote(json.dumps([{"name": "plant.xml", "size": len(data)}]))
        )
        connection.putheader("Content-Length", str(len(data)))
        connection.endheaders(data[:half])
        deadline = time.monotonic() + 10
        runs_dir = client.server.store.runs_dir
        while not any(runs_dir.iterdir()):
            assert time.monotonic() < deadline, "the run folder was not created"
            time.sleep(0.01)
        run_id = next(runs_dir.iterdir()).name
        assert client.server.analyst.is_active(run_id)
        headers = {"X-Dexpi-Token": client.token}
        refused = client.request("DELETE", f"/api/runs/{run_id}", headers=headers)
        assert refused.status == 409
        assert "uploaded or analysed" in refused.json()["error"]
        assert (runs_dir / run_id).is_dir()
        connection.send(data[half:])
        reply = connection.getresponse()
        assert reply.status == 202
        assert json.loads(reply.read())["id"] == run_id
    finally:
        connection.close()
    assert client.wait_for(run_id)["status"] == "finished"
    client.server.analyst.wait(timeout=60)
    assert not client.server.analyst.is_active(run_id)
    deleted = client.request(
        "DELETE", f"/api/runs/{run_id}", headers={"X-Dexpi-Token": client.token}
    )
    assert deleted.status == 200


def test_a_failed_upload_frees_the_run_for_deletion(client: Any) -> None:
    reply = client.upload([("plant.txt", b"<x/>")])
    assert reply.status == 400
    assert client.server.analyst.active is None
