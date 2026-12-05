"""Deterministic JSON dump of a canonical model for debugging and golden tests (FR-MOD-004).

Keys are camel case (decision record 0006: keys of the project's own JSON follow the property
style) and sorted; lists keep the model's order (document order); every record carries ``kind``,
its class name; element provenance omits the document, which is written once at the top. No
memory address, object identity or set order enters the output.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import fields, is_dataclass

from dexpi_kg.model.canonical import CanonicalModel
from dexpi_kg.model.entities import GenericAttribute
from dexpi_kg.model.keys import ElementKey
from dexpi_kg.model.provenance import DocumentProvenance, ElementProvenance

DUMP_FORMAT_VERSION = 1


def camel_case(snake: str) -> str:
    """``dexpi_class_uri`` -> ``dexpiClassUri``."""
    head, *rest = snake.split("_")
    return head + "".join(word[:1].upper() + word[1:] for word in rest)


def to_json_value(value: object) -> object:
    """Convert a model value into plain JSON data."""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, ElementKey):
        return value.value
    if isinstance(value, GenericAttribute):
        return value.to_json_object()
    if isinstance(value, ElementProvenance):
        return {
            "xpath": value.xpath,
            "elementId": value.element_id,
            "line": value.line,
            "elementType": value.element_type,
        }
    if isinstance(value, DocumentProvenance) or (
        is_dataclass(value) and not isinstance(value, type)
    ):
        result: dict[str, object] = {"kind": type(value).__name__}
        for item in fields(value):
            if item.name.startswith("_"):
                continue
            result[camel_case(item.name)] = to_json_value(getattr(value, item.name))
        return result
    if isinstance(value, (tuple, list)):
        return [to_json_value(item) for item in value]
    if isinstance(value, Mapping):
        return {str(key): to_json_value(item) for key, item in value.items()}
    raise TypeError(f"cannot dump a value of type {type(value).__name__}")


def model_to_json_data(model: CanonicalModel) -> dict[str, object]:
    """The dump as plain JSON data."""
    return {
        "dumpFormatVersion": DUMP_FORMAT_VERSION,
        "document": to_json_value(model.document),
        "dexpiModel": to_json_value(model.dexpi_model),
        "entities": [to_json_value(entity) for entity in model.entities],
        "inferredRelationships": [to_json_value(r) for r in model.inferred_relationships],
    }


def dump_model(model: CanonicalModel) -> str:
    """The dump as text: sorted keys, two-space indentation, UTF-8 characters, final newline."""
    text = json.dumps(
        model_to_json_data(model),
        sort_keys=True,
        indent=2,
        separators=(",", ": "),
        ensure_ascii=False,
    )
    return text + "\n"
