"""Neo4j import export (decision record 0009, section 7; FR-EXP-003, FR-EXP-005).

The output is a folder ``neo4j/`` for ``neo4j-admin database import full``:

- ``nodes_<Label>.csv``, one file per class that has nodes, sorted by label, and
  ``rels_<TYPE>.csv``, one file per relationship type that has edges, sorted by type. The first
  line of each file is its header (the tool reads a header in the first file of a data source).
- ``import.sh`` with the import command, ``README.txt`` with the same command for other shells, and
  ``manifest.json`` with the metadata and the counts.

Header grammar, as used by the Neo4j Operations Manual tutorial "Neo4j-admin import" (checked on
2026-10-08): a node file has ``<name>:ID(<id space>)`` and ``:LABEL``; a relationship file has
``:START_ID(<id space>)``, ``:END_ID(<id space>)`` and ``:TYPE``; a property column is
``<name>:<type>`` with the types ``string``, ``long``, ``double`` and ``boolean``. A quote inside a
quoted field is doubled. The node IRI is the identifier column, named ``iri``, so that it is also
stored as the node property ``iri``. String values are always quoted; a missing value is an empty
unquoted field.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from dexpi_kg.export.common import (
    ColumnKinds,
    Counter,
    metadata_items,
    prepare_graph,
    timestamp_of,
)
from dexpi_kg.export.options import ExportOptions, KgSchema
from dexpi_kg.export.safe_write import safe_write_text
from dexpi_kg.kg import EdgeRecord, GraphView, NodeRecord, PropertyValue

ID_SPACE = "dataset"
DIRECTORY = "neo4j"
DEFAULT_DATABASE = "neo4j"


def _field(text: str, kind: str, counter: Counter) -> str:
    if kind != "string":
        return text
    return '"' + counter.clean_csv(text).replace('"', '""') + '"'


def _row(
    leading: list[str],
    names: list[str],
    props: dict[str, PropertyValue],
    scope: str,
    kinds: ColumnKinds,
    counter: Counter,
) -> str:
    cells = list(leading)
    for name in names:
        if name in props:
            kind = kinds.kind(scope, name)
            cells.append(_field(kinds.text(scope, name, props[name]), kind, counter))
        else:
            cells.append("")
    return ",".join(cells)


def _header(names: list[str], scope: str, kinds: ColumnKinds) -> str:
    return ",".join(f"{name}:{kinds.kind(scope, name)}" for name in names)


def _node_file(
    label: str,
    nodes: list[tuple[NodeRecord, dict[str, PropertyValue]]],
    kinds: ColumnKinds,
    counter: Counter,
) -> str:
    names = sorted({n for _, props in nodes for n in props if n != "iri"})
    header = ",".join(
        [f"iri:ID({ID_SPACE})", ":LABEL", *[f"{n}:{kinds.kind('node', n)}" for n in names]]
    )
    lines = [header]
    for node, props in nodes:
        leading = [_field(node.iri, "string", counter), _field(label, "string", counter)]
        lines.append(_row(leading, names, props, "node", kinds, counter))
    return "\n".join(lines) + "\n"


def _relationship_file(
    edges: list[tuple[EdgeRecord, dict[str, PropertyValue]]],
    type_name: str,
    kinds: ColumnKinds,
    counter: Counter,
) -> str:
    names = sorted({n for _, props in edges for n in props})
    header = ",".join(
        [f":START_ID({ID_SPACE})", f":END_ID({ID_SPACE})", ":TYPE", _header(names, "edge", kinds)]
    ).rstrip(",")
    lines = [header]
    for edge, props in edges:
        leading = [
            _field(edge.source, "string", counter),
            _field(edge.target, "string", counter),
            _field(type_name, "string", counter),
        ]
        lines.append(_row(leading, names, props, "edge", kinds, counter))
    return "\n".join(lines) + "\n"


def _import_command(node_files: list[str], rel_files: list[str]) -> list[str]:
    arguments = [f"--nodes={name}" for name in node_files]
    arguments += [f"--relationships={name}" for name in rel_files]
    return ["--multiline-fields=true", *arguments]


def _script(node_files: list[str], rel_files: list[str]) -> str:
    lines = [
        "#!/bin/sh",
        "# Bulk import into an empty or non-existent database (neo4j-admin database import full).",
        "# Usage: sh import.sh [database name]",
        "# The import report goes to a temporary file, because neo4j-admin writes it to the",
        "# current folder by default and the Neo4j user may not be allowed to write there.",
        "set -eu",
        'cd "$(dirname "$0")"',
        'report="$(mktemp "${TMPDIR:-/tmp}/dexpi-kg-import.XXXXXX")"',
        'echo "Import report: $report"',
        f'neo4j-admin database import full "${{1:-{DEFAULT_DATABASE}}}" \\',
        '  --report-file="$report" \\',
    ]
    arguments = _import_command(node_files, rel_files)
    for index, argument in enumerate(arguments):
        lines.append(f"  {argument}" + (" \\" if index < len(arguments) - 1 else ""))
    return "\n".join(lines) + "\n"


def _readme(node_files: list[str], rel_files: list[str]) -> str:
    command = " ".join(
        [
            "neo4j-admin database import full",
            DEFAULT_DATABASE,
            *_import_command(node_files, rel_files),
        ]
    )
    return (
        "Neo4j import files written by dexpi-kg-analyser.\n"
        "\n"
        "Run the import in this folder against an empty or non-existent database:\n"
        "\n"
        f"  {command}\n"
        "\n"
        "neo4j-admin writes the file import.report to the current folder. If the user that runs\n"
        "it may not write to this folder, the import fails: add --report-file=<path> with a path\n"
        "that user can write to. To replace a database that already holds data, add\n"
        "--overwrite-destination=true; this deletes the data in that database.\n"
        "\n"
        "On a system with a POSIX shell, 'sh import.sh [database name]' runs the same command,\n"
        "with the report in a temporary file whose path it prints.\n"
        "The files nodes_<Label>.csv hold the nodes and rels_<TYPE>.csv the relationships. The\n"
        "first line of each file is its header. manifest.json holds the licence and version\n"
        "metadata and the counts of nodes and relationships.\n"
    )


def serialise(view: GraphView, schema: KgSchema, options: ExportOptions) -> dict[str, str]:
    """The files of the Neo4j folder as ``relative name -> text``, in writing order."""
    timestamp = timestamp_of(view, options)
    prepared = prepare_graph(view, schema, timestamp)
    kinds = prepared.kinds
    counter = Counter()

    by_label: dict[str, list[tuple[NodeRecord, dict[str, PropertyValue]]]] = defaultdict(list)
    for node, props in prepared.nodes:
        by_label[node.label].append((node, props))
    by_type: dict[str, list[tuple[EdgeRecord, dict[str, PropertyValue]]]] = defaultdict(list)
    for edge, props in prepared.edges:
        by_type[edge.type].append((edge, props))

    files: dict[str, str] = {}
    entries: list[dict[str, object]] = []
    node_names: list[str] = []
    for label in sorted(by_label):
        name = f"nodes_{label}.csv"
        files[name] = _node_file(label, by_label[label], kinds, counter)
        node_names.append(name)
        entries.append(
            {"path": name, "kind": "nodes", "label": label, "rows": len(by_label[label])}
        )
    rel_names: list[str] = []
    for type_name in sorted(by_type):
        name = f"rels_{type_name}.csv"
        files[name] = _relationship_file(by_type[type_name], type_name, kinds, counter)
        rel_names.append(name)
        entries.append(
            {
                "path": name,
                "kind": "relationships",
                "type": type_name,
                "rows": len(by_type[type_name]),
            }
        )

    manifest: dict[str, object] = {
        **metadata_items(view, schema, options),
        "idSpace": ID_SPACE,
        "files": entries,
        "nodeCount": len(view.nodes),
        "relationshipCount": len(view.edges),
        "nodesPerLabel": {label: len(by_label[label]) for label in sorted(by_label)},
        "relationshipsPerType": {t: len(by_type[t]) for t in sorted(by_type)},
        "replacedCharacters": counter.replaced,
    }
    # The metadata items are plain text; the DEXPI versions are a JSON array in the other formats.
    manifest["dexpiVersions"] = json.loads(str(manifest["dexpiVersions"]))

    files["import.sh"] = _script(node_names, rel_names)
    files["README.txt"] = _readme(node_names, rel_names)
    files["manifest.json"] = (
        json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False, separators=(",", ": "))
        + "\n"
    )
    return files


def write(view: GraphView, schema: KgSchema, out_dir: Path, options: ExportOptions) -> list[Path]:
    """Write the ``neo4j/`` folder below ``out_dir`` and return the paths written."""
    return [
        safe_write_text(out_dir, f"{DIRECTORY}/{name}", text)
        for name, text in serialise(view, schema, options).items()
    ]
