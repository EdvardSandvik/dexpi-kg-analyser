"""The knowledge graph schema: ``kg_schema.yaml``, its typed loader, checks and documentation.

``load_schema()`` returns the packaged schema after the integrity checks; ``check_naming()`` runs
the naming rules of decision record 0006; ``python -m dexpi_kg.schema.docgen`` regenerates
``docs/kg-schema.md``.
"""

from dexpi_kg.schema.loader import (
    SchemaError,
    check_integrity,
    load_schema,
    parse_schema,
    parse_schema_text,
    read_schema_text,
)
from dexpi_kg.schema.naming import check_naming, from_rdf_name, name_matches, to_rdf_name
from dexpi_kg.schema.types import (
    ClassDef,
    Conventions,
    PropertyDef,
    RelationshipDef,
    Schema,
)

__all__ = [
    "ClassDef",
    "Conventions",
    "PropertyDef",
    "RelationshipDef",
    "Schema",
    "SchemaError",
    "check_integrity",
    "check_naming",
    "from_rdf_name",
    "load_schema",
    "name_matches",
    "parse_schema",
    "parse_schema_text",
    "read_schema_text",
    "to_rdf_name",
]
