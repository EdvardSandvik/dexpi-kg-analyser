"""Configuration loader, merge, validation and effective configuration (FR-CFG-001 to -006)."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from dexpi_kg.config import (
    EXTERNAL_PATH,
    CommandLineOverrides,
    Configuration,
    ConfigurationError,
    catalogue_rules,
    configuration_hash,
    effective_configuration,
    enabled_rule_ids,
    load_configuration,
    parse_configuration,
    redact_path,
    rule_enabled,
    rules_by_id,
)


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "dexpi-kg.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_defaults_without_a_file() -> None:
    config = load_configuration(None)
    assert config == Configuration()
    assert config.output.timestamp is True
    assert config.output.fail_on is None
    assert config.rules.pack == "default"


def test_precedence_command_line_then_file_then_default(tmp_path: Path) -> None:
    path = write(tmp_path, '[output]\nfail_on = "important"\n[rules]\npack = "minimal"\n')
    assert load_configuration(None).output.fail_on is None  # default
    assert load_configuration(path).output.fail_on == "important"  # file
    overrides = CommandLineOverrides(fail_on="critical", pack="full")
    merged = load_configuration(path, overrides)  # command line
    assert merged.output.fail_on == "critical"
    assert merged.rules.pack == "full"


def test_command_line_switches_override_the_file(tmp_path: Path) -> None:
    path = write(tmp_path, "[output]\ntimestamp = true\ncombined = false\n")
    merged = load_configuration(path, CommandLineOverrides(timestamp=False, combined=True))
    assert merged.output.timestamp is False
    assert merged.output.combined is True


@pytest.mark.parametrize(
    ("text", "fragment"),
    [
        ("[rulez]\n", "unknown setting 'rulez'"),
        ("[rules]\ndisable_kind = []\n", "unknown setting 'rules.disable_kind'"),
        ("[rules]\npack = 3\n", "'rules.pack'"),
        ('[rules]\npack = "nope"\n', "'rules.pack'"),
        ('[rules]\ndisable_categories = ["B"]\n', "'rules.disable_categories'"),
        ('[rules]\ndisable_kinds = "heuristic"\n', "'rules.disable_kinds'"),
        ('[rules.overrides."NOPE-1"]\nenabled = true\n', "unknown rule"),
        (
            '[rules.overrides."NAME-ID-019"]\nenabled = "yes"\n',
            "'rules.overrides.\"NAME-ID-019\".enabled'",
        ),
        ('[rules.overrides."NAME-ID-019"]\nseverity = "huge"\n', "severity"),
        ('[rules.overrides."NAME-ID-019"]\ncolour = 1\n', "unknown setting"),
        ('[rules.parameters."NAME-ID-019"]\npatern = "x"\n', "unknown setting"),
        ('[rules.parameters."NAME-ID-019"]\npattern = 5\n', "regular expression"),
        ('[rules.parameters."NAME-ID-019"]\npattern = "("\n', "not a valid regular expression"),
        ('[rules.parameters."KG-STRUCT-018"]\nmax_degree = "many"\n', "must be an integer"),
        ('[rules.parameters."KG-STRUCT-018"]\nmax_degree = true\n', "must be an integer"),
        ('[rules.parameters."KG-STRUCT-018"]\nexcluded_classes = [1]\n', "list of strings"),
        ('[rules.parameters."NAME-ID-017"]\nrebuild = 1\n', "true or false"),
        ('[rules.parameters."KG-STRUCT-007"]\nmin_ratio = "x"\n', "must be a number"),
        ('[rules.parameters."META-FAIR-006"]\nreference_time = 5\n', "must be a string"),
        ("[xsd]\npaths = 5\n", "must be a table"),
        ('[xsd.paths]\n"4.2" = 5\n', "'xsd.paths.4.2'"),
        ("[limits]\nmax_depth = 0\n", "positive integer"),
        ("[limits]\nmax_file_bytes = true\n", "positive integer"),
        ("[output]\ntimestamp = 1\n", "'output.timestamp'"),
        ('[output]\nfail_on = "major"\n', "fail_on"),
        ('[export]\ndata_license = ""\n', "'export.data_license'"),
        ("[rules\n", "invalid configuration file"),
    ],
)
def test_invalid_configuration_is_an_error_that_names_the_setting(
    tmp_path: Path, text: str, fragment: str
) -> None:
    with pytest.raises(ConfigurationError) as error:
        load_configuration(write(tmp_path, text))
    assert fragment in str(error.value)


def test_missing_and_binary_configuration_files(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="cannot read"):
        load_configuration(tmp_path / "absent.toml")
    binary = tmp_path / "binary.toml"
    binary.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(ConfigurationError, match="invalid configuration file"):
        load_configuration(binary)


def test_invalid_command_line_values() -> None:
    with pytest.raises(ConfigurationError, match="--rules"):
        load_configuration(None, CommandLineOverrides(pack="nope"))
    with pytest.raises(ConfigurationError, match="--fail-on"):
        load_configuration(None, CommandLineOverrides(fail_on="nope"))


def test_valid_file_with_every_table(tmp_path: Path) -> None:
    schema_dir = tmp_path / "schemas"
    text = f"""
[rules]
pack = "conformance"
disable_categories = ["C"]
disable_kinds = ["heuristic"]
[rules.overrides."NAME-ID-019"]
enabled = true
severity = "important"
[rules.parameters."NAME-ID-019"]
pattern = '^[A-Z]{{2,4}}-[0-9]{{4}}$'
[rules.parameters."KG-STRUCT-018"]
max_degree = 40
[xsd]
dir = "{schema_dir.name}"
[xsd.paths]
"4.2" = "four-two.xsd"
[limits]
max_file_bytes = 1000
max_xsd_violations = 5
max_depth = 50
[output]
timestamp = false
combined = true
fail_on = "minor"
[export]
data_license = "https://creativecommons.org/licenses/by/4.0/"
"""
    config = load_configuration(write(tmp_path, text))
    assert config.rules.overrides["NAME-ID-019"].severity == "important"
    assert config.rules.parameters["KG-STRUCT-018"]["max_degree"] == 40
    assert config.xsd.directory == schema_dir.resolve()
    assert config.xsd.paths["4.2"] == (tmp_path / "four-two.xsd").resolve()
    assert config.limits.max_depth == 50
    assert config.output.combined is True
    assert config.export.data_license is not None


def test_rule_selection_precedence() -> None:
    by_id = rules_by_id()
    tag = by_id["NAME-ID-019"]
    assert not tag["enabled_by_default"]
    default = Configuration()
    assert not rule_enabled(tag, default)
    switched_on = parse_configuration(
        {"rules": {"overrides": {"NAME-ID-019": {"enabled": True}}}}, base_directory=Path()
    )
    assert rule_enabled(tag, switched_on)
    # An explicit switch-on beats a disabled category and a disabled kind.
    both = parse_configuration(
        {
            "rules": {
                "disable_categories": ["D"],
                "disable_kinds": ["heuristic"],
                "overrides": {"NAME-ID-019": {"enabled": True}},
            }
        },
        base_directory=Path(),
    )
    assert rule_enabled(tag, both)
    category_off = parse_configuration(
        {"rules": {"disable_categories": ["C"]}}, base_directory=Path()
    )
    assert not any(rule_enabled(r, category_off) for r in catalogue_rules() if r["category"] == "C")
    switched_off = parse_configuration(
        {"rules": {"overrides": {"DEXPI-CONF-001": {"enabled": False}}}}, base_directory=Path()
    )
    assert "DEXPI-CONF-001" not in enabled_rule_ids(switched_off)


def test_packs_select_by_category_and_kind() -> None:
    def ids(pack: str) -> set[str]:
        config = parse_configuration({"rules": {"pack": pack}}, base_directory=Path())
        return set(enabled_rule_ids(config))

    rules = catalogue_rules()
    assert ids("full") == {r["id"] for r in rules}
    assert ids("default") == {r["id"] for r in rules if r["enabled_by_default"]}
    assert {by["category"] for by in rules if by["id"] in ids("conformance")} == {"A"}
    assert {by["category"] for by in rules if by["id"] in ids("kg-quality")} <= {"C", "D"}
    assert {by["kind"] for by in rules if by["id"] in ids("minimal")} == {"standard"}


def test_effective_configuration_is_redacted_and_hash_is_stable(tmp_path: Path) -> None:
    root = tmp_path / "input"
    root.mkdir()
    outside = tmp_path / "elsewhere" / "schema.xsd"
    text = (
        f'[xsd]\ndir = "{root.name}/schemas"\n[xsd.paths]\n"4.2" = "{outside.as_posix()}"\n'
        '[rules.parameters."KG-STRUCT-018"]\nmax_degree = 40\n'
    )
    config = parse_configuration(tomllib.loads(text), base_directory=tmp_path)
    effective = effective_configuration(config, root)
    assert effective["xsd"]["dir"] == "schemas"
    assert effective["xsd"]["paths"]["4.2"] == EXTERNAL_PATH
    assert str(tmp_path) not in str(effective)
    assert effective["rules"]["parameters"]["KG-STRUCT-018"]["max_degree"] == 40
    # Defaults of enabled rules with parameters are resolved; disabled rules are left out.
    assert effective["rules"]["parameters"]["KG-STRUCT-017"] == {"max_size": 5}
    assert "NAME-ID-019" not in effective["rules"]["parameters"]
    again = effective_configuration(config, root)
    assert configuration_hash(effective) == configuration_hash(again)
    assert len(configuration_hash(effective)) == 64
    changed = parse_configuration({"output": {"timestamp": False}}, base_directory=tmp_path)
    assert configuration_hash(effective_configuration(changed, root)) != configuration_hash(
        effective
    )


def test_hash_does_not_depend_on_where_the_input_lives(tmp_path: Path) -> None:
    first, second = tmp_path / "a" / "input", tmp_path / "b" / "input"
    first.mkdir(parents=True)
    second.mkdir(parents=True)
    config = Configuration()
    assert configuration_hash(effective_configuration(config, first)) == configuration_hash(
        effective_configuration(config, second)
    )


def test_enabled_tag_pattern_is_recorded(tmp_path: Path) -> None:
    text = (
        '[rules.overrides."NAME-ID-019"]\nenabled = true\n'
        "[rules.parameters.\"NAME-ID-019\"]\npattern = '^[A-Z]{2,4}-[0-9]{4}$'\n"
    )
    config = load_configuration(write(tmp_path, text))
    effective = effective_configuration(config, tmp_path)
    assert effective["rules"]["parameters"]["NAME-ID-019"]["pattern"] == "^[A-Z]{2,4}-[0-9]{4}$"


def test_redact_path(tmp_path: Path) -> None:
    assert redact_path(tmp_path / "a" / "b.xsd", tmp_path) == "a/b.xsd"
    assert redact_path(tmp_path.parent / "other", tmp_path) == EXTERNAL_PATH


@pytest.mark.parametrize("table", ["overrides", "parameters"])
def test_a_configuration_naming_a_withdrawn_rule_says_it_is_withdrawn(
    tmp_path: Path, table: str
) -> None:
    text = f'[rules.{table}."DEXPI-CONF-006"]\nenabled = true\n'
    with pytest.raises(ConfigurationError) as error:
        load_configuration(write(tmp_path, text))
    message = str(error.value)
    assert "withdrawn rule DEXPI-CONF-006" in message
    assert "2026-10-11" in message
    assert "unknown rule" not in message
