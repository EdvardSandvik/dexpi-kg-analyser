"""The shared Proteus core: Proteus structure to canonical model (decision record 0008, stage 4).

The walk is iterative (no recursion over document depth). It visits every element once, in
document order, and puts it into exactly one bucket of the mapping coverage: mapped, graphics,
out of scope or unmapped. Entities are collected as drafts while the walk runs; references are
resolved in a second pass over the completed ID table, because references can point forward.

Input faults never raise. An invalid enumeration value, a bad node index or a dangling reference
stays in the model, or becomes an :class:`UnresolvedReference`, and is left to the rules.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import fields
from pathlib import Path
from typing import Any

from lxml import etree

from dexpi_kg.model.canonical import CanonicalModel
from dexpi_kg.model.entities import (
    ENTITY_TYPES,
    Association,
    DexpiModel,
    GenericAttribute,
    SegmentConnection,
)
from dexpi_kg.model.findings import Finding
from dexpi_kg.model.keys import ElementKey
from dexpi_kg.model.provenance import DocumentProvenance, ElementProvenance
from dexpi_kg.model.read_result import ReaderContext, ReaderStatus, ReadResult, XsdResult
from dexpi_kg.model.references import (
    ReferenceAttribute,
    ResolvedReference,
    TargetKind,
    UnresolvedReason,
    UnresolvedReference,
)
from dexpi_kg.readers import xsd
from dexpi_kg.readers.coverage import MappingCoverage, RawXmlView
from dexpi_kg.readers.diagnostics import parse_finding, xsd_unavailable_finding
from dexpi_kg.readers.elementlines import ElementLines, element_lines
from dexpi_kg.readers.proteus.associations import resolve_attribute
from dexpi_kg.readers.proteus.graphics import CONTEXT_GRAPHICS, GRAPHICS_ELEMENTS, is_graphics
from dexpi_kg.readers.proteus.profile import ProteusProfile
from dexpi_kg.readers.sniff import SourceSignature
from dexpi_kg.readers.xmlsafe import (
    classify_error,
    file_sha256,
    has_document_type,
    parse_document,
)
from dexpi_kg.schema import load_schema
from dexpi_kg.spec.tables import class_tables

Reference = ResolvedReference | UnresolvedReference

#: Kinds that own Proteus ``ConnectionPoints`` (the types with ``nodes`` in the model).
NODE_OWNER_KINDS = frozenset(
    {
        "Nozzle",
        "PipingComponent",
        "PipeOffPageConnector",
        "PropertyBreak",
        "ProcessInstrumentationFunction",
        "ActuatingSystemComponent",
        "MeasuringSystemComponent",
    }
)
#: Kinds that carry a Proteus ``<Connection>`` of their own.
CONNECTION_KINDS = frozenset({"PipingNetworkSegment", "SignalConveyingFunction"})
#: Kinds that are not conceptual objects (no associations, no component class).
NON_CONCEPTUAL_KINDS = frozenset({"Drawing"})

#: Kind -> {model field -> DEXPI attribute names that carry it as a generic attribute}.
GENERIC_ATTRIBUTE_FIELDS: Mapping[str, Mapping[str, tuple[str, ...]]] = {
    "MetaData": {
        "drawing_number": ("DrawingNumber",),
        "drawing_name": ("DrawingName",),
        "revision_number": ("RevisionNumber",),
        "creation_date_representation": ("CreationDateRepresentation",),
        "last_modification_date_representation": ("LastModificationDateRepresentation",),
        "approval_date_representation": ("ApprovalDateRepresentation",),
        "project_name": ("ProjectName",),
        "project_number": ("ProjectNumber",),
    },
    "Equipment": {
        "tag_name": ("TagName",),
        "tag_name_prefix": ("TagNamePrefix",),
        "tag_name_sequence_number": ("TagNameSequenceNumber",),
        "tag_name_suffix": ("TagNameSuffix",),
    },
    "Nozzle": {"sub_tag_name": ("SubTagName",)},
    "ActuatingSystemComponent": {"sub_tag_name": ("SubTagName",)},
    "MeasuringSystemComponent": {"sub_tag_name": ("SubTagName",)},
    "PipingNetworkSystem": {
        "line_number": ("LineNumber",),
        "fluid_code": ("FluidCode",),
        "piping_class_code": ("PipingClassCode",),
    },
    "PipingNetworkSegment": {
        "segment_number": ("SegmentNumber",),
        "fluid_code": ("FluidCode",),
        "piping_class_code": ("PipingClassCode",),
        "flow_direction": ("FlowDirection",),
    },
    "PipingComponent": {
        "piping_component_number": ("PipingComponentNumber",),
        "fluid_code": ("FluidCode",),
    },
    "ProcessInstrumentationFunction": {
        "process_instrumentation_function_number": ("ProcessInstrumentationFunctionNumber",),
        "process_instrumentation_function_category": ("ProcessInstrumentationFunctionCategory",),
        "process_instrumentation_functions": ("ProcessInstrumentationFunctions",),
    },
    "InstrumentationLoopFunction": {
        "instrumentation_loop_function_number": ("InstrumentationLoopFunctionNumber",)
    },
    "ProcessSignalGeneratingFunction": {
        "process_signal_generating_function_number": ("ProcessSignalGeneratingFunctionNumber",)
    },
    "ActuatingFunction": {"actuating_function_number": ("ActuatingFunctionNumber",)},
    "ActuatingElectricalFunction": {
        "actuating_electrical_function_number": ("ActuatingElectricalFunctionNumber",)
    },
    "ActuatingSystem": {"actuating_system_number": ("ActuatingSystemNumber",)},
    "MeasuringSystem": {
        "measuring_system_number": ("MeasuringSystemNumber", "ProcessSignalGeneratingSystemNumber")
    },
    "PipeOffPageConnectorReference": {
        "referenced_connector_number": ("ReferencedConnectorNumber",),
        "referenced_drawing_number": ("ReferencedDrawingNumber",),
    },
    "SignalOffPageConnectorReference": {
        "referenced_connector_number": ("ReferencedConnectorNumber",),
        "referenced_drawing_number": ("ReferencedDrawingNumber",),
    },
}

#: (parent kind, child kind) -> the composition field of the parent that holds the child.
PLACEMENT: Mapping[tuple[str, str], str] = {
    ("Equipment", "Nozzle"): "nozzles",
    ("Equipment", "Chamber"): "chambers",
    ("Equipment", "Equipment"): "sub_equipment",
    ("PipingNetworkSystem", "PipingNetworkSegment"): "segments",
    ("PipingNetworkSegment", "Pipe"): "chain",
    ("PipingNetworkSegment", "PipingComponent"): "chain",
    ("PipingNetworkSegment", "PipeOffPageConnector"): "chain",
    ("PipingNetworkSegment", "PropertyBreak"): "chain",
    ("ProcessInstrumentationFunction", "ActuatingFunction"): "actuating_functions",
    ("ProcessInstrumentationFunction", "ProcessSignalGeneratingFunction"): (
        "signal_generating_functions"
    ),
    ("ProcessInstrumentationFunction", "SignalConveyingFunction"): "signal_conveying_functions",
    ("ProcessInstrumentationFunction", "SignalOffPageConnector"): "signal_connectors",
    ("ProcessInstrumentationFunction", "ActuatingElectricalFunction"): (
        "actuating_electrical_functions"
    ),
    ("ActuatingSystem", "ActuatingSystemComponent"): "components",
    ("MeasuringSystem", "MeasuringSystemComponent"): "components",
    ("PipeOffPageConnector", "PipeOffPageConnectorReference"): "connector_references",
    ("SignalOffPageConnector", "SignalOffPageConnectorReference"): "connector_references",
}
#: Model-level composition fields of the ``DexpiModel`` by child kind.
MODEL_PLACEMENT: Mapping[str, str] = {"MetaData": "metadata", "Drawing": "drawings"}
#: Attributes of an ``<Association>`` that name a target in a form other than ``ItemID``.
BY_NAME_ATTRIBUTES: tuple[ReferenceAttribute, ...] = (
    "TagName",
    "Name",
    "ItemURI",
    "PersistentIDIdentifier",
)

_PLANT_INFORMATION_FIELDS: Mapping[str, str] = {
    "Application": "application",
    "ApplicationVersion": "application_version",
    "SchemaVersion": "schema_version",
    "OriginatingSystem": "originating_system",
    "OriginatingSystemVendor": "originating_system_vendor",
    "OriginatingSystemVersion": "originating_system_version",
    "Date": "export_date",
    "Time": "export_time",
    "Units": "units",
    "Discipline": "discipline",
    "Is3D": "is3d",
    "ProjectName": "project_name",
    "ProjectCode": "project_code",
    "CompanyName": "company_name",
}


def local_name(tag: str) -> str:
    """The tag without its namespace."""
    return tag.rsplit("}", 1)[-1] if tag.startswith("{") else tag


class _Draft:
    """An entity under construction."""

    def __init__(
        self,
        kind: str,
        tag: str,
        element: etree._Element,
        key: ElementKey,
        provenance: ElementProvenance,
        owner: _Draft | None,
    ) -> None:
        self.kind = kind
        self.tag = tag
        self.element = element
        self.key = key
        self.provenance = provenance
        self.owner = owner
        self.fields: dict[str, Any] = {}
        self.lists: dict[str, list[ElementKey]] = {}
        self.generic: list[GenericAttribute] = []
        self.associations: list[_AssociationDraft] = []
        self.has_connection_points = False
        self.connection_points_key: ElementKey | None = None
        self.connection_points_xpath = ""
        self.connection_points_line: int | None = None
        self.flow: dict[str, str] = {}
        self.connection: _ConnectionDraft | None = None
        self.persistent_seen = False

    def add(self, field_name: str, key: ElementKey) -> None:
        self.lists.setdefault(field_name, []).append(key)


class _AssociationDraft:
    def __init__(self, key: ElementKey, provenance: ElementProvenance, element: etree._Element):
        self.key = key
        self.provenance = provenance
        self.type = element.get("Type") or ""
        self.attributes = {name: element.get(name) for name in ("ItemID", *BY_NAME_ATTRIBUTES)}


class _ConnectionDraft:
    def __init__(self, key: ElementKey, provenance: ElementProvenance, element: etree._Element):
        self.key = key
        self.provenance = provenance
        self.values = {name: element.get(name) for name in ("FromID", "FromNode", "ToID", "ToNode")}


class _Frame:
    """The state of one open element on the walk stack."""

    __slots__ = (
        "child_counts",
        "depth",
        "draft",
        "key",
        "mode",
        "node_count",
        "oos",
        "seen",
        "set_name",
        "tag",
        "xpath",
    )

    def __init__(
        self,
        mode: str,
        tag: str,
        depth: int,
        xpath: str = "",
        key: ElementKey | None = None,
        draft: _Draft | None = None,
    ) -> None:
        self.mode = mode
        self.tag = tag
        self.depth = depth
        self.xpath = xpath
        self.key = key
        self.draft = draft
        self.child_counts: dict[str, int] = {}
        self.node_count = 0
        self.oos: str | None = None
        self.seen: set[str] = set()
        self.set_name: str | None = None


class _IdTarget:
    """The first element of the file that carries an XML ID, for references to unmapped elements."""

    __slots__ = ("component_class", "component_class_uri", "in_out_of_scope", "parent_tag", "tag")

    def __init__(
        self, element: etree._Element, tag: str, parent_tag: str | None, in_out_of_scope: bool
    ) -> None:
        self.tag = tag
        self.parent_tag = parent_tag
        self.in_out_of_scope = in_out_of_scope
        self.component_class = element.get("ComponentClass")
        self.component_class_uri = element.get("ComponentClassURI")


#: The DEXPI versions whose class tables identify the class of an unmapped element, in the order
#: they are tried for a file of each version (the file's own version first).
_TABLE_ORDER: Mapping[str, tuple[str, str]] = {"1.3": ("1.3", "1.4"), "1.4": ("1.4", "1.3")}


class MappingOutcome:
    """What the core returns: the model parts, findings and the counters."""

    def __init__(self) -> None:
        self.model: CanonicalModel | None = None
        self.findings: list[Finding] = []
        self.coverage = MappingCoverage()
        self.id_index: dict[str, tuple[etree._Element, ...]] = {}


class ProteusMapper:
    """Maps one parsed Proteus tree to a canonical model."""

    def __init__(
        self,
        profile: ProteusProfile,
        document: DocumentProvenance,
        context: ReaderContext,
        lines: ElementLines | None = None,
    ) -> None:
        self.profile = profile
        self.spec = profile.spec
        #: The exact element lines; without them the parser's lines are used.
        self.lines = lines if lines is not None else ElementLines(None)
        self.document = document
        self.context = context
        self.schema = load_schema()
        self.mapped: dict[str, int] = {}
        self.graphics: dict[str, int] = {}
        self.unmapped: dict[str, int] = {}
        self.out_of_scope: dict[str, int] = {}
        self.drafts: list[_Draft] = []
        self.used_keys: set[ElementKey] = set()
        self.id_counts: dict[str, int] = {}
        self.first_by_id: dict[str, _Draft] = {}
        self.id_elements: dict[str, list[etree._Element]] = {}
        self.model_lists: dict[str, list[ElementKey]] = {}
        self.header: dict[str, str | None] = {}
        self.root_prov: ElementProvenance | None = None
        self.root_key: ElementKey | None = None
        self.findings: list[Finding] = []
        self.depth_reported = False
        self._tag_index: dict[str, list[ElementKey]] | None = None
        self._by_key: dict[ElementKey, _Draft] = {}
        #: Every XML ID of the file -> its first element (mapped or not).
        self.all_ids: dict[str, _IdTarget] = {}

    # ------------------------------------------------------------------------------ counting

    @staticmethod
    def _count(bucket: dict[str, int], name: str) -> None:
        bucket[name] = bucket.get(name, 0) + 1

    def _inert(self, tag: str, parent_tag: str | None, depth: int) -> _Frame:
        if tag in GRAPHICS_ELEMENTS or (parent_tag, tag) in CONTEXT_GRAPHICS:
            self._count(self.graphics, tag)
        else:
            self._count(self.unmapped, tag)
        return _Frame("inert", tag, depth)

    # ----------------------------------------------------------------------------- the walk

    def run(self, root: etree._Element) -> MappingOutcome:
        """Walk the tree, resolve references and assemble the model."""
        stack: list[_Frame] = []
        for event, element in etree.iterwalk(root, events=("start", "end")):
            if not isinstance(element.tag, str):
                continue
            if event == "start":
                parent = stack[-1] if stack else None
                stack.append(self._open(element, parent))
            else:
                stack.pop()
        outcome = MappingOutcome()
        outcome.findings = self.findings
        outcome.model = self._assemble()
        outcome.coverage = MappingCoverage(
            mapped=self.mapped,
            graphics=self.graphics,
            out_of_scope=self.out_of_scope,
            unmapped=self.unmapped,
        )
        outcome.id_index = {key: tuple(value) for key, value in self.id_elements.items()}
        return outcome

    def _open(self, element: etree._Element, parent: _Frame | None) -> _Frame:
        tag = local_name(str(element.tag))
        if parent is None:
            self._note_id(element, tag, None, in_out_of_scope=False)
            return self._open_root(element, tag)
        depth = parent.depth + 1
        position = parent.child_counts.get(tag, 0) + 1
        parent.child_counts[tag] = position
        if parent.mode == "oos":
            assert parent.oos is not None
            self._note_id(element, tag, parent.tag, in_out_of_scope=True)
            self._count(self.out_of_scope, parent.oos)
            frame = _Frame("oos", tag, depth)
            frame.oos = parent.oos
            return frame
        entry = self.schema.out_of_scope_entry(tag)
        self._note_id(element, tag, parent.tag, in_out_of_scope=entry is not None)
        if entry is not None:
            self._count(self.out_of_scope, entry.name)
            frame = _Frame("oos", tag, depth)
            frame.oos = entry.name
            return frame
        max_depth = self.context.max_depth
        if max_depth is not None and depth > max_depth:
            if not self.depth_reported:
                self.depth_reported = True
                self.findings.append(
                    parse_finding(
                        file=self.document.source_file,
                        message=(
                            f"The element nesting is deeper than the configured maximum "
                            f"of {max_depth}; deeper elements are not mapped."
                        ),
                        severity="important",
                        line=self.lines.line_of(element),
                        reason="depthExceeded",
                        evidence={"maxDepth": max_depth},
                    )
                )
            return self._inert(tag, parent.tag, depth)
        if parent.mode == "inert" or parent.mode in {
            "units",
            "node0",
            "ga",
            "assoc",
            "conn",
            "pid",
        }:
            return self._inert(tag, parent.tag, depth)
        xpath = f"{parent.xpath}/{tag}[{position}]"
        if parent.mode == "root":
            return self._open_in_root(element, parent, tag, depth, position, xpath)
        if parent.mode == "info":
            if tag == "UnitsOfMeasure" and "UnitsOfMeasure" not in parent.seen:
                parent.seen.add(tag)
                self._count(self.mapped, tag)
                return _Frame("units", tag, depth)
            return self._inert(tag, parent.tag, depth)
        if parent.mode == "cp":
            return self._open_in_connection_points(element, parent, tag, depth, position, xpath)
        if parent.mode == "gas":
            if tag == "GenericAttribute":
                self._count(self.mapped, tag)
                assert parent.draft is not None
                parent.draft.generic.append(self._generic_attribute(element, parent.set_name))
                return _Frame("ga", tag, depth)
            return self._inert(tag, parent.tag, depth)
        return self._open_in_entity(element, parent, tag, depth, position, xpath)

    def _note_id(
        self,
        element: etree._Element,
        tag: str,
        parent_tag: str | None,
        *,
        in_out_of_scope: bool,
    ) -> None:
        """Remember the first element with each XML ID, whether the reader maps it or not."""
        element_id = element.get("ID")
        if element_id and element_id not in self.all_ids:
            self.all_ids[element_id] = _IdTarget(element, tag, parent_tag, in_out_of_scope)

    # ------------------------------------------------------------------------------- root

    def _open_root(self, element: etree._Element, tag: str) -> _Frame:
        xpath = f"/{tag}[1]"
        self.root_key = ElementKey.for_root(tag)
        self.used_keys.add(self.root_key)
        self.root_prov = self._provenance(xpath, element, tag, element_id=None)
        self._count(self.mapped, tag)
        return _Frame("root", tag, 1, xpath, self.root_key)

    def _open_in_root(
        self,
        element: etree._Element,
        parent: _Frame,
        tag: str,
        depth: int,
        position: int,
        xpath: str,
    ) -> _Frame:
        if tag == "PlantInformation" and "PlantInformation" not in parent.seen:
            parent.seen.add(tag)
            self._count(self.mapped, tag)
            self.header = {
                name: element.get(name)
                for name in _PLANT_INFORMATION_FIELDS
                if name in element.attrib
            }
            return _Frame("info", tag, depth, xpath)
        if tag == self.profile.drawing_tag:
            return self._new_entity(element, parent, tag, "Drawing", depth, position, xpath)
        kind = self.profile.tag_kinds.get(tag)
        if kind is None:
            return self._inert(tag, parent.tag, depth)
        return self._new_entity(element, parent, tag, kind, depth, position, xpath)

    # ----------------------------------------------------------------------------- entities

    def _open_in_entity(
        self,
        element: etree._Element,
        parent: _Frame,
        tag: str,
        depth: int,
        position: int,
        xpath: str,
    ) -> _Frame:
        owner = parent.draft
        if owner is None:
            return self._inert(tag, parent.tag, depth)
        kind = owner.kind
        conceptual = kind not in NON_CONCEPTUAL_KINDS
        key = self._structural_key(parent, tag, position)
        if tag == "GenericAttributes":
            self._count(self.mapped, tag)
            frame = _Frame("gas", tag, depth, xpath, key, owner)
            frame.set_name = element.get("Set")
            return frame
        if conceptual and tag == "Association":
            self._count(self.mapped, tag)
            prov = self._provenance(xpath, element, tag, element.get("ID"))
            owner.associations.append(_AssociationDraft(key, prov, element))
            return _Frame("assoc", tag, depth, xpath, key, owner)
        if conceptual and tag == "PersistentID" and not owner.persistent_seen:
            owner.persistent_seen = True
            self._count(self.mapped, tag)
            owner.fields["persistent_identifier"] = element.get("Identifier")
            owner.fields["persistent_identifier_context"] = element.get("Context")
            return _Frame("pid", tag, depth)
        if (
            tag == "ConnectionPoints"
            and kind in NODE_OWNER_KINDS
            and not owner.has_connection_points
        ):
            owner.has_connection_points = True
            owner.connection_points_key = key
            owner.connection_points_xpath = xpath
            owner.connection_points_line = self.lines.line_of(element)
            for name in ("FlowIn", "FlowOut"):
                value = element.get(name)
                if value is not None:
                    owner.flow[name] = value
            self._count(self.mapped, tag)
            return _Frame("cp", tag, depth, xpath, key, owner)
        if tag == "Connection" and kind in CONNECTION_KINDS and owner.connection is None:
            self._count(self.mapped, tag)
            prov = self._provenance(xpath, element, tag, element.get("ID"))
            owner.connection = _ConnectionDraft(key, prov, element)
            return _Frame("conn", tag, depth, xpath, key, owner)
        if (parent.tag, tag) in CONTEXT_GRAPHICS:
            return self._inert(tag, parent.tag, depth)
        child_kind = self.profile.tag_kinds.get(tag)
        if child_kind is not None and conceptual:
            return self._new_entity(element, parent, tag, child_kind, depth, position, xpath)
        return self._inert(tag, parent.tag, depth)

    def _open_in_connection_points(
        self,
        element: etree._Element,
        parent: _Frame,
        tag: str,
        depth: int,
        position: int,
        xpath: str,
    ) -> _Frame:
        owner = parent.draft
        if tag != "Node" or owner is None:
            return self._inert(tag, parent.tag, depth)
        index = parent.node_count
        parent.node_count += 1
        if index == 0:
            self._count(self.mapped, tag)
            self._reserve_id(element.get("ID"), element)
            return _Frame("node0", tag, depth)
        node_type = element.get("Type")
        kind = "SignalNode" if node_type == "signal" else "PipingNode"
        frame = self._new_entity(element, parent, tag, kind, depth, position, xpath)
        assert frame.draft is not None
        frame.draft.fields.update(
            node_index=index,
            node_type=node_type,
            node_function=element.get("Function"),
            node_flow=element.get("Flow"),
        )
        owner.add("nodes", frame.draft.key)
        return frame

    def _new_entity(
        self,
        element: etree._Element,
        parent: _Frame,
        tag: str,
        kind: str,
        depth: int,
        position: int,
        xpath: str,
    ) -> _Frame:
        owner = parent.draft
        element_id = element.get("ID") or None
        parent_key = parent.key
        assert parent_key is not None
        key = self._entity_key(element_id, parent_key, tag, position)
        provenance = self._provenance(xpath, element, tag, element_id)
        component_class = element.get("ComponentClass")
        if (
            kind == "Equipment"
            and owner is not None
            and owner.kind == "Equipment"
            and self.spec.is_a(self.spec.class_for_component_class(component_class), "Chamber")
        ):
            kind = "Chamber"
        draft = _Draft(kind, tag, element, key, provenance, owner)
        if kind not in NON_CONCEPTUAL_KINDS:
            draft.fields.update(
                dexpi_class=component_class,
                dexpi_class_uri=element.get("ComponentClassURI"),
                component_name=element.get("ComponentName"),
            )
        draft.fields["_tag_attribute"] = element.get("TagName")
        self._fill_attributes(draft, element)
        self.drafts.append(draft)
        self._by_key[key] = draft
        self._count(self.mapped, tag)
        if element_id is not None:
            self.first_by_id.setdefault(element_id, draft)
            self.id_elements.setdefault(element_id, []).append(element)
        # Placement in the parent.
        if kind in ("PipingNode", "SignalNode"):
            pass  # the connection points handler already placed the node
        elif owner is None:
            self.model_lists.setdefault(MODEL_PLACEMENT.get(kind, "plant_items"), []).append(key)
        else:
            owner.add(PLACEMENT.get((owner.kind, kind), "contained"), key)
        return _Frame("entity", tag, depth, xpath, key, draft)

    def _fill_attributes(self, draft: _Draft, element: etree._Element) -> None:
        if draft.kind == "Drawing":
            draft.fields.update(
                drawing_name=element.get("Name"),
                drawing_type=element.get("Type"),
                drawing_revision=element.get("Revision"),
                drawing_title=element.get("Title"),
            )
        elif draft.kind == "PipingNetworkSegment":
            draft.fields["dual_flow"] = _boolean(element.get("DualFlow"))

    def _generic_attribute(self, element: etree._Element, set_name: str | None) -> GenericAttribute:
        get = element.get
        return GenericAttribute(
            name=get("Name"),
            value=get("Value"),
            set_name=set_name,
            value_uri=get("ValueURI"),
            units=get("Units"),
            units_uri=get("UnitsURI"),
            format=get("Format"),
            attribute_uri=get("AttributeURI"),
            language=get("Language"),
            type_name=get("Type"),
            type_uri=get("TypeURI"),
        )

    # ------------------------------------------------------------------ keys and provenance

    def _reserve_id(self, element_id: str | None, element: etree._Element) -> None:
        if element_id:
            self.id_elements.setdefault(element_id, []).append(element)
            self.id_counts[element_id] = self.id_counts.get(element_id, 0) + 1

    def _entity_key(
        self, element_id: str | None, parent_key: ElementKey, tag: str, position: int
    ) -> ElementKey:
        if element_id:
            occurrence = self.id_counts.get(element_id, 0) + 1
            key = ElementKey.for_id(element_id, occurrence)
            while key in self.used_keys:
                occurrence += 1
                key = ElementKey.for_id(element_id, occurrence)
            self.id_counts[element_id] = occurrence
        else:
            key = parent_key.child(tag, position)
            suffix = 1
            while key in self.used_keys:  # only reachable through a crafted ID such as "x~2"
                suffix += 1
                key = ElementKey(f"{parent_key.child(tag, position).value}~{suffix}")
        self.used_keys.add(key)
        return key

    def _structural_key(self, parent: _Frame, tag: str, position: int) -> ElementKey:
        assert parent.key is not None
        return parent.key.child(tag, position)

    def _provenance(
        self, xpath: str, element: etree._Element, tag: str, element_id: str | None
    ) -> ElementProvenance:
        return ElementProvenance(
            document=self.document,
            xpath=xpath,
            element_id=element_id or None,
            line=self.lines.line_of(element),
            element_type=tag,
        )

    def _attribute_provenance(self, base: ElementProvenance, attribute: str) -> ElementProvenance:
        return ElementProvenance(
            document=self.document,
            xpath=f"{base.xpath}/@{attribute}",
            element_id=base.element_id,
            line=base.line,
            element_type=base.element_type,
        )

    # -------------------------------------------------------------------------- resolution

    def _tags(self) -> dict[str, list[ElementKey]]:
        """Tag form index: tag (or ``EquipmentTag-NozzleTag``) -> keys of the tagged entities."""
        if self._tag_index is None:
            index: dict[str, list[ElementKey]] = {}

            def add(tag: str | None, key: ElementKey) -> None:
                if tag and key not in index.setdefault(tag, []):
                    index[tag].append(key)

            for draft in self.drafts:
                add(draft.fields.get("_tag_attribute"), draft.key)
                if draft.kind == "Equipment":
                    add(self._generic_value(draft, ("TagName",)), draft.key)
                elif draft.kind == "Nozzle" and draft.owner is not None:
                    sub = self._generic_value(draft, ("SubTagName",)) or draft.fields.get(
                        "_tag_attribute"
                    )
                    equipment = draft.owner
                    if sub and equipment.kind == "Equipment":
                        equipment_tag = self._generic_value(
                            equipment, ("TagName",)
                        ) or equipment.fields.get("_tag_attribute")
                        if equipment_tag:
                            add(f"{equipment_tag}-{sub}", draft.key)
            self._tag_index = index
        return self._tag_index

    def _generic_value(self, draft: _Draft, attributes: tuple[str, ...]) -> str | None:
        names: set[str] = set()
        for attribute in attributes:
            names |= self.spec.generic_attribute_names(attribute)
        chosen: GenericAttribute | None = None
        for item in draft.generic:
            if item.name in names:
                if item.set_name == "DexpiAttributes":
                    chosen = item
                    break
                if chosen is None:
                    chosen = item
        return None if chosen is None else chosen.value

    def _find_item(self, value: str) -> tuple[_Draft | None, str, UnresolvedReason | None]:
        """Resolve an item reference: first as an XML ID, then in tag form.

        The XML ID is the form the specification defines (DEXPI 1.3 section 8.54.26 and 8.54.28),
        so an ID of an element that the reader does not map wins over the tag form and gives
        ``targetNotModelled``.
        """
        draft = self.first_by_id.get(value)
        if draft is not None:
            return draft, "id", None
        if value in self.all_ids:
            return None, "id", "targetNotModelled"
        keys = self._tags().get(value, [])
        if len(keys) == 1:
            return self._by_key[keys[0]], "tag", None
        if len(keys) > 1:
            return None, "tag", "ambiguousTag"
        return None, "id", "notFound"

    def _target_details(self, value: str) -> dict[str, Any]:
        """The ``target_*`` fields of a ``targetNotModelled`` record for the ID ``value``."""
        target = self.all_ids[value]
        kind: TargetKind
        dexpi_class: str | None = None
        if target.in_out_of_scope:
            kind = "outOfScope"
        elif target.tag == "Node" and target.parent_tag == "ConnectionPoints":
            kind = "connectionPoint"
        elif is_graphics(target.tag, target.parent_tag):
            kind = "graphics"
        else:
            kind = "proteus"
            for version in _TABLE_ORDER.get(self.profile.dexpi_version, ("1.3", "1.4")):
                tables = class_tables(version)
                if target.tag not in tables.mapped_tags:
                    continue
                kind = "dexpiClass"
                dexpi_class = _class_of(
                    tables, target.tag, target.component_class, target.component_class_uri
                )
                if dexpi_class is not None:
                    break
        return {
            "target_element": target.tag,
            "target_kind": kind,
            "target_dexpi_class": dexpi_class,
        }

    def _unresolved(
        self,
        key: ElementKey,
        attribute: ReferenceAttribute,
        value: str,
        reason: UnresolvedReason,
        provenance: ElementProvenance,
        target_id: str | None = None,
    ) -> UnresolvedReference:
        """An unresolved-reference record; ``target_id`` names the unmapped target, if any."""
        details: dict[str, Any] = {}
        if reason == "targetNotModelled":
            assert target_id is not None
            details = self._target_details(target_id)
        return UnresolvedReference(
            key=key,
            attribute=attribute,
            value=value,
            reason=reason,
            provenance=provenance,
            **details,
        )

    def _resolve_node(
        self,
        owner: _Draft | None,
        attribute: ReferenceAttribute,
        value: str,
        key: ElementKey,
        provenance: ElementProvenance,
        unmapped_item: str | None = None,
    ) -> Reference:
        """Resolve a node index (``FromNode``, ``ToNode``, ``FlowIn`` or ``FlowOut``) to a node.

        ``unmapped_item`` is the XML ID of the item when it is an element the reader does not map;
        the index then cannot be resolved for that reason (``targetNotModelled``).
        """
        reason: UnresolvedReason
        if owner is None and unmapped_item is not None:
            return self._unresolved(
                key.attribute(attribute),
                attribute,
                value,
                "targetNotModelled",
                provenance,
                unmapped_item,
            )
        if owner is None:
            reason = "notFound"
        elif not owner.has_connection_points:
            reason = "noConnectionPoints"
        else:
            nodes = owner.lists.get("nodes", [])
            text = value.strip()
            index = int(text) if text.isascii() and text.isdigit() else 0
            if 1 <= index <= len(nodes):
                return ResolvedReference(
                    attribute=attribute, value=value, target=nodes[index - 1], provenance=provenance
                )
            reason = "indexOutOfRange"
        return UnresolvedReference(
            key=key.attribute(attribute),
            attribute=attribute,
            value=value,
            reason=reason,
            provenance=provenance,
        )

    def _resolve_connection(self, draft: _Draft) -> SegmentConnection | None:
        connection = draft.connection
        if connection is None:
            return None
        values = connection.values
        parts: dict[str, Reference | None] = {}
        for item_attribute, node_attribute in (("FromID", "FromNode"), ("ToID", "ToNode")):
            item_value = values[item_attribute]
            item: _Draft | None = None
            unmapped_item: str | None = None
            parts[item_attribute] = None
            if item_value is not None:
                prov = self._attribute_provenance(connection.provenance, item_attribute)
                found, form, reason = self._find_item(item_value)
                item = found
                if reason == "targetNotModelled":
                    unmapped_item = item_value
                if found is not None:
                    parts[item_attribute] = ResolvedReference(
                        attribute=item_attribute,  # type: ignore[arg-type]
                        value=item_value,
                        target=found.key,
                        provenance=prov,
                        form=form,  # type: ignore[arg-type]
                    )
                else:
                    assert reason is not None
                    parts[item_attribute] = self._unresolved(
                        connection.key.attribute(item_attribute),
                        item_attribute,  # type: ignore[arg-type]
                        item_value,
                        reason,
                        prov,
                        unmapped_item,
                    )
            node_value = values[node_attribute]
            parts[node_attribute] = None
            if node_value is not None:
                parts[node_attribute] = self._resolve_node(
                    item,
                    node_attribute,  # type: ignore[arg-type]
                    node_value,
                    connection.key,
                    self._attribute_provenance(connection.provenance, node_attribute),
                    unmapped_item,
                )
        return SegmentConnection(
            provenance=connection.provenance,
            source_item=parts["FromID"],
            source_node=parts["FromNode"],
            target_item=parts["ToID"],
            target_node=parts["ToNode"],
        )

    def _holder_class(self, draft: _Draft) -> str | None:
        for candidate in (
            self.spec.class_for_component_class(draft.fields.get("dexpi_class")),
            draft.tag,
            draft.kind,
        ):
            if candidate is not None and self.spec.has_class(candidate):
                return candidate
        return None

    def _resolve_association(self, draft: _Draft, item: _AssociationDraft) -> Association:
        item_id = item.attributes["ItemID"]
        target: Reference
        target_draft: _Draft | None = None
        if item_id is not None:
            target_draft = self.first_by_id.get(item_id)
            prov = self._attribute_provenance(item.provenance, "ItemID")
            if target_draft is not None:
                target = ResolvedReference(
                    attribute="ItemID", value=item_id, target=target_draft.key, provenance=prov
                )
            else:
                unmapped = item_id in self.all_ids
                target = self._unresolved(
                    item.key.attribute("ItemID"),
                    "ItemID",
                    item_id,
                    "targetNotModelled" if unmapped else "notFound",
                    prov,
                    item_id if unmapped else None,
                )
        else:
            name = next((n for n in BY_NAME_ATTRIBUTES if item.attributes[n] is not None), None)
            if name is not None:
                target = UnresolvedReference(
                    key=item.key.attribute(name),
                    attribute=name,
                    value=item.attributes[name] or "",
                    reason="unsupportedForm",
                    provenance=self._attribute_provenance(item.provenance, name),
                )
            else:
                target = UnresolvedReference(
                    key=item.key.attribute("ItemID"),
                    attribute="ItemID",
                    value="",
                    reason="noReference",
                    provenance=item.provenance,
                )
        dexpi_attribute: str | None = None
        side = None
        if isinstance(target, ResolvedReference) and target_draft is not None:
            found = resolve_attribute(
                self.spec,
                item.type,
                self._holder_class(draft),
                self._holder_class(target_draft),
            )
            if found is not None:
                dexpi_attribute = found.attribute.qualified_name
                side = found.side
        return Association(
            key=item.key,
            provenance=item.provenance,
            association_type=item.type,
            target=target,
            dexpi_attribute=dexpi_attribute,
            side=side,
        )

    # ------------------------------------------------------------------------------ assembly

    def _generic_fields(self, draft: _Draft) -> dict[str, str | None]:
        result: dict[str, str | None] = {}
        for field_name, attributes in GENERIC_ATTRIBUTE_FIELDS.get(draft.kind, {}).items():
            result[field_name] = self._generic_value(draft, attributes)
        return result

    def _build(self, draft: _Draft) -> Any:
        cls = ENTITY_TYPES[draft.kind]
        kwargs: dict[str, Any] = {"key": draft.key, "provenance": draft.provenance}
        for name, value in draft.fields.items():
            if not name.startswith("_"):
                kwargs[name] = value
        kwargs.update(self._generic_fields(draft))
        kwargs["generic_attributes"] = tuple(draft.generic)
        if draft.kind not in NON_CONCEPTUAL_KINDS:
            kwargs["associations"] = tuple(
                self._resolve_association(draft, a) for a in draft.associations
            )
        for name, keys in draft.lists.items():
            kwargs[name] = tuple(keys)
        if draft.kind in NODE_OWNER_KINDS:
            for name, field_name in (("FlowIn", "flow_in"), ("FlowOut", "flow_out")):
                value = draft.flow.get(name)
                if value is not None:
                    assert draft.connection_points_key is not None
                    base = ElementProvenance(
                        document=self.document,
                        xpath=draft.connection_points_xpath,
                        element_id=None,
                        line=draft.connection_points_line,
                        element_type="ConnectionPoints",
                    )
                    kwargs[field_name] = self._resolve_node(
                        draft,
                        name,  # type: ignore[arg-type]
                        value,
                        draft.connection_points_key,
                        self._attribute_provenance(base, name),
                    )
        if draft.kind in CONNECTION_KINDS:
            kwargs["connection"] = self._resolve_connection(draft)
        allowed = {item.name for item in fields(cls)}
        unknown = set(kwargs) - allowed
        if unknown:
            raise AssertionError(f"{draft.kind} has no fields {sorted(unknown)}")
        return cls(**kwargs)

    def _assemble(self) -> CanonicalModel:
        assert self.root_key is not None
        assert self.root_prov is not None
        entities = tuple(self._build(draft) for draft in self.drafts)
        header = {
            _PLANT_INFORMATION_FIELDS[name]: value
            for name, value in self.header.items()
            if name in _PLANT_INFORMATION_FIELDS
        }
        model = DexpiModel(
            key=self.root_key,
            provenance=self.root_prov,
            metadata=tuple(self.model_lists.get("metadata", ())),
            drawings=tuple(self.model_lists.get("drawings", ())),
            plant_items=tuple(self.model_lists.get("plant_items", ())),
            **header,
        )
        return CanonicalModel(document=self.document, dexpi_model=model, entities=entities)


def _class_of(
    tables: Any, tag: str, component_class: str | None, component_class_uri: str | None
) -> str | None:
    """The one DEXPI class that an element with ``tag`` and ``ComponentClass`` implements, or None.

    A class counts only when the element's tag is one of the class's XML tags (the class tables'
    ``xml_tag``). The ``ComponentClass`` (with its URI when that narrows the choice) picks the
    class; without one, the class whose name is the tag.
    """
    accepted = tables.accepted_tags
    found = sorted(
        name for name in tables.candidates(component_class, None) if tag in accepted.get(name, ())
    )
    if len(found) > 1 and component_class_uri:
        narrowed = sorted(
            name
            for name in tables.candidates(component_class, component_class_uri)
            if name in found
        )
        found = narrowed or found
    if len(found) == 1:
        return str(found[0])
    if not found and tag in accepted.get(tag, ()):
        return tag
    return None


def _boolean(value: str | None) -> bool | None:
    if value is None:
        return None
    lowered = value.strip().lower()
    if lowered in ("true", "1"):
        return True
    if lowered in ("false", "0"):
        return False
    return None


class ProteusReader:
    """The reader for one DEXPI version, driven by its profile."""

    def __init__(self, profile: ProteusProfile) -> None:
        self.profile = profile

    @property
    def reader_id(self) -> str:
        """The reader identifier of the registry."""
        return self.profile.reader_id

    def read(self, path: Path, signature: SourceSignature, context: ReaderContext) -> ReadResult:
        """Stages 2 to 4 of decision record 0008 for one file; never raises on bad input."""
        file = context.source_file
        findings: list[Finding] = []
        try:
            sha256 = file_sha256(path)
        except OSError as error:
            failure = classify_error(error)
            return ReadResult(
                reader_id=self.reader_id,
                status="failed",
                findings=(
                    parse_finding(file=file, message=failure.message, reason=failure.reason),
                ),
            )
        document = DocumentProvenance(
            source_file=context.source_file,
            document_key=context.document_key,
            sha256=sha256,
            dexpi_version=self.profile.dexpi_version,
            file_format="proteusXml",
        )
        try:
            tree = parse_document(path)
        except (etree.LxmlError, OSError, UnicodeError, MemoryError) as error:
            failure = classify_error(error)
            return ReadResult(
                reader_id=self.reader_id,
                status="failed",
                document=document,
                findings=(
                    parse_finding(
                        file=file,
                        message=failure.message,
                        line=failure.line,
                        column=failure.column,
                        reason=failure.reason,
                    ),
                ),
            )
        if has_document_type(tree):
            findings.append(
                parse_finding(
                    file=file,
                    message=(
                        "The file has a document type declaration. It is ignored: entities are "
                        "not resolved and no external file or address is opened."
                    ),
                    severity="minor",
                    line=1,
                    reason="documentTypeIgnored",
                )
            )
        lines = element_lines(path, tree)
        xsd_result = self._validate(tree, signature, context, findings, lines)
        mapper = ProteusMapper(self.profile, document, context, lines)
        outcome = mapper.run(tree.getroot())
        findings.extend(outcome.findings)
        status: ReaderStatus = "partial" if any(f.rule_id == "parse" for f in findings) else "ok"
        view = RawXmlView(
            tree=tree, id_index=outcome.id_index, coverage=outcome.coverage, lines=lines
        )
        return ReadResult(
            reader_id=self.reader_id,
            status=status,
            document=document,
            model=outcome.model,
            findings=tuple(findings),
            xsd=xsd_result,
            raw_xml=view,
            mapping_coverage=outcome.coverage.unmapped,
            out_of_scope_counts=outcome.coverage.out_of_scope,
            graphics_counts=outcome.coverage.graphics,
            version_note=_join_notes(self._version_note(signature.schema_version), lines.note),
        )

    def _version_note(self, declared: str | None) -> str | None:
        """The note for a further patch level of a known ``SchemaVersion``, else ``None``."""
        if declared is None or self.profile.is_exact_release(declared):
            return None
        known = self.profile.known_version(declared)
        if known is None:
            return None
        return (
            f"SchemaVersion '{declared}' is a further patch level of '{known}' "
            f"(DEXPI {self.profile.dexpi_version}). The file is read as that family and validated "
            f"against the schema of '{self.profile.xsd_keys[known]}'; the exact release is unknown."
        )

    def _validate(
        self,
        tree: etree._ElementTree,
        signature: SourceSignature,
        context: ReaderContext,
        findings: list[Finding],
        lines: ElementLines | None = None,
    ) -> XsdResult:
        declared = signature.schema_version or ""
        xsd_key = self.profile.xsd_key_for(declared) or declared
        file = context.source_file
        path = xsd.locate_schema(xsd_key, declared, context)
        if path is None:
            findings.append(
                xsd_unavailable_finding(file=file, schema_version=declared, reason="notFound")
            )
            return XsdResult(status="unavailable", schema_version=declared)
        compiled = xsd.compile_schema(path)
        if isinstance(compiled, xsd.SchemaProblem):
            findings.append(
                xsd_unavailable_finding(
                    file=file,
                    schema_version=declared,
                    reason=compiled.reason,
                    detail=compiled.detail,
                )
            )
            return XsdResult(status="unavailable", schema_version=declared)
        try:
            return xsd.validate(
                tree,
                compiled,
                declared,
                max_violations=context.max_xsd_violations,
                lines=lines,
            )
        except etree.LxmlError as error:
            findings.append(
                xsd_unavailable_finding(
                    file=file,
                    schema_version=declared,
                    reason="validationFailed",
                    detail=f"The schema validator stopped: {error}",
                )
            )
            return XsdResult(status="unavailable", schema_version=declared)


def _join_notes(*notes: str | None) -> str | None:
    """The notes of a file's report entry joined into one, or ``None`` when there are none.

    The entry has one note field (``versionNote``); the note that the element lines fell back to
    the parser's lines is added to it, since a field of its own would change the
    findings format.
    """
    present = [note for note in notes if note]
    return " ".join(present) if present else None
