"""Mapping coverage and the raw XML view that a Proteus reader returns (FR-ING-011).

``ReadResult.mapping_coverage`` holds only the unmapped element names, as the model documents it.
The fuller report, with the mapped, graphics and out-of-scope buckets, is :class:`MappingCoverage`
on :class:`RawXmlView` (``ReadResult.raw_xml``); use :func:`coverage_of` to reach it.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING

from lxml import etree

from dexpi_kg.model.read_result import ReadResult
from dexpi_kg.readers.elementlines import ElementLines

if TYPE_CHECKING:
    from dexpi_kg.readers.dexpi_xml.classes import ClassModel


def _frozen(counts: Mapping[str, int]) -> Mapping[str, int]:
    return MappingProxyType(dict(sorted(counts.items())))


@dataclass(frozen=True, slots=True, kw_only=True)
class MappingCoverage:
    """Element counts per bucket; every element of the file is in exactly one bucket.

    - ``mapped``: elements that became an entity or that the reader consumed as part of one
      (generic attributes, associations, connection points, the header);
    - ``graphics``: graphics elements (``readers/proteus/graphics.py``);
    - ``out_of_scope``: elements below an out-of-scope element, per schema entry name, with the
      out-of-scope element itself (for example ``shapeCatalogue``);
    - ``unmapped``: everything else, per element name.
    """

    mapped: Mapping[str, int] = field(default_factory=dict)
    graphics: Mapping[str, int] = field(default_factory=dict)
    out_of_scope: Mapping[str, int] = field(default_factory=dict)
    unmapped: Mapping[str, int] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for name in ("mapped", "graphics", "out_of_scope", "unmapped"):
            object.__setattr__(self, name, _frozen(getattr(self, name)))

    @property
    def total(self) -> int:
        """The number of elements in all four buckets."""
        return sum(sum(bucket.values()) for bucket in self.buckets())

    def buckets(self) -> tuple[Mapping[str, int], ...]:
        """The four buckets in the order mapped, graphics, out of scope, unmapped."""
        return (self.mapped, self.graphics, self.out_of_scope, self.unmapped)

    def summary(self) -> dict[str, int]:
        """The four bucket totals, for reports."""
        return {
            "mapped": sum(self.mapped.values()),
            "graphics": sum(self.graphics.values()),
            "outOfScope": sum(self.out_of_scope.values()),
            "unmapped": sum(self.unmapped.values()),
        }


@dataclass(frozen=True, slots=True, kw_only=True, eq=False)
class RawXmlView:
    """The raw XML for the category A rules: the parsed tree, an ID index and the coverage.

    ``id_index`` maps each ``ID`` value of a mapped or structural element to its elements in
    document order, so that duplicates are visible. ``lines`` gives the exact line of every
    element (the first line of its start tag); ``None`` means the parser's lines.
    ``class_model`` is the DEXPI XML class model of the file, with the classes of the extension
    models it imports (decision record 0003, amendments R-17 and of 2026-12-22); ``None`` for a
    Proteus file, whose rules read the 1.x class tables. ``prefixes`` maps the ``Import`` prefixes
    of a DEXPI XML file to the models they name (``C`` -> ``Core``, decision record 0003, R-17b),
    as the reader read them; empty for a Proteus file.
    """

    tree: etree._ElementTree
    id_index: Mapping[str, tuple[etree._Element, ...]]
    coverage: MappingCoverage
    lines: ElementLines | None = None
    class_model: ClassModel | None = None
    prefixes: Mapping[str, str] = field(default_factory=dict)


def coverage_of(result: ReadResult) -> MappingCoverage | None:
    """The full mapping coverage of a read result, or ``None`` when the file had no model."""
    view = result.raw_xml
    return view.coverage if isinstance(view, RawXmlView) else None
