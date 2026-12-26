"""Read, validate and merge the configuration (requirements FR-CFG-001 to FR-CFG-005).

Precedence: command line, then the file, then the defaults. Every problem is a
:class:`ConfigurationError` whose message names the setting; the command-line tool turns it into
exit code 2.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dexpi_kg.config.catalogue import rules_by_id, withdrawn_rules
from dexpi_kg.config.model import (
    DEFAULT_GRAPH_NODE_LIMIT,
    PACKS,
    RULE_CATEGORIES,
    RULE_KINDS,
    SEVERITY_ORDER,
    CausesConfig,
    Configuration,
    ExportConfig,
    LimitsConfig,
    OutputConfig,
    ParameterValue,
    RuleOverride,
    RulesConfig,
    XsdConfig,
)


class ConfigurationError(ValueError):
    """A usage or configuration error (exit code 2)."""


@dataclass(frozen=True, slots=True, kw_only=True)
class CommandLineOverrides:
    """Settings given on the command line; ``None`` means "not given"."""

    pack: str | None = None
    fail_on: str | None = None
    timestamp: bool | None = None
    combined: bool | None = None
    drawing: bool | None = None
    source: bool | None = None
    known_causes: Path | None = None
    my_rules: Path | None = None


def load_configuration(
    path: Path | None = None, overrides: CommandLineOverrides | None = None
) -> Configuration:
    """The effective configuration: defaults, then the file at ``path``, then ``overrides``."""
    config = Configuration()
    if path is not None:
        try:
            raw = path.read_bytes()
        except OSError as error:
            raise ConfigurationError(
                f"cannot read the configuration file {path}: {error.strerror or error}"
            ) from error
        try:
            data = tomllib.loads(raw.decode("utf-8"))
        except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
            raise ConfigurationError(f"invalid configuration file {path}: {error}") from error
        config = parse_configuration(data, base_directory=path.resolve().parent)
    return apply_overrides(config, overrides) if overrides is not None else config


def apply_overrides(config: Configuration, overrides: CommandLineOverrides) -> Configuration:
    """Merge command-line settings over ``config`` (FR-CFG-001)."""
    rules = config.rules
    if overrides.pack is not None:
        _check_choice("--rules", overrides.pack, PACKS)
        rules = replace(rules, pack=overrides.pack)
    if overrides.my_rules is not None:
        rules = replace(rules, my_rules=overrides.my_rules.resolve())
    output = config.output
    if overrides.fail_on is not None:
        _check_choice("--fail-on", overrides.fail_on, SEVERITY_ORDER)
        output = replace(output, fail_on=overrides.fail_on)
    if overrides.timestamp is not None:
        output = replace(output, timestamp=overrides.timestamp)
    if overrides.combined is not None:
        output = replace(output, combined=overrides.combined)
    if overrides.drawing is not None:
        output = replace(output, drawing=overrides.drawing)
    if overrides.source is not None:
        output = replace(output, source=overrides.source)
    causes = config.causes
    if overrides.known_causes is not None:
        causes = replace(causes, known_causes=overrides.known_causes.resolve())
    return replace(config, rules=rules, output=output, causes=causes)


def parse_configuration(data: Mapping[str, Any], *, base_directory: Path) -> Configuration:
    """Validate parsed TOML data. Relative paths are taken relative to ``base_directory``."""
    _only_keys("", data, {"rules", "xsd", "limits", "output", "export", "causes"})
    return Configuration(
        rules=_parse_rules(_table(data, "rules"), base_directory),
        xsd=_parse_xsd(_table(data, "xsd"), base_directory),
        limits=_parse_limits(_table(data, "limits")),
        output=_parse_output(_table(data, "output")),
        export=_parse_export(_table(data, "export")),
        causes=_parse_causes(_table(data, "causes"), base_directory),
    )


# ------------------------------------------------------------------------------------ helpers


def _table(parent: Mapping[str, Any], name: str, prefix: str = "") -> Mapping[str, Any]:
    value = parent.get(name, {})
    if not isinstance(value, dict):
        raise ConfigurationError(f"setting '{prefix}{name}' must be a table")
    return value


def _only_keys(prefix: str, table: Mapping[str, Any], allowed: set[str]) -> None:
    for key in table:
        if key not in allowed:
            raise ConfigurationError(
                f"unknown setting '{prefix}{key}' (allowed here: {', '.join(sorted(allowed))})"
            )


def _check_choice(name: str, value: str, choices: tuple[str, ...]) -> None:
    if value not in choices:
        raise ConfigurationError(f"{name} must be one of {', '.join(choices)}, not {value!r}")


def _boolean(table: Mapping[str, Any], key: str, default: bool, prefix: str) -> bool:
    value = table.get(key, default)
    if not isinstance(value, bool):
        raise ConfigurationError(f"setting '{prefix}{key}' must be true or false")
    return value


def _string(table: Mapping[str, Any], key: str, prefix: str) -> str | None:
    value = table.get(key)
    if value is not None and (not isinstance(value, str) or not value):
        raise ConfigurationError(f"setting '{prefix}{key}' must be a non-empty string")
    return value


def _integer(table: Mapping[str, Any], key: str, default: int | None, prefix: str) -> int | None:
    value = table.get(key, default)
    if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 1):
        raise ConfigurationError(f"setting '{prefix}{key}' must be a positive integer")
    return value


def _choices(
    table: Mapping[str, Any], key: str, allowed: tuple[str, ...], prefix: str
) -> tuple[str, ...]:
    value = table.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ConfigurationError(f"setting '{prefix}{key}' must be a list of strings")
    for item in value:
        if item not in allowed:
            raise ConfigurationError(
                f"setting '{prefix}{key}' has the unknown value {item!r} "
                f"(allowed: {', '.join(allowed)})"
            )
    return tuple(sorted(set(value)))


# ------------------------------------------------------------------------------------- tables


def _unknown_rule_message(name: str, rule_id: str) -> str:
    """The error for a rule that is not active: a withdrawn rule says so and gives the date."""
    for rule in withdrawn_rules():
        if rule["id"] == rule_id:
            return (
                f"setting '{name}' names the withdrawn rule {rule_id} "
                f"(withdrawn on {rule.get('withdrawn_on', 'an unknown date')}); "
                "remove the setting, a withdrawn rule is never run"
            )
    return f"setting '{name}' names an unknown rule"


def _parse_rules(table: Mapping[str, Any], base: Path) -> RulesConfig:
    _only_keys(
        "rules.",
        table,
        {"pack", "disable_categories", "disable_kinds", "overrides", "parameters", "my_rules"},
    )
    my_rules = _string(table, "my_rules", "rules.")
    pack = table.get("pack", "default")
    if not isinstance(pack, str) or pack not in PACKS:
        raise ConfigurationError(
            f"setting 'rules.pack' must be one of {', '.join(PACKS)}, not {pack!r}"
        )
    catalogue = rules_by_id()
    overrides: dict[str, RuleOverride] = {}
    for rule_id, entry in sorted(_table(table, "overrides", "rules.").items()):
        name = f'rules.overrides."{rule_id}"'
        if rule_id not in catalogue:
            raise ConfigurationError(_unknown_rule_message(name, rule_id))
        if not isinstance(entry, dict):
            raise ConfigurationError(f"setting '{name}' must be a table")
        _only_keys(f"{name}.", entry, {"enabled", "severity"})
        enabled = entry.get("enabled")
        if enabled is not None and not isinstance(enabled, bool):
            raise ConfigurationError(f"setting '{name}.enabled' must be true or false")
        severity = entry.get("severity")
        if severity is not None and (
            not isinstance(severity, str) or severity not in SEVERITY_ORDER
        ):
            raise ConfigurationError(
                f"setting '{name}.severity' must be one of {', '.join(SEVERITY_ORDER)}"
            )
        overrides[rule_id] = RuleOverride(enabled=enabled, severity=severity)
    parameters: dict[str, dict[str, ParameterValue]] = {}
    for rule_id, entry in sorted(_table(table, "parameters", "rules.").items()):
        name = f'rules.parameters."{rule_id}"'
        if rule_id not in catalogue:
            raise ConfigurationError(_unknown_rule_message(name, rule_id))
        if not isinstance(entry, dict):
            raise ConfigurationError(f"setting '{name}' must be a table")
        parameters[rule_id] = _parse_parameters(name, catalogue[rule_id], entry)
    return RulesConfig(
        pack=pack,
        disable_categories=_choices(table, "disable_categories", RULE_CATEGORIES, "rules."),
        disable_kinds=_choices(table, "disable_kinds", RULE_KINDS, "rules."),
        overrides=overrides,
        parameters=parameters,
        my_rules=_resolve(base, my_rules) if my_rules is not None else None,
    )


def _parse_parameters(
    name: str, rule: Mapping[str, Any], entry: Mapping[str, Any]
) -> dict[str, ParameterValue]:
    declared = {parameter["name"]: parameter for parameter in rule.get("parameters", [])}
    result: dict[str, ParameterValue] = {}
    for key in sorted(entry):
        if key not in declared:
            known = ", ".join(sorted(declared)) or "none"
            raise ConfigurationError(
                f"unknown setting '{name}.{key}' (parameters of the rule: {known})"
            )
        result[key] = check_rule_parameter(
            rule["id"], key, f"{name}.{key}", declared[key]["type"], entry[key]
        )
    return result


def parse_instant(text: str) -> datetime | None:
    """An ISO 8601 text as an aware instant (no zone means UTC), or ``None`` if it is not one."""
    try:
        parsed = datetime.fromisoformat(text.strip())
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _check_instant(name: str, value: ParameterValue) -> None:
    if not isinstance(value, str) or parse_instant(value) is None:
        raise ConfigurationError(f"setting '{name}' must be an ISO 8601 instant, not {value!r}")


def _check_share(name: str, value: ParameterValue) -> None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= 1:
        raise ConfigurationError(f"setting '{name}' must be a number from 0 to 1, not {value!r}")


#: Checks of the value of one parameter beyond its catalogue type, by ``(rule, parameter)``.
#: A bad value is a configuration error (exit code 2), found when the configuration is loaded.
_VALUE_CHECKS: Mapping[tuple[str, str], Callable[[str, ParameterValue], None]] = {
    ("META-FAIR-006", "reference_time"): _check_instant,
    ("DEXPI-CONF-036", "tolerance_share"): _check_share,
}


def check_rule_parameter(
    rule_id: str, parameter: str, name: str, kind: str, value: Any
) -> ParameterValue:
    """:func:`check_parameter`, plus the value check registered for this rule's parameter."""
    checked = check_parameter(name, kind, value)
    check = _VALUE_CHECKS.get((rule_id, parameter))
    if check is not None:
        check(name, checked)
    return checked


def check_parameter(name: str, kind: str, value: Any) -> ParameterValue:
    """Check one rule parameter against its catalogue type and return the stored value."""
    if kind == "boolean" and isinstance(value, bool):
        return value
    if kind == "integer" and isinstance(value, int) and not isinstance(value, bool):
        return value
    if kind == "number" and isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    if kind == "string" and isinstance(value, str):
        return value
    if kind == "list" and isinstance(value, list) and all(isinstance(i, str) for i in value):
        return tuple(value)
    if kind == "regex" and isinstance(value, str):
        try:
            re.compile(value)
        except re.error as error:
            raise ConfigurationError(
                f"setting '{name}' is not a valid regular expression: {error}"
            ) from error
        return value
    expected = {
        "boolean": "true or false",
        "integer": "an integer",
        "number": "a number",
        "string": "a string",
        "list": "a list of strings",
        "regex": "a regular expression string",
    }.get(kind, kind)
    raise ConfigurationError(f"setting '{name}' must be {expected}")


def _parse_xsd(table: Mapping[str, Any], base: Path) -> XsdConfig:
    _only_keys("xsd.", table, {"dir", "paths"})
    directory = _string(table, "dir", "xsd.")
    paths_table = _table(table, "paths", "xsd.")
    paths: dict[str, Path] = {}
    for version, value in sorted(paths_table.items()):
        if not isinstance(value, str) or not value:
            raise ConfigurationError(f"setting 'xsd.paths.{version}' must be a non-empty string")
        paths[version] = _resolve(base, value)
    return XsdConfig(
        directory=_resolve(base, directory) if directory is not None else None, paths=paths
    )


def _resolve(base: Path, value: str) -> Path:
    return (base / value).resolve()


def _parse_limits(table: Mapping[str, Any]) -> LimitsConfig:
    _only_keys("limits.", table, {"max_file_bytes", "max_xsd_violations", "max_depth"})
    defaults = LimitsConfig()
    max_file_bytes = _integer(table, "max_file_bytes", defaults.max_file_bytes, "limits.")
    max_violations = _integer(table, "max_xsd_violations", defaults.max_xsd_violations, "limits.")
    return LimitsConfig(
        max_file_bytes=max_file_bytes or defaults.max_file_bytes,
        max_xsd_violations=max_violations or defaults.max_xsd_violations,
        max_depth=_integer(table, "max_depth", None, "limits."),
    )


def _parse_output(table: Mapping[str, Any]) -> OutputConfig:
    _only_keys(
        "output.",
        table,
        {"timestamp", "combined", "fail_on", "graph_node_limit", "drawing", "source"},
    )
    fail_on = _string(table, "fail_on", "output.")
    if fail_on is not None:
        _check_choice("setting 'output.fail_on'", fail_on, SEVERITY_ORDER)
    return OutputConfig(
        timestamp=_boolean(table, "timestamp", True, "output."),
        combined=_boolean(table, "combined", False, "output."),
        fail_on=fail_on,
        graph_node_limit=_integer(table, "graph_node_limit", DEFAULT_GRAPH_NODE_LIMIT, "output.")
        or DEFAULT_GRAPH_NODE_LIMIT,
        drawing=_boolean(table, "drawing", True, "output."),
        source=_boolean(table, "source", True, "output."),
    )


def _parse_export(table: Mapping[str, Any]) -> ExportConfig:
    _only_keys("export.", table, {"data_license"})
    return ExportConfig(data_license=_string(table, "data_license", "export."))


def _parse_causes(table: Mapping[str, Any], base: Path) -> CausesConfig:
    _only_keys("causes.", table, {"known_causes"})
    known = _string(table, "known_causes", "causes.")
    return CausesConfig(known_causes=_resolve(base, known) if known is not None else None)
