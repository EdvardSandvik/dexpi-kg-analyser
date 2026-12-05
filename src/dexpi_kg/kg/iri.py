"""Instance identifiers (IRIs) of the knowledge graph (decision record 0005, sections 1 and 4).

An Internationalized Resource Identifier (IRI) of a node is
``{base}id/n`` + 26 characters, and of an edge ``{base}id/e`` + 26 characters. The 26 characters are
the first 130 bits of a SHA-256 digest in the lower-case base32 alphabet of RFC 4648 section 6,
without padding. The digest input is UTF-8 text whose fields are separated by U+001F:

- node: ``dexpi-kg-id-1``, ``node``, document key, element key;
- edge: ``dexpi-kg-id-1``, ``edge``, document key, relationship type, source key, target key and,
  only for ``ASSOCIATED_WITH``, the discriminator (the key of the ``<Association>`` element). For an
  undirected type the two keys are sorted first, so both orientations give one IRI;
- run record (dataset, build, agent): ``dexpi-kg-id-1``, ``run``, record name, then the sorted
  document keys of the run (decision record 0005, section 3, last row).

Nothing in an IRI depends on the clock, the machine, absolute paths or Python's ``hash()``.
"""

from __future__ import annotations

import base64
import hashlib
import re
from collections.abc import Iterable

DERIVATION_SCHEME = "dexpi-kg-id-1"
SEPARATOR = "\x1f"
LOCAL_PART = re.compile(r"^[ne][a-z2-7]{26}$")


def _hash(*fields: str) -> str:
    # The first 26 characters carry 130 bits: they depend only on the first 17 bytes (136 bits).
    digest = hashlib.sha256(SEPARATOR.join(fields).encode("utf-8")).digest()
    return base64.b32encode(digest[:17]).decode("ascii")[:26].lower()


def node_iri(base: str, document_key: str, element_key: str) -> str:
    """The IRI of the node for one element of one document."""
    return f"{base}id/n{_hash(DERIVATION_SCHEME, 'node', document_key, element_key)}"


def edge_iri(
    base: str,
    document_key: str,
    relationship_type: str,
    source_key: str,
    target_key: str,
    *,
    directed: bool = True,
    discriminator: str | None = None,
) -> str:
    """The IRI of an edge; undirected types sort the endpoint keys first."""
    first, second = (source_key, target_key)
    if not directed and second < first:
        first, second = second, first
    fields = [DERIVATION_SCHEME, "edge", document_key, relationship_type, first, second]
    if discriminator is not None:
        fields.append(discriminator)
    return f"{base}id/e{_hash(*fields)}"


def run_record_iri(base: str, record: str, document_keys: Iterable[str]) -> str:
    """The IRI of a run-level record (``dataset``, ``build`` or ``agent``) of a set of documents."""
    return f"{base}id/n{_hash(DERIVATION_SCHEME, 'run', record, *sorted(document_keys))}"


def is_minted_iri(iri: str, base: str) -> bool:
    """Whether ``iri`` has the form of an instance IRI minted under ``base``."""
    prefix = f"{base}id/"
    return iri.startswith(prefix) and LOCAL_PART.match(iri[len(prefix) :]) is not None
