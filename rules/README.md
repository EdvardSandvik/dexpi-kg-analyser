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
`applies_to_versions` holds exactly `'1.3'`, `'1.4'` or `'2.0'` (the version families; `'2.0'` covers DEXPI 2.0
and 2.0.1, serialised as DEXPI XML). Which rules apply to `'2.0'`, and why, is the audit below.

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

## DEXPI 2.0 (version label `2.0`)

Audit of catalogue version 1.12.0 for files read by the DEXPI 2.0 reader (DEXPI XML, `fileFormat` `dexpiXml`).
59 of the 91 active rules apply to `2.0`, 32 do not. Two guards keep the Proteus rules off a DEXPI XML file: the
catalogue (`applies_to_versions`) and the engine, which never runs an `xsd` or `raw-xml` rule on a file whose
version profile is not Proteus (`dexpi_kg.spec.profiles`), whatever the catalogue says.
`tests/test_rule_catalogue.py` holds the set; changing it needs this table to change.

Version-dependent rules read the version profile (`dexpi_kg.spec.profiles.version_profile`), never the file.
DEXPI 2.0 has no class tables of its own here. Its P&ID content is that of the P&ID Specification 1.4
(dexpiorg-specs: 2.0 "includes P&ID Specification 1.4 and Process Specification"), so a rule that looks a class up
reads the 1.4 tables first and the 1.3 tables second. `ProcessSafetyFunction`, the one P&ID class that 2.0.1 adds,
is looked up as the `ProcessInstrumentationFunction` it specialises (spec201 changelog, digest section 4 item 5).
No other class needs a mapping: the 1.4 tables already hold `MeasuringSystem` and the refined nozzles
(`ProcessNozzle`, `AccessNozzle`, `InstrumentNozzle`). The 2.0 equivalents of `Custom*` classes do not exist (2.0.1
has no custom classes), so they never reach a rule.

| Rule | 2.0 | Reason |
|---|---|---|
| DEXPI-CONF-001 | no | Validity against the Proteus XSD of a `SchemaVersion`. A DEXPI XML file has neither; validating it against the DEXPI XML schema is the reader's job, and no rule reports that result yet. |
| DEXPI-CONF-002 to -005, -007 to -010 | no | `PlantInformation` header and `Drawing` attributes of Proteus, with the values that the 1.x specifications fix. 2.0 has no such header: the data are on the `EngineeringModel`. |
| DEXPI-CONF-011, -012 | no | Read the Proteus `ID` attributes in the raw XML. DEXPI XML has `id` attributes with its own pattern. |
| DEXPI-CONF-013 to -015, -018 to -020 | no | Proteus `GenericAttributes` groups, `Value`/`ValueURI`, `Units`/`UnitsURI`. 2.0 writes typed `Data` elements. |
| DEXPI-CONF-016, -017 | no | Proteus `ComponentClass` and `ComponentClassURI` against the element tag. 2.0 names the class in `Object@type` and has no class URI in the instance. |
| DEXPI-CONF-026, -027, -034, -036, -037 | no | Proteus `CenterLine` order, `FromNode`/`ToNode` omission, segment children, drawn geometry and the `ShapeCatalogue`, all in the raw XML. |
| DEXPI-CONF-021, -022, -023, -030 | no | `Association@ItemID`, `Connection@FromID`/`@ToID`, tag-form references and the Proteus by-name reference forms. 2.0 references are `#id` values; a 2.0 rule for a dangling reference is open work. |
| DEXPI-CONF-024 | no | Node indices. 2.0 references nodes by identifier, so an index cannot be out of range. |
| DEXPI-CONF-033 | no | Paired associations. 2.0 writes a reference on the owning side only, so a missing inverse is the norm. |
| DEXPI-CONF-025 | yes (adapted) | Rule 1.2.0. The ownership check (the node at a segment end belongs to the item at that end) applies. The `Type` check does not: every 2.0 node is a piping node and has no `Type` (profile `connection_node_types`). |
| DEXPI-CONF-028 | yes (mapped) | Rule 2.3.0. Endpoint classes come from the 1.4 tables, then 1.3, with `ProcessSafetyFunction` read as `ProcessInstrumentationFunction`; the schema lists are version-neutral. |
| DEXPI-CONF-029 | yes | Reads the KG schema's cardinalities, not a 1.x table. |
| DEXPI-CONF-031 | yes (adapted) | Rule 1.1.0. A segment with one end; the message names the 2.0 terms `SourceItem` and `TargetItem`. |
| DEXPI-CONF-032, -038 | yes | Model facts that do not depend on the serialisation (tag names, presence of plant items). |
| DEXPI-CONF-035 | yes (adapted) | Rule 1.1.0. An end is present when the line owns an association resolved to `SignalConveyingFunction.Source` or `.Target`, the form a 2.0 reference takes in the model. |
| KG-STRUCT-001 to -019 | yes | Read the KG, its schema or the RDF view, which are the same for every version. |
| NAME-ID-001 to -023 | yes | Read the KG, its schema or the RDF view. |
| META-FAIR-001, -002 | yes | 2.0 has `PlantModel.MetaData` (`PlantMetaData`) with `DrawingNumber`, `DrawingName` and `RevisionNumber`. |
| META-FAIR-003 | no | Whether 2.0.1 `PlantMetaData` has a creation date is not verified; without it the rule would fire on every 2.0 file. |
| META-FAIR-004 | no | The Proteus `Drawing@Revision`. 2.0 states the revision as `PlantMetaData.RevisionNumber`, which META-FAIR-002 checks. |
| META-FAIR-005 | yes (adapted) | Rule 1.2.0. The message names the 2.0 data `OriginatingSystemVendorName` and `OriginatingSystemVersion` of the `EngineeringModel`. |
| META-FAIR-006 to -013 | yes | Export date and time, persistent identifiers, provenance, licence and run metadata of the KG and its export. |

What the reader must give for these rules to work on 2.0: the export date and time as `export_date` and
`export_time` of `DexpiModel`, the originating system as `originating_system`, `_vendor` and `_version`;
`PlantMetaData` as a `MetaData` entity; a `PersistentIdentifier` as `persistent_identifier`; segment ends in
`SegmentConnection` (with the Proteus attribute names `FromID`, `ToID`, `FromNode`, `ToNode`, which the model
requires); and a signal line's `Source` and `Target` as associations whose `dexpi_attribute` is
`SignalConveyingFunction.Source` or `.Target` with side `forward`.

