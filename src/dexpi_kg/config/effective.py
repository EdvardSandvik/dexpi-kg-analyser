"""Rule selection, the effective configuration and its hash (requirement FR-CFG-006).

The effective configuration is the merged configuration after the path redaction of decision record
0009, section 1, rule 4: a path below the input root is written relative to it, any other path as
``<external>``. The hash is computed over this redacted form, so it does not depend on the machine.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dexpi_kg.config.catalogue import catalogue_rules
from dexpi_kg.config.model import DEFAULT_GRAPH_NODE_LIMIT, Configuration, ParameterValue

EXTERNAL_PATH = "<external>"


def rule_enabled(rule: Mapping[str, Any], config: Configuration) -> bool:
    """Whether a catalogue rule is selected (decision record 0011, section 4).

    A rule of the user's own file is on unless the file switches it off, under every pack.
    Precedence for the others, most specific first: the per-rule override, then the disabled
    categories and kinds, then the pack, then ``enabled_by_default``.
    """
    override = config.rules.overrides.get(rule["id"])
    if override is not None and override.enabled is not None:
        return override.enabled
    if rule["category"] == "own":
        return bool(rule["enabled_by_default"])
    if rule["category"] in config.rules.disable_categories:
        return False
    if rule["kind"] in config.rules.disable_kinds:
        return False
    pack = config.rules.pack
    if pack == "full":
        return True
    if pack == "default":
        return bool(rule["enabled_by_default"])
    if not rule["enabled_by_default"]:
        return False
    if pack == "conformance":
        return bool(rule["category"] == "A")
    if pack == "kg-quality":
        return bool(rule["category"] in ("C", "D"))
    return bool(rule["kind"] == "standard")  # pack "minimal"


def enabled_rule_ids(config: Configuration) -> tuple[str, ...]:
    """The identifiers of the selected rules, in catalogue order."""
    return tuple(rule["id"] for rule in catalogue_rules() if rule_enabled(rule, config))


def redact_path(path: Path, root: Path) -> str:
    """``path`` relative to ``root`` with ``/`` separators, or ``<external>``."""
    try:
        relative = path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return EXTERNAL_PATH
    return relative


def _json_value(value: ParameterValue) -> object:
    return list(value) if isinstance(value, tuple) else value


def effective_configuration(
    config: Configuration,
    input_root: Path,
    *,
    known_causes_sha256: str | None = None,
    own_rules: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """The effective configuration as JSON data with camel-case keys and redacted paths.

    The ``causes`` table is written only when a known-causes file is set, with its redacted path
    and ``known_causes_sha256``, the SHA-256 of its bytes, so that the default hash stays the same
    and a changed file changes the hash. ``own_rules`` describes the user's rule file and is
    written as ``rules.ownRules``, likewise only when there is one.
    """
    resolved: dict[str, dict[str, object]] = {}
    for rule in catalogue_rules():
        if not rule.get("parameters") or not rule_enabled(rule, config):
            continue
        chosen = config.rules.parameters.get(rule["id"], {})
        values: dict[str, object] = {}
        for parameter in rule["parameters"]:
            value = chosen.get(parameter["name"], parameter["default"])
            if value is not None:
                values[parameter["name"]] = (
                    list(value) if isinstance(value, (tuple, list)) else _json_value(value)
                )
        resolved[rule["id"]] = values
    rules: dict[str, Any] = {
        "pack": config.rules.pack,
        "disableCategories": list(config.rules.disable_categories),
        "disableKinds": list(config.rules.disable_kinds),
        "overrides": {
            rule_id: {
                key: value
                for key, value in (("enabled", o.enabled), ("severity", o.severity))
                if value is not None
            }
            for rule_id, o in sorted(config.rules.overrides.items())
        },
        "parameters": resolved,
    }
    if own_rules is not None:
        rules["ownRules"] = dict(own_rules)
    xsd: dict[str, Any] = {
        "paths": {
            version: redact_path(path, input_root)
            for version, path in sorted(config.xsd.paths.items())
        }
    }
    if config.xsd.directory is not None:
        xsd["dir"] = redact_path(config.xsd.directory, input_root)
    output: dict[str, Any] = {
        "combined": config.output.combined,
        "timestamp": config.output.timestamp,
    }
    if config.output.fail_on is not None:
        output["failOn"] = config.output.fail_on
    if config.output.graph_node_limit != DEFAULT_GRAPH_NODE_LIMIT:
        output["graphNodeLimit"] = config.output.graph_node_limit
    if not config.output.drawing:  # only when off, so that the default hash stays the same
        output["drawing"] = False
    if not config.output.source:  # likewise
        output["source"] = False
    export: dict[str, Any] = {}
    if config.export.data_license is not None:
        export["dataLicense"] = config.export.data_license
    limits: dict[str, Any] = {
        "maxFileBytes": config.limits.max_file_bytes,
        "maxXsdViolations": config.limits.max_xsd_violations,
    }
    if config.limits.max_depth is not None:
        limits["maxDepth"] = config.limits.max_depth
    result: dict[str, Any] = {
        "export": export,
        "limits": limits,
        "output": output,
        "rules": rules,
        "xsd": xsd,
    }
    if config.causes.known_causes is not None:
        causes: dict[str, Any] = {
            "knownCauses": redact_path(config.causes.known_causes, input_root)
        }
        if known_causes_sha256 is not None:
            causes["knownCausesSha256"] = known_causes_sha256
        result["causes"] = causes
    return result


def configuration_hash(effective: Mapping[str, Any]) -> str:
    """SHA-256 (hexadecimal) of the canonical JSON of the effective configuration."""
    text = json.dumps(effective, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
