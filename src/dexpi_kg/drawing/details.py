"""What the drawing page and the side-by-side header say about the element in focus.

An identifier such as a generated ``ID`` does not tell a user what they are looking at, so the page
carries, per knowledge graph node, a short description taken from the knowledge graph and the
drawing model (the file is not read again):

- ``title``: a readable name (the node's identifier property such as the tag or line number, else
  the text of a label that refers to the element on the drawing, else its ``componentName``), then
  its DEXPI class (the ``ComponentClass``, else the knowledge graph class), for example
  ``"H1007 — PlateHeatExchanger"``; without a name, ``"PlateHeatExchanger without tag or name"``;
- ``kgClass``: the knowledge graph class, only when it differs from the DEXPI class (the class row
  of the node panel of ``graph.html``, requirement FR-VIZ-002);
- ``chain``: the owner chain through the composition edges whose owner is a plant object (the
  ``partOf`` types of :func:`~dexpi_kg.viz.render.force_layout_types`), up to the piping network
  segment or at most :data:`MAX_OWNERS` owners, for example ``"nozzle N3 of plate heat exchanger
  H1007"``; only when there is an owner;
- ``line``: the line where the element starts (provenance ``sourceLine``);
- ``attributes``: at most :data:`MAX_ATTRIBUTES` generic attributes with a value, as
  ``[readable name, value with unit]``, and ``more``: how many more have a value. In the page the
  name is an index into the page's ``attributeNames`` (:func:`pack_attribute_names`).

The Proteus ``ID`` is the page's ``ids`` entry (or ``id`` in a page without graphics); the file name
is in the page's ``meta``. Every string goes through :func:`~dexpi_kg.export.common.clean_text`;
the page script writes them with ``textContent`` only.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any

from dexpi_kg.drawing.model import DrawingModel
from dexpi_kg.export.common import clean_text
from dexpi_kg.kg import KnowledgeGraph
from dexpi_kg.viz.render import force_layout_types

#: Generic attributes shown at most; the rest is counted ("… more in the XML").
MAX_ATTRIBUTES = 10
#: Owners named at most in the chain.
MAX_OWNERS = 3
#: The chain stops after an owner of this class (the segment a piping item belongs to).
STOP_CLASSES = frozenset({"PipingNetworkSegment"})
#: Label texts joined at most for a name, and the longest name or value kept (characters).
LABEL_TEXTS = 3
LONGEST = 80
#: The separator between name and class in a title.
DASH = " — "

_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_ATTRIBUTE_SUFFIXES = ("AssignmentClass", "Class")


def _short(text: str) -> str:
    text = " ".join(clean_text(text).split())
    return text if len(text) <= LONGEST else text[: LONGEST - 1] + "…"


def readable(name: str) -> str:
    """A class or attribute name in words: ``PlateHeatExchanger`` gives ``plate heat exchanger``.

    A trailing ``AssignmentClass`` or ``Class`` of a generic attribute name is left out
    (``FluidCodeAssignmentClass`` gives ``fluid code``). A word written in capitals stays so.
    """
    for suffix in _ATTRIBUTE_SUFFIXES:
        if name.endswith(suffix) and len(name) > len(suffix):
            name = name[: -len(suffix)]
            break
    words = _CAMEL.sub(" ", name).replace("_", " ").split()
    return " ".join(word if word.isupper() and len(word) > 1 else word.lower() for word in words)


def identifier_property(graph: KnowledgeGraph, label: str) -> str | None:
    """The identifier property of a class or of its nearest ancestor that names one."""
    schema = graph.schema
    queue, seen = [label], set()
    while queue:
        name = queue.pop(0)
        if name in seen:
            continue
        seen.add(name)
        cls = schema.get_class(name)
        if cls is None:
            continue
        if cls.identifier_property:
            return cls.identifier_property
        queue.extend(cls.parents)
    return None


def label_texts(model: DrawingModel | None) -> dict[str, str]:
    """The texts of the labels that refer to each element ``ID`` on the drawing.

    A text refers to an element when it names it through ``ObjectAttributesReference`` or sits in a
    ``Label`` of that element. At most :data:`LABEL_TEXTS` distinct texts, in document order.
    """
    found: dict[str, list[str]] = {}
    if model is None:
        return {}
    for item in model.items:
        primitive = item.primitive
        if primitive is None or primitive.kind != "text" or not primitive.text.strip():
            continue
        targets = list(item.refers)
        if item.is_label and item.owner and item.owner not in targets:
            targets.append(item.owner)
        for target in targets:
            texts = found.setdefault(target, [])
            text = " ".join(primitive.text.split())
            if text not in texts and len(texts) < LABEL_TEXTS:
                texts.append(text)
    return {key: " ".join(texts) for key, texts in found.items()}


def _attributes(text: object) -> tuple[list[list[str]], int]:
    try:
        listed = json.loads(str(text))
    except ValueError:
        return [], 0
    if not isinstance(listed, list):
        return [], 0
    rows: list[list[str]] = []
    for entry in listed:
        if not isinstance(entry, dict):
            continue
        value = entry.get("value")
        if value is None or str(value).strip() == "":
            continue
        shown = str(value)
        if entry.get("units"):
            shown += f" {entry['units']}"
        rows.append([_short(readable(str(entry.get("name", "")))), _short(shown)])
    return rows[:MAX_ATTRIBUTES], max(0, len(rows) - MAX_ATTRIBUTES)


class Describer:
    """Builds the description of each node of one knowledge graph (see the module text)."""

    def __init__(self, graph: KnowledgeGraph, model: DrawingModel | None) -> None:
        self.graph = graph
        self.part_of = frozenset(force_layout_types(graph.schema)["partOf"])
        self.labels = label_texts(model)
        self._names: dict[str, str] = {}

    def _class(self, iri: str) -> str:
        dexpi_class = self.graph.properties(iri).get("dexpiClass")
        return str(dexpi_class) if dexpi_class else self.graph.label(iri)

    def name(self, iri: str) -> str:
        """The readable name of a node, or ``""``."""
        if iri not in self._names:
            properties = self.graph.properties(iri)
            candidates: list[object] = []
            key = identifier_property(self.graph, self.graph.label(iri))
            if key is not None:
                candidates.append(properties.get(key))
            candidates.append(properties.get("tagName"))
            element_id = self.graph.provenance(iri).get("sourceElementId")
            if element_id is not None:
                candidates.append(self.labels.get(str(element_id)))
            candidates.append(properties.get("componentName"))
            self._names[iri] = next(
                (_short(str(c)) for c in candidates if isinstance(c, str) and c.strip()), ""
            )
        return self._names[iri]

    def title(self, iri: str) -> str:
        """``"<name> — <class>"``, or ``"<class> without tag or name"``."""
        name, cls = self.name(iri), _short(self._class(iri))
        return f"{name}{DASH}{cls}" if name else f"{cls} without tag or name"

    def phrase(self, iri: str) -> str:
        """``"plate heat exchanger H1007"``: the class in words and the name."""
        return " ".join(part for part in (readable(self._class(iri)), self.name(iri)) if part)

    def owner(self, iri: str) -> str | None:
        """The owner through a plant-object composition edge (the first by edge identifier)."""
        owners = [edge for edge in self.graph.in_edges(iri) if edge.type in self.part_of]
        return next((e.source for e in owners if self.known(e.source)), None)

    def known(self, iri: str) -> bool:
        """Whether the node has its own data (a node that only an edge named has none)."""
        try:
            self.graph.label(iri)
        except KeyError:
            return False
        return True

    def chain(self, iri: str) -> str:
        """``"nozzle N3 of plate heat exchanger H1007"``, or ``""`` without an owner."""
        parts = [self.phrase(iri)]
        current: str | None = iri
        seen = {iri}
        while len(parts) <= MAX_OWNERS and current is not None:
            if current != iri and self.graph.label(current) in STOP_CLASSES:
                break
            current = self.owner(current)
            if current is None or current in seen:
                break
            seen.add(current)
            parts.append(self.phrase(current))
        return " of ".join(parts) if len(parts) > 1 else ""

    def describe(self, iri: str, *, with_id: bool = False) -> dict[str, Any]:
        """The description of one node (only the keys that have a value)."""
        if not self.known(iri):
            return {"title": "Element named only by a reference (no data in the file)"}
        properties = self.graph.properties(iri)
        provenance = self.graph.provenance(iri)
        entry: dict[str, Any] = {"title": self.title(iri)}
        dexpi_class = properties.get("dexpiClass")
        if dexpi_class and dexpi_class != self.graph.label(iri):
            entry["kgClass"] = clean_text(self.graph.label(iri))
        chain = self.chain(iri)
        if chain:
            entry["chain"] = chain
        if with_id and provenance.get("sourceElementId") is not None:
            entry["id"] = clean_text(str(provenance["sourceElementId"]))
        line = provenance.get("sourceLine")
        if isinstance(line, int) and not isinstance(line, bool):
            entry["line"] = line
        rows, more = _attributes(properties.get("genericAttributes", "[]"))
        if rows:
            entry["attributes"] = rows
        if more:
            entry["more"] = more
        return entry


def describe_nodes(
    graph: KnowledgeGraph, model: DrawingModel | None, iris: Iterable[str], *, with_id: bool = False
) -> list[dict[str, Any]]:
    """The descriptions of the given nodes, in the given order."""
    describer = Describer(graph, model)
    return [describer.describe(iri, with_id=with_id) for iri in iris]


def source_file(graph: KnowledgeGraph | None) -> str:
    """The file name of a one-file graph, or ``""`` (a combined graph names no single file)."""
    if graph is None or len(graph.documents) != 1:
        return ""
    return clean_text(graph.documents[0].source_file)


def pack_attribute_names(entries: Iterable[dict[str, Any]]) -> list[str]:
    """Replace each attribute name by its index in the returned sorted list of names (in place).

    The same names recur on many elements (for example the nominal diameter of every piping
    node), so the page carries each name once.
    """
    listed = list(entries)
    names = sorted({row[0] for entry in listed for row in entry.get("attributes", ())})
    index = {name: i for i, name in enumerate(names)}
    for entry in listed:
        if "attributes" in entry:
            entry["attributes"] = [[index[name], value] for name, value in entry["attributes"]]
    return names
