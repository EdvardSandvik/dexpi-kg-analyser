"""The DEXPI 2.0.1 class model and the class-to-kind table of the DEXPI XML reader.

The class model is the derived package file ``data/classes_2_0_1.json`` (generated from the
specification's ``Core.xml`` and ``Plant.xml`` by ``scripts/derive_dexpi_xml_tables.py``; source
note in ``vendor/dexpi/SOURCE.md``). It gives each class its supertypes and properties, so that
the reader decides from data, not from names written in code:

- the **canonical kind** of a class (decision record 0003, amendment of 2026-12-19, R-04): first
  the few anchors of :data:`ANCHOR_KINDS` (classes whose 2.0 name or place differs from 1.x), then
  the 1.x class of the same name (DEXPI 1.4 tables, then 1.3) and the canonical kind of its
  Proteus tag, then the nearest supertype that has a kind; otherwise none;
- the **declaring class** of a reference property, which gives the ``dexpi_attribute`` of an
  association (``SignalConveyingFunction.Source``) in the form the knowledge graph schema lists;
- the address (``rdl_uri``) of a class, a property and an enumeration literal;
- the data types (primitive, enumeration, aggregated and abstract, with their supertypes), so that
  the conformance rules of DEXPI XML can judge a ``Data`` value against the type of its property
  (decision record 0003, amendment of 2026-12-22). The reader itself does not use them.

A file can import an extension model (R-17): its classes and class extensions are added to a copy
of the model for that file only (:meth:`ClassModel.extended`), so that an extension class takes
the kind of its nearest known supertype and an extension property is known as such.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from functools import cache
from importlib import resources
from types import MappingProxyType
from typing import Any

from dexpi_kg.spec.tables import load_spec_data

#: The DEXPI release whose class model the data file holds.
MODEL_RELEASE = "2.0.1"
#: How an instance file names the first 2.0 release in its imports.
FIRST_RELEASES = frozenset({"2.0", "2.0.0"})
#: The unit enumeration that release 2.0.1 renamed (R-23): 2.0.0 has ``PercentageUnit`` with the
#: one literal ``Percent``, where 2.0.1 has ``RatioUnit`` with ``Percent`` and further literals.
PERCENTAGE_UNIT = "Core/PhysicalQuantities.PercentageUnit"
RATIO_UNIT = "Core/PhysicalQuantities.RatioUnit"
DATA_FILE = "classes_2_0_1.json"
#: The qualified type of the root object of an instance file (spec 2.0.1 section 3.1.1).
ENGINEERING_MODEL = "Core/EngineeringModel"
PERSISTENT_IDENTIFIER = "Core/PersistentIdentifier"
#: Connections of a segment that are not pipes: consumed for the order of the chain (R-07).
DIRECT_PIPING_CONNECTION = "Plant/Piping.DirectPipingConnection"
#: The model (prefix) of the Process package: out of scope in this version (R-12).
PROCESS_MODEL_PREFIX = "Process/"
#: The graphics packages (Core diagram classes and the Plant diagram labels), R-12.
GRAPHICS_PACKAGES = ("Core/Diagram.", "Plant/Diagram.")

#: Classes whose kind does not follow from the 1.x name (2.0 renames, or 2.0-only structure).
#: Every entry is checked against the class model by the tests.
ANCHOR_KINDS: Mapping[str, str] = MappingProxyType(
    {
        "Core/Diagram.Diagram": "Drawing",
        "Core/Diagram.MetaData": "MetaData",
        "Plant/Diagram.PlantMetaData": "MetaData",
        "Plant/ProcessEquipment.Chamber": "Chamber",
        "Plant/Piping.Pipe": "Pipe",
        "Plant/Piping.PipingNode": "PipingNode",
    }
)
#: Proteus tag of a 1.x class table entry -> canonical kind (the union of the 1.3 and 1.4 profiles
#: of the Proteus reader; ``readers/proteus/profile.py`` is not imported, so that the 1.x code
#: and this table stay independent, FR-ING-014). A test checks that the two agree.
TAG_KINDS: Mapping[str, str] = MappingProxyType(
    {
        "MetaData": "MetaData",
        "PlantStructureItem": "PlantStructureItem",
        "Equipment": "Equipment",
        "Nozzle": "Nozzle",
        "PipingNetworkSystem": "PipingNetworkSystem",
        "PipingNetworkSegment": "PipingNetworkSegment",
        "CenterLine": "Pipe",
        "PipingComponent": "PipingComponent",
        "PipeOffPageConnector": "PipeOffPageConnector",
        "PipeOffPageConnectorReference": "PipeOffPageConnectorReference",
        "PropertyBreak": "PropertyBreak",
        "ProcessInstrumentationFunction": "ProcessInstrumentationFunction",
        "InstrumentationLoopFunction": "InstrumentationLoopFunction",
        "ProcessSignalGeneratingFunction": "ProcessSignalGeneratingFunction",
        "ActuatingFunction": "ActuatingFunction",
        "ActuatingElectricalFunction": "ActuatingElectricalFunction",
        "InformationFlow": "SignalConveyingFunction",
        "SignalOffPageConnector": "SignalOffPageConnector",
        "SignalOffPageConnectorReference": "SignalOffPageConnectorReference",
        "ActuatingSystem": "ActuatingSystem",
        "ActuatingSystemComponent": "ActuatingSystemComponent",
        "ProcessSignalGeneratingSystem": "MeasuringSystem",
        "ProcessSignalGeneratingSystemComponent": "MeasuringSystemComponent",
        "MeasuringSystem": "MeasuringSystem",
        "MeasuringSystemComponent": "MeasuringSystemComponent",
    }
)
#: The 1.x class tables consulted for a class name, in this order (R-04).
_BRIDGE_VERSIONS = ("1.4", "1.3")


def simple_name(qualified: str) -> str:
    """``Plant/Piping.GateValve`` -> ``GateValve``."""
    return qualified.rsplit("/", 1)[-1].rsplit(".", 1)[-1]


@dataclass(frozen=True, slots=True)
class Property:
    """One property of a class: ``kind`` is ``composition``, ``data`` or ``reference``."""

    name: str
    kind: str
    types: tuple[str, ...]
    lower: int
    upper: int | None
    rdl_uri: str | None
    declaring_class: str
    #: ``True`` for a property of a ``ClassExtension`` of an imported extension model (R-17);
    #: ``declaring_class`` is then the qualified name of the extension.
    extension: bool = False
    #: The type parameters that the property's bound data type binds, as pairs of parameter and
    #: types (``CylinderLength``: the ``UnitType`` of ``PhysicalQuantity`` is ``LengthUnit``).
    bindings: tuple[tuple[str, tuple[str, ...]], ...] = ()


@dataclass(frozen=True, slots=True)
class KindDecision:
    """The canonical kind of a class and why: ``anchor``, ``dexpi-1.4``, ``dexpi-1.3`` or
    ``supertype`` (``source`` names the supertype or the 1.x class)."""

    kind: str
    basis: str
    source: str


@dataclass(frozen=True, slots=True)
class ClassModel:
    """The indexed class model of one DEXPI XML release."""

    release: str
    classes: Mapping[str, Mapping[str, Any]]
    enumerations: Mapping[str, Mapping[str, str | None]]
    #: Qualified data type -> ``kind`` (``string``, ``integer``, ``double``, ``boolean``,
    #: ``dateTime``, ``undefined``, ``enumeration``, ``aggregated``, ``abstract``, ``singleton``),
    #: ``supers`` and, for an aggregated type, ``properties`` and ``parameters``.
    datatypes: Mapping[str, Mapping[str, Any]] = field(default_factory=lambda: MappingProxyType({}))
    #: Qualified extension property (``P13/AngleValve_P13.part1``) -> (base class, property).
    extension_properties: Mapping[str, tuple[str, Property]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    _ancestors: dict[str, tuple[str, ...]] = field(default_factory=dict, repr=False)
    _properties: dict[str, Mapping[str, Property]] = field(default_factory=dict, repr=False)
    _kinds: dict[str, KindDecision | None] = field(default_factory=dict, repr=False)

    def has_class(self, qualified: str | None) -> bool:
        """Whether ``qualified`` is a class of the model."""
        return qualified is not None and qualified in self.classes

    def is_complete(self, qualified: str) -> bool:
        """Whether the model holds the class and all its supertypes. An extension class can
        inherit from a model that only the extension imports, which is not read (R-17); what such
        a class inherits is unknown."""
        return all(name in self.classes for name in self.ancestors(qualified))

    def is_abstract(self, qualified: str) -> bool:
        """Whether a known class is abstract."""
        return bool(self.classes[qualified].get("abstract"))

    def ancestors(self, qualified: str) -> tuple[str, ...]:
        """The class and its supertypes, breadth first, each once (unknown classes: itself)."""
        found = self._ancestors.get(qualified)
        if found is None:
            order: list[str] = []
            pending = [qualified]
            while pending:
                current = pending.pop(0)
                if current in order:
                    continue
                order.append(current)
                pending.extend(self.classes.get(current, {}).get("supers", ()))
            found = tuple(order)
            self._ancestors[qualified] = found
        return found

    def is_a(self, qualified: str | None, other: str) -> bool:
        """Whether ``qualified`` is ``other`` or inherits from it."""
        return qualified is not None and other in self.ancestors(qualified)

    def properties(self, qualified: str) -> Mapping[str, Property]:
        """The properties of a class with the inherited ones; the nearest declaration wins."""
        found = self._properties.get(qualified)
        if found is None:
            result: dict[str, Property] = {}
            for owner in self.ancestors(qualified):
                for name, entry in self.classes.get(owner, {}).get("properties", {}).items():
                    if name in result:
                        continue
                    result[name] = _property(name, entry, owner)
            found = MappingProxyType(result)
            self._properties[qualified] = found
        return found

    def datatype_kind(self, qualified: str) -> str | None:
        """The kind of a known data type (``string``, ``enumeration``, ...), else ``None``."""
        entry = self.datatypes.get(qualified)
        return None if entry is None else str(entry["kind"])

    def datatype_ancestors(self, qualified: str) -> tuple[str, ...]:
        """The data type and its supertypes, breadth first, each once."""
        order: list[str] = []
        pending = [qualified]
        while pending:
            current = pending.pop(0)
            if current in order:
                continue
            order.append(current)
            pending.extend(self.datatypes.get(current, {}).get("supers", ()))
        return tuple(order)

    def datatype_is_a(self, qualified: str, other: str) -> bool:
        """Whether the data type ``qualified`` is ``other`` or one of its subtypes."""
        return other in self.datatype_ancestors(qualified)

    def datatype_properties(self, qualified: str) -> Mapping[str, Property]:
        """The properties of an aggregated data type (none for any other type)."""
        entries = self.datatypes.get(qualified, {}).get("properties", {})
        return MappingProxyType(
            {name: _property(name, entry, qualified) for name, entry in entries.items()}
        )

    def datatype_parameters(self, qualified: str) -> Mapping[str, tuple[str, ...]]:
        """The type parameters of an aggregated data type and the types each admits."""
        entries = self.datatypes.get(qualified, {}).get("parameters", {})
        return MappingProxyType({name: tuple(types) for name, types in entries.items()})

    def extension_property(self, qualified: str, name: str) -> Property | None:
        """The extension property ``name`` (written qualified, as in ``Data@property``) if it
        extends ``qualified`` or one of its supertypes (R-17)."""
        found = self.extension_properties.get(name)
        if found is None or not self.is_a(qualified, found[0]):
            return None
        return found[1]

    def extended(
        self,
        classes: Mapping[str, Mapping[str, Any]],
        extension_properties: Mapping[str, tuple[str, Property]],
    ) -> ClassModel:
        """A copy with the classes and extension properties of imported extension models; a
        class of the base model is never replaced."""
        if not classes and not extension_properties:
            return self
        merged = {**{k: v for k, v in classes.items() if k not in self.classes}, **self.classes}
        properties = {**self.extension_properties, **extension_properties}
        return ClassModel(
            release=self.release,
            classes=MappingProxyType(merged),
            enumerations=self.enumerations,
            datatypes=self.datatypes,
            extension_properties=MappingProxyType(properties),
        )

    def for_releases(self, releases: Iterable[str]) -> ClassModel:
        """The model for a file that imports these releases: for the first 2.0 release a copy that
        also holds the unit enumeration under its 2.0.0 name, as a subtype of its 2.0.1 successor,
        so that a 2.0.0 percentage is a value of the properties that take one (R-23)."""
        if PERCENTAGE_UNIT in self.enumerations or FIRST_RELEASES.isdisjoint(releases):
            return self
        percent = self.enumerations[RATIO_UNIT]["Percent"]
        return replace(
            self,
            enumerations=MappingProxyType(
                {**self.enumerations, PERCENTAGE_UNIT: MappingProxyType({"Percent": percent})}
            ),
            datatypes=MappingProxyType(
                {
                    **self.datatypes,
                    PERCENTAGE_UNIT: MappingProxyType(
                        {"kind": "enumeration", "supers": [RATIO_UNIT]}
                    ),
                }
            ),
        )

    def class_uri(self, qualified: str) -> str | None:
        """The class's address in the reference data library, if the model gives one."""
        uri = self.classes.get(qualified, {}).get("rdl_uri")
        return None if uri is None else str(uri)

    def literal_uri(self, reference: str) -> str | None:
        """The address of an enumeration literal ``Model/Package.Enumeration.Literal``."""
        enumeration, _, literal = reference.rpartition(".")
        uri = self.enumerations.get(enumeration, {}).get(literal)
        return None if uri is None else str(uri)

    def kind_of(self, qualified: str) -> KindDecision | None:
        """The canonical kind of a class (see the module docstring), or ``None``."""
        if qualified in self._kinds:
            return self._kinds[qualified]
        decision: KindDecision | None = None
        if qualified in self.classes:
            decision = self._own_kind(qualified)
            if decision is None:
                for ancestor in self.ancestors(qualified)[1:]:
                    inherited = self._own_kind(ancestor)
                    if inherited is not None:
                        decision = KindDecision(inherited.kind, "supertype", ancestor)
                        break
        self._kinds[qualified] = decision
        return decision

    def _own_kind(self, qualified: str) -> KindDecision | None:
        anchor = ANCHOR_KINDS.get(qualified)
        if anchor is not None:
            return KindDecision(anchor, "anchor", qualified)
        if qualified.startswith(GRAPHICS_PACKAGES) or not qualified.startswith("Plant/"):
            return None
        name = simple_name(qualified)
        for version in _BRIDGE_VERSIONS:
            entry = load_spec_data(version)["classes"].get(name)
            if entry is None:
                continue
            kind = TAG_KINDS.get(str(entry.get("xml_tag") or ""))
            if kind is not None:
                return KindDecision(kind, f"dexpi-{version}", name)
        return None


def _property(name: str, entry: Mapping[str, Any], owner: str) -> Property:
    return Property(
        name=name,
        kind=str(entry["kind"]),
        types=tuple(entry.get("types", ())),
        lower=int(entry.get("lower", 0)),
        upper=entry.get("upper"),
        rdl_uri=entry.get("rdl_uri"),
        declaring_class=owner,
        bindings=tuple(
            (key, tuple(value)) for key, value in sorted(entry.get("bindings", {}).items())
        ),
    )


@cache
def load_class_model() -> ClassModel:
    """The class model of the data file; read once per process."""
    text = (resources.files("dexpi_kg") / "readers" / "dexpi_xml" / "data" / DATA_FILE).read_text(
        encoding="utf-8"
    )
    data = json.loads(text)
    return ClassModel(
        release=str(data["meta"]["dexpi_version"]),
        classes=data["classes"],
        enumerations=data["enumerations"],
        datatypes=data.get("datatypes", {}),
    )
