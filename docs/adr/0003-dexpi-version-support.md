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
