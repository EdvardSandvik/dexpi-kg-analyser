"""The rule context: what a rule is allowed to see (decision record 0011, section 3).

The context offers exactly one layer view, the one the catalogue names in ``detection.layer``:

=========== ===========================================================================
Layer       View
=========== ===========================================================================
``xsd``     :class:`XsdLayer`, the XML schema validation result of the file
``raw-xml`` :class:`RawXmlAccess`, read-only helpers over the parsed tree
``model``   the canonical model of the file
``kg``      :class:`KgLayer`, the knowledge graph with its schema and run metadata
=========== ===========================================================================

A rule of a category other than A never receives the ``xsd`` or ``raw-xml`` view (requirement
FR-RUL-007): the engine refuses such a catalogue entry when it starts.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import cached_property
from types import MappingProxyType
from typing import TYPE_CHECKING, TypeVar

from lxml import etree

from dexpi_kg.config.model import ParameterValue
from dexpi_kg.export.options import ExportOptions
from dexpi_kg.export.turtle import RdfViews, Triple
from dexpi_kg.kg.graph import KnowledgeGraph
from dexpi_kg.model.canonical import CanonicalModel
from dexpi_kg.model.provenance import BuildInfo, DocumentProvenance
from dexpi_kg.model.read_result import XsdResult
from dexpi_kg.readers.coverage import RawXmlView
from dexpi_kg.readers.xmlsafe import element_line
from dexpi_kg.rules.base import Layer, LayerUnavailableError
from dexpi_kg.schema.types import Schema

if TYPE_CHECKING:
    from dexpi_kg.drawing.model import DrawingModel
    from dexpi_kg.readers.dexpi_xml.classes import ClassModel

T = TypeVar("T")

_ANY_WITH_ATTRIBUTE = re.compile(r"//\*\[@([A-Za-z_][A-Za-z0-9_.-]*)\]")


@dataclass(frozen=True, slots=True, kw_only=True)
class XsdLayer:
    """The result of validating the file against its XML schema.

    The schema is the Proteus schema of a 1.x file's ``SchemaVersion``, or the DEXPI XML schema of
    a 2.0 file (DEXPI 2.0 and 2.0.1 share one schema; decision record 0003, R-15).
    """

    result: XsdResult

    @property
    def schema_name(self) -> str | None:
        """The release that selected the schema: a ``SchemaVersion`` such as ``4.2``, or a DEXPI
        XML release such as ``2.0.1``."""
        return self.result.schema_version


class RawXmlAccess:
    """Read-only helpers over the parsed tree that the reader keeps (decision record 0008)."""

    def __init__(self, view: RawXmlView) -> None:
        self._view = view
        self._drawing: DrawingModel | None = None

    def drawing(self) -> DrawingModel:
        """The drawing model of the tree, read once per file by the drawing view's own reader.

        The rules that judge the drawn geometry (DEXPI-CONF-036) use the same reading
        as the drawing view (``dexpi_kg.drawing.read_drawing``, decision record 0012), so a finding
        and the drawing agree on where an element is. The import is deferred: the drawing package
        is loaded only when such a rule asks for it.
        """
        if self._drawing is None:
            from dexpi_kg.drawing.reader import read_drawing

            self._drawing = read_drawing(self._view.tree)
        return self._drawing

    @staticmethod
    def draws_itself(element: etree._Element) -> bool:
        """Whether a placed element carries a drawing primitive of its own.

        The drawing view's own test (``dexpi_kg.drawing.reader.has_own_primitives``):
        a drawable primitive reached without passing through another element with an ``ID`` or a
        ``ComponentName``; a ``Text`` without ``String`` does not count. Shared so that rule
        DEXPI-CONF-037 and the drawing's "no geometry" count agree. The import is deferred, as
        for :meth:`drawing`.
        """
        from dexpi_kg.drawing.reader import has_own_primitives

        return has_own_primitives(element)

    @property
    def class_model(self) -> ClassModel | None:
        """The DEXPI XML class model of the file, with the classes of the extension models it
        imports; ``None`` for a Proteus file (its rules read the 1.x class tables)."""
        return self._view.class_model

    @property
    def prefixes(self) -> Mapping[str, str]:
        """The ``Import`` prefixes of a DEXPI XML file -> the models they name (``C`` -> ``Core``,
        decision record 0003, R-17b), as the reader read them; empty for a Proteus file."""
        return self._view.prefixes

    @property
    def id_index(self) -> Mapping[str, tuple[etree._Element, ...]]:
        """Each ``ID`` value to its elements in document order, so that duplicates are visible."""
        return self._view.id_index

    def with_attribute(self, name: str) -> tuple[etree._Element, ...]:
        """Every element that has the attribute ``name``, in document order.

        Same result as ``xpath("//*[@name]")``, in linear time: libxml2 evaluates that expression
        in quadratic time on a tree with many siblings (20 000 plant items take 8 seconds).
        """
        return tuple(
            element
            for element in self._view.tree.iter()
            if isinstance(element.tag, str) and element.get(name) is not None
        )

    def xpath(self, expression: str) -> tuple[etree._Element, ...]:
        """The elements selected by an XPath 1.0 expression, in document order.

        The expression ``//*[@name]`` is answered by :meth:`with_attribute` (same result, linear
        time); every other expression goes to libxml2.
        """
        simple = _ANY_WITH_ATTRIBUTE.fullmatch(expression)
        if simple is not None:
            return self.with_attribute(simple.group(1))
        selected = self._view.tree.xpath(expression)
        if not isinstance(selected, list):
            raise TypeError(f"the expression {expression!r} does not select nodes")
        return tuple(item for item in selected if isinstance(item, etree._Element))

    def line_of(self, element: etree._Element) -> int | None:
        """The first line of an element's start tag, or ``None`` when no line is known.

        The reader's exact element lines are used; a view without them, or an element
        they do not know, gets the parser's line.
        """
        lines = self._view.lines
        if lines is None:
            return element_line(element)
        return lines.line_of(element)

    @staticmethod
    def xpath_of(element: etree._Element) -> str:
        """The canonical absolute XPath: a positional predicate on every step (record 0007)."""
        steps: list[str] = []
        node: etree._Element | None = element
        while node is not None:
            tag = node.tag
            parent = node.getparent()
            if not isinstance(tag, str):  # comment or processing instruction
                return "/" + "/".join(reversed(steps))
            siblings = [
                sibling
                for sibling in (parent if parent is not None else (node,))
                if sibling.tag == tag
            ]
            steps.append(f"{tag}[{siblings.index(node) + 1}]")
            node = parent
        return "/" + "/".join(reversed(steps))


@dataclass(frozen=True, slots=True, kw_only=True)
class RunMetadata:
    """The run metadata that the exporters render (subject ``run-metadata``).

    ``dexpi_versions`` lists the version family labels of the analysed files, sorted.
    ``tool_license`` is the licence identifier of the analyser itself, which every export carries
    (requirement FR-EXP-005). ``data_license`` is the licence identifier from the configuration, or
    ``None`` when none was configured. ``build_timestamp`` is ``None`` when timestamps are
    switched off.
    """

    analyser_version: str
    schema_version: str
    dexpi_versions: tuple[str, ...]
    tool_license: str
    data_license: str | None
    build_timestamp: str | None
    config_hash: str


@dataclass(frozen=True, kw_only=True, eq=False)
class KgLayer:
    """The knowledge graph view.

    For a per-file rule ``graph`` is the graph of the file. A run-scoped rule (subjects
    ``kg-schema`` and ``run-metadata``) gets ``graph`` set to ``None`` and the graphs of all files
    in ``graphs``. ``schema`` is the knowledge graph schema, ``build_info`` and ``run_metadata`` are
    the run's.

    The RDF view (the triples that the Turtle export contains, decision record 0011, section 9 (d))
    is built lazily, only when a rule asks for it: :attr:`rdf_triples` for the graph of the file,
    :meth:`rdf_triples_of` for any graph of ``graphs``. It is built at most once per graph and run:
    ``rdf_views`` belongs to the run and the Turtle exporter serialises the same subject groups.
    A fixture may supply the triples directly (``rdf_override``), so that a rule on the RDF view
    can be tested without a graph.
    """

    graph: KnowledgeGraph | None
    graphs: tuple[KnowledgeGraph, ...]
    schema: Schema
    build_info: BuildInfo
    documents: tuple[DocumentProvenance, ...] = ()
    run_metadata: RunMetadata | None = None
    rdf_override: tuple[Triple, ...] | None = None
    rdf_views: RdfViews = field(default_factory=RdfViews, repr=False)

    def rdf_triples_of(self, graph: KnowledgeGraph) -> tuple[Triple, ...]:
        """The triples of ``graph`` in the stable order of the Turtle export, built once.

        Terms are in N-Triples form (``<iri>``, ``"text"``, ``"text"^^<datatype>``).
        """
        if self.rdf_override is not None:
            return self.rdf_override
        return self.rdf_views.triples(graph, graph.view, graph.schema, self._rdf_options(graph))

    def _rdf_options(self, graph: KnowledgeGraph) -> ExportOptions:
        return ExportOptions(
            base_iri=graph.schema.info.base_namespace,
            data_license=self.run_metadata.data_license if self.run_metadata else None,
            include_timestamp=graph.build_info.build_timestamp is not None,
        )

    def rdf_derived(self, name: str, build: Callable[[tuple[Triple, ...]], T]) -> T:
        """Something that several rules work out from the file's triples, built once per run.

        ``name`` identifies it; ``build`` gets the triples. The result is dropped when the rule
        stage ends (it can be as large as the view).
        """
        triples = self.rdf_triples
        if self.rdf_override is not None or self.graph is None:
            return build(triples)
        return self.rdf_views.derived(
            self.graph, self._rdf_options(self.graph), name, lambda: build(triples)
        )

    @property
    def rdf_triples(self) -> tuple[Triple, ...]:
        """The triples of the file's graph (per-file rules), built on first use."""
        if self.rdf_override is not None:
            return self.rdf_override
        if self.graph is None:
            raise LayerUnavailableError(
                "a run-scoped rule has no single graph; use ctx.kg.rdf_triples_of(graph)"
            )
        return self.rdf_triples_of(self.graph)

    @property
    def run(self) -> RunMetadata:
        """The run metadata."""
        if self.run_metadata is None:
            raise LayerUnavailableError("the engine gave no run metadata")
        return self.run_metadata

    @cached_property
    def degrees(self) -> Mapping[str, int]:
        """The degree of every node of ``graph`` over all relationship types, built once.

        A self-loop counts twice. Nodes without edges are present with degree 0.
        """
        if self.graph is None:
            raise LayerUnavailableError("a run-scoped rule has no single graph; use ctx.kg.graphs")
        counts = dict.fromkeys(self.graph.nodes(), 0)
        for edge in self.graph.edges():
            counts[edge.source] = counts.get(edge.source, 0) + 1
            counts[edge.target] = counts.get(edge.target, 0) + 1
        return MappingProxyType(counts)


@dataclass(frozen=True, slots=True, kw_only=True, eq=False)
class RuleContext:
    """Everything one rule execution may use.

    ``params`` holds the rule's parameters with defaults and overrides applied and type-checked;
    a rule never reads the configuration file. ``file`` is the path of the file under analysis,
    relative to the input root, or ``run:`` for a run-scoped rule. ``dexpi_version`` is the version
    family label of the file (``1.3`` or ``1.4``), or ``None`` for a run-scoped rule.
    """

    rule_id: str
    layer: Layer
    file: str
    dexpi_version: str | None
    params: Mapping[str, ParameterValue]
    timestamps_enabled: bool
    _xsd: XsdLayer | None = None
    _raw_xml: RawXmlAccess | None = None
    _model: CanonicalModel | None = None
    _kg: KgLayer | None = None

    @property
    def xsd(self) -> XsdLayer:
        """The XML schema validation result (layer ``xsd``)."""
        if self._xsd is None:
            raise LayerUnavailableError(f"{self.rule_id} was not given the xsd layer")
        return self._xsd

    @property
    def raw_xml(self) -> RawXmlAccess:
        """Read-only access to the parsed tree (layer ``raw-xml``)."""
        if self._raw_xml is None:
            raise LayerUnavailableError(f"{self.rule_id} was not given the raw-xml layer")
        return self._raw_xml

    @property
    def model(self) -> CanonicalModel:
        """The canonical model of the file (layer ``model``)."""
        if self._model is None:
            raise LayerUnavailableError(f"{self.rule_id} was not given the model layer")
        return self._model

    @property
    def kg(self) -> KgLayer:
        """The knowledge graph view (layer ``kg``)."""
        if self._kg is None:
            raise LayerUnavailableError(f"{self.rule_id} was not given the kg layer")
        return self._kg
