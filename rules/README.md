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

## Cause declarations (`causes.yaml`)

After the rules have run, the findings are grouped into causes (`docs/adr/0013-finding-causes.md`).
`causes.yaml`, validated by `causes.schema.json` and `tests/causes/test_declarations.py`, says for each rule
which evidence fields form the pattern of its cause (`signature`), how a value that depends on the
serialisation is mapped to one version-neutral value (`normalise`, for example `FromID` and `SourceItem` to
`start`), which field another serialisation names otherwise (`rename`), and which built-in recognisers look at its findings. A rule that is not listed uses all its evidence
fields. It describes the report only: changing it changes no finding and no `findingId`, but it changes the
`causeId` of that rule's causes, so note it in the changelog.

When you add a rule whose evidence names one element (an identifier, an IRI, a tag, a free text), counts
something of one element or file, or holds a value that differs between Proteus and DEXPI XML, add a
declaration that leaves that field out, renames or normalises it, or else every finding of the rule becomes a
cause of its own, and a DEXPI 1.3 file and its 2.0 conversion give different causes
(`tests/causes/test_declarations.py` checks this on the positive fixtures). A built-in recogniser needs a
public source for the situation it calls `expected` (the one recogniser, `instrument-supply`, cites
ANSI/ISA-5.1-2009 Table 5.3.2 and ISA-5.1-1984 section 6.2); it only classifies and ranks, it never removes
a finding.

## DEXPI 2.0 (version label `2.0`)

Audit of catalogue version 1.13.0 for files read by the DEXPI 2.0 reader (DEXPI XML, `fileFormat` `dexpiXml`).
71 of the 100 active rules apply to `2.0`, 29 do not. Nine of the 71 read DEXPI XML only (DEXPI-CONF-039 to -047,
`applies_to_versions` `['2.0']`). Two guards keep each `raw-xml` rule on its own serialisation: the catalogue
(`applies_to_versions`) and the engine, which runs a `raw-xml` rule that names a Proteus version (1.3, 1.4) only on
a Proteus file, and one that names no Proteus version only on a DEXPI XML file, whatever else the catalogue says.
The `xsd` layer runs on every file: the DEXPI 2.0 reader validates against the DEXPI XML schema of 2.0.1, so
DEXPI-CONF-001 reports its violations. `tests/test_rule_catalogue.py` holds the set; changing it needs this table
to change.

Version-dependent model rules read the version profile (`dexpi_kg.spec.profiles.version_profile`), never the file.
For the knowledge-graph rules DEXPI 2.0 has no class tables of its own here. Its P&ID content is that of the P&ID
Specification 1.4 (dexpiorg-specs: 2.0 "includes P&ID Specification 1.4 and Process Specification"), so a model
rule that looks a class up reads the 1.4 tables first and the 1.3 tables second. `ProcessSafetyFunction`, the one
P&ID class that 2.0.1 adds, is looked up as the `ProcessInstrumentationFunction` it specialises (spec201
changelog, digest section 4 item 5). No other class needs a mapping: the 1.4 tables already hold `MeasuringSystem`
and the refined nozzles (`ProcessNozzle`, `AccessNozzle`, `InstrumentNozzle`). The 2.0 equivalents of `Custom*`
classes do not exist (2.0.1 has no custom classes), so they never reach a rule.

The DEXPI XML rules read the raw XML with the file's 2.0.1 class model (`RawXmlAccess.class_model`: the classes,
properties, multiplicities, data types, enumerations and unit bindings of `Core.xml` and `Plant.xml`, source key
`spec201-models`, with the classes of the extension models the file imports; decision record 0003, amendment of
2026-12-22). They do not judge what the class model does not know: objects of the `Process` model (out of scope),
objects and properties of an extension model the reader could not read, and properties whose type the model does
not define. They are siblings of the Proteus rules, not new versions of them, because a catalogue entry has one
detection layer and one serialisation, and because a 2.0 reference that the model does not map (in the drawing, or
to an unmapped object) never reaches the model layer of the Proteus rules.

| Rule | 2.0 | Reason |
|---|---|---|
| DEXPI-CONF-001 | yes (adapted) | Rule 1.2.0. Validity against the XML schema of the file's version: for DEXPI XML the DEXPI XML schema of 2.0.1 (gl-spec-src), which the reader validates against. That schema types `Object@id` as `xsd:ID` (so a duplicate or malformed id is reported here) and `DateTime` as `xsd:dateTime`. |
| DEXPI-CONF-002, -010 | no (covered) | Required `PlantInformation` and `Drawing` attributes of Proteus. In 2.0 the same data are properties of `EngineeringModel` (`ExportDateTime`, `OriginatingSystemName`, `-VendorName`, `-Version`, multiplicity 1) and `Diagram`, whose required properties DEXPI-CONF-041 checks for every class. A missing `EngineeringModel` is the reader's parse finding `noEngineeringModel`. |
| DEXPI-CONF-003, -004, -005, -007, -009 | no | Proteus header values with no 2.0 counterpart: `Application`, `Discipline`, `Is3D`, `ApplicationVersion`, `SchemaVersion` and `UnitsOfMeasure`. A DEXPI XML file states its release only through the URIs of its `Import`s, which the reader checks (a release it does not know is `unsupported-version`, a further patch level a version note). Units are per value in 2.0 (DEXPI-CONF-044). |
| DEXPI-CONF-008 | no (covered) | Proteus `Date` and `Time` as `xsd:date` and `xsd:time` without a time zone. 2.0 has one `ExportDateTime` of type `DateTime`, which the XML schema types as `xsd:dateTime` (DEXPI-CONF-001); 2.0.1 says nothing about a time zone, so there is no basis for the time-zone part. |
| DEXPI-CONF-011, -012 | no (covered) | Unique and valid Proteus `ID`s. The DEXPI XML schema types `Object@id` as `xsd:ID`, so the schema validation reports both (DEXPI-CONF-001). |
| DEXPI-CONF-013 | no | `GenericAttributes@Number`. DEXPI XML has no count attribute. |
| DEXPI-CONF-014, -015 | no (sibling) | One `DexpiAttributes` group per parent; a number with units. In 2.0 the counterparts are DEXPI-CONF-041 (multiplicity, which covers a property written twice and a `PhysicalQuantity` without its `Unit`) and DEXPI-CONF-042 (a value of the wrong type, such as a number as a `String`). |
| DEXPI-CONF-016, -017 | no (sibling) | `ComponentClass` and `ComponentClassURI` against the tag. In 2.0 the class is `Object@type`: DEXPI-CONF-039 (the class exists and is concrete). 2.0 has no class URI in the instance. |
| DEXPI-CONF-018, -019 | no (sibling) | Enumeration and unit literals of Proteus. In 2.0: DEXPI-CONF-043 (the `DataReference` names a literal of the property's enumeration) and DEXPI-CONF-044 (the unit is a unit of the quantity the property binds, for example `LengthUnit` for `CylinderLength`). |
| DEXPI-CONF-020 | no (sibling) | Attributes defined for the class. In 2.0: DEXPI-CONF-040 (every `Data`, `Components` and `References` names a property of the class, of that kind, including class extension properties). |
| DEXPI-CONF-021, -022, -024 | no (sibling) | `Association@ItemID`, `Connection@FromID`/`@ToID` and node indices. In 2.0 every such reference is a `#id` token of a `References` (or an `ObjectReference`): DEXPI-CONF-045 reports a token that names no object of the file, anywhere in the file (2.0.1 2.1.2: "An IDREF is a reference to an ID in the same file"; the imported models hold classes, not objects). DEXPI-CONF-046 reports a target, or a composed object, of a class the property does not take. Nodes are referenced by id, so an index cannot be out of range. |
| DEXPI-CONF-023 | no | Tag-form `FromID`/`ToID`. DEXPI XML has no tag form; a name-form reference is DEXPI-CONF-030. |
| DEXPI-CONF-026 | no | Two adjacent `CenterLine`s. 2.0 has no `CenterLine`; the pipes of a segment are its `Connections`, which are not ordered. |
| DEXPI-CONF-027 | no | `FromNode`/`ToNode` omitted although the item has several nodes. The Proteus rule is a heuristic on the 1.3 text "omit the FromNode attribute when it is clear from the context"; 2.0.1 has no such text (`SourceNode` and `TargetNode` are simply 0..1). A 2.0 sibling would be a heuristic without a 2.0 source; not added. |
| DEXPI-CONF-033 | no | Paired associations. 2.0 writes a reference on the holding side only; the other side has an "opposite multiplicity" in the class tables but no property of its own, so there is no inverse to be missing. |
| DEXPI-CONF-034 | no (sibling) | A segment with items but no pipe and no end. In 2.0: DEXPI-CONF-047 (items, no `Connections` and no `SourceItem` or `TargetItem`), the same heuristic. |
| DEXPI-CONF-036, -037 | no | Drawn geometry of a segment and the Proteus `ShapeCatalogue`. 2.0 draws through `Diagram` objects that `Represent` the plant objects; the drawing view reads them, but no 2.0 rule judges the drawing yet. |
| DEXPI-CONF-025 | yes (adapted) | Rule 1.2.0. The ownership check (the node at a segment end belongs to the item at that end) applies. The `Type` check does not: every 2.0 node is a piping node and has no `Type` (profile `connection_node_types`). |
| DEXPI-CONF-028 | yes (mapped) | Rule 2.3.0. Endpoint classes come from the 1.4 tables, then 1.3, with `ProcessSafetyFunction` read as `ProcessInstrumentationFunction`; the schema lists are version-neutral. A 2.0 reference to an object of the wrong class becomes no typed edge, so DEXPI-CONF-046 reports it. |
| DEXPI-CONF-029 | yes | Reads the KG schema's cardinalities, not a 1.x table. |
| DEXPI-CONF-030 | yes (adapted) | Rule 1.1.0. A `References` token in the name form (`Prefix/Name`), which the reader does not resolve, on any reference property including the four ends of a segment or connection; the message names the property. |
| DEXPI-CONF-031 | yes (adapted) | Rule 1.1.0. A segment with one end; the message names the 2.0 terms `SourceItem` and `TargetItem`. |
| DEXPI-CONF-032, -038 | yes | Model facts that do not depend on the serialisation (tag names, presence of plant items). |
| DEXPI-CONF-035 | yes (adapted) | Rule 1.2.0. An end is present when the line owns an association resolved to `SignalConveyingFunction.Source` or `.Target`, the form a 2.0 reference takes in the model, or a written `Source` or `Target` reference that does not resolve (DEXPI-CONF-045 or -030 reports it). |
| DEXPI-CONF-039 to -047 | yes (2.0 only) | The DEXPI XML rules above: class (039), property (040), multiplicity (041), value type (042), enumeration literal (043), unit (044), dangling identifier (045), class of a target (046), segment without connection and end (047, heuristic). Silent on the DEXPI 2.0.1 reference P&ID. |
| KG-STRUCT-001 to -019 | yes | Read the KG, its schema or the RDF view, which are the same for every version. |
| NAME-ID-001 to -023 | yes | Read the KG, its schema or the RDF view. |
| META-FAIR-001, -002 | yes | 2.0 has `PlantModel.MetaData` (`PlantMetaData`) with `DrawingNumber`, `DrawingName` and `RevisionNumber`. |
| META-FAIR-003 | yes (adapted) | Rule 1.1.0. 2.0.1 `PlantMetaData` inherits `CreationDateRepresentation` (Undefined or String, 0..1) from `Core/Diagram.MetaData` (spec201 3.1.4; `Core.xml`); the reader maps it to the creation date. This settles the open item of catalogue 1.12.0. |
| META-FAIR-004 | no | The Proteus `Drawing@Revision`. 2.0 states the revision as `PlantMetaData.RevisionNumber`, which META-FAIR-002 checks. |
| META-FAIR-005 | yes (adapted) | Rule 1.2.0. The message names the 2.0 data `OriginatingSystemVendorName` and `OriginatingSystemVersion` of the `EngineeringModel`. |
| META-FAIR-006 to -013 | yes | Export date and time, persistent identifiers, provenance, licence and run metadata of the KG and its export. |

What the reader must give for these rules to work on 2.0: the export date and time as `export_date` and
`export_time` of `DexpiModel`, the originating system as `originating_system`, `_vendor` and `_version`;
`PlantMetaData` as a `MetaData` entity; a `PersistentIdentifier` as `persistent_identifier`; segment ends in
`SegmentConnection` (with the Proteus attribute names `FromID`, `ToID`, `FromNode`, `ToNode`, which the model
requires); and a signal line's `Source` and `Target` as associations whose `dexpi_attribute` is
`SignalConveyingFunction.Source` or `.Target` with side `forward`.
