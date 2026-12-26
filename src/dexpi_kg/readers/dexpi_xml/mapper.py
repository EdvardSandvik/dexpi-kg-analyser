"""DEXPI XML (DEXPI 2.0 and 2.0.1) to the canonical model (decision record 0008, stage 4).

The walk is iterative and visits every element once, in document order, putting it into exactly
one bucket of the mapping coverage: mapped, graphics, out of scope or unmapped. An ``Object`` is
counted under its ``type`` value (the class, as a Proteus element is counted under its tag), every
other element under its tag (R-13). Entities are collected as drafts; references are resolved in a
second pass over the completed ID table, because references can point forward.

What becomes what (decision record 0003, amendment of 2026-12-19; the R-numbers are its
assumptions):

- ``Core/EngineeringModel`` gives the header of the ``DexpiModel`` (R-03); its ``ConceptualModel``
  (``Plant/PlantModel``) is the model level: its compositions hold the plant items;
- an ``Object`` whose class has a canonical kind (``classes.ClassModel.kind_of``, R-04) becomes an
  entity; its ``Data`` become generic attributes and typed fields (R-05, R-06); its
  ``References`` become associations (R-08), except the four ends of a segment and of a piping
  connection;
- a segment's ``Items`` and its ``Pipe`` connections form its chain, ordered by walking the
  connections from the segment's ``SourceItem`` (R-07); a ``DirectPipingConnection`` orders the
  chain and is no entity; the segment's own ``SourceItem``, ``SourceNode``, ``TargetItem`` and
  ``TargetNode`` give its :class:`SegmentConnection`, and a side without an own end takes the outer
  end of the first or last connection (R-07a); a connection end that neither orders the chain nor
  is an end of the segment stays an association;
- the ``Import`` prefixes of the file name its models: every class and literal reference is read
  with them (R-17b);
- ``PipingNode`` objects in ``Nodes`` are the nodes of their owner (R-09); 2.0 has no signal
  nodes (R-10);
- the first ``Core/PersistentIdentifier`` gives the persistent identifier of its owner;
- ``Core/Diagram.Diagram`` gives the ``Drawing`` with its name; everything inside it, and every
  other diagram class, is graphics (R-12); ``ShapeCatalogues`` are the out-of-scope shape
  catalogue and the ``Process`` model is out of scope (R-12);
- an ``Object`` of a class that the model does not know, or that has no kind, is unmapped with
  everything inside it, as an unmapped Proteus element is (R-14).

Input faults never raise: a dangling reference becomes an :class:`UnresolvedReference` (at most
``ReaderContext.max_unresolved_references`` per file, then one finding counts the rest, R-08b), a
duplicated ``id`` a second key ``id:X~2`` (decision record 0005).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import fields
from typing import Any

from lxml import etree

from dexpi_kg.model.canonical import CanonicalModel
from dexpi_kg.model.entities import (
    ENTITY_TYPES,
    Association,
    AssociationSide,
    DexpiModel,
    GenericAttribute,
    SegmentConnection,
)
from dexpi_kg.model.findings import Finding
from dexpi_kg.model.keys import ElementKey
from dexpi_kg.model.provenance import DocumentProvenance, ElementProvenance
from dexpi_kg.model.read_result import ReaderContext
from dexpi_kg.model.references import (
    ReferenceAttribute,
    ResolvedReference,
    TargetKind,
    UnresolvedReason,
    UnresolvedReference,
)
from dexpi_kg.readers.common.canonical import (
    NODE_KINDS,
    NON_CONCEPTUAL_KINDS,
    TYPED_FIELDS,
    placement,
)
from dexpi_kg.readers.coverage import MappingCoverage
from dexpi_kg.readers.dexpi_xml.classes import (
    DIRECT_PIPING_CONNECTION,
    ENGINEERING_MODEL,
    GRAPHICS_PACKAGES,
    PERSISTENT_IDENTIFIER,
    PROCESS_MODEL_PREFIX,
    ClassModel,
    simple_name,
)
from dexpi_kg.readers.dexpi_xml.imports import qualify_type
from dexpi_kg.readers.dexpi_xml.values import DEXPI_SET, children, generic_attributes
from dexpi_kg.readers.diagnostics import parse_finding
from dexpi_kg.readers.elementlines import ElementLines

Reference = ResolvedReference | UnresolvedReference

#: The schema's out-of-scope entry of the shape catalogue (``ShapeCatalogues`` of the model).
SHAPE_CATALOGUE = "shapeCatalogue"
#: The out-of-scope count of the Process package (R-12; no schema entry yet, see the amendment).
PROCESS_MODEL = "processModel"
#: The ends of a segment or of a piping connection -> the reference attribute they are kept as
#: (the 1.x names of the ``<Connection>`` attributes, R-08).
END_ATTRIBUTES: Mapping[str, ReferenceAttribute] = {
    "SourceItem": "FromID",
    "SourceNode": "FromNode",
    "TargetItem": "ToID",
    "TargetNode": "ToNode",
}
_HEADER_FIELDS: Mapping[str, str] = {
    "OriginatingSystemName": "originating_system",
    "OriginatingSystemVendorName": "originating_system_vendor",
    "OriginatingSystemVersion": "originating_system_version",
}
_EXPORT_DATE_TIME = "ExportDateTime"
_CONSUMED_MODES = frozenset({"consumed", "graphics", "oos", "inert"})


def local_name(tag: str) -> str:
    """The tag without its namespace."""
    return tag.rsplit("}", 1)[-1] if tag.startswith("{") else tag


def count_name(element: etree._Element, tag: str, prefixes: Mapping[str, str] | None = None) -> str:
    """The coverage name of an element: an ``Object`` by its class (with the model names of
    ``prefixes``, R-17b), anything else by its tag."""
    if tag == "Object":
        return qualify_type(element.get("type") or "", prefixes or {}) or "Object"
    return tag


class _ReferenceDraft:
    """One ``<References>`` element: its property and its referenced IDs."""

    def __init__(self, key: ElementKey, provenance: ElementProvenance, element: etree._Element):
        self.key = key
        self.provenance = provenance
        self.property = element.get("property") or ""
        #: The referenced IDs in order, each once: a repeated token names the same object again.
        self.tokens = list(dict.fromkeys((element.get("objects") or "").split()))


class _Draft:
    """An entity under construction (or a direct piping connection, which is none)."""

    def __init__(
        self,
        kind: str,
        type_name: str,
        key: ElementKey,
        provenance: ElementProvenance,
        owner: _Draft | None,
    ) -> None:
        self.kind = kind
        self.type_name = type_name
        self.key = key
        self.provenance = provenance
        self.owner = owner
        self.fields: dict[str, Any] = {}
        self.lists: dict[str, list[ElementKey]] = {}
        self.generic: list[GenericAttribute] = []
        self.references: list[_ReferenceDraft] = []
        self.ends: dict[str, _ReferenceDraft] = {}
        #: Further ``References`` of an end already in ``ends``: kept as associations.
        self.extra_ends: list[_ReferenceDraft] = []
        #: A segment's connections in document order: pipes and direct piping connections.
        self.connections: list[_Draft] = []
        self.persistent_seen = False

    def add(self, field_name: str, key: ElementKey) -> None:
        self.lists.setdefault(field_name, []).append(key)


class _Frame:
    """The state of one open element on the walk stack."""

    __slots__ = ("child_counts", "depth", "draft", "key", "mode", "oos", "prop", "xpath")

    def __init__(
        self,
        mode: str,
        depth: int,
        xpath: str = "",
        key: ElementKey | None = None,
        draft: _Draft | None = None,
        prop: str | None = None,
    ) -> None:
        self.mode = mode
        self.depth = depth
        self.xpath = xpath
        self.key = key
        self.draft = draft
        self.prop = prop
        self.child_counts: dict[str, int] = {}
        self.oos: str | None = None


class _IdTarget:
    """The first element of the file with an ``id``, for references to unmapped objects."""

    __slots__ = ("bucket", "type_name")

    def __init__(self, type_name: str, bucket: str) -> None:
        self.type_name = type_name
        self.bucket = bucket


class MappingOutcome:
    """What the mapper returns: the model, findings and the counters."""

    def __init__(self) -> None:
        self.model: CanonicalModel | None = None
        self.findings: list[Finding] = []
        self.coverage = MappingCoverage()
        self.id_index: dict[str, tuple[etree._Element, ...]] = {}
        self.has_engineering_model = False


class DexpiXmlMapper:
    """Maps one parsed DEXPI XML tree to a canonical model."""

    def __init__(
        self,
        classes: ClassModel,
        document: DocumentProvenance,
        context: ReaderContext,
        lines: ElementLines | None = None,
        release: str | None = None,
        prefixes: Mapping[str, str] | None = None,
    ) -> None:
        self.classes = classes
        #: Import prefix of the file -> model name (``imports.instance_prefixes``, R-17b).
        self.prefixes: Mapping[str, str] = prefixes or {}
        self.document = document
        self.context = context
        self.lines = lines if lines is not None else ElementLines(None)
        self.release = release
        self.mapped: dict[str, int] = {}
        self.graphics: dict[str, int] = {}
        self.unmapped: dict[str, int] = {}
        self.out_of_scope: dict[str, int] = {}
        self.drafts: list[_Draft] = []
        self.used_keys: set[ElementKey] = set()
        self.id_counts: dict[str, int] = {}
        self.first_by_id: dict[str, _Draft] = {}
        self.id_elements: dict[str, list[etree._Element]] = {}
        self.all_ids: dict[str, _IdTarget] = {}
        self.model_lists: dict[str, list[ElementKey]] = {}
        self.header: dict[str, str | None] = {}
        self.root_key: ElementKey | None = None
        self.root_prov: ElementProvenance | None = None
        self.findings: list[Finding] = []
        self.depth_reported = False
        self.engineering_seen = False
        #: (reference draft, 1-based token) of the connection ends that order a chain or are a
        #: segment's connection; every other end is kept as an association (R-07).
        self.absorbed: set[tuple[int, int]] = set()
        #: A segment's (by ``id`` of its draft) ends taken from its first or last connection.
        self.filled_ends: dict[int, dict[str, tuple[ResolvedReference, _ReferenceDraft]]] = {}
        self.unresolved_count = 0
        self.unresolved_omitted = 0

    def _type(self, element: etree._Element) -> str:
        """The class of an ``Object`` with its prefix read as the model it names (R-17b)."""
        return qualify_type(element.get("type") or "", self.prefixes)

    # ------------------------------------------------------------------------------ counting

    @staticmethod
    def _count(bucket: dict[str, int], name: str) -> None:
        bucket[name] = bucket.get(name, 0) + 1

    def _bucket(self, mode: str, oos: str | None, name: str) -> None:
        if mode == "graphics":
            self._count(self.graphics, name)
        elif mode == "oos":
            assert oos is not None
            self._count(self.out_of_scope, oos)
        elif mode == "inert":
            self._count(self.unmapped, name)
        else:
            self._count(self.mapped, name)

    def _subtree(self, mode: str, name: str, depth: int, oos: str | None = None) -> _Frame:
        """Count an element and open a frame whose descendants all go into the same bucket."""
        self._bucket(mode, oos, name)
        frame = _Frame(mode, depth)
        frame.oos = oos
        return frame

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
        outcome.has_engineering_model = self.engineering_seen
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
        name = count_name(element, tag, self.prefixes)
        if parent is None:
            self.root_key = ElementKey.for_root(tag)
            self.used_keys.add(self.root_key)
            xpath = f"/{tag}[1]"
            self.root_prov = self._provenance(xpath, element, tag, None)
            self._count(self.mapped, name)
            return _Frame("root", 1, xpath, self.root_key)
        depth = parent.depth + 1
        position = parent.child_counts.get(tag, 0) + 1
        parent.child_counts[tag] = position
        xpath = f"{parent.xpath}/{tag}[{position}]"
        if parent.mode in _CONSUMED_MODES:
            if tag == "Object":
                self._note_id(element, parent.mode)
            return self._subtree(parent.mode, name, depth, parent.oos)
        max_depth = self.context.max_depth
        if max_depth is not None and depth > max_depth:
            self._report_depth(element, max_depth)
            return self._subtree("inert", name, depth)
        assert parent.key is not None
        key = parent.key.child(tag, position)
        if parent.mode == "root":
            return self._open_in_root(element, tag, name, depth, xpath, key)
        if parent.mode == "engineering":
            return self._open_in_engineering(element, tag, name, depth, xpath, key)
        if parent.mode == "engineering-components":
            return self._open_engineering_part(element, parent, tag, name, depth, xpath, key)
        if parent.mode in ("conceptual", "entity", "drawing"):
            return self._open_in_object(element, parent, tag, name, depth, xpath, key)
        if parent.mode == "components":
            return self._open_component(element, parent, tag, name, depth, position, xpath, key)
        return self._subtree("inert", name, depth)  # pragma: no cover - every mode is handled

    def _report_depth(self, element: etree._Element, max_depth: int) -> None:
        if self.depth_reported:
            return
        self.depth_reported = True
        self.findings.append(
            parse_finding(
                file=self.document.source_file,
                message=(
                    f"The element nesting is deeper than the configured maximum of {max_depth}; "
                    "deeper elements are not mapped."
                ),
                severity="important",
                line=self.lines.line_of(element),
                reason="depthExceeded",
                evidence={"maxDepth": max_depth},
            )
        )

    def _note_id(self, element: etree._Element, bucket: str) -> None:
        """Remember the first object with each ``id``, whether it is mapped or not."""
        element_id = element.get("id")
        if element_id:
            self.id_elements.setdefault(element_id, []).append(element)
            if element_id not in self.all_ids:
                self.all_ids[element_id] = _IdTarget(self._type(element) or "Object", bucket)

    # ----------------------------------------------------------------------- the model level

    def _open_in_root(
        self,
        element: etree._Element,
        tag: str,
        name: str,
        depth: int,
        xpath: str,
        key: ElementKey,
    ) -> _Frame:
        if tag == "Import":
            return self._subtree("consumed", name, depth)
        if (
            tag == "Object"
            and self._type(element) == ENGINEERING_MODEL
            and not self.engineering_seen
        ):
            self.engineering_seen = True
            self._note_id(element, "consumed")
            self._count(self.mapped, name)
            return _Frame("engineering", depth, xpath, key)
        if tag == "Object":
            self._note_id(element, "inert")
        return self._subtree("inert", name, depth)

    def _open_in_engineering(
        self,
        element: etree._Element,
        tag: str,
        name: str,
        depth: int,
        xpath: str,
        key: ElementKey,
    ) -> _Frame:
        prop = element.get("property") or ""
        if tag == "Data":
            if prop == _EXPORT_DATE_TIME or prop in _HEADER_FIELDS:
                self._header_value(element, prop)
                return self._subtree("consumed", name, depth)
            return self._subtree("inert", name, depth)
        if tag == "Components":
            if prop == "ShapeCatalogues":
                return self._subtree("oos", name, depth, SHAPE_CATALOGUE)
            if prop in ("ConceptualModel", "Diagram"):
                self._count(self.mapped, name)
                return _Frame("engineering-components", depth, xpath, key, prop=prop)
        return self._subtree("inert", name, depth)

    def _header_value(self, element: etree._Element, prop: str) -> None:
        value = next(
            (child.text or "" for child in children(element) if child.tag != "Undefined"), None
        )
        if prop == _EXPORT_DATE_TIME:
            if value is not None:
                date, separator, time = value.partition("T")
                self.header["export_date"] = date
                self.header["export_time"] = time if separator else None
        else:
            self.header[_HEADER_FIELDS[prop]] = value

    def _open_engineering_part(
        self,
        element: etree._Element,
        parent: _Frame,
        tag: str,
        name: str,
        depth: int,
        xpath: str,
        key: ElementKey,
    ) -> _Frame:
        type_name = self._type(element)
        if tag != "Object":
            return self._subtree("inert", name, depth)
        if parent.prop == "Diagram":
            if self.classes.is_a(type_name, "Core/Diagram.Diagram"):
                frame = self._new_entity(element, None, "Drawing", type_name, depth, xpath, key)
                frame.mode = "drawing"
                return frame
            self._note_id(element, "graphics")
            return self._subtree("graphics", name, depth)
        if type_name.startswith(PROCESS_MODEL_PREFIX):
            self._note_id(element, "oos")
            return self._subtree("oos", name, depth, PROCESS_MODEL)
        if self.classes.is_a(type_name, "Core/ConceptualModel"):
            self._note_id(element, "consumed")
            self._count(self.mapped, name)
            return _Frame("conceptual", depth, xpath, key)
        self._note_id(element, "inert")
        return self._subtree("inert", name, depth)

    # ------------------------------------------------------------------------------ objects

    def _open_in_object(
        self,
        element: etree._Element,
        parent: _Frame,
        tag: str,
        name: str,
        depth: int,
        xpath: str,
        key: ElementKey,
    ) -> _Frame:
        draft = parent.draft
        if parent.mode == "drawing" and tag != "Data":
            return self._subtree("graphics", name, depth)
        if draft is not None and draft.kind == "DirectPipingConnection" and tag != "References":
            return self._subtree("inert", name, depth)
        if tag == "Components":
            self._count(self.mapped, name)
            return _Frame("components", depth, xpath, key, draft, element.get("property"))
        if draft is None:  # Data and References of the conceptual model itself
            return self._subtree("inert", name, depth)
        if tag == "Data":
            name_written = element.get("property") or ""
            prop = self.classes.properties(draft.type_name).get(
                name_written
            ) or self.classes.extension_property(draft.type_name, name_written)
            draft.generic.extend(generic_attributes(element, prop, self.classes, self.prefixes))
            return self._subtree("consumed", name, depth)
        if tag == "References" and draft.kind not in NON_CONCEPTUAL_KINDS:
            reference = _ReferenceDraft(key, self._provenance(xpath, element, tag, None), element)
            if reference.property in END_ATTRIBUTES and draft.kind in (
                "PipingNetworkSegment",
                "Pipe",
                "DirectPipingConnection",
            ):
                if reference.property in draft.ends:
                    draft.extra_ends.append(reference)
                else:
                    draft.ends[reference.property] = reference
            else:
                draft.references.append(reference)
            return self._subtree("consumed", name, depth)
        return self._subtree("inert", name, depth)

    def _open_component(
        self,
        element: etree._Element,
        parent: _Frame,
        tag: str,
        name: str,
        depth: int,
        position: int,
        xpath: str,
        key: ElementKey,
    ) -> _Frame:
        owner = parent.draft
        if tag != "Object":
            return self._subtree("inert", name, depth)  # ObjectReference (R-14)
        type_name = self._type(element)
        if type_name.startswith(PROCESS_MODEL_PREFIX):
            self._note_id(element, "oos")
            return self._subtree("oos", name, depth, PROCESS_MODEL)
        if type_name.startswith(GRAPHICS_PACKAGES) and self.classes.kind_of(type_name) is None:
            self._note_id(element, "graphics")
            return self._subtree("graphics", name, depth)
        if type_name == PERSISTENT_IDENTIFIER and owner is not None and not owner.persistent_seen:
            owner.persistent_seen = True
            self._note_id(element, "consumed")
            for data in children(element):
                if data.tag == "Data" and data.get("property") in ("Value", "Context"):
                    value = next((v.text or "" for v in children(data) if v.tag == "String"), None)
                    field_name = (
                        "persistent_identifier"
                        if data.get("property") == "Value"
                        else "persistent_identifier_context"
                    )
                    owner.fields[field_name] = value
            return self._subtree("consumed", name, depth)
        if (
            type_name == DIRECT_PIPING_CONNECTION
            and owner is not None
            and owner.kind == "PipingNetworkSegment"
        ):
            self._note_id(element, "consumed")
            connection = _Draft(
                "DirectPipingConnection",
                type_name,
                key,
                self._provenance(xpath, element, tag, element.get("id")),
                owner,
            )
            owner.connections.append(connection)
            self._count(self.mapped, name)
            return _Frame("entity", depth, xpath, key, connection)
        decision = self.classes.kind_of(type_name)
        if decision is None:
            self._note_id(element, "inert")
            return self._subtree("inert", name, depth)
        frame = self._new_entity(element, owner, decision.kind, type_name, depth, xpath, key)
        assert frame.draft is not None
        if owner is not None and owner.kind == "PipingNetworkSegment" and decision.kind == "Pipe":
            owner.connections.append(frame.draft)
        if decision.kind in NODE_KINDS:
            frame.draft.fields["node_index"] = position
        return frame

    def _new_entity(
        self,
        element: etree._Element,
        owner: _Draft | None,
        kind: str,
        type_name: str,
        depth: int,
        xpath: str,
        structural_key: ElementKey,
    ) -> _Frame:
        element_id = element.get("id") or None
        key = self._entity_key(element_id, structural_key)
        draft = _Draft(
            kind, type_name, key, self._provenance(xpath, element, "Object", element_id), owner
        )
        if kind not in NON_CONCEPTUAL_KINDS:
            draft.fields.update(
                dexpi_class=simple_name(type_name),
                dexpi_class_uri=self.classes.class_uri(type_name),
            )
        self.drafts.append(draft)
        self._count(self.mapped, count_name(element, "Object", self.prefixes))
        self._note_id(element, "mapped")
        if element_id is not None:
            self.first_by_id.setdefault(element_id, draft)
        if owner is None:
            self.model_lists.setdefault(placement(None, kind), []).append(key)
        else:
            owner.add(placement(owner.kind, kind), key)
        return _Frame("entity", depth, xpath, key, draft)

    # ------------------------------------------------------------------ keys and provenance

    def _entity_key(self, element_id: str | None, structural: ElementKey) -> ElementKey:
        if element_id:
            occurrence = self.id_counts.get(element_id, 0) + 1
            key = ElementKey.for_id(element_id, occurrence)
            while key in self.used_keys:
                occurrence += 1
                key = ElementKey.for_id(element_id, occurrence)
            self.id_counts[element_id] = occurrence
        else:
            key = structural
            suffix = 1
            while key in self.used_keys:  # only reachable through a crafted id such as "x~2"
                suffix += 1
                key = ElementKey(f"{structural.value}~{suffix}")
        self.used_keys.add(key)
        return key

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

    def _attribute_provenance(self, base: ElementProvenance) -> ElementProvenance:
        return ElementProvenance(
            document=self.document,
            xpath=f"{base.xpath}/@objects",
            element_id=base.element_id,
            line=base.line,
            element_type=base.element_type,
        )

    # -------------------------------------------------------------------------- resolution

    def _target_details(self, value: str) -> dict[str, Any]:
        target = self.all_ids[value]
        kind: TargetKind
        dexpi_class: str | None = None
        if target.bucket == "graphics":
            kind = "graphics"
        elif target.bucket == "oos":
            kind = "outOfScope"
        elif self.classes.has_class(target.type_name):
            kind = "dexpiClass"
            dexpi_class = simple_name(target.type_name)
        else:
            kind = "proteus"  # R-14: any other element (the enumeration has no neutral value)
        return {
            "target_element": target.type_name,
            "target_kind": kind,
            "target_dexpi_class": dexpi_class,
        }

    def _resolve_token(
        self,
        token: str,
        attribute: ReferenceAttribute,
        key: ElementKey,
        provenance: ElementProvenance,
        *,
        nodes_only: bool = False,
    ) -> tuple[Reference, _Draft | None]:
        """Resolve one ``objects`` token (``#id``) to an entity, or an unresolved record."""
        form = "id" if attribute in ("FromID", "ToID") else None
        reason: UnresolvedReason
        if not token.startswith("#"):
            name_attribute: ReferenceAttribute = "Name" if attribute == "ItemID" else attribute
            record = UnresolvedReference(
                key=key,
                attribute=name_attribute,
                value=token,
                reason="unsupportedForm",
                provenance=provenance,
            )
            return record, None
        value = token[1:]
        draft = self.first_by_id.get(value)
        if draft is not None and not (nodes_only and draft.kind not in NODE_KINDS):
            resolved = ResolvedReference(
                attribute=attribute,
                value=value,
                target=draft.key,
                provenance=provenance,
                form=form,  # type: ignore[arg-type]
            )
            return resolved, draft
        details: dict[str, Any] = {}
        if draft is not None:
            reason = "notANode"  # a node end names a mapped object that is no piping node
        elif value in self.all_ids:
            reason = "targetNotModelled"
            details = self._target_details(value)
        else:
            reason = "notFound"
        record = UnresolvedReference(
            key=key,
            attribute=attribute,
            value=value,
            reason=reason,
            provenance=provenance,
            **details,
        )
        return record, None

    def _admit(self, reference: Reference) -> bool:
        """Whether a record may go into the model: a resolved one always, an unresolved one while
        the file has fewer than ``max_unresolved_references`` of them (the rest are counted)."""
        if isinstance(reference, ResolvedReference):
            return True
        if self.unresolved_count < self.context.max_unresolved_references:
            self.unresolved_count += 1
            return True
        self.unresolved_omitted += 1
        return False

    def _end(
        self, draft: _Draft, name: str
    ) -> tuple[Reference | None, _Draft | None, _ReferenceDraft | None]:
        """The first token of an end; further tokens and ends are associations (R-07)."""
        reference = draft.ends.get(name)
        if reference is None:
            return None, None, None
        attribute = END_ATTRIBUTES[name]
        provenance = self._attribute_provenance(reference.provenance)
        token = reference.tokens[0] if reference.tokens else ""
        if not token:
            record = UnresolvedReference(
                key=reference.key.attribute("objects"),
                attribute=attribute,
                value="",
                reason="notFound",
                provenance=provenance,
            )
            return record, None, reference
        resolved, target = self._resolve_token(
            token,
            attribute,
            reference.key.attribute("objects"),
            provenance,
            nodes_only=attribute in ("FromNode", "ToNode"),
        )
        return resolved, target, reference

    def _segment_connection(self, draft: _Draft) -> SegmentConnection | None:
        """The segment's own ends; a side without an own end takes the open outer end of the
        first or last connection of the chain (``filled_ends``, R-07)."""
        filled = self.filled_ends.get(id(draft), {})
        if not draft.ends and not filled:
            return None
        parts: dict[str, Reference | None] = {}
        first: _ReferenceDraft | None = None
        first_filled: _ReferenceDraft | None = None
        for name in END_ATTRIBUTES:
            element: _ReferenceDraft | None
            if name in draft.ends:
                reference, _, element = self._end(draft, name)
                if element is not None and (first is None or element.key < first.key):
                    first = element
            else:
                reference, element = filled.get(name, (None, None))
                first_filled = first_filled or element  # the source side first
            parts[name] = reference if reference is None or self._admit(reference) else None
        source = first or first_filled
        assert source is not None
        provenance = ElementProvenance(
            document=self.document,
            xpath=source.provenance.xpath,
            element_id=None,
            line=source.provenance.line,
            element_type="References",
        )
        return SegmentConnection(
            provenance=provenance,
            source_item=parts["SourceItem"],
            source_node=parts["SourceNode"],
            target_item=parts["TargetItem"],
            target_node=parts["TargetNode"],
        )

    def _connection_ends(self, connection: _Draft) -> tuple[ElementKey | None, ElementKey | None]:
        """The resolved source and target items of a pipe or direct piping connection."""
        source = self._end(connection, "SourceItem")[1]
        target = self._end(connection, "TargetItem")[1]
        return (
            source.key if source is not None else None,
            target.key if target is not None else None,
        )

    def _prepare_segment(self, segment: _Draft) -> None:
        """Order the chain, fill the open sides of the segment's connection and decide which
        connection ends are consumed (R-07); before any entity is built."""
        for reference in segment.ends.values():
            self.absorbed.add((id(reference), 1))  # the first token is the segment's connection
        own = set(segment.lists.get("chain", ()))
        self._order_chain(segment, own)
        covered: set[ElementKey] = set()
        for name in END_ATTRIBUTES:
            resolved = self._end(segment, name)[1]
            if resolved is not None:
                covered.add(resolved.key)
        covered.update(end.target for end, _ in self.filled_ends.get(id(segment), {}).values())
        for connection in segment.connections:
            for name, reference in connection.ends.items():
                target = self._end(connection, name)[1]
                if target is None:
                    continue
                item = target.owner if target.kind in NODE_KINDS else target
                if target.key in covered or (item is not None and item.key in own):
                    self.absorbed.add((id(reference), 1))

    def _order_chain(self, segment: _Draft, own: set[ElementKey]) -> None:
        """Order the chain by walking the connections from the segment's source item (R-07).

        The walk starts at the segment's ``SourceItem``; without one, at the first pipe whose
        source end is open, else at the source of the first connection that no other connection
        leads to. It follows, at each item, the first unused connection that starts there, else
        the first that ends there. Pipes and own items met on the way are the chain in this
        order; whatever the walk does not reach follows in document order. The connections are
        indexed by their source and target items, so the walk is linear in their number.

        A side of the segment without an own end (``SourceItem``, ``TargetItem``) takes the item
        where the walk starts or stops when that item is outside the segment: the outer end of
        the first or last connection, with its node (:meth:`_segment_connection`).
        """
        chain = segment.lists.get("chain")
        if not chain:
            return
        ends = [(c, *self._connection_ends(c)) for c in segment.connections]
        by_source: dict[ElementKey, list[int]] = {}
        by_target: dict[ElementKey, list[int]] = {}
        for index, (_, source, target) in enumerate(ends):
            if source is not None:
                by_source.setdefault(source, []).append(index)
            if target is not None:
                by_target.setdefault(target, []).append(index)
        cursors: dict[tuple[bool, ElementKey], int] = {}
        used: set[int] = set()
        ordered: list[ElementKey] = []
        placed: set[ElementKey] = set()

        def take(key: ElementKey | None) -> None:
            if key is not None and key in own and key not in placed:
                placed.add(key)
                ordered.append(key)

        def first_unused(
            table: dict[ElementKey, list[int]], reverse: bool, key: ElementKey
        ) -> int | None:
            indices = table.get(key, ())
            position = cursors.get((reverse, key), 0)
            while position < len(indices) and indices[position] in used:
                position += 1
            cursors[(reverse, key)] = position
            return indices[position] if position < len(indices) else None

        start = self._end(segment, "SourceItem")[1]
        current = start.key if start is not None else None
        opened = False
        if current is None:
            # a pipe whose source is open (it starts the segment) comes first, else an item
            # that is the source of a connection and the target of none
            open_start = next(
                (
                    i
                    for i, (c, s, t) in enumerate(ends)
                    if c.kind == "Pipe" and s is None and t is not None
                ),
                None,
            )
            if open_start is not None:
                opened = True
                used.add(open_start)
                take(ends[open_start][0].key)
                current = ends[open_start][2]
            else:
                current = next(
                    (s for _, s, _ in ends if s is not None and s not in by_target),
                    None,
                )
        first_item = current
        first_step: tuple[int, bool] | None = None
        last_step: tuple[int, bool] | None = None
        take(current)
        while current is not None:
            step = first_unused(by_source, False, current)
            reverse = False
            if step is None:
                step = first_unused(by_target, True, current)
                reverse = True
            if step is None:
                break
            used.add(step)
            first_step = first_step or (step, reverse)
            last_step = (step, reverse)
            connection, source, target = ends[step]
            if connection.kind == "Pipe":
                take(connection.key)
            current = source if reverse else target
            take(current)
        for key in chain:
            take(key)
        segment.lists["chain"] = ordered
        filled: dict[str, tuple[ResolvedReference, _ReferenceDraft]] = {}
        if (
            "SourceItem" not in segment.ends
            and not opened
            and first_step is not None
            and first_item is not None
            and first_item not in own
        ):
            self._fill(segment, filled, "Source", ends[first_step[0]][0], not first_step[1])
        if (
            "TargetItem" not in segment.ends
            and last_step is not None
            and current is not None
            and current not in own
        ):
            self._fill(segment, filled, "Target", ends[last_step[0]][0], last_step[1])
        if filled:
            self.filled_ends[id(segment)] = filled

    def _fill(
        self,
        segment: _Draft,
        filled: dict[str, tuple[ResolvedReference, _ReferenceDraft]],
        side: str,
        connection: _Draft,
        source_end: bool,
    ) -> None:
        """Give the segment's ``side`` (``Source``, ``Target``) the item, and the node if the
        segment has none, of an outer end of ``connection`` (its source end if ``source_end``)."""
        written = "Source" if source_end else "Target"
        for part, attribute, form in (
            ("Item", "FromID" if side == "Source" else "ToID", "id"),
            ("Node", "FromNode" if side == "Source" else "ToNode", None),
        ):
            if f"{side}{part}" in segment.ends:
                continue
            reference, _, element = self._end(connection, f"{written}{part}")
            if isinstance(reference, ResolvedReference) and element is not None:
                filled[f"{side}{part}"] = (
                    ResolvedReference(
                        attribute=attribute,  # type: ignore[arg-type]
                        value=reference.value,
                        target=reference.target,
                        provenance=reference.provenance,
                        form=form,  # type: ignore[arg-type]
                    ),
                    element,
                )

    def _association_attribute(
        self, holder: _Draft, prop_name: str, target: _Draft | None
    ) -> tuple[str | None, AssociationSide | None]:
        """``DeclaringClass.Property`` of a reference property and the side (R-08)."""
        prop = self.classes.properties(holder.type_name).get(prop_name)
        if prop is None or prop.kind != "reference" or target is None:
            return None, None
        if prop.types and not any(self.classes.is_a(target.type_name, t) for t in prop.types):
            return None, None
        return f"{simple_name(prop.declaring_class)}.{prop_name}", "forward"

    def _associations(self, draft: _Draft) -> tuple[Association, ...]:
        """The references of an entity as associations (R-08). A connection end (of a pipe, a
        direct piping connection or the segment) is one too unless it orders the chain or is the
        segment's connection (``absorbed``), so that no stated end is lost (R-07)."""
        found: list[Association] = []
        items: list[tuple[_ReferenceDraft, bool]] = [(r, False) for r in draft.references]
        if draft.kind in ("Pipe", "PipingNetworkSegment"):
            items.extend((r, True) for r in (*draft.ends.values(), *draft.extra_ends))
        for connection in draft.connections:
            if connection.kind == "DirectPipingConnection":
                items.extend((r, True) for r in (*connection.ends.values(), *connection.extra_ends))
        for reference, structural in items:
            tokens = reference.tokens or [""]
            for index, token in enumerate(tokens, start=1):
                if structural and (id(reference), index) in self.absorbed:
                    continue
                key = reference.key if len(tokens) == 1 else reference.key.child("objects", index)
                provenance = self._attribute_provenance(reference.provenance)
                attribute: ReferenceAttribute = (
                    END_ATTRIBUTES[reference.property] if structural else "ItemID"
                )
                target_draft: _Draft | None = None
                target: Reference
                if not token:
                    target = UnresolvedReference(
                        key=key.attribute("objects"),
                        attribute=attribute,
                        value="",
                        reason="noReference",
                        provenance=reference.provenance,
                    )
                else:
                    target, target_draft = self._resolve_token(
                        token,
                        attribute,
                        key.attribute("objects"),
                        provenance,
                        nodes_only=attribute in ("FromNode", "ToNode"),
                    )
                if not self._admit(target):
                    continue
                dexpi_attribute, side = (None, None)
                if not structural:
                    dexpi_attribute, side = self._association_attribute(
                        draft, reference.property, target_draft
                    )
                found.append(
                    Association(
                        key=key,
                        provenance=reference.provenance,
                        association_type=reference.property,
                        target=target,
                        dexpi_attribute=dexpi_attribute,
                        side=side,
                    )
                )
        return tuple(found)

    # ------------------------------------------------------------------------------ assembly

    @staticmethod
    def _typed_value(draft: _Draft, names: tuple[str, ...]) -> str | None:
        chosen: GenericAttribute | None = None
        for item in draft.generic:
            if item.name in names:
                if item.set_name == DEXPI_SET:
                    return item.value
                if chosen is None:
                    chosen = item
        return None if chosen is None else chosen.value

    def _build(self, draft: _Draft) -> Any:
        cls = ENTITY_TYPES[draft.kind]
        kwargs: dict[str, Any] = {"key": draft.key, "provenance": draft.provenance}
        kwargs.update(draft.fields)
        for field_name, names in TYPED_FIELDS.get(draft.kind, {}).items():
            kwargs[field_name] = self._typed_value(draft, names)
        if draft.kind == "Drawing":
            kwargs["drawing_name"] = self._typed_value(draft, ("Name",))
        kwargs["generic_attributes"] = tuple(draft.generic)
        if draft.kind not in NON_CONCEPTUAL_KINDS:
            kwargs["associations"] = self._associations(draft)
        for name, keys in draft.lists.items():
            kwargs[name] = tuple(keys)
        if draft.kind == "PipingNetworkSegment":
            kwargs["connection"] = self._segment_connection(draft)
        allowed = {item.name for item in fields(cls)}
        unknown = set(kwargs) - allowed
        if unknown:
            raise AssertionError(f"{draft.kind} has no fields {sorted(unknown)}")
        return cls(**kwargs)

    def _assemble(self) -> CanonicalModel:
        assert self.root_key is not None
        assert self.root_prov is not None
        for draft in self.drafts:
            if draft.kind == "PipingNetworkSegment":
                self._prepare_segment(draft)
        entities = tuple(self._build(draft) for draft in self.drafts)
        if self.unresolved_omitted:
            limit = self.context.max_unresolved_references
            self.findings.append(
                parse_finding(
                    file=self.document.source_file,
                    message=(
                        f"{self.unresolved_omitted} further unresolved references were not "
                        f"recorded (limit {limit} per file)."
                    ),
                    severity="important",
                    reason="unresolvedReferencesOmitted",
                    evidence={"limit": limit, "omitted": self.unresolved_omitted},
                )
            )
        model = DexpiModel(
            key=self.root_key,
            provenance=self.root_prov,
            schema_version=self.release,
            metadata=tuple(self.model_lists.get("metadata", ())),
            drawings=tuple(self.model_lists.get("drawings", ())),
            plant_items=tuple(self.model_lists.get("plant_items", ())),
            **self.header,
        )
        return CanonicalModel(document=self.document, dexpi_model=model, entities=entities)
