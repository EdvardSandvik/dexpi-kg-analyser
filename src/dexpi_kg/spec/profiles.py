"""What a rule may assume of a DEXPI version family: the rule-side version profiles.

Rules never sniff the version (decision record 0003, "Rules and versions"). A rule that depends on
the version reads the label of the file (``SourceDocument.dexpiVersion``, in ``RuleContext``) and
asks this registry. A profile is data only: the serialisation the raw XML view has, the class
tables to consult and how the file names the few things that a rule message quotes.

The ``2.0`` family (DEXPI 2.0 and 2.0.1, DEXPI XML) has no class tables of its own in this package.
Its P&ID content is that of the P&ID Specification 1.4 ("DEXPI 2.0 includes P&ID Specification 1.4
and Process Specification", dexpiorg-specs; spec digest section 4 item 2), so the rules that look a
class up read the 1.4 tables first and the 1.3 tables second. The one class that 2.0.1 adds to the
P&ID part and that the 1.4 tables lack, ``ProcessSafetyFunction``, is looked up as the class it
specialises (spec201 changelog, digest section 4 item 5). No other class is renamed: the 1.4 tables
already hold ``MeasuringSystem`` and the refined nozzles ``ProcessNozzle``, ``AccessNozzle`` and
``InstrumentNozzle``. The audit of the rules is in ``rules/README.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

__all__ = [
    "PROTEUS_VERSIONS",
    "TABLE_VERSIONS",
    "VersionProfile",
    "has_class_tables",
    "table_versions",
    "version_profile",
]

#: The version families with class tables in this package (``dexpi_1_3.yaml``, ``dexpi_1_4.yaml``).
TABLE_VERSIONS: tuple[str, ...] = ("1.3", "1.4")
#: The version families serialised as Proteus XML (the raw-XML and XSD rules are written for these).
PROTEUS_VERSIONS: tuple[str, ...] = ("1.3", "1.4")


@dataclass(frozen=True, slots=True, kw_only=True)
class VersionProfile:
    """The rule-side facts of one DEXPI version family.

    ``proteus`` says whether the raw XML view is Proteus XML (only then may a raw-XML or XSD rule
    run). ``class_tables`` lists the class tables to consult, the closest first. ``table_class``
    maps a class of the family that the tables lack to the table class it specialises.
    ``connection_node_types`` says whether a connection node carries the Proteus ``Type``
    (``process`` or ``signal``); DEXPI 2.0 has piping nodes only. ``connection_end_terms`` are the
    names of a segment's source and target item in the file; ``originating_system`` names the
    element and the attributes that state the exporting tool.
    """

    label: str
    proteus: bool
    class_tables: tuple[str, ...]
    table_class: Mapping[str, str] = field(default_factory=dict)
    connection_node_types: bool = True
    connection_end_terms: tuple[str, str] = ("FromID", "ToID")
    originating_system: tuple[str, str, str] = (
        "PlantInformation",
        "OriginatingSystemVendor",
        "OriginatingSystemVersion",
    )

    def table_class_name(self, dexpi_class: str) -> str:
        """The class of the tables under which ``dexpi_class`` is looked up."""
        return self.table_class.get(dexpi_class, dexpi_class)


_PROFILES: Mapping[str, VersionProfile] = MappingProxyType(
    {
        "1.3": VersionProfile(label="1.3", proteus=True, class_tables=("1.3", "1.4")),
        "1.4": VersionProfile(label="1.4", proteus=True, class_tables=("1.4", "1.3")),
        "2.0": VersionProfile(
            label="2.0",
            proteus=False,
            class_tables=("1.4", "1.3"),
            table_class=MappingProxyType(
                {"ProcessSafetyFunction": "ProcessInstrumentationFunction"}
            ),
            connection_node_types=False,
            connection_end_terms=("SourceItem", "TargetItem"),
            originating_system=(
                "EngineeringModel",
                "OriginatingSystemVendorName",
                "OriginatingSystemVersion",
            ),
        ),
    }
)

#: The profile of a file whose version is not known: both tables, the 1.x terms.
_UNKNOWN = VersionProfile(label="", proteus=False, class_tables=("1.3", "1.4"))


def version_profile(version: str | None) -> VersionProfile:
    """The profile of a version label; an unknown or absent label gets a neutral profile."""
    if version is None:
        return _UNKNOWN
    return _PROFILES.get(version, _UNKNOWN)


def has_class_tables(version: str | None) -> bool:
    """Whether the package has class tables of exactly this version family."""
    return version in TABLE_VERSIONS


def table_versions(version: str | None) -> tuple[str, ...]:
    """The class tables to consult for a file of ``version``, the closest first."""
    return version_profile(version).class_tables
