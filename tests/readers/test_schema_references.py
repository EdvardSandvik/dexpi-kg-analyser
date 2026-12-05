"""A schema supplied through the configuration must not make the analyser open other files.

``xsd:import``, ``xsd:include`` and ``xsd:redefine`` are opened by
libxml2 itself, without any resolver hook in lxml. The analyser therefore refuses a schema whose
references leave the folder of the schema file or name a web address (NFR-SEC-001).
"""

from __future__ import annotations

import http.server
import socket
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from dexpi_kg.readers.xmlsafe import schema_reference_problem
from dexpi_kg.readers.xsd import CompiledSchema, SchemaProblem, compile_schema

HEADER = '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:o="urn:o">'
OTHER = (
    '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema" targetNamespace="urn:o">'
    '<xs:element name="Other" type="xs:string"/></xs:schema>'
)


def schema_text(reference: str) -> str:
    return (
        f'{HEADER}{reference}<xs:element name="Q"><xs:complexType><xs:sequence>'
        '<xs:element ref="o:Other"/></xs:sequence></xs:complexType></xs:element></xs:schema>'
    )


@pytest.fixture
def folders(tmp_path: Path) -> tuple[Path, Path]:
    inside = tmp_path / "schemas"
    inside.mkdir()
    (tmp_path / "outside.xsd").write_text(OTHER, encoding="utf-8")
    (inside / "inside.xsd").write_text(OTHER, encoding="utf-8")
    return tmp_path, inside


def test_an_import_of_a_file_outside_the_folder_is_refused(folders: tuple[Path, Path]) -> None:
    _, inside = folders
    main = inside / "main.xsd"
    main.write_text(
        schema_text('<xs:import namespace="urn:o" schemaLocation="../outside.xsd"/>'),
        encoding="utf-8",
    )
    outcome = compile_schema(main)
    assert isinstance(outcome, SchemaProblem)
    assert outcome.reason == "compileFailed"
    assert "leaves the folder" in outcome.detail


def test_an_import_of_a_file_in_the_same_folder_still_works(folders: tuple[Path, Path]) -> None:
    _, inside = folders
    main = inside / "main.xsd"
    main.write_text(
        schema_text('<xs:import namespace="urn:o" schemaLocation="inside.xsd"/>'),
        encoding="utf-8",
    )
    assert isinstance(compile_schema(main), CompiledSchema)


def test_a_reference_found_in_an_imported_file_is_checked_too(folders: tuple[Path, Path]) -> None:
    _, inside = folders
    (inside / "middle.xsd").write_text(
        f'{HEADER}<xs:include schemaLocation="../outside.xsd"/></xs:schema>', encoding="utf-8"
    )
    main = inside / "main.xsd"
    main.write_text(
        f'{HEADER}<xs:include schemaLocation="middle.xsd"/></xs:schema>', encoding="utf-8"
    )
    assert "leaves the folder" in (schema_reference_problem(main) or "")


def test_a_symbolic_link_out_of_the_folder_is_refused(folders: tuple[Path, Path]) -> None:
    root, inside = folders
    try:
        (inside / "link.xsd").symlink_to(root / "outside.xsd")
    except OSError:
        pytest.skip("symbolic links are not available")
    main = inside / "main.xsd"
    main.write_text(
        schema_text('<xs:import namespace="urn:o" schemaLocation="link.xsd"/>'), encoding="utf-8"
    )
    assert "leaves the folder" in (schema_reference_problem(main) or "")


@pytest.fixture
def web_server() -> Iterator[tuple[int, list[str]]]:
    hits: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            hits.append(self.path)
            self.send_response(404)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_port, hits
    server.shutdown()
    server.server_close()


def test_a_web_address_is_refused_and_nothing_is_requested(
    folders: tuple[Path, Path], web_server: tuple[int, list[str]]
) -> None:
    _, inside = folders
    port, hits = web_server
    main = inside / "web.xsd"
    main.write_text(
        schema_text(
            f'<xs:import namespace="urn:o" schemaLocation="http://127.0.0.1:{port}/x.xsd"/>'
        ),
        encoding="utf-8",
    )
    outcome = compile_schema(main)
    assert isinstance(outcome, SchemaProblem)
    assert outcome.reason == "compileFailed"
    assert hits == []


def test_compiling_a_schema_with_references_opens_no_socket(
    folders: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("a network socket was opened")

    monkeypatch.setattr(socket, "socket", refuse)
    _, inside = folders
    main = inside / "socketless.xsd"
    main.write_text(
        schema_text(
            '<xs:import namespace="urn:o" schemaLocation="https://example.invalid/x.xsd"/>'
        ),
        encoding="utf-8",
    )
    assert isinstance(compile_schema(main), SchemaProblem)


def test_an_included_schema_with_a_document_type_declaration_is_refused(
    folders: tuple[Path, Path],
) -> None:
    """Libxml2 would expand the external entity of an included schema."""
    root, inside = folders
    (root / "secret.txt").write_text('<xs:element name="Leak" type="xs:string"/>', encoding="utf-8")
    (inside / "inner.xsd").write_text(
        f'<!DOCTYPE xs:schema [<!ENTITY e SYSTEM "../secret.txt">]>{HEADER}&e;</xs:schema>',
        encoding="utf-8",
    )
    main = inside / "main.xsd"
    main.write_text(
        f'{HEADER}<xs:include schemaLocation="inner.xsd"/></xs:schema>', encoding="utf-8"
    )
    assert "document type declaration" in (schema_reference_problem(main) or "")
    outcome = compile_schema(main)
    assert isinstance(outcome, SchemaProblem)
    assert "document type declaration" in outcome.detail


def test_a_main_schema_with_a_document_type_declaration_is_refused(
    folders: tuple[Path, Path],
) -> None:
    _, inside = folders
    main = inside / "main.xsd"
    main.write_text(f"<!DOCTYPE xs:schema []>{HEADER}</xs:schema>", encoding="utf-8")
    assert "document type declaration" in (schema_reference_problem(main) or "")
