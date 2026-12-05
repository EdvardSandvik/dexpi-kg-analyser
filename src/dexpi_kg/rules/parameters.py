"""Effective rule parameters: catalogue defaults, configuration overrides, type checks.

Decision record 0011, section 4. Names, types and defaults come from the catalogue. The
configuration loader already rejects unknown rules, unknown parameters and wrong types in a
configuration file; this module repeats the check because a :class:`Configuration` can also be built
in code, and a rule must never see an unchecked value.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from dexpi_kg.config.loader import ConfigurationError, check_rule_parameter
from dexpi_kg.config.model import Configuration, ParameterValue


def validate_rule_settings(
    config: Configuration, catalogue: Mapping[str, Mapping[str, Any]]
) -> None:
    """Raise :class:`ConfigurationError` for unknown rules, unknown parameters or wrong types.

    The check covers every configured rule, also one that is switched off.
    """
    for rule_id in sorted({*config.rules.overrides, *config.rules.parameters}):
        if rule_id not in catalogue:
            raise ConfigurationError(f"unknown rule identifier '{rule_id}' in the configuration")
    for rule_id, chosen in sorted(config.rules.parameters.items()):
        declared = {p["name"]: p for p in catalogue[rule_id].get("parameters", [])}
        for name in sorted(chosen):
            label = f'rules.parameters."{rule_id}".{name}'
            if name not in declared:
                known = ", ".join(sorted(declared)) or "none"
                raise ConfigurationError(
                    f"unknown setting '{label}' (parameters of the rule: {known})"
                )
            value = chosen[name]
            check_rule_parameter(
                rule_id,
                name,
                label,
                declared[name]["type"],
                list(value) if isinstance(value, tuple) else value,
            )


def resolve_parameters(
    rule: Mapping[str, Any], config: Configuration
) -> Mapping[str, ParameterValue]:
    """The parameters of ``rule`` with overrides applied; every value is type-checked.

    A parameter whose catalogue default is ``None`` (for example ``reference_time``) stays
    ``None`` unless the configuration sets it.
    """
    chosen = config.rules.parameters.get(rule["id"], {})
    values: dict[str, ParameterValue] = {}
    for parameter in rule.get("parameters", []):
        name = parameter["name"]
        label = f'rules.parameters."{rule["id"]}".{name}'
        value = chosen[name] if name in chosen else parameter["default"]
        if value is None:
            values[name] = None
        else:
            values[name] = check_rule_parameter(
                rule["id"],
                name,
                label,
                parameter["type"],
                list(value) if isinstance(value, tuple) else value,
            )
    return MappingProxyType(values)
