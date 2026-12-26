# 0003. DEXPI version support: one reader per version, one canonical model

- Status: accepted (Phase 2 gate approved by the user, 2026-10-08; reviews 025, 031)
- Date: 2026-10-07
- Deciders: the project author; user (version scope)

## Context

The user decided at the Phase 1 gate that v1 reads **DEXPI 1.3.x and 1.4**, and that DEXPI 2.x is
added later as a reader that coexists with the 1.x readers and builds on them through the shared
canonical model (requirements §10, OQ-4; Journal 2026-10-07). The facts that constrain the design:

- **Three serialisations exist.** DEXPI 1.3 is exchanged as Proteus XML with Proteus Schema 4.1 in
  the spec text, but every official example is DEXPI 1.3.1 with `SchemaVersion` 4.1.1 and validates
  only against the 4.1.1 release-candidate XSD (digest 1.3). DEXPI 1.4 uses Proteus 4.2; the spec
  says "4.2.0" while the 4.2 XSD fixes "4.2" (digest 1.3 item 6). DEXPI 2.0 and 2.0.1 use a new
  format, "DEXPI XML", with root `Model`, generic `Object`/`Data`/`References` elements and class
  names as attribute values (digest 4 item 1).
- **Detection is cheap and reliable.** Root `PlantModel` means Proteus, root `Model` means DEXPI XML;
  for Proteus, `PlantInformation@SchemaVersion` selects the XSD (digest 1.5).
- **The class model is shared, the serialisation is not.** The spec defines the DEXPI classes once,
  with a Proteus mapping for 1.x and a DEXPI XML mapping for 2.x (digest 4, design implications).
  The 1.3 and 1.4 class tables differ in details (brief 018: 315 versus 329 classes, new root
  `ConceptualObject` in 1.4, `ProcessSignalGeneratingSystem` renamed `MeasuringSystem`; also digest 4
  item 5).
- **2.x removes the node-index problem.** In 1.3 a `Connection` points at a node by a zero-based
  index (`FromNode`/`ToNode`), which the reader must resolve (spec13 8.54.27, 8.58.2; digest 2.6,
  2.8); in 2.x references are by id (digest 4 item 4).

Requirements: FR-ING-002 (detection), FR-ING-003 (XSD per file), FR-ING-006 (registry; v1 has a
1.3.x reader, a 1.4 reader and a 2.x stub), FR-ING-014 (a 2.x reader coexists without changing 1.x
code), FR-MOD-001 and FR-MOD-002 (version-neutral canonical model), FR-RUL-A1 (b) (per-version
header checks), FR-RUL-007 (only category A rules see raw XML).

## Options considered

1. **One Proteus reader with version switches inside it** (`if schema_version == "4.2": ...`).
   Simple at first. Version differences spread through the parsing code; adding 2.x later would
   either bloat the same reader or duplicate it. A 2.x reader could not be added "without modifying
   1.x code" (FR-ING-014 test).
2. **A separate, independent reader per version** (copy of the Proteus code for 1.4). Isolated, but
   duplicates the large shared part of 1.3 and 1.4 (same Proteus element structure; digest 1.3 item
   5 lists the few 4.1 to 4.1.1 XSD differences) and doubles the maintenance.
3. **Reader per version over a shared Proteus core, driven by a version profile (data), all mapping
   into one version-neutral canonical model; DEXPI XML as its own reader family.** The shared core
   parses the Proteus structure; each version is a small module that supplies a profile (accepted
   `SchemaVersion` values, spec-fixed header values, XSD resource, tag renames, class table) and, only
   where data cannot express a difference, a named hook.
4. **Use the DEXPI XML (2.x) structure as the canonical model** and convert 1.x into it. The 2.x model
   is close to the spec's class model, but adopting a serialisation as the internal model ties every
   later stage to one format (FR-MOD-001), and 2.0.1 is days old (released 2026-09-30, digest 1.1),
   with no reader in v1.

## Decision

Option 3.

**Detection.** A sniffer reads the file with a safe, streaming parser (ADR-0008) only until it has
the root element and, for Proteus, the `PlantInformation` attributes. It returns a `SourceSignature`
(root name, `SchemaVersion`, `ApplicationVersion`, for DEXPI XML the `Import@source` URLs). It never
fails: an unreadable or non-DEXPI file yields a parse or "not DEXPI" finding (FR-ING-002, FR-ING-005).

**Registry.** An ordered, explicit tuple of `ReaderSpec(id, file_format, accepts(signature),
factory)`, the constant `READERS` in `registry.py`; `select(signature, readers=READERS)` returns the
first entry whose `accepts` is true, and the order is fixed in code so that selection is
deterministic. There is no mutable registration: a test that needs a test-only reader (FR-ING-006,
FR-ING-014) passes an extended tuple as `readers`, so registering it changes no module. When no entry
accepts, the caller emits an `unsupported-version` finding (reserved IDs: ADR-0009 §2). v1 registers:

| Reader id | Accepts | `dexpiVersion` recorded | Profile |
|---|---|---|---|
| `proteus-1.3` | root `PlantModel`, `SchemaVersion` in {`4.1`, `4.1.1`} or a further patch level of one (amendment of 2026-10-12) | `1.3` (also for files that declare `ApplicationVersion` 1.3.1) | `spec/dexpi_1_3.yaml`, Proteus 4.1 and 4.1.1 RC1 XSDs |
| `proteus-1.4` | root `PlantModel`, `SchemaVersion` in {`4.2`, `4.2.0`} or a further patch level of one (amendment of 2026-10-12) | `1.4` | `spec/dexpi_1_4.yaml`, Proteus 4.2 XSD |
| `dexpi-xml-2` (stub) | root `Model` | none: no model is built in v1; the version in `Import@source` is a heuristic hint only (digest 1.5) and goes into the finding's `evidence` | none in v1; returns an `unsupported-version` finding |

**Version labels** (review 025 M2). Wherever a DEXPI version is a *value* (the `dexpiVersion`
property and its schema enumeration, the findings JSON `dexpiVersions` and `files[].dexpiVersion`, the
catalogue's `applies_to_versions`, the configuration and the provenance records) it is exactly the
string `1.3` or `1.4`. The label names the version family: `1.3` covers DEXPI 1.3 and 1.3.1. Prose may
write "DEXPI 1.3.x" for the family. Reader IDs (`proteus-1.3`, `proteus-1.4`, `dexpi-xml-2`) are
names, not values, and keep their form. A future 2.x reader adds its label to the schema enumeration
(a minor schema change).

Anything else (another `SchemaVersion`, missing marker, other root) gives a finding with a reserved
rule ID and no model (FR-ING-002). Acceptance is not conformance: the readers accept 4.1.1, 1.3.1 and
4.2/4.2.0, and the category A rules report the deviations from the spec-fixed values (KD-1, KD-2,
KD-5 in requirements §6.5.1; withdrawn on 2026-10-11, see the amendments at the end).

**Shared core and profiles.** This is the one reader design (review 025 M4); ADR-0008 §5 refers to
it and adds only the parsing stages. Package layout (ADR-0002 `src/` layout):

```
readers/
  sniff.py            # SourceSignature, never raises (ADR-0008 stage 1)
  registry.py         # ReaderSpec, READERS tuple, select()
  base.py             # Reader protocol, ReaderContext, ReadResult
  xmlsafe.py          # the one safe XMLParser factory and error classification (ADR-0008 §3)
  xsd.py              # XSD locator and validator (ADR-0008 stage 3 and §4)
  proteus/
    core.py           # Proteus structure -> canonical model; reference and node-index resolution
    profile.py        # ProteusProfile dataclass (data only)
    v1_3.py           # PROFILE_1_3 + reader factory
    v1_4.py           # PROFILE_1_4 + reader factory (+ hooks, if any)
  dexpi_xml/
    stub.py           # v1: unsupported-version finding; later: the 2.x reader
  common/             # created when the 2.x reader is written: helpers shared across families
```

The reader interface is `Reader.read(path, signature, context) -> ReadResult`. `ReaderContext`
carries the reader-relevant part of the effective configuration (limits, XSD locations, document key).
`ReadResult` holds: the canonical model or `None`; the reader's findings (reserved IDs `parse`,
`unsupported-version`, `xsd-unavailable`); the XSD result (violations or "unavailable", for the `xsd`
rule layer); the raw-XML view for the `raw-xml` rule layer (ADR-0011 §3); the mapping-coverage
counters (FR-ING-011); and the `SourceDocument` data (FR-ING-002).

There is **one profile per DEXPI version**, not per Proteus schema variant. A `ProteusProfile` holds:
the DEXPI version label (`1.3` or `1.4`); accepted `SchemaVersion` values; per accepted
`SchemaVersion`, the XSD resource key (fetched, not vendored: requirements OQ-5, ADR-0008 §4) and
any element or attribute difference of that schema variant (for 1.3, the few 4.1 to 4.1.1 XSD
differences, digest 1.3 item 5); the spec-fixed `PlantInformation` values (for the A rules, which read
the profile, not the XML); the element-tag map to canonical kinds, including renames
(`ProcessSignalGeneratingSystem` in 4.1/4.1.1, `MeasuringSystem` in 4.2, both to the KG class
`MeasuringSystem`); the class table file from brief 018; and the association-type map. The 1.3 to
1.4 differences that the 1.4 profile encodes are those established by brief 018 (handoff 018,
`docs/research/dexpi-class-tables.md`, checked in review 025 §2). A version difference that data
cannot express is a method on the version module that overrides a named hook of the core (for
example `map_measuring_system`), never an `if version` in the core.

**Association-type map** (review 025 M8). The map says which `<Association>` becomes which
relationship type (ADR-0004 §3) and which `Type` is the forward and which the inverse side of a pair.
It is built from the `association_type` and `opposite_association_type` entries of the class tables
(brief 027, which added both to every association attribute of the 1.3 and 1.4 tables) and is
**keyed by (owner class, attribute name)**, with the attribute's forward `Type`, opposite `Type` and
target type as values. Neither `Type` alone nor (owner class, `Type`) is a unique key: "is located in"
implements 20 attributes, and one owner class can use one `Type` for two attributes
(`Vessel.Agitator` and `Vessel.ColumnSections` both have "is the location of"; handoff 027). Lookup of
an `<Association>`: the owner class is the DEXPI class of the element that holds it (from its tag and,
where the tag is ambiguous, its `ComponentClass` and the class table, ADR-0004 §3); the candidates are
the owner class's attributes (including inherited ones) whose forward or opposite `Type` equals
`Association@Type`; if several remain, the one whose target type the referenced element's class
satisfies (class table ancestry) is chosen. If none, or still more than one, remains, the association
becomes an `ASSOCIATED_WITH` edge with its verbatim `associationType` (ADR-0004 §3), so an ambiguity is
visible, never resolved by guesswork. A resolved attribute that the schema maps to a typed
relationship gives that relationship; any other gives `ASSOCIATED_WITH`.

**Canonical model is version-neutral.** It uses the KG class names of `schema/kg_schema.yaml`
(ADR-0004), stores the concrete DEXPI class as `dexpiClass`/`dexpiClassUri`, and stores the detected
version once per document (`SourceDocument.dexpiVersion`, plus the declared `schemaVersion` and
`applicationVersion` on `DexpiModel`). Where the 1.x and 2.x names differ, the current name is used
and the version profile records the old one (`version_names` in the schema). References are resolved
by the reader into element keys (ADR-0005), so that 1.x node indices never leave the reader
(FR-MOD-006), which is exactly the 2.x shape (digest 4, design implications).

**Extension point for 2.x (FR-ING-014).** A 2.x reader is a new module under `readers/dexpi_xml/`
and one new registry entry. It may import shared helpers (class-URI handling, generic-attribute
records, key derivation) from `readers/common/` (ADR-0008), but no 1.x module changes. New model
content that 2.x needs (for example the Process package of 2.0) is added to the schema and model as
new classes, not by changing existing ones. The FR-ING-014 test hashes the 1.x reader modules
before and after registering a test-only 2.x stub.

**Rules and versions.** Rules never sniff the version. A rule that depends on the version (header
values, class tables) gets the profile through `SourceDocument.dexpiVersion` and the profile
registry. Only category A rules see the raw XML or the XSD result (FR-RUL-007).

## Consequences

- Positive: adding 1.4 costs a profile and a test module; adding 2.x costs a reader package and a
  registry line; the builder, exporters, rules and visualisation do not change (FR-ING-006, FR-ING-014).
- Positive: version differences are visible in one place per version (the profile and its hooks),
  which makes the review of version-specific behaviour concrete.
- Positive: the KG and its IRIs do not depend on the serialisation: the same element key gives the
  same IRI whichever reader built it (ADR-0005).
- Negative: the shared Proteus core must not encode 1.3-only assumptions. Brief 018 found 1.4 changes
  (for example `ConceptualObject` and new compositions); each difference that affects the mapping
  needs a profile entry or a hook, and a 1.4 fixture that exercises it (FR-ING-012).
- Negative: `ConceptualModel` compositions differ between versions (1.4 adds `Notes`,
  `ActuatingElectricalSystems`, `MeasuringSystems`; tables). Elements the profile does not map are
  counted in the mapping-coverage summary (FR-ING-011), not silently dropped.
- Closed: the 1.4 `ApplicationVersion` value is sourced: spec14 4.4, p. 46, "ApplicationVersion:
  fixed value 1.4" (checked in review 025 §2); the 1.4 profile takes it from the 1.4 tables.

## Sources

- docs/research/dexpi-spec-digest.md sections 1.1, 1.3, 1.5, 2.6, 2.8, 4 (keys `spec13`, `spec14`,
  `spec201`, `proteus-gh`, `proteus-411rc1-xsd`, `gl-spec-src` in docs/sources.md).
- Brief 018 class tables, `src/dexpi_kg/spec/dexpi_1_3.yaml` and `dexpi_1_4.yaml` (reviewed in
  review 025 §2): class counts, `ConceptualObject`, `MeasuringSystem` (spec14 9.18).
- docs/requirements.md draft 4: FR-ING-002, -003, -006, -011, -012, -014; FR-MOD-001, -002, -006;
  FR-RUL-A1, FR-RUL-007; §6.5.1; §10 OQ-4.
- ADR-0004 (canonical model and KG), ADR-0005 (element keys), ADR-0008 (parser, shared helpers),
  ADR-0009 §2 (reserved IDs).
- Review 025 (M2, M4, M8 keying, m3) and brief 026; brief 027 (association types in the tables).

## Amendment 2026-10-08: the association lookup as built (briefs 037 and 038)

This section records how the association-type map is looked up in the readers (brief 037,
`readers/proteus/associations.py`) and used by the knowledge graph builder (brief 038). The decision
above is not rewritten; where it differs, this amendment applies.

1. **Why the wording changes.** The decision says that the owner class is "the DEXPI class of the
   element that holds" the `<Association>`. That finds only the forward side. The class tables list
   each association attribute once, on the class that owns it, with its forward `association_type`
   and its `opposite_association_type`. An element that writes the inverse `Type` (for example a
   valve writing "is referenced by") does not own the attribute, so the inverse side can only be
   found through the class of the referenced element.
2. **The key stays (owner class, attribute name).** Nothing about the map changes; only the lookup
   uses both ends of the association.
3. **The exact lookup.** For an `<Association Type="T" ItemID="x">` held by element h:
   - the class of an element is its `ComponentClass`; if it has none, its tag; if the tag is not a
     class of the tables, the canonical kind of the element;
   - **forward candidates:** the association attributes of h's class, inherited ones included, whose
     `association_type` equals T and whose target type x's class satisfies (class-table ancestry);
   - **exactly one forward candidate:** it wins, and the association's side is `forward`;
   - **several forward candidates:** the association stays unresolved (ambiguous);
   - **no forward candidate:** the inverse candidates are the association attributes of x's class
     whose `opposite_association_type` equals T and whose target type h's class satisfies. Exactly
     one inverse candidate wins, and the side is `inverse`; none or several leave the association
     unresolved;
   - a class that is not in the tables does not filter the candidates of the other end;
   - an unresolved association keeps `dexpi_attribute` and `side` empty and becomes an
     `ASSOCIATED_WITH` edge with its verbatim `associationType`. Nothing is resolved by guesswork.
4. **What the builder does with the result.** It looks the attribute (`OwnerClass.AttributeName`)
   up in the schema field `dexpi.attributes`. A listed attribute gives one edge of that relationship
   type in the direction of the attribute:
   - from the holder to the target on the `forward` side;
   - from the target to the holder on the `inverse` side.

   Both sides of a pair merge into one edge, with `declaredBy` `forward`, `inverse` or `both`, as
   decision record 0004 section 3 says. The edge's provenance is the first forward `<Association>`,
   else the first inverse one.

   An attribute that the schema does not list gives `ASSOCIATED_WITH`. So does a typed edge whose
   endpoints do not fit the relationship's main domain and range: the amendment to decision record
   0004 explains this fallback.

## Amendment 2026-10-12: one version family, patch levels of a known SchemaVersion (brief 069)

User decisions of 2026-10-12 (journal), on top of the family principle of 2026-10-11:

1. **One definition of the version family.** `same_version_family` (`src/dexpi_kg/spec/version_family.py`)
   is used by DEXPI-CONF-005, DEXPI-CONF-007, the reader registry and the schema validation. Levels are
   compared as digit strings without leading zeros (`1.03`, `01.3` and `4.01` belong to no family); the
   fixed value is a prefix of the observed value by whole levels; a trailing `.0` is equal only on the
   observed side's extension (`4.2` and `4.2.0` are one family, a fixed `2.0` does not accept `2.5`).
2. **A `SchemaVersion` of the schema's family gives no schema finding.** When the XML schema validator
   reports the fixed-value error on `PlantInformation@SchemaVersion` and the file's value is in the family
   of the value the schema fixes (`4.2.0` against the 4.2 schema), that error is not a finding; every other
   schema error still is. This replaces the sentence above that a `4.2.0` file gets the fixed-value error.
3. **The reader accepts a further patch level of a known `SchemaVersion`** (`4.2.1`, `4.1.2`): the table
   above reads "`SchemaVersion` in {...} or a further patch level of one of these values". The known value
   with the most levels that is a prefix decides the reader and the schema (`4.1.1.3` goes with `4.1.1`,
   `4.1.2` with `4.1`). The file is validated against the schema of the known value and its entry in
   `findings.json` carries a `versionNote` (and `report.html` a line) saying that the exact release is
   unknown; the note is not a finding (findings schema 1.1.0, decision record 0009). A value that is no
   release of a known value (`4.10`, `4.3`, `4.01`, `4.0.1`) stays `unsupported-version`.

## Amendment 2026-12-19: the DEXPI XML 2.x reader

The `dexpi-xml-2` stub is replaced by a reader of DEXPI 2.0 and 2.0.1 files ("DEXPI XML", root `Model`; specification 2.0.1, section 2.1). It follows the extension point above. The new modules are under `readers/dexpi_xml/`: `reader.py` (the stages), `mapper.py` (the tree to the canonical model), `classes.py` (the class model), `values.py` (`Data` to generic attributes) and `data/` (derived data files). Shared tables are in `readers/common/canonical.py`. The registry entry changes its factory and nothing else. No module under `readers/proteus/` changes. `stub.py` is deleted, and the FR-ING-014 test registers its own test-only reader as before, now hashing the `dexpi_xml` modules as well. `xsd.py` is unchanged. The equivalence of the 2.0.1 reference P&ID and its 1.3 counterpart C01V04 is tested in `tests/readers/test_dexpi_xml_equivalence.py`. Its differences K1 to K7 are listed there.

**Class model.** The DEXPI XML schema checks only the generic `Object`/`Data`/`Components`/`References` structure. The classes, their inheritance and their properties are defined in the model files `Core.xml` and `Plant.xml` of the specification. `scripts/derive_dexpi_xml_tables.py` derives a JSON table from the hash-pinned published files: 342 classes and the enumerations with their literals and `rdl_uri`. The table is committed, with its source in `vendor/dexpi/SOURCE.md`, under CC BY 4.0.

Assumptions (each one line of reason; the tests name them where they matter):

- **R-01** The version-family label is `2.0` for DEXPI 2.0 and 2.0.1, and `file_format` is `dexpiXml`. The two releases share one schema, and rules key on the family.
- **R-02** The exact release is read from the `Import@source` addresses (`/models/<release>/Core.xml`, `Plant.xml`) and stored as `DexpiModel.schema_version`. This is the field of the 1.x analogue (the schema release) and needs no new model field. The published 2.0 files import `/models/2.0.0/`: `2.0`, `2.0.0` and `2.0.1` are the releases known exactly.
  - A further patch level of 2.0 (`2.0.7`), several releases, or no import gives a `version_note`.
  - A release of another family (`3.0`) gives `unsupported-version` (`unknownDexpiXmlRelease`).
  - A model file (classes, no `Object`) gives `unsupported-version` (`dexpiXmlModelFile`).
- **R-03** The header comes from the `Core/EngineeringModel` data. `ExportDateTime` is split at `T` into `export_date` and `export_time`. `OriginatingSystemName`, `...VendorName` and `...Version` go to `originating_*`. `application` and `application_version` stay None, because 2.0 has no such header values. A file without an engineering model gives the parse finding `noEngineeringModel` (status partial).
- **R-04** The canonical kind of a class is decided in three steps:
  1. A table of six anchors: `Diagram`, `MetaData`, `PlantMetaData`, `Chamber`, `Pipe`, `PipingNode`. Their 2.0 names or structure differ from 1.x.
  2. For a `Plant/` class, the same simple class name in the 1.4 and then the 1.3 class table, through the Proteus tag of that entry. 2.0.1 kept the 1.x class names; this covers 228 classes.
  3. The nearest supertype (`ProcessSafetyFunction` becomes a process instrumentation function).

  `dexpi_class` is the 2.0 simple name and `dexpi_class_uri` is the class's `rdl_uri`. The 1.3 name is the same except for the renames the anchors list.
- **R-05** Every `Data` of a mapped object becomes a generic attribute, so nothing is lost. It gets `set_name` `DexpiAttributes` when the class defines that data property, and None otherwise. The typed fields (tag name parts, numbers, line number, fluid code and so on) are filled from these attributes with the field table of the 1.x reader.
- **R-06** Values are converted as follows:
  - A scalar keeps its text and gets the format `string`, `integer`, `double`, `boolean` or `dateTime`.
  - `Undefined` becomes value None.
  - `DataReference` becomes the literal name, with the literal's `rdl_uri` as `value_uri` and the enumeration as `type_name`.
  - `PhysicalQuantity` becomes value, `units` and `units_uri`.
  - `MultiLanguageString` becomes one attribute per language.
  - Any other aggregated value is flattened to `Property.Member`.
- **R-07** A segment's chain is its `Items` plus its `Pipe` connections. They are ordered by walking the connections from the segment's `SourceItem` (forward first, then backward), because 2.0 connections are unordered. Without a `SourceItem`, the walk starts at a pipe whose source end is open, else at an item that starts a connection and ends none. What the walk does not reach follows in document order.
  - A `DirectPipingConnection` orders the chain and is no entity, since 1.x has no counterpart.
  - Resolved pipe and connection ends are consumed when they order the chain or are the segment's connection; any other end stays as an association without `dexpi_attribute` (revised 2026-12-26, see R-07a below). An unresolved end stays as an association without `dexpi_attribute`.
  - The node a pipe ends at is not stored, because the model has no field for it.
- **R-08** A `References` element becomes an association per referenced id. Its `association_type` is the property name, and its `dexpi_attribute` is `DeclaringClass.Property` with side `forward` when the target's class satisfies the property's type (else None), so the schema's typed relationships apply unchanged.
  - The ends of a segment or pipe are kept with the 1.x attribute names `FromID`/`FromNode`/`ToID`/`ToNode`; all other references use `ItemID`.
  - A token without `#` is `unsupportedForm`.
  - A node end that names no node is `notFound`; one that names a mapped object that is no piping node is `notANode` (revised 2026-12-26, R-08a below).
- **R-09** A piping node's `node_index` is its 1-based position in the owner's `Nodes`. `node_type` and `node_flow` stay None, and so do the `flow_in` and `flow_out` of items, because 2.0 has none of these.
- **R-10** 2.0 has no signal nodes. A signal conveying function keeps its `Source` and `Target` references as associations and has no `SegmentConnection`. Its graph edges `HAS_LOGICAL_START`/`HAS_LOGICAL_END` are those of 1.3.
- **R-11** Element keys follow ADR-0005:
  - An object with an id is keyed `id:` + id; a duplicate gets `~k`.
  - An object without one is keyed by the parent key plus its path, for example `id:ActuatingSystem1/Components[2]/Object[1]`, where `Components[n]` counts the parent's `Components` elements.
  - The root is `/Model[1]`.
  - An association has the key of its `References` element, plus `/objects[k]` when it lists several ids.
- **R-12** Graphics and out of scope (not mapped in this iteration, counted per FR-ING-011):
  - Graphics: everything inside the diagram except its `Data`, and every object of `Core/Diagram.` or `Plant/Diagram.` without a kind. They are counted in `graphics_counts`, and the diagram itself becomes the `Drawing`.
  - Out of scope: `ShapeCatalogues` is counted as `shapeCatalogue`, and the `Process` package as `processModel`. That name has no schema entry yet (open).
- **R-13** Coverage counts an `Object` under its `type` and every other element under its tag, as a Proteus element is counted under its tag.
- **R-14** An object whose class is unknown or has no kind is unmapped with everything inside it, as an unmapped Proteus element is. Examples are `Core/Note`, a second persistent identifier and `ObjectReference`. A reference to such an object is `targetNotModelled`, with `target_kind` `dexpiClass` when the class is known and `proteus` otherwise (the enumeration has no neutral value; open).
- **R-15** The reader validates against `data/DEXPI_XML_Schema_2_0_1.xsd`, the vendored 2.0.1 schema with its internal entities expanded. The safe parser expands no entities and refuses a schema with a document type declaration. `xsd_paths` `2.0.1` (or `2.0`) overrides it.
- **R-16** Status: a parse finding (document type ignored, depth exceeded, no engineering model) gives partial, and a file that is not well-formed gives failed. A duplicate id or a dangling reference gives no reader finding, as in the 1.x reader; the rules report them.
- **R-17** An `Import` other than the DEXPI Core, Plant, Process and MetaData models and the Builtin meta model is an extension model (Process and MetaData added 2026-12-26, R-17a below) (`readers/dexpi_xml/imports.py`). Such files come, for example, from a converter that adds `CustomEquipment` or `X_P13` class extensions.
  - It is read only when `source` is a relative file name that stays inside the input file's folder after symbolic links are resolved. Reading uses the safe parser and the context's size and depth limits, and nothing is ever fetched over the network.
  - Its `ConcreteClass`/`AbstractClass` entries are added, for that file only, under the import's prefix (`P13/CustomEquipment`). Their supertypes are written with the extension's own prefixes for Core and Plant, so their kind falls through to the nearest known supertype (R-04). `dexpi_class` is the extension class name and `dexpi_class_uri` is None.
  - A property declared on an extension class counts as a class-model property (`set_name` `DexpiAttributes`). A `ClassExtension` property, written `P13/AngleValve_P13.part1`, becomes a generic attribute named `part1` in the set `P13/AngleValve_P13`, so it stays apart from the DEXPI attributes and can be traced to its extension. A `ClassExtension` reference property gives an association without `dexpi_attribute`.
  - An extension import that is missing, refused (remote, absolute, outside the folder), too large, too deep, not well-formed or not a `Model` gives one `parse` finding (severity important, reason `importNotRead`, evidence `source`, `prefix`, `cause`), and the file is partial. Its classes then stay unmapped (R-14).
  - Imports inside the extension model are not followed.
- **R-18** (2026-12-20) An extension model that is itself one of the input files, and that another input file imports under the rules of R-17, is not analysed as an input of its own (`imported_model_files` in `readers/dexpi_xml/imports.py`, called by `api.analyse`).
  - No reader runs on it. Its file record has the reader status `skipped`, which the findings schema already allowed and which only the orchestration sets (a reader still cannot return it), and a version note naming the importing files. It gets no finding and no graph.
  - It counts only if its root `Model` declares classes and holds no object (the same test that gives `dexpiXmlModelFile`), it is within the size limit, and a local `Import@source` of another input names it. Candidates are sniffed first; only a named one is parsed, with the safe parser.
  - A model file that no input imports, or that is given alone, is still refused as before (`unsupported-version`, reason `dexpiXmlModelFile`, critical), because then it is the only thing the user asked to analyse.
  - Reason: a converted folder holds each plant file beside its extension model. Before R-18, every such folder gave one critical finding per extension model, although the model had been read correctly as part of its plant file.

### Amendment 2026-12-26: review fixes of the DEXPI XML reader

A code and security review of the reader found ends of a segment that were dropped, prefixes that were not read, and work that was not bounded. The following assumptions revise or add to those above. Tests: `tests/readers/test_dexpi_xml_mapping.py`, `test_dexpi_xml_imports.py`, `test_dexpi_xml_scaling.py`.

- **R-07a** A side of a segment (source or target) that has no own end (`SourceItem`, `TargetItem`) takes the outer end of the chain's first or last connection: the item where the walk of R-07 starts or stops, when that item is outside the segment, with the connection's node on that side if the segment states none. The reference keeps the provenance of the pipe's `References`. Every other resolved connection end that neither orders the chain (an own item, or a node of one) nor is an end of the segment's connection is kept as an association, so no stated end is lost. Reason: `complete-plant.xml` lost the edge between `GlobeValve1` and `Pipe3` of its second segment, which states only its target, and DEXPI-CONF-031 reported the segment as having one end.
- **R-07b** The walk indexes the connections by their source and target items, and the chain by a set, so ordering a segment is linear in its size. Its result is unchanged.
- **R-08a** A `References` names each id once: a repeated token is dropped. Only the first token of the first `References` of an end is the end; a further token or a further `References` of the same end is kept as an association instead of being dropped. A `SourceNode` or `TargetNode` that names a mapped object which is no piping node is unresolved with the reason `notANode` (KG schema 0.5.0), not `notFound`, because the id exists.
- **R-08b** A file keeps at most 10 000 unresolved-reference records (`ReaderContext.max_unresolved_references`). Past the limit, a reference is not recorded, and one `parse` finding (severity important, reason `unresolvedReferencesOmitted`, evidence `limit`, `omitted`) counts the rest; the file is then partial. This follows the limit of schema violations.
- **R-17a** The Process and MetaData models of a release (`https://data.dexpi.org/models/<release>/Process.xml`, `MetaData.xml`; the 2.0.1 Core and Plant models import the latter) are known models: their import is never read and does not make the file partial. The extension imports of one file are bounded. An import of the file itself is refused (cause `selfImport`). Each target file is parsed once, and a further import of it, under another prefix, reuses it. At most 16 extension imports are considered (`ReaderContext.max_extension_imports`); one finding (reason `importLimitReached`, evidence `limit`, `notRead`) names how many further ones were not read. The files read stay within 100 000 000 bytes together (`max_import_bytes`; cause `importBytesExceeded`). These limits are not settings of the configuration file.
- **R-17b** The `Import` prefixes of the file name its models. They are read once per file (`imports.instance_prefixes`): a known model's prefix maps to its name (`C` for `.../Core.xml` is `Core`), an extension model's prefix to itself. Every class name the mapper compares (`Object@type`, `AggregatedDataValue@type`) and every enumeration literal (`DataReference@data`) is read with them, as R-17 reads the supertypes of an extension model. A file that imports Core and Plant under other prefixes gives the graph of the standard prefixes. The graphics reader reads them too (decision record 0012, G-15).

## Amendment 2026-12-22: the rules on DEXPI XML (catalogue 1.13.0)

The reader-to-rule contract for a DEXPI XML file widens in three points; the 1.x contract does not change. The rules themselves are in `rules/catalogue.yaml` (1.13.0) and the audit in `rules/README.md`, "DEXPI 2.0".

- **R-19** The raw-XML view of a DEXPI XML file carries the file's class model: `RawXmlView.class_model` (`readers/coverage.py`), reached by the rules as `RawXmlAccess.class_model` (`rules/context.py`). It is the per-file model of R-17 (the 2.0.1 classes plus the classes and class extensions of the extension models the file imports). A Proteus file has `None`; its rules keep reading the 1.x class tables.
  - Reason: which classes exist, which properties they have, their multiplicity and their types is the class model, not the XML schema (specification 2.0.1, 2.1.2). The rules need the same model the reader mapped with, extensions included, or they would report every extension class as unknown.
  - The rule modules still import no reader and no XML library (`tests/rules/test_rule_engine.py`); they see the model as an opaque object with the methods of `readers/dexpi_xml/classes.py`.
  - The view also carries the file's `Import` prefixes as the reader read them (`RawXmlView.prefixes`, `RawXmlAccess.prefixes`; R-17b), and the rules read every type and literal with them, so that a file importing Core as `C` is judged as one importing it as `Core` (review of 2026-12-26).
- **R-20** The derived class table (`data/classes_2_0_1.json`, `scripts/derive_dexpi_xml_tables.py`) also holds the data types: for each data type of `Core.xml` and `Plant.xml` and the eight Builtin primitives (specification 2.0.1, 2.2.10) its kind (`string`, `double`, `enumeration`, `aggregated`, `abstract`, ...), its supertypes and, for an aggregated data type, its properties and type parameters. Each property keeps the bindings of its bound data types (`CylinderLength`: `PhysicalQuantity` with `UnitType` bound to `LengthUnit`) as `Property.bindings`. The classes and enumerations are unchanged; the input hashes are the same.
  - Reason: DEXPI-CONF-042 to -044 judge a value against the property's type and a unit against the bound unit type. The Builtin types are not in the published model files, so the script lists them, with the section as source.
- **R-21** The engine runs a `raw-xml` rule on a file of its serialisation only: a rule whose `applies_to_versions` names a Proteus version (1.3, 1.4) runs only on a Proteus file, and a rule that names none (DEXPI-CONF-039 to -047, `['2.0']`) only on a DEXPI XML file, whatever else the catalogue says. The `xsd` layer runs on every file, because the 2.0 reader validates (R-15): DEXPI-CONF-001 (1.2.0) reports the violations of a DEXPI XML file against the 2.0.1 schema, and the reader's `xsd-unavailable` finding covers the case where the schema cannot be compiled.
  - Reason: before, the engine kept every `xsd` and `raw-xml` rule off DEXPI XML. The schema result was then recorded but never reported, so a 2.0 file with a duplicate id looked valid.
- **R-22** What R-16 leaves to the rules is now reported for DEXPI XML: a duplicate or malformed id by DEXPI-CONF-001 (the schema types `Object@id` as `xsd:ID`); a `#id` that names no object of the file by DEXPI-CONF-045, also outside the mapped model (graphics, unmapped objects); a name-form reference (`unsupportedForm` of R-08) by DEXPI-CONF-030 (1.1.0), on any reference property including the four ends of a segment or connection. A reference to an object of a class that the property does not take is no typed edge (R-08), so DEXPI-CONF-028 never sees it; DEXPI-CONF-046 reports it from the raw XML.
- **R-23** (review of 2026-12-26) A file that imports release `2.0` or `2.0.0` is read and judged with the 2.0.1 class model plus the one 2.0.0 name that 2.0.1 replaced and that a file can hold: the unit enumeration `Core/PhysicalQuantities.PercentageUnit`, with its literal `Percent`, as a subtype of its successor `RatioUnit` (`ClassModel.for_releases`). A 2.0.0 percentage is then a valid unit (DEXPI-CONF-044) and its literal has its address in the graph. In a 2.0.1 file the old name is still reported.
  - Reason: the model sources of the two releases (tags `V2.0.0` and `V2.0.1` of <https://gitlab.com/dexpi/Specification>, `src/model`) were compared on 2026-12-26. Besides this rename, 2.0.1 adds `ProcessSafetyFunction`, declares `TubeBundle` on `Heater` instead of `ElectricHeater`, and relaxes opposite multiplicities that the rules do not judge. None of these gives a finding on a valid 2.0.0 file. The 2.0.1 names are also accepted in a 2.0.0 file: the rules do not keep a second class table.
- **R-24** (review of 2026-12-26) The imports of an extension model are not followed (R-17), so a class of the extension can have a supertype that the class model does not hold (`ClassModel.is_complete`). What it inherits is unknown: DEXPI-CONF-040 does not report a property that is not found on such a class, and DEXPI-CONF-046 does not report an object of such a class. What the known supertypes give is judged as before.
