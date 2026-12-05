# Rule catalogue

`catalogue.yaml` (drafted in Phase 2, revised in brief 028) is the single source of truth for every analysis
rule; `catalogue.schema.json` validates it and `tests/test_rule_catalogue.py` enforces the policies the schema
cannot express. The engine design is `docs/adr/0011-rule-engine-design.md`.

## Categories and IDs

An ID is `<prefix>-<three digits>`. The categories are A `DEXPI-CONF`, C `KG-STRUCT`, D `NAME-ID` and
E `META-FAIR`. There is no category B: the P&ID topology rules (`PID-TOPO-*`) were dropped on 2026-10-08,
because the analyser flags faults that can be traced in the file or in the knowledge graph it builds and does
not judge engineering design. The letters of the other categories are not renumbered.

Reserved finding IDs (`parse`, `internal-error`, `unsupported-version`, `xsd-unavailable`, `layer-skipped`)
are engine findings, not catalogue rules.

## Kind and severity

`kind` is `standard` (required by a specification), `best-practice` (from cited literature) or `heuristic`
(engineering judgement). A heuristic is never labelled `standard`, and it is `minor` or disabled by default.
`applies_to_versions` holds exactly `'1.3'` or `'1.4'`.

## Enabling NAME-ID-019 (tag-number pattern)

NAME-ID-019 is a heuristic with secondary sources only, and the project has no tag convention of its own, so it
is disabled by default. To use it, enable it in the TOML configuration file and give it your project's regular
expression (single quotes keep the backslashes literal):

```toml
[rules.overrides."NAME-ID-019"]
enabled = true

[rules.parameters."NAME-ID-019"]
pattern = '^[A-Z]{2,4}-[0-9]{4}$'     # your tag convention
```

The `pattern` must match the whole tag. If the rule is enabled without a `pattern`, the default ISA-5.1-style
pattern of the catalogue is used; that default comes from secondary sources, so set your own. An invalid regular
expression is a configuration error (exit code 2). The `scope_properties` parameter lists the KG properties
whose values are tested; its default covers the instrumentation function and loop numbers, and an equipment
`TagName` is tested only if you add it. While the rule is disabled it does not run.
