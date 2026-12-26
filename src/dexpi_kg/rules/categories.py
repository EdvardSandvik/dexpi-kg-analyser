"""The names of the finding categories, read from the rule catalogue.

``rules/catalogue.yaml`` holds the one list of names (``category_names``, next to ``id_scheme``):
the four rule categories A, C, D and E and the engine categories ``parse`` and ``internal``. The
HyperText Markup Language (HTML) report and the generated rule documentation
(``scripts/gen_rule_docs.py``) both show a category with :func:`category_label`, so the two cannot
drift apart. The functions take the parsed catalogue, so that the documentation generator can pass
the catalogue it reads itself; without one they use the packaged catalogue.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from dexpi_kg.config.catalogue import load_catalogue


def category_names(catalogue: Mapping[str, Any] | None = None) -> Mapping[str, str]:
    """The ``category_names`` of the catalogue: category key to name."""
    data = load_catalogue() if catalogue is None else catalogue
    names: Mapping[str, str] = data["category_names"]
    return names


def category_label(key: str, catalogue: Mapping[str, Any] | None = None) -> str:
    """The category with its name, for example ``A: DEXPI conformance (DEXPI-CONF)``.

    A rule category adds its rule identifier prefix in brackets; ``parse`` and ``internal`` have
    none (``parse: reading the file``). ``own`` is no catalogue category: it marks the findings of a
    user's own rule file (decision record 0015).
    """
    if key == "own":
        return "own: rules from your own rule file"
    data = load_catalogue() if catalogue is None else catalogue
    name = category_names(data)[key]
    prefix = data["id_scheme"].get(key)
    return f"{key}: {name} ({prefix})" if prefix else f"{key}: {name}"
