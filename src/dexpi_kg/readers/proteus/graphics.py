"""The graphics elements of the Proteus XML schemas.

Graphics elements describe how a drawing looks, not what the plant contains. The reader counts
them in a separate graphics bucket of the mapping coverage, never as unmapped elements.

Source: the global element declarations of the three Proteus schema files (4.1, 4.1.1 release
candidate 1 and 4.2; ``ProteusPIDSchema 4.1.xsd``, ``ProteusPIDSchema 4.1.1 release candidate
1.xsd`` and ``ProteusPIDSchema 4.2.xsd``, ProteusXML repository commit
``d00e5b55f6720aa7b47501c61fd62675c4538a8d``). The list is taken from the schemas, which are
complete, and not from the specification tables, whose graphics section is marked incomplete.
``tests/readers/test_reader_profiles.py`` checks that every name below is declared in a cached
schema and that no name here is also mapped to a plant entity.

What is not on the list although it looks technical: ``History``, ``Identifier``, ``Transaction``
and ``Remark`` (administrative), the plant-data elements of ``PlantItem`` such as
``NominalDiameter`` or ``Description`` (not graphics), and ``Note`` (a DEXPI conceptual object in
1.4). Those are counted as unmapped elements.
"""

from __future__ import annotations

#: Position and extent of a drawing element.
PLACEMENT_ELEMENTS = frozenset(
    {"Presentation", "Extent", "Min", "Max", "Position", "Location", "Axis", "Reference", "Scale"}
)
#: Geometry: coordinates, curves (the ``Curve`` substitution group) and their parts.
CURVE_ELEMENTS = frozenset(
    {
        "Coordinate",
        "Curve",
        "BsplineCurve",
        "Circle",
        "CompositeCurve",
        "Ellipse",
        "Line",
        "PolyLine",
        "Shape",
        "TrimmedCurve",
        "ControlPoints",
        "ControlPointArray",
        "ControlPointWeight",
        "Knot",
        "Knots",
        "KnotsU",
        "KnotsV",
        "KnotMultiplicities",
        "KnotMultiplicitiesU",
        "KnotMultiplicitiesV",
        "Multiplicity",
        "Weights",
        "WeightsData",
    }
)
#: Surfaces (the ``Surface`` substitution group) and their boundaries.
SURFACE_ELEMENTS = frozenset(
    {"Surface", "BsplineSurface", "CurveBoundedSurface", "Plane", "OuterBoundary", "InnerBoundary"}
)
#: Text on a drawing and the format that links it to object attributes.
TEXT_ELEMENTS = frozenset(
    {"Text", "String", "TextStringFormatSpecification", "ObjectAttributesReference"}
)
#: Annotation items that only draw something (symbols, labels, arrows, the drawing border).
ANNOTATION_ELEMENTS = frozenset(
    {
        "Label",
        "Symbol",
        "InsulationSymbol",
        "PipeConnectorSymbol",
        "PipeFlowArrow",
        "PipeSlopeSymbol",
        "ScopeBubble",
        "SignalConnectorSymbol",
        "CrossPageConnection",
        "LinkedPersistentID",
        "DrawingBorder",
    }
)

#: Every graphics element name.
GRAPHICS_ELEMENTS: frozenset[str] = (
    PLACEMENT_ELEMENTS | CURVE_ELEMENTS | SURFACE_ELEMENTS | TEXT_ELEMENTS | ANNOTATION_ELEMENTS
)

#: ``(parent tag, tag)`` pairs that are graphics only in this place. The ``CenterLine`` of a
#: segment is a pipe (a plant entity); the ``CenterLine`` of an ``InformationFlow`` is the line
#: geometry of a signal line.
CONTEXT_GRAPHICS: frozenset[tuple[str, str]] = frozenset({("InformationFlow", "CenterLine")})


def is_graphics(tag: str, parent_tag: str | None) -> bool:
    """Whether an element counts in the graphics bucket."""
    return tag in GRAPHICS_ELEMENTS or (parent_tag, tag) in CONTEXT_GRAPHICS
