"""Options shared by the knowledge graph exporters (architecture decision record 0009)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypeAlias

from dexpi_kg.schema import Schema

KgSchema: TypeAlias = Schema
"""The knowledge graph schema type, under the name the exporter interface uses."""

DEFAULT_BASE_IRI = "https://w3id.org/dexpi-kg/"


@dataclass(frozen=True, slots=True, kw_only=True)
class ExportOptions:
    """What the exporters need beyond the graph and the schema.

    ``base_iri`` is the base namespace of decision record 0005 (term IRIs are ``{base}def/...``
    and run records ``{base}id/...``). ``data_license`` is written only when the user configured
    it (``export.dataLicense``). ``include_timestamp`` switches the one ``buildTimestamp`` of a
    run on or off in every format (decision record 0007, section 2).
    """

    base_iri: str = DEFAULT_BASE_IRI
    data_license: str | None = None
    include_timestamp: bool = True

    @property
    def base(self) -> str:
        """The base IRI with exactly one trailing slash."""
        return self.base_iri.rstrip("/") + "/"

    @property
    def term_namespace(self) -> str:
        """The namespace of schema terms, ``{base}def/``."""
        return f"{self.base}def/"

    @property
    def instance_namespace(self) -> str:
        """The namespace of instances, ``{base}id/``."""
        return f"{self.base}id/"
