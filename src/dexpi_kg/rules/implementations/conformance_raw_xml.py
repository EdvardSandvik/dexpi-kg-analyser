"""Category A rules on the raw XML layer.

Every rule here reads the parsed tree through ``ctx.raw_xml`` and, where the catalogue says so, the
class, enumeration and unit tables of the declared DEXPI version, through the neutral table module
``dexpi_kg.spec.tables`` (shared with the model and knowledge graph rules).

This module imports neither the readers nor an XML library (the test
``test_the_modules_of_non_conformance_rules_import_no_reader_or_xml_library`` applies to it), so
XML elements are typed as ``Any``.

Speed: a rule never selects with ``//*[@name]``-like XPath expressions, which libxml2 evaluates in
quadratic time on a wide tree; it walks ``RawXmlAccess.with_attribute`` (linear) instead, and it
asks the tables once per distinct question, not once per element.
"""

from __future__ import annotations

import re
import weakref
from collections import defaultdict
from collections.abc import Iterator, Mapping
from datetime import date
from math import hypot
from typing import TYPE_CHECKING, Any

from dexpi_kg.rules.base import EvidenceInput, Location, Violation
from dexpi_kg.rules.context import RawXmlAccess, RuleContext
from dexpi_kg.rules.registry import register
from dexpi_kg.spec.profiles import PROTEUS_VERSIONS, has_class_tables, version_profile
from dexpi_kg.spec.tables import ClassTables, class_tables, same_rdl_address
from dexpi_kg.spec.version_family import known_version_for, same_version_family

if TYPE_CHECKING:
    from dexpi_kg.drawing.model import Box, DrawingModel

#: An XML element of the parsed tree (the type of the XML library is deliberately not imported).
XmlElement = Any
Evidence = dict[str, EvidenceInput]

PLANT_INFORMATION = "/PlantModel/PlantInformation"


def _tables_of(ctx: RuleContext) -> ClassTables | None:
    """The tables of the file's version; ``None`` for a family that is not Proteus or has none."""
    version = ctx.dexpi_version
    if version not in PROTEUS_VERSIONS or not has_class_tables(version):
        return None
    return class_tables(version)


def _other_tables_of(ctx: RuleContext) -> ClassTables | None:
    """The tables of the DEXPI version that the file does not declare (1.3 for 1.4 and back).

    DEXPI-CONF-017 and -020 accept an identifier of either version (user decision of 2026-10-10):
    the official 1.3.1 examples use the 1.4 spellings, and the 1.3 specification itself writes the
    hyphen-free ones.
    """
    version = ctx.dexpi_version
    if version not in PROTEUS_VERSIONS or not has_class_tables(version):
        return None
    return class_tables(version_profile(version).class_tables[1])


# ------------------------------------------------------------------------------ helpers


class _Paths:
    """The canonical XPath of elements (``RawXmlAccess.xpath_of``), with sibling positions kept.

    ``xpath_of`` lists the siblings of every step on each call, which is quadratic when a parent has
    many children and a rule reports many of them (the benchmark plant: 20 000 equipment items under
    one parent). This computes the position of every child of a parent once.
    """

    def __init__(self) -> None:
        self._positions: dict[XmlElement, dict[XmlElement, int]] = {}

    def xpath_of(self, element: XmlElement) -> str:
        steps: list[str] = []
        node = element
        while node is not None:
            tag = node.tag
            if not isinstance(tag, str):  # comment or processing instruction
                break
            parent = node.getparent()
            steps.append(f"{tag}[{self._position(parent, node)}]")
            node = parent
        return "/" + "/".join(reversed(steps))

    def _position(self, parent: XmlElement, node: XmlElement) -> int:
        if parent is None:
            return 1
        positions = self._positions.get(parent)
        if positions is None:
            counts: dict[str, int] = {}
            positions = {}
            for sibling in parent:
                if isinstance(sibling.tag, str):
                    counts[sibling.tag] = counts.get(sibling.tag, 0) + 1
                    positions[sibling] = counts[sibling.tag]
            self._positions[parent] = positions
        return positions[node]


_PATHS: weakref.WeakKeyDictionary[RawXmlAccess, _Paths] = weakref.WeakKeyDictionary()


def _xpath_of(raw: RawXmlAccess, element: XmlElement) -> str:
    paths = _PATHS.get(raw)
    if paths is None:
        paths = _PATHS[raw] = _Paths()
    return paths.xpath_of(element)


def _location(raw: RawXmlAccess, element: XmlElement) -> Location:
    return Location(
        line=raw.line_of(element), xpath=_xpath_of(raw, element), element_id=element.get("ID")
    )


def _in_shape_catalogue(element: XmlElement) -> bool:
    """Whether the element is a shape of a ShapeCatalogue (graphics; exempt from class mapping)."""
    return any(ancestor.tag == "ShapeCatalogue" for ancestor in element.iterancestors())


def _plant_information(raw: RawXmlAccess) -> XmlElement | None:
    found = raw.xpath(PLANT_INFORMATION)
    return found[0] if found else None


def _class_candidates(tables: ClassTables, element: XmlElement) -> frozenset[str]:
    """The table classes that the ComponentClass (and URI) of an element name; may be empty."""
    return tables.candidates(element.get("ComponentClass"), element.get("ComponentClassURI"))


def _owner_classes(tables: ClassTables, attribute: XmlElement) -> frozenset[str]:
    """The classes of the element that owns a GenericAttribute (via its GenericAttributes group)."""
    group = attribute.getparent()
    owner = group.getparent() if group is not None else None
    if owner is None or group.tag != "GenericAttributes":
        return frozenset()
    candidates = _class_candidates(tables, owner)
    if not candidates:
        # The pair is unknown (rule DEXPI-CONF-017): fall back to the ComponentClass alone.
        candidates = tables.candidates(owner.get("ComponentClass"), None)
    return candidates


def _elements_with(raw: RawXmlAccess, tag: str, attribute: str) -> Iterator[XmlElement]:
    """The elements ``tag`` that have ``attribute``, in document order (linear, no XPath)."""
    return (element for element in raw.with_attribute(attribute) if element.tag == tag)


# ------------------------------------------------------------------------------ header rules


@register("DEXPI-CONF-002")
def plant_information_required_attributes(ctx: RuleContext) -> Iterator[Violation]:
    """PlantInformation exists and carries its seven required attributes."""
    raw = ctx.raw_xml
    roots = raw.xpath("/PlantModel")
    if not roots:
        return
    information = _plant_information(raw)
    if information is None:
        yield Violation(
            message="The PlantModel element has no PlantInformation child.",
            location=_location(raw, roots[0]),
            evidence={"missing": "PlantInformation"},
        )
        return
    for name in (
        "SchemaVersion",
        "OriginatingSystem",
        "Date",
        "Time",
        "Is3D",
        "Units",
        "Discipline",
    ):
        if information.get(name) is None:
            yield Violation(
                message=f"PlantInformation has no {name} attribute.",
                location=_location(raw, information),
                evidence={"missing": name},
            )


@register("DEXPI-CONF-003")
def application_discipline_is3d_values(ctx: RuleContext) -> Iterator[Violation]:
    """Application is 'Dexpi', Discipline is 'PID' and Is3D is 'no'."""
    raw = ctx.raw_xml
    tables = _tables_of(ctx)
    information = _plant_information(raw)
    if tables is None or information is None:
        return
    for name in ("Application", "Discipline", "Is3D"):
        expected = tables.header_value(name)
        observed = information.get(name)
        if observed == expected:
            continue
        if observed is None:
            message = (
                f"PlantInformation has no {name} attribute (the specification fixes '{expected}')."
            )
        else:
            message = (
                f"PlantInformation@{name} is '{observed}' (the specification fixes '{expected}')."
            )
        evidence: Evidence = {"attribute": name, "specValue": expected}
        if observed is not None:
            evidence["observedValue"] = observed
        yield Violation(message=message, location=_location(raw, information), evidence=evidence)


@register("DEXPI-CONF-004")
def application_version_present(ctx: RuleContext) -> Iterator[Violation]:
    """PlantInformation@ApplicationVersion exists."""
    raw = ctx.raw_xml
    information = _plant_information(raw)
    if information is not None and information.get("ApplicationVersion") is None:
        yield Violation(
            message="PlantInformation has no ApplicationVersion attribute.",
            location=_location(raw, information),
        )


@register("DEXPI-CONF-005")
def application_version_value(ctx: RuleContext) -> Iterator[Violation]:
    """ApplicationVersion is the value the specification fixes, or a release of it."""
    raw = ctx.raw_xml
    tables = _tables_of(ctx)
    information = _plant_information(raw)
    if tables is None or information is None:
        return
    observed = information.get("ApplicationVersion")
    expected = tables.header_value("ApplicationVersion")
    if observed is not None and not same_version_family(observed, expected):
        yield Violation(
            message=(
                f"PlantInformation@ApplicationVersion is '{observed}' (the specification fixes "
                f"'{expected}' for DEXPI {ctx.dexpi_version}; a release of it that adds further "
                "numeric levels is accepted)."
            ),
            location=_location(raw, information),
            evidence={"specValue": expected, "observedValue": observed},
        )


#: The accepted ``SchemaVersion`` values and the DEXPI version each one belongs to.
_SCHEMA_VERSION_FAMILY: Mapping[str, str] = {
    "4.1": "1.3",
    "4.1.1": "1.3",
    "4.2": "1.4",
    "4.2.0": "1.4",
}


def _schema_version_family(value: str) -> str | None:
    """The DEXPI version of a ``SchemaVersion``: a known value or a further patch level of one."""
    known = known_version_for(value, _SCHEMA_VERSION_FAMILY)
    return None if known is None else _SCHEMA_VERSION_FAMILY[known]


def _application_version_family(value: str) -> str | None:
    for family in PROTEUS_VERSIONS:
        if same_version_family(value, family):
            return family
    return None


@register("DEXPI-CONF-007")
def schema_and_application_version_agree(ctx: RuleContext) -> Iterator[Violation]:
    """SchemaVersion and ApplicationVersion belong to the same DEXPI version family."""
    raw = ctx.raw_xml
    information = _plant_information(raw)
    if information is None:
        return
    schema_version = information.get("SchemaVersion")
    application_version = information.get("ApplicationVersion")
    if schema_version is None or application_version is None:
        return  # absence is DEXPI-CONF-002 and DEXPI-CONF-004
    schema_family = _schema_version_family(schema_version)
    application_family = _application_version_family(application_version)
    if schema_family is not None and schema_family == application_family:
        return
    yield Violation(
        message=(
            f"SchemaVersion '{schema_version}' (DEXPI {schema_family or 'unknown'}) does not go "
            f"with ApplicationVersion '{application_version}' "
            f"(DEXPI {application_family or 'unknown'})."
        ),
        location=_location(raw, information),
        evidence={
            "schemaVersion": schema_version,
            "applicationVersion": application_version,
            "schemaFamily": schema_family or "",
            "applicationFamily": application_family or "",
        },
    )


_ZONE = r"(?:Z|[+-]\d{2}:\d{2})"
_DATE = re.compile(r"(-?\d{4,})-(\d{2})-(\d{2})(" + _ZONE + r")?")
_TIME = re.compile(r"(\d{2}):(\d{2}):(\d{2})(\.\d+)?(" + _ZONE + r")?")


def _date_problem(value: str) -> str | None:
    """Why a value is not a plain xsd:date, or ``None``."""
    match = _DATE.fullmatch(value.strip())
    if match is None:
        return "is not a valid xsd:date (expected YYYY-MM-DD)"
    year, month, day, zone = match.groups()
    try:
        date(int(year), int(month), int(day))
    except ValueError:
        return "is not a valid calendar date"
    return "carries a time-zone designator" if zone else None


def _time_problem(value: str) -> str | None:
    """Why a value is not a plain xsd:time, or ``None``."""
    match = _TIME.fullmatch(value.strip())
    if match is None:
        return "is not a valid xsd:time (expected hh:mm:ss with optional fraction)"
    hour, minute, second, fraction, zone = match.groups()
    h, m, s = int(hour), int(minute), int(second)
    midnight_end = h == 24 and m == 0 and s == 0 and not (fraction and int(fraction[1:]) != 0)
    if not midnight_end and (h > 23 or m > 59 or s > 59):
        return "is not a valid time of day"
    return "carries a time-zone designator" if zone else None


@register("DEXPI-CONF-008")
def export_date_and_time(ctx: RuleContext) -> Iterator[Violation]:
    """PlantInformation@Date and @Time are valid xsd:date and xsd:time values without time zone."""
    raw = ctx.raw_xml
    information = _plant_information(raw)
    if information is None:
        return
    for name, check in (("Date", _date_problem), ("Time", _time_problem)):
        value = information.get(name)
        if value is None:
            continue  # absence is DEXPI-CONF-002
        problem = check(value)
        if problem is not None:
            yield Violation(
                message=f"PlantInformation@{name} '{value}' {problem}.",
                location=_location(raw, information),
                evidence={"attribute": name, "value": value},
            )


@register("DEXPI-CONF-009")
def units_of_measure_child(ctx: RuleContext) -> Iterator[Violation]:
    """PlantInformation has a UnitsOfMeasure child."""
    raw = ctx.raw_xml
    information = _plant_information(raw)
    if information is not None and information.find("UnitsOfMeasure") is None:
        yield Violation(
            message="PlantInformation has no UnitsOfMeasure child.",
            location=_location(raw, information),
        )


# ------------------------------------------------------------------------------ identifiers

_NAME_START = (
    "A-Z_a-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u02ff\u0370-\u037d\u037f-\u1fff\u200c-\u200d"
    "\u2070-\u218f\u2c00-\u2fef\u3001-\ud7ff\uf900-\ufdcf\ufdf0-\ufffd\U00010000-\U000effff"
)
_NAME_CHAR = _NAME_START + "\\-.0-9\u00b7\u0300-\u036f\u203f-\u2040"
#: NCName: a Name without the colon (XML 1.0 fifth edition productions, Namespaces in XML 1.0).
_NCNAME = re.compile(f"[{_NAME_START}][{_NAME_CHAR}]*")


@register("DEXPI-CONF-011")
def xml_ids_unique(ctx: RuleContext) -> Iterator[Violation]:
    """No @ID value occurs more than once in the file; one finding per duplicate value."""
    raw = ctx.raw_xml
    groups: dict[str, list[XmlElement]] = defaultdict(list)
    for element in raw.with_attribute("ID"):
        groups[element.get("ID") or ""].append(element)
    for value, elements in groups.items():
        if len(elements) < 2:
            continue
        lines = [line for line in (raw.line_of(e) for e in elements) if line is not None]
        yield Violation(
            message=(
                f"The ID '{value}' is used by {len(elements)} elements ("
                + ", ".join(f"line {line}" for line in lines)
                + ")."
            ),
            location=_location(raw, elements[0]),
            evidence={
                "id": value,
                "occurrences": len(elements),
                "lines": lines,
                "xpaths": [_xpath_of(raw, e) for e in elements],
            },
        )


@register("DEXPI-CONF-012")
def xml_ids_are_ncnames(ctx: RuleContext) -> Iterator[Violation]:
    """Every @ID value is a valid XML NCName; one finding per element with an invalid value."""
    raw = ctx.raw_xml
    for element in raw.with_attribute("ID"):
        value = element.get("ID") or ""
        if _NCNAME.fullmatch(value) is None:
            yield Violation(
                message=f"The ID '{value}' is not a valid XML NCName.",
                location=_location(raw, element),
                evidence={"id": value},
            )


# ------------------------------------------------------------------------------ generic attributes


_XPATH_NUMBER = re.compile(r"\s*(-?(?:\d+(?:\.\d*)?|\.\d+))\s*")


def _xpath_number(text: str) -> float | None:
    """The XPath 1.0 ``number()`` of a string, or ``None`` for NaN (as the catalogue's query)."""
    match = _XPATH_NUMBER.fullmatch(text)
    return float(match.group(1)) if match else None


@register("DEXPI-CONF-013")
def generic_attributes_number(ctx: RuleContext) -> Iterator[Violation]:
    """GenericAttributes@Number equals the number of GenericAttribute children."""
    raw = ctx.raw_xml
    for group in _elements_with(raw, "GenericAttributes", "Number"):
        count = len(group.findall("GenericAttribute"))
        number = group.get("Number") or ""
        if _xpath_number(number) == count:
            continue
        yield Violation(
            message=f"GenericAttributes@Number is '{number}' but the element has {count} "
            "GenericAttribute children.",
            location=_location(raw, group),
            evidence={"number": number, "childCount": count},
        )


@register("DEXPI-CONF-014")
def one_dexpi_attributes_group(ctx: RuleContext) -> Iterator[Violation]:
    """At most one GenericAttributes group with Set 'DexpiAttributes' per parent."""
    raw = ctx.raw_xml
    for parent in raw.xpath("//*[count(GenericAttributes[@Set='DexpiAttributes']) > 1]"):
        count = len(parent.xpath("GenericAttributes[@Set='DexpiAttributes']"))
        yield Violation(
            message=f"The element <{parent.tag!s}> has {count} GenericAttributes groups with "
            "Set 'DexpiAttributes' (at most one is allowed).",
            location=_location(raw, parent),
            evidence={"groups": count},
        )


@register("DEXPI-CONF-015")
def physical_quantity_has_units(ctx: RuleContext) -> Iterator[Violation]:
    """A predefined numeric GenericAttribute with a Value has Units and UnitsURI.

    Only GenericAttribute children of GenericAttributes[@Set='DexpiAttributes'] are checked: the
    source (spec 1.3 section 3.3.4) covers the predefined data attributes, which DEXPI writes in
    that set; custom (spec 1.3 section 3.4) and tool-specific sets are out of scope.
    """
    raw = ctx.raw_xml
    query = (
        "//GenericAttributes[@Set='DexpiAttributes']"
        "/GenericAttribute[@Format='double' and @Value and not(@Units and @UnitsURI)]"
    )
    for attribute in raw.xpath(query):
        missing = [name for name in ("Units", "UnitsURI") if attribute.get(name) is None]
        yield Violation(
            message=(
                f"The numeric GenericAttribute '{attribute.get('Name')}' has a Value but no "
                + " and no ".join(missing)
                + "."
            ),
            location=_location(raw, attribute),
            evidence={"name": attribute.get("Name") or "", "missing": missing},
        )


# ------------------------------------------------------------------------------ class tables


@register("DEXPI-CONF-016")
def class_mapped_elements_have_component_class(ctx: RuleContext) -> Iterator[Violation]:
    """Class-mapped elements carry ComponentClass and ComponentClassURI."""
    raw = ctx.raw_xml
    tables = _tables_of(ctx)
    if tables is None:
        return
    for element in raw.xpath("//*"):
        if element.tag not in tables.mapped_tags or _in_shape_catalogue(element):
            continue
        missing = [
            name for name in ("ComponentClass", "ComponentClassURI") if element.get(name) is None
        ]
        if missing:
            yield Violation(
                message=f"The element <{element.tag}> has no " + " and no ".join(missing) + ".",
                location=_location(raw, element),
                evidence={"tag": element.tag, "missing": missing},
            )


def _check_name_only(
    raw: RawXmlAccess,
    element: XmlElement,
    component_class: str,
    tables: ClassTables,
    other: ClassTables,
) -> Violation | None:
    """DEXPI-CONF-017 for an element with a ComponentClass and no ComponentClassURI.

    The name is looked up alone in both tables; it is reported when it names no class whose tag is
    the element's tag in either table (an exporting tool's own name, an abstract class name such as
    PipingComponent, or a misspelling).
    """
    tag = element.tag
    named: list[tuple[ClassTables, frozenset[str]]] = [
        (table, table.candidates(component_class, None)) for table in (tables, other)
    ]
    for table, candidates in named:
        if any(tag in table.accepted_tags.get(name, ()) for name in candidates):
            return None
    if any(candidates for _, candidates in named):
        expected = sorted(
            {t for table, names in named for n in names for t in table.accepted_tags.get(n, ())}
        )
        problem = (
            "names a class that the class tables map to the tag "
            + " or ".join(f"<{t}>" for t in expected)
            if expected
            else "names a class that has no element of its own in the class tables"
        )
    else:
        problem = "names no class of either table"
    return Violation(
        message=(
            f"The element <{tag}> has ComponentClass '{component_class}' and no "
            "ComponentClassURI; only the name was checked, and it "
            + problem
            + f" (DEXPI {tables.version} and {other.version} class tables)."
        ),
        location=_location(raw, element),
        evidence={
            "tag": tag,
            "componentClass": component_class,
            "componentClassURI": "",
            "checked": "componentClassOnly",
        },
    )


@register("DEXPI-CONF-017")
def component_class_resolves(ctx: RuleContext) -> Iterator[Violation]:
    """The pair (ComponentClass, ComponentClassURI) names a class with this tag.

    The pair is looked up in the table of the declared version and, if it is not there, in the
    table of the other DEXPI version; a pair in neither table is reported. The tag check uses the
    table in which the pair was found.
    """
    raw = ctx.raw_xml
    tables = _tables_of(ctx)
    other = _other_tables_of(ctx)
    if tables is None or other is None:
        return
    instrument_nozzle = tables.classes.get("InstrumentNozzle", {})
    for element in raw.xpath("//*"):
        tag = element.tag
        component_class = element.get("ComponentClass")
        uri = element.get("ComponentClassURI")
        if tag not in tables.mapped_tags or component_class is None:
            continue  # not class-mapped, or no ComponentClass (DEXPI-CONF-016)
        if _in_shape_catalogue(element):
            continue  # graphics shape
        if uri is None:
            # Only the name can be checked; the missing address is DEXPI-CONF-016.
            violation = _check_name_only(raw, element, component_class, tables, other)
            if violation is not None:
                yield violation
            continue
        if (
            ctx.dexpi_version == "1.4"
            and tag == "Nozzle"
            and component_class == "ProcessNozzle"
            and same_rdl_address(uri, instrument_nozzle.get("component_class_uri"))
        ):
            continue  # unconfirmed table row of InstrumentNozzle (catalogue note)
        found_in = tables
        candidates = tables.pair(component_class, uri)
        if not candidates:
            found_in = other
            candidates = other.pair(component_class, uri)
        if not candidates:
            yield Violation(
                message=(
                    f"The pair ComponentClass '{component_class}' and ComponentClassURI '{uri}' "
                    f"is in neither the DEXPI {ctx.dexpi_version} class table nor the table of "
                    "the other DEXPI version."
                ),
                location=_location(raw, element),
                evidence={"tag": tag, "componentClass": component_class, "componentClassURI": uri},
            )
        elif not any(tag in found_in.accepted_tags.get(name, ()) for name in candidates):
            expected = sorted({t for n in candidates for t in found_in.accepted_tags.get(n, ())})
            yield Violation(
                message=(
                    f"The element <{tag}> names the class {component_class}, which the "
                    f"DEXPI {found_in.version} class table maps to the tag "
                    + " or ".join(f"<{t}>" for t in expected)
                    + "."
                ),
                location=_location(raw, element),
                evidence={"tag": tag, "componentClass": component_class, "componentClassURI": uri},
            )


@register("DEXPI-CONF-018")
def enumeration_value_and_uri(ctx: RuleContext) -> Iterator[Violation]:
    """Value and ValueURI of an enumeration attribute are a literal of its enumeration."""
    raw = ctx.raw_xml
    tables = _tables_of(ctx)
    if tables is None:
        return
    enumerations: Mapping[str, Any] = tables.data["enumerations"]
    for attribute in _elements_with(raw, "GenericAttribute", "AttributeURI"):
        if attribute.get("Name") is None or attribute.get("Value") is None:
            continue
        owners = _owner_classes(tables, attribute)
        matches = tables.class_attribute(
            owners, attribute.get("Name") or "", attribute.get("AttributeURI") or ""
        )
        types = {
            m["type"]
            for m in matches
            if m.get("implementation") == "generic_attribute_enumeration"
            and m.get("type") in enumerations
        }
        if not types:
            continue
        value = attribute.get("Value") or ""
        value_uri = attribute.get("ValueURI")
        problem: str | None = None
        for enumeration in sorted(types):
            literals = {
                literal["name"]: literal["uri"] for literal in enumerations[enumeration]["literals"]
            }
            if value not in literals:
                problem = f"'{value}' is not a literal of the enumeration {enumeration}"
            elif value_uri is None:
                problem = f"has no ValueURI (the literal '{value}' has the URI '{literals[value]}')"
            elif not same_rdl_address(value_uri, literals[value]):
                problem = (
                    f"has ValueURI '{value_uri}' but the literal '{value}' of {enumeration} "
                    f"has the URI '{literals[value]}'"
                )
            else:
                problem = None
                break
        if problem is not None:
            yield Violation(
                message=f"The enumeration attribute '{attribute.get('Name')}': Value {problem}."
                if problem.startswith("'")
                else f"The enumeration attribute '{attribute.get('Name')}' {problem}.",
                location=_location(raw, attribute),
                evidence={
                    "name": attribute.get("Name") or "",
                    "value": value,
                    "valueURI": value_uri or "",
                    "enumeration": sorted(types)[0],
                },
            )


@register("DEXPI-CONF-019")
def units_belong_to_quantity(ctx: RuleContext) -> Iterator[Violation]:
    """Units and UnitsURI are a literal of the unit enumeration of the attribute's quantity."""
    raw = ctx.raw_xml
    tables = _tables_of(ctx)
    if tables is None:
        return
    type_units: Mapping[str, str] = tables.data["attribute_type_units"]
    unit_tables: Mapping[str, Any] = tables.data["units"]
    for attribute in _elements_with(raw, "GenericAttribute", "AttributeURI"):
        if attribute.get("Name") is None or attribute.get("Units") is None:
            continue
        owners = _owner_classes(tables, attribute)
        matches = tables.class_attribute(
            owners, attribute.get("Name") or "", attribute.get("AttributeURI") or ""
        )
        unit_enumerations = {
            type_units[m["type"]]
            for m in matches
            if m.get("implementation") == "generic_attribute_physical_quantity"
            and m.get("type") in type_units
            and type_units[m["type"]] in unit_tables
        }
        if not unit_enumerations:
            continue
        units = attribute.get("Units") or ""
        units_uri = attribute.get("UnitsURI")
        problem: str | None = None
        for enumeration in sorted(unit_enumerations):
            literals = {
                literal["name"]: literal["uri"] for literal in unit_tables[enumeration]["literals"]
            }
            if units not in literals:
                problem = f"Units '{units}' is not a literal of {enumeration}"
            elif units_uri is not None and not same_rdl_address(units_uri, literals[units]):
                problem = (
                    f"UnitsURI '{units_uri}' is not the URI of the unit '{units}' of "
                    f"{enumeration} ('{literals[units]}')"
                )
            else:
                problem = None  # a missing UnitsURI is DEXPI-CONF-015
                break
        if problem is not None:
            yield Violation(
                message=f"The physical quantity '{attribute.get('Name')}': {problem}.",
                location=_location(raw, attribute),
                evidence={
                    "name": attribute.get("Name") or "",
                    "units": units,
                    "unitsURI": units_uri or "",
                    "unitEnumeration": sorted(unit_enumerations)[0],
                },
            )


@register("DEXPI-CONF-020")
def dexpi_attributes_defined_for_class(ctx: RuleContext) -> Iterator[Violation]:
    """Attributes of a DexpiAttributes group are defined for the owning class or an ancestor.

    The attribute is looked up in the table of the declared version and, if it is not defined
    there, in the table of the other DEXPI version (owning class and attribute both from that
    table); an attribute that neither table defines for the class is reported.
    """
    raw = ctx.raw_xml
    tables = _tables_of(ctx)
    other = _other_tables_of(ctx)
    if tables is None or other is None:
        return
    for group in _elements_with(raw, "GenericAttributes", "Set"):
        if group.get("Set") != "DexpiAttributes":
            continue
        for attribute in group.iterchildren("GenericAttribute"):
            owners = _owner_classes(tables, attribute)
            other_owners = _owner_classes(other, attribute)
            if not owners and not other_owners:
                continue  # the owner is not a class of either table (DEXPI-CONF-016 and -017)
            name = attribute.get("Name") or ""
            uri = attribute.get("AttributeURI") or ""
            if owners and tables.class_attribute(owners, name, uri):
                continue
            if other_owners and other.class_attribute(other_owners, name, uri):
                continue
            shown = owners or other_owners
            graphics = tables.graphics_attribute(name, uri) or other.graphics_attribute(name, uri)
            if graphics:
                if _in_shape_catalogue(attribute):
                    continue  # an attribute of the graphics class Shape on a shape
                yield Violation(
                    message=(
                        f"The attribute '{name}' (AttributeURI '{uri}') belongs to the graphics "
                        f"class {graphics[0]} (the symbol in the shape "
                        "catalogue), not to the class " + " or ".join(sorted(shown)) + "; a DEXPI "
                        "reader looks for it on the shape in the ShapeCatalogue."
                    ),
                    location=_location(raw, attribute),
                    evidence={"name": name, "attributeURI": uri, "class": sorted(shown)[0]},
                )
                continue
            renamed = (tables.attribute_by_model_name(owners, name) if owners else ()) or (
                other.attribute_by_model_name(other_owners, name) if other_owners else ()
            )
            if renamed:
                proteus = renamed[0]
                yield Violation(
                    message=(
                        f"The class {' or '.join(sorted(shown))} has the attribute '{name}', but "
                        "the file writes it under its information-model name. Its Proteus name is "
                        f"'{proteus.get('xml_name')}' (AttributeURI "
                        f"'{proteus.get('attribute_uri')}'); a DEXPI reader looks for that name "
                        "and will not find the value."
                    ),
                    location=_location(raw, attribute),
                    evidence={
                        "name": name,
                        "attributeURI": uri,
                        "class": sorted(shown)[0],
                        "proteusName": str(proteus.get("xml_name")),
                        "proteusAttributeURI": str(proteus.get("attribute_uri")),
                    },
                )
                continue
            yield Violation(
                message=(
                    f"The attribute '{name}' (AttributeURI '{uri}') is not defined for the class "
                    + " or ".join(sorted(shown))
                    + " or its ancestors in the DEXPI "
                    f"{ctx.dexpi_version} class table or in the table of the other DEXPI version."
                ),
                location=_location(raw, attribute),
                evidence={"name": name, "attributeURI": uri, "class": sorted(shown)[0]},
            )


# ------------------------------------------------------------------------------ piping


_SEGMENT_ITEM_TAGS: frozenset[str] = frozenset(
    {"PipeOffPageConnector", "PipingComponent", "PropertyBreak"}
)


@register("DEXPI-CONF-026")
def centerlines_separated_by_item(ctx: RuleContext) -> Iterator[Violation]:
    """Two CenterLines of a segment are separated by at least one segment item."""
    raw = ctx.raw_xml
    for segment in raw.xpath("//PipingNetworkSegment"):
        previous_is_center_line = False
        for child in segment:
            if child.tag == "CenterLine":
                if previous_is_center_line:
                    yield Violation(
                        message=(
                            "This CenterLine follows another CenterLine of the same "
                            "PipingNetworkSegment without a piping network segment item "
                            "(PipeOffPageConnector, PipingComponent or PropertyBreak) between them."
                        ),
                        location=_location(raw, child),
                        evidence={"segment": segment.get("ID") or ""},
                    )
                previous_is_center_line = True
            elif child.tag in _SEGMENT_ITEM_TAGS:
                previous_is_center_line = False


@register("DEXPI-CONF-034")
def segment_without_pipe_and_ends(ctx: RuleContext) -> Iterator[Violation]:
    """A segment holds items but has no CenterLine and no Connection end (a catch-all container).

    Heuristic observation. By spec13 8.19 two successive items of a segment are directly
    connected, so the knowledge graph links the items of such a segment in document order; the
    finding warns that these links are only what the file states (user decision of 2026-10-17). A
    segment with one item is reported too, with its own message: it still describes no piping
    (spec13 8.54.1 and 8.54.3), but no document-order link exists.
    """
    raw = ctx.raw_xml
    for segment in raw.xpath("//PipingNetworkSegment"):
        if _in_shape_catalogue(segment):
            continue
        items = [child for child in segment if child.tag in _SEGMENT_ITEM_TAGS]
        if not items or any(child.tag == "CenterLine" for child in segment):
            continue
        if any(
            (connection.get("FromID") or connection.get("ToID"))
            for connection in segment
            if connection.tag == "Connection"
        ):
            continue
        links = len(items) - 1
        if len(items) == 1:
            # One item: no document-order link exists, so there is no link to distrust; the
            # segment still describes no piping (spec13 8.54.1 and 8.54.3) and the item is in no
            # pipe.
            message = (
                "The PipingNetworkSegment holds 1 piping item but has no CenterLine and no "
                "Connection end, so the item is not placed in any pipe. With no other item in the "
                "segment, the knowledge graph has no connected-to link for it from this segment; "
                "the file does not say where the item sits in the piping."
            )
        else:
            message = (
                f"The PipingNetworkSegment holds {len(items)} piping items but has no "
                "CenterLine and no Connection end, so its items are not placed in any pipe. The "
                f"knowledge graph links them in document order ({links} connected-to link(s)), "
                "as the specification reads successive items of a segment (spec13 8.19); these "
                "links should not be trusted."
            )
        yield Violation(
            message=message,
            location=_location(raw, segment),
            evidence={
                "segment": segment.get("ID") or "",
                "itemCount": len(items),
                "connectedToLinks": links,
            },
        )


#: The elements on which a drawn segment end counts as attached: their own drawn box.
_ATTACHMENT_TAGS: tuple[str, ...] = (
    "Equipment",
    "Nozzle",
    "PipingComponent",
    "PipeOffPageConnector",
)

Point = tuple[float, float]


def _has_connection_end(segment: XmlElement) -> bool:
    """Whether a segment has a Connection child with a non-empty FromID or ToID."""
    return any(
        (child.get("FromID") or child.get("ToID")) for child in segment if child.tag == "Connection"
    )


def _inside(point: Point, box: Box, tolerance: float) -> bool:
    x, y = point
    return (
        box.min_x - tolerance <= x <= box.max_x + tolerance
        and box.min_y - tolerance <= y <= box.max_y + tolerance
    )


class _DrawnEnds:
    """What a drawn segment end can touch in one drawing, read once per file (DEXPI-CONF-036)."""

    def __init__(self, drawing: DrawingModel, line_segments: dict[str, str]) -> None:
        tags = {located.element_id: located.tag for located in drawing.elements}
        #: The centre lines of each element, as point lists in document order. A centre line with
        #: an ID of its own is the owner of its points in the drawing; its points are
        #: filed under the segment that holds it (``line_segments``: centre line ID to segment ID).
        self.center_lines: dict[str, list[tuple[Point, ...]]] = defaultdict(list)
        for item in drawing.items:
            primitive = item.primitive
            if primitive is not None and primitive.source == "CenterLine" and item.owner:
                owner = line_segments.get(item.owner, item.owner)
                self.center_lines[owner].append(primitive.points)
        #: The own boxes of the elements a segment end may be attached to, in document order.
        self.boxes: list[tuple[str, str, Box]] = [
            (located.element_id, located.tag, located.box)
            for located in drawing.elements
            if located.tag in _ATTACHMENT_TAGS and located.how == "own" and located.box is not None
        ]
        #: The ends of every centre line of every piping network segment.
        self.segment_ends: list[tuple[str, Point]] = [
            (owner, end)
            for owner, lines in self.center_lines.items()
            if tags.get(owner) == "PipingNetworkSegment"
            for line in lines
            for end in (line[0], line[-1])
        ]

    def touched(self, point: Point, own_ids: set[str], tolerance: float) -> tuple[str, str] | None:
        """The element (identifier, class) that ``point`` lies on, other than the segment's own.

        Of several boxes the smallest wins (a nozzle on the edge of its equipment), the first in
        document order on a tie; a segment end counts only when no box is touched.
        """
        best: tuple[float, str, str] | None = None
        for element_id, tag, box in self.boxes:
            if element_id in own_ids or not _inside(point, box, tolerance):
                continue
            area = box.width * box.height
            if best is None or area < best[0]:
                best = (area, element_id, tag)
        if best is not None:
            return best[1], best[2]
        for owner, end in self.segment_ends:
            if owner not in own_ids and hypot(point[0] - end[0], point[1] - end[1]) <= tolerance:
                return owner, "PipingNetworkSegment"
        return None


@register("DEXPI-CONF-036")
def segment_drawn_attached_without_connection(ctx: RuleContext) -> Iterator[Violation]:
    """A drawn segment without any Connection end has a drawn end that lies on another element.

    Heuristic observation (user decision of 2026-10-20). FromID and ToID are 0..1
    (spec13 8.54.26 to 8.54.29), so a segment may name no end; but when the drawing shows an end
    of its centre line on a nozzle, a piping component, an equipment, an off-page connector or the
    end of another segment, the file has the attachment in its graphics and not in its model.
    The drawing is read by the drawing view's own reader (``RawXmlAccess.drawing``), so the boxes
    are the ones the drawing view shows. Without graphics, or when no end touches anything, the
    rule is silent.
    """
    raw = ctx.raw_xml
    candidates = [
        segment
        for segment in raw.xpath("//PipingNetworkSegment")
        if segment.get("ID")
        and not _in_shape_catalogue(segment)
        and any(child.tag == "CenterLine" for child in segment)
        and not _has_connection_end(segment)
    ]
    if not candidates:
        return
    drawing = raw.drawing()
    if not drawing.has_graphics:
        return
    sheet = drawing.sheet.box
    share = ctx.params["tolerance_share"]
    if isinstance(share, bool) or not isinstance(share, int | float):
        raise TypeError(f"expected a number, got {share!r}")
    tolerance = float(share) * hypot(sheet.width, sheet.height)
    line_segments: dict[str, str] = {
        line_id: holder_id
        for holder in raw.xpath("//PipingNetworkSegment")
        if (holder_id := holder.get("ID"))
        for line in holder
        if line.tag == "CenterLine" and (line_id := line.get("ID"))
    }
    ends = _DrawnEnds(drawing, line_segments)
    for segment in candidates:
        segment_id: str = segment.get("ID") or ""
        lines = ends.center_lines.get(segment_id)
        if not lines:
            continue  # no centre line with at least two points: nothing is drawn
        own_ids: set[str] = {
            element_id
            for element in segment.iter()
            if isinstance(element.tag, str) and (element_id := element.get("ID"))
        }
        evidence: Evidence = {"segment": segment_id}
        touched: list[str] = []
        for name, point in (("start", lines[0][0]), ("end", lines[-1][-1])):
            found = ends.touched(point, own_ids, tolerance)
            evidence[f"{name}Touches"] = found[0] if found else ""
            evidence[f"{name}TouchesClass"] = found[1] if found else ""
            if found:
                touched.append(f"its drawn {name} lies on {found[1]} '{found[0]}'")
        if not touched:
            continue
        yield Violation(
            message=(
                "The PipingNetworkSegment has a drawn centre line but no Connection with a FromID "
                f"or ToID, although {' and '.join(touched)}. The drawing shows the segment "
                "attached; the model does not say what it is connected to."
            ),
            location=_location(raw, segment),
            evidence=evidence,
        )


# ------------------------------------------------------------------------------ graphics


#: The drawing primitives of the Proteus graphics; a catalogue entry with none of them below it
#: draws nothing.
_PRIMITIVE_TAGS: frozenset[str] = frozenset(
    {
        "PolyLine",
        "Line",
        "Circle",
        "Ellipse",
        "TrimmedCurve",
        "Shape",
        "Text",
        "BsplineCurve",
        "CompositeCurve",
    }
)


@register("DEXPI-CONF-037")
def catalogue_entry_without_geometry(ctx: RuleContext) -> Iterator[Violation]:
    """A shape-catalogue entry that placed elements use has no drawing primitive.

    Heuristic observation (user decision of 2026-10-20). A placed element is drawn by
    the primitives of the catalogue entry its ``ComponentName`` names (research note
    ``docs/research/proteus-graphics.md`` section 2.4); an entry without any primitive makes every
    element that uses it invisible. A name resolves to the first entry with that name, as in the
    drawing view, so only that entry is judged.

    Only a placed element without a drawing primitive of its own is invisible: an
    element that carries its own lines or texts is drawn by them. The test is the drawing view's
    (``RawXmlAccess.draws_itself``). An entry is reported only when at least one placed
    element using it draws nothing; the evidence counts both kinds of user.
    """
    raw = ctx.raw_xml
    first: dict[str, XmlElement] = {}
    for catalogue in raw.xpath("//ShapeCatalogue"):
        for entry in catalogue:
            name = entry.get("ComponentName") if isinstance(entry.tag, str) else None
            if name and name not in first:
                first[name] = entry
    empty = {
        name: entry
        for name, entry in first.items()
        if not any(
            isinstance(below.tag, str) and below.tag in _PRIMITIVE_TAGS for below in entry.iter()
        )
    }
    if not empty:
        return
    invisible: dict[str, int] = defaultdict(int)
    self_drawn: dict[str, int] = defaultdict(int)
    for element in raw.with_attribute("ComponentName"):
        name = element.get("ComponentName")
        if (
            name in empty
            and any(child.tag == "Position" for child in element)
            and not _in_shape_catalogue(element)
        ):
            if raw.draws_itself(element):
                self_drawn[name] += 1
            else:
                invisible[name] += 1
    for name, entry in empty.items():
        count = invisible.get(name, 0)
        if not count:
            continue
        drawn = self_drawn.get(name, 0)
        also = (
            f" ({drawn} other placed element(s) using it draw their own lines or texts)"
            if drawn
            else ""
        )
        yield Violation(
            message=(
                f"The shape-catalogue entry '{name}' ({entry.tag}) has no drawing primitive, and "
                f"{count} placed element(s) use it by ComponentName without a drawing primitive "
                f"of their own; they are invisible on the drawing{also}."
            ),
            location=_location(raw, entry),
            evidence={
                "componentName": name,
                "entryClass": entry.tag,
                "invisibleElements": count,
                "selfDrawnElements": drawn,
            },
        )


@register("DEXPI-CONF-027")
def node_omitted_with_several_process_nodes(ctx: RuleContext) -> Iterator[Violation]:
    """FromNode or ToNode is given when the item has more than one process node.

    Only the Connection of a piping network segment is checked: the specification defines
    FromNode and ToNode there (spec13 8.54.26 to 8.54.29); a signal line's ends are its logical
    start and end (9.26 to 9.28), so its drawn Connection is skipped (user decision of
    2026-10-17).
    """
    raw = ctx.raw_xml
    items: dict[str, XmlElement] = {}
    for element in raw.with_attribute("ID"):
        items.setdefault(element.get("ID") or "", element)
    for connection in raw.xpath("//Connection"):
        parent = connection.getparent()
        if parent is None or parent.tag != "PipingNetworkSegment":
            continue  # a signal line's drawn Connection, or a Connection elsewhere
        for id_name, node_name in (("FromID", "FromNode"), ("ToID", "ToNode")):
            item_id = connection.get(id_name)
            if item_id is None or connection.get(node_name) is not None:
                continue
            item = items.get(item_id)
            if item is None:
                continue
            process_nodes = item.xpath("ConnectionPoints/Node[@Type='process']")
            if len(process_nodes) > 1:
                yield Violation(
                    message=(
                        f"Connection@{node_name} is omitted although the item '{item_id}' has "
                        f"{len(process_nodes)} process nodes."
                    ),
                    location=_location(raw, connection),
                    evidence={
                        "attribute": node_name,
                        "itemId": item_id,
                        "processNodes": len(process_nodes),
                    },
                )
