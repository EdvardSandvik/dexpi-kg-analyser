# DEXPI 1.3 and 1.4 class, attribute, enumeration and unit tables

Date: 2026-10-07.

Data files: `src/dexpi_kg/spec/dexpi_1_3.yaml` and `src/dexpi_kg/spec/dexpi_1_4.yaml` (same structure).
This document says how they were built, what they contain, what they do not, and how 1.3 and 1.4 differ.
"Spec says" statements cite the section and printed page of the PDF; "Interpretation" is mine.
Source keys are defined in `docs/sources.md` and in the `sources` block of each YAML file.

## 1. How the tables were built

1. Downloaded to a scratch folder (not the repository), hash-checked, then opened: the DEXPI P&ID Specification 1.3 PDF (blob at commit `fef459bf...`, as in the Digest) and 1.4 PDF (`DEXPI_PID_Specification_1.4.pdf`, master, accessed 2026-10-07), and the Proteus XSDs `4.1`, `4.1.1 release candidate 1` and `4.2` (ProteusXML repo, commit `d00e5b55...`). PDFs and XSDs are **not** stored in the repository (the Proteus XSDs have no licence; the PDFs are CC BY 4.0 but 40 MB each).
2. `pdftotext -layout` turned each PDF into text. A throw-away parser (kept in the scratchpad, not in the repository, per the brief's "YAML data files only") split the text by section number. Every class, enumeration and data type of chapters 4 to 14 has the same layout in both versions: a heading `N.M. Name`, a kind line (`Class`, `Abstract class`, `Enumeration`, `Data type`), `Supertypes`/`Subtypes` bullets, an attribute table, an "Implementation in Proteus Schema" block (`Tag`, `RDL reference`, `ComponentClass`, `ComponentClassURI`), and one subsection `N.M.K AttributeName` per attribute (multiplicity, type, Proteus mapping, `Name`, `AttributeURI`, association types).
3. The YAML was generated from the parse. Attribute entries come from the per-attribute subsections (not from the table, which wraps over pages). The attribute table of each class was used as a cross-check.
4. XSD facts (enumerations, fixed attributes, `PlantInformation` attributes) were read with lxml, with line numbers.
5. Checks run (2026-10-07):
   - Completeness against the table of contents: every `N.M.` heading of chapters 4 to 14 was parsed in both versions (the only TOC entries not parsed are the five chapter 1 to 3 headings and the "Overview" headings).
   - For each class, the attribute-table names equal the subsection names: 0 mismatches in 1.3 and 1.4 after the parser handled the attribute `NominalCapacity(Volume)` (parentheses in the name). Every class has `complete: true`.
   - Every entry has a `source`. A script walked both files: 0 entries without `source`.
   - Cross-check against the 35 public 1.3.1 examples (section 5): all 10 `Units`/`UnitsURI` pairs and all 17 enumeration `Value`/`ValueURI` pairs in the examples are in the unit and enumeration tables.

Not checked: the parse was not compared against the PDF by a second person; spot checks (Pump, TaggedPlantItem, PipingNetworkSegment, DexpiModel, NominalDiameterBreakClassification, AreaUnit) were compared with the PDF text by eye.

## 2. YAML structure (shared by both files)

Top-level keys, in order:

| Key | Content |
|---|---|
| `meta` | file format version, DEXPI version, description, licence note, one-line description of each key |
| `sources` | key to full reference for the source strings (`SPEC13`, `SPEC14`, `PROTEUS-4.1`, `PROTEUS-4.1.1RC1`, `PROTEUS-4.2`) |
| `header` | `plant_information`: the `PlantInformation` attributes the spec fixes or requires (value, requirement, source); `xsd_schema_version_fixed`: the `SchemaVersion` value each Proteus XSD fixes; `notes` |
| `classes` | class name to entry (below) |
| `enumerations` | enumeration name to `literals` (list of `{name, uri}`), `null_literal`, `source` |
| `units` | unit enumeration (`LengthUnit`, ...) to `literals` (`name` = `GenericAttribute@Units`, `uri` = `@UnitsURI`, `un_code` where given, `basis: UNVERIFIED` + `note` for the one truncated URI), `source` (start page of the section), `literals_page` (page of the literal table) |
| `quantities` | physical-quantity data type (`Length`) to its `unit_enumeration`, `nullable_type`, `generic_attribute_format: double` |
| `attribute_type_units` | attribute type name (`NullableLength`) to unit enumeration name, for looking up the legal units of an attribute |
| `datatypes` | primitive data types of the information model (name, kind) |
| `proteus_xsd` | per XSD file: `simple_types` (enumerated, with line), `attribute_enumerations` (for example `Association@Type`, `Node@Type`, `Node@Function`, `Node@Flow`), `fixed_attributes`, `plant_information_attributes` (use, type, fixed, line), `elements` (all top-level element names) |
| `graphics` | graphics-package classes: names, supertypes, subtypes, attribute names and types only, `complete: false` |
| `uncovered` | areas not covered, with reasons, each `complete: false` |
| `public_examples_check` | (1.3 file only) the 65 distinct (tag, `ComponentClass`, `ComponentClassURI`) triples of the 35 public examples and the class the table assigns to the URI |

A `classes` entry has these keys:

| Key | Meaning |
|---|---|
| `package` | `DexpiModel`, `MetaData`, `PlantStructure`, `Equipment`, `Piping`, `Instrumentation`, `Customization` |
| `abstract` | true for "Abstract class" |
| `description` | first sentence(s) of the spec definition (shortened) |
| `superclasses`, `subclasses` | as listed by the spec; `ancestors`: transitive closure of `superclasses` |
| `xml_tag` | the Proteus tag from "Tag:" (absent when the class has no element of its own) |
| `component_class`, `component_class_uri`, `rdl_reference` | from "ComponentClass", "ComponentClassURI", "RDL reference"; absent for abstract classes ("depending on subclass") and unmapped classes |
| `component_class_uri_requirement` | `required`, `by_subclass` or `not_applicable` (below) |
| `xml_tag_in_xsd` | the tag is a top-level element of the version's primary XSD |
| `attributes` | name to `{category (data, reference, composition), multiplicity, type, implementation, generic_attribute_format, xml_name, attribute_uri, association_type, opposite_association_type, association_type_page, opposite_association_type_page, proteus_note, basis, source}` |
| `complete`, `complete_note` | `false` if the table and the parsed attribute list disagree |
| `basis` | `standard` for every entry (the source is the specification text); the value is never `practice` |
| `source` | `SPEC13 7.114 p.564`: section and start page |

`attributes[*].implementation` values: `generic_attribute_physical_quantity` (Format `double`, with `Units`/`UnitsURI`), `generic_attribute_string` (`string`), `generic_attribute_enumeration` (`anyURI`, `Value` + `ValueURI`), `generic_attribute_integer` (`integer`), `generic_attribute_multi_language_string` (`string` + `Language`), `association` (with the association type and its opposite), `xml_hierarchy` (child element), `xml_attribute_of_connection` (`FromID`, `FromNode`, `ToID`, `ToNode`), `xml_attribute`, `xml_element`, `subclass_specific`. The mapping names come from spec 3.3 to 3.6 (Digest 2.12).
Attributes of the `Customization` package (23 classes, such as `CustomStringAttribute.Value`) have no classified `implementation`; their mapping is in spec 3.4.

**`xml_name` differs from the attribute name.** For example `TaggedPlantItem.TagName` is written as the generic attribute `TagNameAssignmentClass` (spec 7.147.2 p. 678). A checker of generic attribute names must use `xml_name` and `attribute_uri`, not the class attribute name.

`component_class_uri_requirement` (the brief's "required or recommended"):
- `required`: the class is concrete and the spec gives it a tag, a `ComponentClass` and a `ComponentClassURI` (258 classes in 1.3, 268 in 1.4).
- `by_subclass`: abstract with a tag, but the spec writes "depending on subclass" (12 classes: `TaggedPlantItem`, `Equipment`, `NozzleOwner`, `ChamberOwner`, `PipingComponent`, `PlantStructureItem`, ...).
- `not_applicable`: no element of its own (interfaces and abstract classes such as `PipingNode`, which maps to `<Node>`, `PipingConnection`, `Pipe`).

Basis, and its strength. Spec 3.2 (p. 21, same text in 1.4): "Most classes that are used in the ConceptualModel are mapped to an XML tag name defined by Proteus Schema and to an RDL reference. Instances of these classes are serialized as an XML element with the appropriate tag name. The RDL reference is given using the ComponentClass and ComponentClassURI XML attributes." Each class chapter says "The class is implemented as a Proteus XML element with RDL reference." and lists the values. That makes the reference part of the defined mapping, but the text never says "must", and the XSD keeps both attributes optional (`PlantItem`, Proteus-4.1.1rc1:L1364-1365; Digest 2.4). **Interpretation:** `required` here means "the spec defines the mapping to include them for this class", not "the XSD rejects a file without them". This is what the Digest (2.4, rule candidate table) asked for; it lets FR-RUL-A1 (d) be limited to the classes of the table. Whether the Digest retags (d) from `practice` to `standard` is the Digest owner's decision; the statement above is the evidence for it, with the strength caveat.

## 3. Coverage

| Area | 1.3 | 1.4 |
|---|---|---|
| Classes in `classes` (chapters 4 to 10) | 315 (32 abstract) | 329 (35 abstract) |
| by package | Equipment 159, Piping 79, Instrumentation 34, Customization 23, PlantStructure 17, DexpiModel 2, MetaData 1 | Equipment 168, Piping 80, Instrumentation 35, Customization 23, PlantStructure 17, DexpiModel 5, MetaData 1 |
| Attribute entries (all classes) | 724 | 752 |
| Enumerations (chapter 11) | 28, 176 literals | 28, 176 literals |
| Unit enumerations (chapter 12) | 17, 71 literals | 17, 71 literals |
| Physical-quantity types | 17 | 17 |
| Primitive data types | 20 | 21 (adds `Boolean`) |
| Graphics classes (chapter 13, names only) | 11 | 89 |
| XSD enumerations | from Proteus 4.1.1 RC1 and 4.1 | from Proteus 4.2 |

Scope: this is the whole of the DEXPI information model for the P&ID packages, not only the classes the examples use ("breadth over depth"). The classes the 35 examples use are all inside it (section 5), as are their superclasses.

The classes the brief names, with their section in SPEC13 (page of the section start in the YAML): equipment (`Equipment` 7.74 p. 390, `Pump` 7.114, `Vessel` 7.155, `TaggedPlantItem` 7.147 p. 676, `NozzleOwner` 7.108; 159 classes), `Nozzle` (7.107 p. 537), piping (`PipingNetworkSegment` 8.54 p. 834, `PipingNetworkSystem` 8.56 p. 859, `PipingComponent`, `PipingConnection`, `Pipe`, `PipeOffPageConnector`, `PropertyBreak`), instrumentation (`ProcessInstrumentationFunction` 9.22 p. 970, `InstrumentationLoopFunction` 9.15 p. 946, `ProcessSignalGeneratingFunction` 9.23 p. 986, `SignalConveyingFunction` 9.26 p. 997, `ActuatingFunction`, the systems and their components). Every class carries its own `source`.

### Known gaps (`complete: false` areas, also in `uncovered`)

- **Graphics (chapter 13).** Names, supertypes and attributes only. The Proteus mapping of graphics classes was not analysed; in the examples these are the `Label`, `Symbol`, shape and `PipeFlowArrow` elements. 1.3 describes graphics as informative, so it has 11 classes; 1.4 makes it normative with 89 classes (Digest 4 item 6).
- **Prose constraints** such as "The SourceNode must belong to the SourceItem" (8.53) are not extracted (they are in the Digest).
- **Descriptions, examples and RDL definitions** of attributes are not extracted.
- **Custom attribute mapping** (spec 3.4, `Set="CustomAttributes"`) is in the Digest, not the tables.
- **Inherited attributes** are not copied into subclasses; use `ancestors`. Spec diagrams show inherited ones as well, but the attribute tables list only own attributes (checked for `Pump`).
- **Enumeration symbols** (display text in the spec, e.g. "DN 100 (DIN 2448)") and **unit symbols** are not extracted (unit symbols with superscripts do not survive the text extraction); `Value`, `ValueURI`, `Units`, `UnitsURI` are what a checker needs.
- **Association types** are recorded per attribute with the opposite type (38 reference attributes in 1.3, 43 in 1.4; section 7), but the YAML does not give the full XSD-vs-spec list; the XSD enumeration is in `proteus_xsd.<file>.attribute_enumerations["Association@Type"]` (53 values, not 50 as the Digest and earlier requirements say: counted in both 4.1.1 RC1 and 4.2).
- **One-to-many `ComponentClassURI`.** The URI is not unique per class (`Blower` and `Fan` both use `.../BlowerFan`; `TaggedColumnSection` and `SubTaggedColumnSection` both use `.../ColumnSection`), and `ComponentClass` differs from the class name for 19 classes in 1.3 (21 in 1.4), for example `Fan` has `ComponentClass` `BlowerFan`, `Dryer` has `Drier`, `PlantArea` has `AreaIsa95`, `GearBox` has `Gearbox`. A checker must therefore look classes up by `(component_class, component_class_uri)` and accept several candidate classes, not compare `ComponentClass` with the class name.
- **Spec oddities taken over verbatim, not corrected:** in 1.4 `InstrumentNozzle` has `ComponentClass` `ProcessNozzle` with URI `.../RDS431675630` (the class `ProcessNozzle` has `.../RDS4316825252`); 1.4 spells the attribute `NominalCapacity(Volume)` with parentheses in `Name` and `AttributeURI`, where 1.3 has `NominalCapacityVolume`; 1.4 spells `IndustrialComplexIso10209-2012` and `PlantSectionIso10209-2012`, where 1.3 has `...Iso102092012`. Which spelling a tool should emit is `UNVERIFIED`; the 35 official 1.3.1 examples use the 1.4 spellings (section 5).

## 4. The 1.3 to 1.4 differences

Everything below was compared mechanically between the two YAML files and checked against the PDF text; section numbers are those of the 1.4 PDF where they differ (the DexpiModel class is 4.3 in 1.3 and 4.4 in 1.4).

### 4.1 Header

| Item | 1.3 | 1.4 | Source |
|---|---|---|---|
| `ApplicationVersion` | "1.3" | "1.4" | SPEC13 4.3 p. 38-39; SPEC14 4.4 p. 45 |
| `SchemaVersion` | "4.1" | "4.2.0" | same |
| `Application`, `Discipline`, `Is3D` | "Dexpi", "PID", "no" | same | same |
| Proteus schema | 4.1 (spec text); the examples use 4.1.1 RC1 | 4.2.0 (spec text) | SPEC13 chapter 3 p. 21 (Digest 1.3); SPEC14 chapter 3 |
| XSD fixes `SchemaVersion` | 4.1: "4.1"; 4.1.1 RC1: "4.1.1" | 4.2: **"4.2"** (not "4.2.0") | Proteus-4.1:L1273; Proteus-4.1.1rc1:L1283; Proteus-4.2:L1288 |

The 1.4 spec and the 4.2 XSD disagree (Digest 1.3 item 6). A file with `SchemaVersion="4.2.0"`, as spec 1.4 requires, fails the published 4.2 XSD; a file with "4.2" satisfies the XSD but not the spec. This matters for FR-RUL-A1 (b) if 1.4 files are accepted later.

### 4.2 Classes

- **Added in 1.4 (22):** `AccessNozzle`, `CustomNozzle`, `InstrumentNozzle`, `ProcessNozzle` (subclasses of `Nozzle`); `ConceptualObject` (new common superclass, see below); `CustomInlineMeasuringElement`, `CustomMeasuringSystemComponent`, `InlineMeasuringElement`, `InlineMeasuringElementReference`, `MeasuringElement`, `MeasuringSystem`, `OfflineMeasuringElement`; `EquipmentVent`, `Vent`, `VentLine`; `Mount`; `Note`; `PersistentIdentifier`; `Sensorwell`, `SensorwellReference`; `TransmissionDriver`, `TransmissionSystem`.
- **Removed in 1.4 (8), replaced by renames:** `ProcessSignalGeneratingSystem` to `MeasuringSystem`; `PrimaryElement` to `MeasuringElement`; `InlinePrimaryElement` to `InlineMeasuringElement`; `InlinePrimaryElementReference` to `InlineMeasuringElementReference`; `OfflinePrimaryElement` to `OfflineMeasuringElement`; `CustomInlinePrimaryElement` to `CustomInlineMeasuringElement`; `CustomProcessSignalGeneratingSystemComponent` to `CustomMeasuringSystemComponent` (these pairings are Interpretation from the parallel names and from the supertype changes of the flow-meter classes, e.g. `ElectromagneticFlowMeter` has `InlinePrimaryElement` in 1.3 and `InlineMeasuringElement` in 1.4; the spec text shown does not say "renamed"). `VentilationDevice` (1.3, a `PipeFitting`) has no clean successor: 1.4 adds `Vent`, `VentLine` and `EquipmentVent` (Interpretation). Matching tag changes: `<ProcessSignalGeneratingSystem>` to `<MeasuringSystem>`, `<ProcessSignalGeneratingSystemComponent>` to `<MeasuringSystemComponent>`, `<InformationFlowOffPageConnector>` to `<SignalOffPageConnector>`, `<InformationFlowOffPageConnectorReference>` to `<SignalOffPageConnectorReference>`; the first two and `<Note>` mirror the Proteus 4.2 change list (Proteus-4.2 header: "rename <ProcessSignalGeneratingSystem> to <MeasuringSystem>", "add <Note>"). **The signal off-page connector tags are a 1.3 spec/XSD inconsistency:** in SPEC13 six classes (`SignalOffPageConnector`, `FlowInSignalOffPageConnector`, `FlowOutSignalOffPageConnector`, `SignalOffPageConnectorReference`, `SignalOffPageConnectorObjectReference`, `SignalOffPageConnectorReferenceByNumber`) are mapped to the tags `<InformationFlowOffPageConnector>` and `<InformationFlowOffPageConnectorReference>`, which are not elements of the 4.1.1 RC1 XSD (the XSD has `SignalOffPageConnector` and `SignalOffPageConnectorReference`; `xml_tag_in_xsd: false` in `dexpi_1_3.yaml` for these six classes). SPEC14 and Proteus 4.2 agree on the `Signal...` tags (`xml_tag_in_xsd: true` for all 1.4 classes). A conformance check that compares tags with the 1.3 table must therefore treat those two tag names as a known spec error (Interpretation: the XSD wins for validation, and the examples contain no such elements).
- **New superclass `ConceptualObject`** (with `PersistentIdentifiers`, `ReferencedNotes`, 1.4 only): most 1.3 classes that had `CustomAttributeOwner` as a superclass now also have `ConceptualObject` (all `TaggedPlantItem`, `TechnicalItem`, `PipingNetworkSegment`, `Nozzle`, ...). 1.4 chapter 4 also adds `Note` (4.5, tag `<Note>`, Proteus 4.2) and `PersistentIdentifier` (4.6; the XSD has had the `PersistentID` element since 4.1.1 RC1, L551-557).
- **`Nozzle`:** a single class in 1.3 (`RDS415214`, 7.107); in 1.4 it has four subclasses (`AccessNozzle` `sandbox.dexpi.org/rdl/AccessNozzle`, `ProcessNozzle` `RDS4316825252`, `InstrumentNozzle`, `CustomNozzle`), and still has `<Nozzle>` as tag. **Row 11 of the notebook review:** in 1.3 `<Nozzle>` elements carry only `ComponentClass` `Nozzle` (the table has no subclass); in 1.4 they may carry the four subclass values. The tag `<Nozzle>` is still the reliable key.
- **`Equipment`:** `GearBoxes` removed; `TransmissionSystems`, `DrivingTransmissionSystem`, `Mounts` and `Vents` added; supertype `TransmissionDriver` added.
- **Heat tracing:** `HeatTracingType`, `HeatTracingTypeRepresentation`, `LowerLimitHeatTracingTemperature` moved from `CheckValve`, `OperatedValve`, `PipeFitting` and `CustomPipingComponent` up to `PipingComponent`.
- **Other attribute changes** (24 attributes added and 14 removed across the classes present in both versions; counted from the YAML): `ElectricHeater` now extends `Heater` (was `HeatExchanger`) and gains `DesignHeatTransferArea`, `DesignHeatTransferCoefficient`; `CustomHeater` gains `DesignHeatTransferArea`, `DesignHeatTransferCoefficient`, `DesignPower`, `TubeBundle`; `CustomPipeFitting` gains four `LocationNominalDiameter*` attributes; `PipeOffPageConnector` gains `PipeConnectorNumber` (generic attribute name `PipeConnectorNumberAssignmentClass`) and `PipeConnectorDescription`; `SignalOffPageConnector` gains `SignalConnectorNumber` and `SignalConnectorDescription`; `ConceptualModel` gains `ActuatingElectricalSystems`, `MeasuringSystems`, `Notes` and loses `ProcessSignalGeneratingSystems`; `ProcessSignalGeneratingFunction.Systems` has type `MeasuringSystem`; `NominalCapacity(Volume)` name and URI (section 3).
- **Enumerations and units:** the same 28 enumerations and 176 literals, the same 17 unit enumerations and 71 literals. No URI changed. (Handoff 018 reported `Tempering1061` to `Tempering1045`; that was an extraction artefact, the page number printed after the URI was glued on. Both versions have `http://sandbox.dexpi.org/rdl/Tempering`; review 025 M9, fixed in brief 027.) Data types: `Boolean` added in 1.4.
- **Graphics:** 11 classes in 1.3, 89 in 1.4 (Digest 4 item 6).

### 4.3 What this means for the checker (Interpretation)

- A `ProcessSignalGeneratingSystem` in a file is a 1.3 class; `MeasuringSystem` is its 1.4 name. A file that declares 1.3 but contains `MeasuringSystem`, or the reverse, is inconsistent with its declared version.
- The class-table rules must be run against the table of the file's declared version. A single merged table would pass 1.3 files that use 1.4-only classes.
- The official 1.3.1 examples contain 1.4-only spellings (section 5), so an exact-literal check against the 1.3 table raises findings on them; this is a documented deviation of the examples, not of the table (Digest 1.3, principle in requirements section 1).

## 5. Cross-check against the 35 public examples

`public_examples_check` in `dexpi_1_3.yaml` lists the 65 distinct (tag, `ComponentClass`, `ComponentClassURI`) triples found in `tests/fixtures/public/dexpi-1.3/*.xml` (measured 2026-10-07, ElementTree).

- **50 of 65 triples match a class of the 1.3 table by URI; for all 50 the `ComponentClass` and the tag also match** (0 mismatches).
- **15 triples are not in the 1.3 table:**
  - 13 are `<Label>` elements with `ComponentClass` values such as `ValveLabel`, `NozzleStandardLabel`, `ProcessInstrumentationFunctionLabel`, `EquipmentTagNameLabel` (URIs `http://sandbox.dexpi.org/rdl/<Name>`). They are graphics classes; all 13 names are graphics classes of the **1.4** PDF (chapter 13), where no `ComponentClassURI` is given for them (1.3 has 11 graphics classes and none of these). So FR-RUL-A1 (d) must exempt graphics elements (`Label`, `Symbol`, shapes) or it will raise a finding on every official example.
  - 2 are `<PlantStructureItem>` with `ComponentClass` `IndustrialComplexIso10209-2012` and `PlantSectionIso10209-2012`: the **1.4** spelling; 1.3 has `...Iso102092012`.
- **Generic attributes:** the examples use 115 distinct (`Name`, `AttributeURI`) pairs; 109 are in the 1.3 table. The 6 that are not: `NominalCapacity(Volume)` with the URI `.../NominalCapacity(Volume)` (the 1.4 spelling; 4 uses), `PipeConnectorNumberAssignmentClass` (1.4-only attribute; 1 use), `SymbolRegistrationNumberAssignmentClass` (51 uses; occurs only in the 1.4 PDF, graphics), and three company-specific ones (`BasfLineNumberAssignmentClass`, `PipeOffPageConnectorNumber`, `NormalStateRepresentation`, URIs under `basf.com` and `flexpi.org`; custom attributes by spec 3.4).
  - Note (brief 078 B, 2026-10-17): all 51 uses of `SymbolRegistrationNumberAssignmentClass` are on elements inside the `ShapeCatalogue`. It is the Proteus name of `Shape.SymbolRegistrationNumber` (specification 1.4 section 13.75.4, p. 1256); the specification gives no Proteus implementation for Shape (13.75), ShapeUsage (13.77) or Static (13.86), so `dexpi_1_4.yaml` records the name and the address `http://sandbox.dexpi.org/rdl/SymbolRegistrationNumberAssignmentClass` in the `graphics` block with `proteus_name_basis: practice` (as written in these examples). DEXPI-CONF-020 accepts it on shapes of a `ShapeCatalogue` only.
- **Units and enumeration values:** all 10 distinct (`Units`, `UnitsURI`) pairs and all 17 distinct (`Name`, `Value`, `ValueURI`) enumeration usages in the examples are in the tables.

Interpretation: the "1.3.1" examples are not a pure 1.3 serialisation. They adopt several 1.4 spellings and attributes. This supports the Digest's position (1.3 section 1.3) that the spec text, not the examples, defines conformance, and that deviations are reported with both values.

## 6. Consequences for the requirements (for the architect and rules engineer)

- **FR-RUL-A1 (d)** can be made `standard` for classes with `component_class_uri_requirement: required`, with the strength caveat in section 2; graphics elements (`Label`, `Symbol`, shapes, `PipeFlowArrow`) must be excluded, and the lookup is by `(ComponentClass, ComponentClassURI)` to a set of classes (section 3). Retagging in the Digest is a Digest-owner decision.
- **FR-RUL-A2** (enumeration values and units valid) can now use `enumerations`, `units` and `attribute_type_units`: for a generic attribute whose class attribute has type `NullableLength`, `Units` must be a literal of `LengthUnit` and `UnitsURI` its URI; for an enumeration-typed attribute, `Value` is a literal name and `ValueURI` its URI. The attribute is found by `xml_name`/`attribute_uri`. The XSD does not constrain any of this (Digest 2.12, 2.14). The spec fixes no unit for `NominalDiameter`: the nominal diameter is a string family plus an enumeration (`NominalDiameterStandardClassification`, 66 literals including `NULL`), not a physical quantity (Digest 2.14, re-checked: attributes `NominalDiameterRepresentation`, `NominalDiameterNumericalValueRepresentation`, `NominalDiameterTypeRepresentation`, `NominalDiameterStandard` of `PipingNode` and `PipingNetworkSegment` have types `NullableString`/`NominalDiameterStandardClassification`; `Nozzle` has the parallel `NominalPressure*` family).
- **FR-RUL-A1 (b)** `SchemaVersion` and `ApplicationVersion` per version: the `header` block.
- **Association checks:** for an `association` attribute the table gives the legal `Type` and its opposite; `SensingLocation` has subtypes `Nozzle`, `PipingComponent`, `PipingNetworkSegment` in 1.3 and adds `Mount` in 1.4 (the Digest 2.10 candidate "SensingLocation target is a legal type" needs only this list).
- **Packaging:** the YAML files are 0.55 and 0.6 MB; if they are shipped in the wheel, `pyproject.toml` must include them as package data (not changed here: the brief allows YAML only).

## 7. Reproduction

**Checker (brief 027).** `scripts/extract_dexpi_tables.py` is in the repository. `check <1.3|1.4> <pdf>` compares the YAML with the PDF text for the association types (type, opposite type, page), the UN code and literal-table page of every unit literal, and that every spec URI is a whole token of the PDF text (or wrapped over two lines); `apply` writes the association and unit fields. It needs `pdftotext`. `tests/test_spec_tables.py` checks the YAML structure without the PDF. The full class-and-attribute parser of brief 018 is still not in the repository.

**PDF identity (review 025 m2).** `meta.source_pdf_sha256` in each YAML file is the SHA-256 of the PDF the tables were checked against (2026-10-08, same hashes as the reviewer's):

| Version | SHA-256 | URL |
|---|---|---|
| 1.3 | `5b23182e98bc0350ff0b65631d399db5736bfed195f2a2afef8c1447f3777575` | blob at commit `fef459bf3f8232840cea44096e688b41582dabc0` |
| 1.4 | `9d52e0b3a80a88ea060571eda7588408d339f01c91f4e2ed732b1e2ebf5e38be` | `master`, 2026-10-08 (not pinned to a commit; see handoff 027) |

**Association types (review 025 M8).** For all 38 (1.3) and 43 (1.4) attributes implemented by `<Association>`, the YAML records `association_type` and `opposite_association_type` as printed in the PDF ("Association type for the attribute ower: ..." and "Opposite association type: ..."; the PDF misspells "owner"), with `association_type_page`. `opposite_association_type_page` is present only where the opposite line is on the next page. A type is shared by many owner classes, and one class can have two attributes with the same type (`Vessel.Agitator` and `Vessel.ColumnSections`, both "is the location of"), so a lookup key must be (owner class, attribute name); (owner class, type) is not unique.

**Other repairs (brief 027).** Six unit literals gained their UN code (Micrometre `4H`, PoundMassPerHour `4U`, PoundForcePerInchSquared `PS` in two enumerations, FootCubedPerHour `2K`, FootCubedPerMinute `2L`). `SignalConveyingTypeClassification.ConductedRadiationSignalConveying` has the URI `.../ConductedRadiationSignalConv`, truncated in the PDF itself, and is marked `basis: UNVERIFIED`. A URI scan found the page-number defect only in the two Tempering URIs: 738 spec URIs checked in 1.3 (0 not found after the fix) and 757 in 1.4 (107 of them wrapped over two lines in the PDF, each verified as an immediate continuation).

The remaining text of this section is the 1.4 method of brief 018. To reproduce: extract the text of both PDFs with `pdftotext -layout`; split by heading `N.M. Name`; read the blocks as described in section 1. The text layout is the same in both versions. The extraction is mechanical, so a PDF re-release with a different layout would need a new parser; therefore the YAML files carry the PDF version and the Specification-repository commit in `sources`.
