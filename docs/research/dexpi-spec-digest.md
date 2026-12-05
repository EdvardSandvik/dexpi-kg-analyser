# DEXPI specification digest (1.3 primary, 2.0 extension point)

Date: 2026-10-07.

How to read this document.
- "Spec says" blocks quote or closely paraphrase a source and give a citation. "Interpretation" blocks are mine.
- Rule candidates are tagged `standard` (a specification or the XSD requires it) or `practice` (only
  observed practice, engineering judgement, or a convention the spec leaves open). Nothing tagged
  `practice` may become a `standard` rule in the catalogue.
- Source keys are defined in the table at the end. `UNVERIFIED` marks claims I could not confirm.
- Page numbers refer to the printed page numbers of the PDFs. XSD citations are `file:line` in
  `ProteusPIDSchema 4.1.1 release candidate 1.xsd` (called **Proteus-4.1.1rc1**) unless stated. That
  file is not in the repository (license unclear, section 1.4); line numbers are for the version at
  the pinned commit given in the sources table.
- I checked every empirical statement about the examples against the 35 public DEXPI 1.3 files in
  `tests/fixtures/public/dexpi-1.3/` (called "the 35 examples").

---

## 1. Version landscape

### 1.1 Table

| Version | Release date (source) | Status on 2026-10-07 | Serialisation | Source |
|---|---|---|---|---|
| DEXPI P&ID Spec 1.2 | 2017-05-19 (GitLab release "V1.2.0") | Superseded | Proteus XML; the 1.2 example files carry `SchemaVersion="4.0.1"` (173 of 185 XML files; 1 file has 4.1.1/1.3.1, 1 has 3.3.3, 10 show no `SchemaVersion` in the first 3 kB) | [GL-SPEC-REL], [GL-TTC] |
| DEXPI P&ID Spec 1.3 (1.3.0) | PDF cover: "Released ... on June 1, 2021"; GitLab release "V1.3.0" dated 2021-05-31 | Superseded by 1.4 and 2.0 | Proteus Schema **4.1** (spec text) | [SPEC13] cover and Ch. 3; [GL-SPEC-REL] |
| DEXPI 1.3.1 | "bug fix release 1.3.1" (no date found) | The example files declare it | Proteus 4.1.1 (in the example files) | [GL-TTC] `dexpi 1.3/README.md`; example files |
| DEXPI P&ID Spec 1.4 | PDF cover: December 12, 2024; GitLab release "V1.4.0" 2024-12-11 | Superseded by 2.0 | Proteus Schema **4.2.0** (spec text; the 4.2 XSD fixes `SchemaVersion="4.2"`) | [SPEC14] Ch. 3 and PlantInformation text; [PROTEUS-GH] |
| DEXPI Process Spec 1.0 | 2020-09 (day not given) | Folded into 2.0 | n/a | [DEXPIORG-SPECS] |
| **DEXPI Spec 2.0 (2.0.0)** | **2025-10-10** (GitLab release "V2.0.0"; dexpi.org) | Superseded by 2.0.1 | **DEXPI XML** (new format, root element `Model`) | [GL-SPEC-REL], [DEXPIORG-SPECS] |
| **DEXPI Spec 2.0.1** | **2026-09-30** (GitLab release "V2.0.1"; dexpi.org) | **Current** ("Fix Release ... corrects issues identified in DEXPI 2.0") | DEXPI XML | [GL-SPEC-REL], [DEXPIORG-SPECS], [SPEC201] |

Interpretation: the project brief and journal say "DEXPI 1.3 fully supported, 2.0 designed in". The
landscape moved: 1.4 exists (Proteus 4.2) and 2.0 is now at 2.0.1. The DEXPI.org specification page
lists only 2.0.1, 2.0, 1.4 and Process 1.0 as current items; it does not list 1.3 [DEXPIORG-SPECS].
Files exported by real tools in 2026 may therefore be 1.3.x (Proteus 4.1/4.1.1), 1.4 (Proteus 4.2)
or 2.0.x (DEXPI XML). The reader layer should detect all three (rule candidate in 1.5).

### 1.2 Verification of the brief section 6 claims about 2.0

| Brief claim | Verdict | Evidence |
|---|---|---|
| "DEXPI Specification 2.0 was reportedly released in late 2025" | Correct: 2025-10-10 | GitLab release V2.0.0 `released_at` 2025-10-10 [GL-SPEC-REL]; dexpi.org lists "DEXPI Specification 2.0, Release Date: 2025-10-10" [DEXPIORG-SPECS] |
| "combines process (PFD) and plant (P&ID) models" | Correct | Spec intro: "With DEXPI 2.0, the process model is included and combined in the same specification as the plant model" [SPEC201] section 1.3; the model chapters are Core, Plant, Process ([SPEC201] contents) |
| "introduces a new, simplified serialisation" | Correct (the word "simplified" is from news/press; the spec calls it "DEXPI XML") | [SPEC201] section 2.1 "DEXPI XML"; dexpi.org: 2.0 is the "first version making use of DEXPI XML as the format" [DEXPIORG-SPECS] |
| (implicit) 2.0 is current | Outdated: 2.0.1 replaced it on 2026-09-30 | [DEXPIORG-SPECS] ("The Update Replacing DEXPI 2.0" news item); [GL-SPEC-REL] |

Spec says about the future of Proteus: "Future versions of the DEXPI P&ID Specification will skip
support for Proteus Schema, such that additional features can be added to the Graphics package"
([SPEC201], section 3.1.4 "Diagram" technical note; same text in the 1.4 PDF [SPEC14]). Interpretation:
Proteus is a legacy exchange format; 1.3 support is a backward-compatibility decision, not a
forward-looking one.

### 1.3 DEXPI 1.3 and Proteus 4.1.1: is the pairing correct?

**Verdict: partly correct. It needs a more precise statement.**

1. **Spec 1.3.0 text says Proteus Schema 4.1, not 4.1.1.** [SPEC13] p. 21: "The exchange format for
   DEXPI 1.3 is Proteus Schema 4.1 (see https://github.com/ProteusXML)". The DexpiModel mapping
   (p. 39) fixes `ApplicationVersion` to "1.3" and `SchemaVersion` to "4.1".
2. **The official 1.3 example files say DEXPI 1.3.1 and Proteus 4.1.1.** All 35 files in
   `dexpi 1.3/example pids/` carry `ApplicationVersion="1.3.1"` and `SchemaVersion="4.1.1"` in
   `PlantInformation`. The DEXPI TrainingTestCases README says the folder contains examples "for
   DEXPI 1.3 (including the bug fix release 1.3.1)" [GL-TTC].
3. **The Proteus repository publishes 4.1.1 only as a release candidate.** The ProteusXML repo holds
   `ProteusPIDSchema 4.0.1.xsd`, `... 4.1.xsd`, `... 4.1.1 release candidate 1.xsd` (added 2022-09-09)
   and `... 4.2.xsd` (added 2024-12-13). There is no file named plain "4.1.1" and no release/tag other
   than v4.0.1 [PROTEUS-GH]. The only XSD with `SchemaVersion` fixed to "4.1.1" is the release
   candidate (Proteus-4.1.1rc1:1283).
4. **Empirical check (2026-10-07, lxml).** The 35 examples validate against Proteus-4.1.1rc1 with 0
   errors, against Proteus 4.1 with 35 errors (the fixed `SchemaVersion` attribute), and against 4.2
   with 35 errors (same reason). So the XSD for "DEXPI 1.3.x as exported in practice" is 4.1.1rc1.
5. **Differences 4.1 to 4.1.1rc1** (from `diff` of the two XSDs): `Label` allowed in `PlantItem`'s
   choice (L702); `Presentation` optional (L1044); `Type`/`TypeURI` added on `GenericAttribute`
   (L1128-1130); `SchemaVersion` fixed "4.1.1" (L1283); `Symbol` allowed (L1343);
   `ActuatingElectricalSystem`, `ActuatingElectricalSystemComponent`, `ActuatingElectricalFunction`
   added (L1426-2067). The `Type`/`TypeURI` additions match the spec's custom-attribute mapping
   (spec section 3.4 requires `Type` and `TypeURI` on custom `GenericAttribute`s [SPEC13] p. 25).
6. **Spec 1.4 pairing:** "The exchange format for DEXPI 1.4 is Proteus Schema 4.2.0" and
   `SchemaVersion: fixed value 4.2.0` [SPEC14]. But Proteus-4.2.xsd:1288 fixes `SchemaVersion="4.2"`
   (commit "fix version number in 4.2", 2024-12-13). This is a spec/XSD mismatch; a 4.2.0 file would
   fail that XSD.

Rule/reader consequences:
- Accept `SchemaVersion` in {4.1, 4.1.1} for DEXPI 1.3.x and select the matching XSD per file.
- `ApplicationVersion` is fixed to "1.3" in the spec (4.3.1), in the same way as `SchemaVersion` is
  fixed to "4.1", but every official example says "1.3.1". Treat both alike: the value check is
  `standard` (spec 4.3.1), and the examples' "1.3.1" (and "4.1.1") is a documented deviation of
  the examples from the spec, not a reason to downgrade the check. The finding text must record
  both the spec value and the observed value (see section 2.2).
- Where the spec says one thing and the examples another, record both in the finding text.

### 1.4 Where to get the schemas, and licenses

| Schema | Location | License status |
|---|---|---|
| Proteus 4.0.1 / 4.1 / 4.1.1rc1 / 4.2 XSD | https://github.com/ProteusXML/proteusxml (root of repo) | **Unclear: no license file, no license header.** GitHub API reports no license; `LICENSE`, `LICENSE.md`, `LICENSE.txt` return 404. Not downloaded into the repo; used in a scratch area. |
| DEXPI XML Schema (2.0, 2.0.1) | https://gitlab.com/dexpi/Specification, `src/documentation/_static/DEXPI_XML_Schema.xsd` | No file-level notice. The spec it belongs to is CC BY 4.0 [SPEC201] license page. Downloaded to `vendor/dexpi/dexpi-2.0.1/` with the caveat recorded in `vendor/dexpi/SOURCE.md` and `docs/licenses.md`. |

The Proteus repo README says the schema is "the development and release platform for the Proteus P&ID
schema" and points to DEXPI and CII for contributions [PROTEUS-GH]. Open question for the user (also in
the handoff): ask the DEXPI e.V. or the ProteusXML maintainers to confirm a license so that the XSD can
be vendored, or fetch it at test time (network-dependent, not recommended for CI).

### 1.5 Detection of file flavour (rule candidates)

| Check | Basis | Tag |
|---|---|---|
| Root element `PlantModel` means Proteus; root `Model` means DEXPI XML (2.x) | [SPEC13] p. 39 (root `PlantModel`); [SPEC201] section 2.1 (root `Model`) | `standard` (for choosing a reader) |
| Proteus: `PlantInformation@SchemaVersion` selects the XSD | XSD fixed attribute, Proteus-4.1.1rc1:1283 | `standard` |
| DEXPI XML: `Import@source` URL contains the model version, e.g. `https://data.dexpi.org/models/2.0.1/Plant.xml` | `reference_pid.xml` lines 2-3 (2.0.1 reference P&ID) | `practice` (observed in one file; the spec does not state the URL pattern as a rule; UNVERIFIED for 2.0.0) |

---

## 2. Proteus XML structure (DEXPI 1.3)

Notation: `@X` is an XML attribute. "Spec" means [SPEC13] section and page. "XSD" means
Proteus-4.1.1rc1 line. "Ex" means the 35 examples.

### 2.1 Root and top-level layout

**Spec says.** "The class [DexpiModel] is implemented using the Proteus root element `<PlantModel>`,
i.e., a DexpiModel corresponds to an entire Proteus XML document. Note that Proteus Schema requires
that the `<PlantModel>` element contains a `<PlantInformation>` element." (Spec 4.3.1, p. 39).
`ConceptualModel` has no direct implementation: it is "a container for the conceptual content" and
its parts sit directly under `<PlantModel>` (Spec 4.2, p. 29-38). The `Diagram` is a `<Drawing>`
child of `<PlantModel>` (Spec 4.3.3, p. 40).

**XSD.** `PlantModel` (L1391) is a sequence: `PlantInformation` (required), `MetaData` (0..1),
`PlantStructureItem` (0..n), `RDLService` (0..n), `Extent` (0..1), then an unbounded choice of
`Presentation, ShapeCatalogue, Drawing, PlantArea, Equipment, InstrumentComponent,
InstrumentationLoopFunction, ProcessInstrumentationFunction, ProcessSignalGeneratingSystem,
ActuatingSystem, InstrumentLoop, InformationFlow, ActuatingElectricalSystem, SignalConnectorSymbol,
PipingNetworkSystem, ProcessInstrument, Curve, Surface, Text`. Because the tail is a choice, the
order of top-level items is free.

**Ex.** `PlantModel` has no namespace and no `xsi:schemaLocation` in the 35 examples (first lines of
`E06V01-VER.EX01.xml`). Interpretation: schema selection must come from `SchemaVersion`.

Rule candidates:
- Root is `PlantModel` with `PlantInformation` as its first child: `standard` (XSD).
- XSD validation as such: `standard` (XSD), with the file-specific XSD choice from section 1.3.

### 2.2 PlantInformation

**Spec says** (Spec 4.3.1, p. 39): `Application` fixed "Dexpi"; `ApplicationVersion` fixed "1.3";
`Date` and `Time` from ExportDateTime (no time zone, Spec 4.3.4 p. 41); `Discipline` fixed "PID";
`Is3D` fixed "no"; `OriginatingSystem` from OriginatingSystemName (required by Proteus, so null is
not possible, Spec 4.3.5 p. 42); `SchemaVersion` fixed "4.1"; and a mandatory `<UnitsOfMeasure>`
child "none of [whose] attributes ... is relevant for DEXPI". `Units` is also required (Spec 4.3.1
text; XSD).

**XSD** (L1273-1301): required: `SchemaVersion` (fixed), `OriginatingSystem`, `Date` (`xsd:date`),
`Time` (`xsd:time`), `Is3D` (fixed "no"), `Units` (`LengthUnitsType`, L108), `Discipline` (fixed "PID").
Optional: `Application`, `ApplicationVersion`, `OriginatingSystemVendor`, `OriginatingSystemVersion`,
`ModelName`, `ProjectName`, `ProjectCode`, `ProjectDescription`, `CompanyName`. Child
`UnitsOfMeasure` (L457) has optional `Area`, `Angle`, `Distance`, `Temperature`, `Pressure`,
`Volume`, `Weight` unit attributes.

**Ex.** Typical value: `Application="Dexpi" ApplicationVersion="1.3.1" Date="2019-07-08"
Discipline="PID" Is3D="no" OriginatingSystem="P&ID Toolbox" OriginatingSystemVendor="pnb plants &
bytes GmbH, Aachen, Germany" OriginatingSystemVersion="0.9" SchemaVersion="4.1.1" Time="03:02:01"
Units="mm"` with an empty `<UnitsOfMeasure/>` (all 35 files).

Rule candidates:
| Candidate | Basis | Tag |
|---|---|---|
| `Application` present and equal to "Dexpi" | Spec 4.3.1 "required by DEXPI" though optional in XSD | `standard` (spec, not XSD) |
| `ApplicationVersion` present and equal to "1.3" | Spec 4.3.1 p. 39 fixes the value "1.3", on the same footing as `SchemaVersion` "4.1"; the XSD makes the attribute optional. The official examples say "1.3.1": a documented deviation of the examples from the spec (as "4.1.1" is for `SchemaVersion`), which does not change the tag | `standard` for presence and for the value (a `minor` finding when the value differs, with the observed value in the finding text; the official examples are expected to trigger it) |
| `Date`/`Time` carry no time-zone suffix | Spec 4.3.4 p. 41 ("must not contain timezone information") | `standard` |
| `UnitsOfMeasure` child present | Spec 4.3.1; XSD | `standard` |
| `OriginatingSystemVendor` and `OriginatingSystemVersion` present | Spec 4.3.6 (vendor attribute is multiplicity 1 in the model, but optional in XSD); version attr [SPEC13] 4.3.7 gives multiplicity 1 for `OriginatingSystemVersion` too | `standard` for both, on the multiplicity 1 given by spec 4.3.6 and 4.3.7 (the XSD makes them optional); report as metadata gap (category E) |

### 2.3 Identity of elements: ID and ID references

**XSD.**
- `PlantItem` (L1328), the base type of `Equipment`, `Nozzle`, `PipingNetworkSystem`,
  `PipingNetworkSegment`, `PipingComponent`, `ProcessInstrumentationFunction`,
  `InstrumentationLoopFunction`, `InformationFlow`, `MetaData`, `PlantStructureItem`: `@ID` is
  `xsd:ID`, **required** (L1328-1359; the attribute is at L1359).
- `Node@ID`: `xsd:ID`, required (L1219). `CenterLine@ID`: optional `xsd:ID` (L866). `ConnectionPoints` has no `ID` attribute
  (L930). `AnnotationItem` types (L691) also carry a required `ID` (L713).
- `Association@ItemID`: `xsd:IDREF`, optional (L543, via `ItemReferenceGroup`). `Text@ItemID`:
  `xsd:IDREF` (L1577). `IdentifierElement@ItemID`: `xsd:IDREF` (L565).
- **`Connection@FromID` and `@ToID` are `xsd:string`, not IDREF** (L911 ff.). The XSD documentation
  states: "ToID and FromID may contain either the ID attribute of the target or the Tag of the
  target. If referencing a Nozzle by its Tag attribute the Tag must include the Tag of the Equiment
  using the format >EquipmentTag<->NozzleTag<. This form can only be used if the Nozzle tag attribute
  doesn't contain a '-' character." (Proteus-4.1.1rc1:913-920).
- `Connection@FromNode` and `@ToNode` are `xsd:positiveInteger` (so 1 or greater).

**Spec says.** `FromID`/`ToID` "is the XML ID of the XML element corresponding to the SourceItem
[TargetItem]" (Spec 8.54.26 p. 854, 8.54.28 p. 856). So DEXPI narrows the Proteus string to an XML ID.

**Uniqueness scope.** `xsd:ID` is unique across the whole XML document, and an ID attribute value
must be an `NCName`. So uniqueness scope is the file, not the element type. The XSD enforces it
only when validating, and `FromID`/`ToID` references are not checked by the XSD.

**Ex.** All `Connection@FromID`/`@ToID` in the 35 examples resolve to an existing `ID` (0 dangling);
all `Association@ItemID` resolve (0 dangling). IDs are readable composites such as `Nozzle-3`,
`PipingNode-1`, `Nozzle-3-DefaultNode`; they are not UUIDs. Do not assume this: other tools use other
styles (UNVERIFIED).

Interpretation: a conformance checker must resolve `FromID`/`ToID` itself, because the XSD will not.

Rule candidates:
| Candidate | Basis | Tag |
|---|---|---|
| All `@ID` unique per file | `xsd:ID` (XSD) | `standard` |
| `Association@ItemID` resolves | `xsd:IDREF` | `standard` |
| `Connection@FromID`/`@ToID` resolve to an ID in the file | Spec 8.54.26/28; XSD leaves it unchecked | `standard` (spec) |
| `Connection@FromID`/`@ToID` that do not match an ID but match a tag name: report as "tag-form reference", severity lower | XSD doc comment L913-920 allows it; DEXPI spec says XML ID | `standard` for the DEXPI narrowing; the tag form is a Proteus legacy |
| `ID` values are NCName-valid | `xsd:ID` | `standard` |

### 2.4 Class mapping: ComponentClass and ComponentClassURI (RDL)

**Spec says.** "Most classes ... are mapped to an XML tag name defined by Proteus Schema and to an
RDL reference. Instances of these classes are serialized as an XML element with the appropriate tag
name. The RDL reference is given using the ComponentClass and ComponentClassURI XML attributes."
Example: DEXPI `Pump` maps to tag `<Equipment>` with `ComponentClassURI="http://data.posccaesar.org/rdl/RDS327239"`.
"The mapping is strictly not to tag names, but to the complex XML types defined in Proteus Schema."
(Spec 3.2 p. 21.) For abstract classes (for example `TaggedPlantItem`, `Equipment`) there is no RDL
reference of their own; it depends on the concrete subclass (Spec 7.147.1 p. 677).

**XSD.** `ComponentClass` and `ComponentClassURI` are **optional** on `PlantItem` (L1364-1365),
typed `xsd:string` and `xsd:anyURI`.

**Interpretation.** The tag name alone (for example `Equipment`) does not identify the DEXPI class;
`ComponentClass` (a name) and `ComponentClassURI` identify it. Two URI families occur:
- ISO 15926 RDL URIs: `http://data.posccaesar.org/rdl/RDS...` for classes that exist in the
  POSC Caesar RDL (Nozzle `RDS415214`, PipingNetworkSegment `RDS267704`, PipingNetworkSystem
  `RDS270359`, CheckValve `RDS292229`, PipeTee `RDS427724`, Pump `RDS327239`, Vessel `RDS414674`;
  Spec examples).
- DEXPI sandbox URIs: `http://sandbox.dexpi.org/rdl/...` for DEXPI-specific classes
  (ProcessInstrumentationFunction, ActuatingFunction, SignalLineFunction, PlateHeatExchanger, and
  the attribute names such as `.../TagNameAssignmentClass`). Examples in the 35 files.

Rule candidates:
| Candidate | Basis | Tag |
|---|---|---|
| Element has `ComponentClass` and `ComponentClassURI` (untyped nodes are a KG pitfall) | Spec 3.2 p. 21 says "**Most** classes" are mapped to an XML tag and an RDL reference, not all; the set of mapped classes is not yet tabulated (section 2.14); the XSD makes both optional | `practice` until the class table exists; then `standard` only for the classes the spec maps (the presence of a reference for those is by 3.2) |
| `ComponentClass` is a known DEXPI class name for that tag | Spec class chapters 7-9 | `standard` (needs a class table, see handoff next steps) |
| `ComponentClassURI` equals the URI the spec assigns to that class | Spec class chapters give each URI | `standard` (needs the table) |
| `ComponentClass` is consistent with the URI (same class) | Spec | `standard` |
| URI host in {`data.posccaesar.org`, `sandbox.dexpi.org`} | Observed in examples only | `practice` |

Observation (Ex): 0 elements with `ComponentClass` but no `ComponentClassURI` in the 35 examples.

### 2.5 Equipment and Nozzle

**Spec says.** `<Equipment>` implements `TaggedPlantItem` and its subclasses (spec 7.147.1 p. 677);
`NozzleOwner` types such as pumps and vessels hold `Nozzles` as composition (spec 7.108 NozzleOwner).
`<Nozzle>` (ComponentClass `Nozzle`, URI `http://data.posccaesar.org/rdl/RDS415214`) is a child of
the owning `<Equipment>` (see the Nozzle target-item example in Spec 8.54.28 p. 856-857, which
shows `<Equipment><Nozzle .../></Equipment>`). A Nozzle is a `PipingNodeOwner`, a `PipingSourceItem`
and a `PipingTargetItem` (Spec 7.107.1 supertypes). It has `SubTagName` (Spec 7.107.7 p. 542).

**XSD.** `Equipment` (L1666) extends `PlantItem`; its choice includes `Equipment` (nested), `Nozzle`
and `Component`. `Nozzle` (L1732) extends `PlantItem` with optional `NozzleType`, `NominalDiameter`,
`Rating`. `PipingComponent` (L1746) extends `PlantItem`.

**Ex.** Nozzles are always children of `<Equipment>` (74 `Nozzle`, 70 `Equipment` in the 35 files).
Each `Nozzle` has a `ConnectionPoints` with two `Node`s: an untyped default node and one
`Type="process"` node (`E06V01-VER.EX01.xml`). Nozzles can also be the location of an instrument
(`Association Type="is the location of"`, spec 9.23.3 p. 988).

**Important empirical finding for topology rules.** In the 35 official examples, 43 of 74 nozzles
(nozzle IDs that never occur as `Connection@FromID/@ToID`) are not the end of any
`Connection` (7 of those 43 are the location of an instrument), and several equipment items have no nozzles at all (`E01`, `E09`, `E11`, `E13`,
`E14`). The examples are didactic fragments, but the spec's own reference P&ID (`C01V04`) has 4
nozzles with no `Connection`. Interpretation: "nozzle not connected" and "equipment without nozzles"
are plausible quality checks but the spec does not forbid them. Tag `practice`/heuristic.

Rule candidates:
| Candidate | Basis | Tag |
|---|---|---|
| `Nozzle` is a child of `Equipment` | Spec 7.107, XSD content model (Nozzle allowed in Equipment) | `standard` |
| Unconnected nozzle (no `Connection` references it) | Not required by the spec; official examples contain such nozzles | `practice` |
| Equipment with no nozzles | Spec allows 0 (multiplicity `*`); official examples contain such equipment | `practice` |
| Nozzle has a `ConnectionPoints` with a `Type="process"` node | Spec 8.58.2 p. 879 ("Nodes" of a PipingNodeOwner); a `Connection` to a nozzle requires a process node | `standard` (if the nozzle is a connection end) |

### 2.6 Piping: PipingNetworkSystem, PipingNetworkSegment, Connection

**Spec says.**
- `PipingNetworkSegment`: "The piping limited by a Node and a Break, Node and Connector, two Nodes,
  two Breaks, two Connectors or a Break and a Connector." Tag `<PipingNetworkSegment>`, URI
  `http://data.posccaesar.org/rdl/RDS267704` (Spec 8.54.1 p. 834-836). Composition: `Connections`
  (`PipingConnection`, `*`) and `Items` (`PipingNetworkSegmentItem`, `*`). Reference: `SourceItem`,
  `SourceNode`, `TargetItem`, `TargetNode` (all 0..1).
- `Items` are the `<PipeOffPageConnector>`, `<PipingComponent>` or `<PropertyBreak>` children of the
  `<PipingNetworkSegment>` (Spec 8.54.11 p. 838ff). The XSD also allows `Equipment`, `ProcessInstrument`,
  `Component`, graphics symbols and `InstrumentConnection` there (L1818 content model); DEXPI maps
  only the three listed to `Items`.
- `Connections`: a `PipingConnection` that is a `Pipe` is a `<CenterLine>` child. "Two `<CenterLine>`
  elements must be separated by at least one element representing a PipingNetworkSegmentItem ...
  otherwise, the two `<CenterLine>` elements would represent a single Pipe" (Spec 8.54.3 p. 837).
  A `DirectPipingConnection` has no element: it is "given implicitly, e.g., by two successive
  `<PipingComponent>` elements" (Spec 8.53, 8.19 p. 763).
- The segment's `SourceItem` is "given by means of the FromID XML attribute of the `<Connection>`
  element in the `<PipingNetworkSegment>` element" (value: XML ID of e.g. a Nozzle or
  PipingComponent); `SourceNode` by `FromNode`; `TargetItem` by `ToID`; `TargetNode` by `ToNode`
  (Spec 8.54.26-29, p. 854-858). `FromNode`/`ToNode` are "the zero-based index of the `<Node>` element
  within the `<ConnectionPoints>` element associated with the owner" and "in certain cases, Proteus
  Schema allows to omit the FromNode attribute when it is clear from the context." The first `<Node>`
  of a `ConnectionPoints` "is never relevant for DEXPI", has no `Type`, and has index 0; process
  nodes follow (Spec 8.58.2 p. 879-880).
- `PipingNetworkSystem`: tag `<PipingNetworkSystem>`, URI `http://data.posccaesar.org/rdl/RDS270359`;
  it contains `PipingNetworkSegment`s (Spec 8.56; XSD L1775).
- A `PipingNetworkSegment` has attribute `FlowDirection` (`PipingNetworkSegmentFlowClassification`,
  literal `DualFlowPipingNetworkSegment` seen in the spec example), implemented as a generic
  attribute named `FlowDirectionSpecialization` (Spec 8.54.4 p. 838-839).

**XSD.** `Connection` (L911): all four attributes optional. `PipingNetworkSegment` (L1818) has
optional `DualFlow` (`xsd:boolean`) in addition to the DEXPI generic attribute; the XSD allows
multiple `Connection` children. `ConnectionPoints` (L930): `NumPoints` required (nonNegativeInteger),
`FlowIn`/`FlowOut` optional positiveInteger, `Node` children. `Node` (L1199): `ID` required; `Type`
in {`unspecified`, `process`, `signal`} (L1222); `Function` in {`unspecified`, `primary`,
`secondary`, `tap`} (L1231); `Flow` in {`unspecified`, `in`, `out`, `both`} (L1241).

**Ex.** In the 35 examples a `<Connection>` has these attribute sets: `FromID+FromNode+ToID+ToNode`
(49), `ToID+ToNode` only (5), `FromID+FromNode` only (5). `FromNode`/`ToNode` values are 1 (55), 2
(42), 3 (8), 4 (3), so they point at process nodes after index 0. Segments with a missing end exist
in the official examples (10 of 59 connections have only one end). `NumPoints="0"` appears on the
`CenterLine`s of the examples.

Interpretation of the XSD against the spec: the XSD cannot express that `FromNode` must be a valid
index of the node list of the element named by `FromID`, nor that the indexed node has
`Type="process"`. `positiveInteger` correctly excludes index 0 (the unused default node), in line with
spec 8.58.2.

Rule candidates:
| Candidate | Basis | Tag |
|---|---|---|
| `FromNode`/`ToNode` is within `[1, NumPoints-1]` of the target's `ConnectionPoints` | Spec 8.54.27 and 8.58.2 (zero-based index; node 0 not relevant); XSD (`positiveInteger`) | `standard` |
| The node at `FromNode`/`ToNode` has `Type="process"` | Spec 8.57.1 p. 875 ("The value of the Proteus XML attribute Type must be "process"") | `standard` |
| `FromNode` present when `FromID` references an element with more than one process node | Spec allows omission only "when it is clear from the context" (8.54.27); "clear from context" is not defined, so how to decide is UNVERIFIED | `practice` |
| Segment connection with only one end (`FromID` or `ToID` missing) | Both are 0..1 in the spec; official examples have such segments | `practice` (dead-end/open-end finding; low severity) |
| Segment has no `Connection` at all | Spec multiplicity `Connections *`/`SourceItem 0..1` allows it | `practice` |
| Two `CenterLine`s in a segment without an item between them | Spec 8.54.3 p. 837 ("must be separated") | `standard` |
| `Connection@FromID` equals `Connection@ToID` (self-loop) | Not addressed | `practice` |
| Disconnected sub-networks: connected components over (segment, item, nozzle) graph | Graph analysis; the spec does not require connectivity | `practice` |

### 2.7 Connectivity model and flow direction

**Spec says.**
- Directed pairs: `PipingConnection` (abstract; subtypes `Pipe`, `DirectPipingConnection`) has
  `SourceItem`, `SourceNode`, `TargetItem`, `TargetNode`, 0..1 each. "The SourceNode must belong to
  the SourceItem." "The TargetNode must belong to the TargetItem." (Spec 8.53.3, 8.53.5 p. 833-834).
  The `PipingNetworkSegment` has the same four attributes, giving the segment's own start and end.
- "Implementation is subclass-specific" for the `PipingConnection` references, meaning that in
  Proteus a `Pipe`'s source/target are derived from neighbouring items, not stored on the
  `<CenterLine>` (Spec 8.53.1-8.53.5; example shows a bare `<CenterLine>`).
- Flow direction in Proteus: the segment-level `FlowDirection` generic attribute only distinguishes
  dual flow from (implicitly) single flow (Spec 8.54.4 p. 838). The notion of source and target is
  described as "start" and "end" ("The item at which the PipingNetworkSegment starts / ends", Spec
  8.54.26, 8.54.28), which Interpretation reads as the intended flow direction of the segment.
  I found no sentence in [SPEC13] that defines `SourceItem` as "upstream"; this is Interpretation.
- Items such as `FlowInPipeOffPageConnector`/`FlowOutPipeOffPageConnector` encode direction at
  connectors (Spec 8.24 p. 770, 8.27 p. 774); `FlowInPipingClassCode`/`FlowOutPipingClassCode`
  on `CustomPipingComponent` describe piping-class changes across a component (Spec 8.17 p. 753).

**XSD.** `ConnectionPoints@FlowIn`/`@FlowOut` (positiveInteger, L930) designate which node (by index)
is the flow-in or flow-out node of a component; `Node@Flow` in {`in`,`out`,`both`,`unspecified`}
(L1241). Neither is mentioned in the 1.3 spec text (grep for `FlowIn` in [SPEC13] returns only the
class names above, not these XML attributes).

**Ex.** Check valve/globe valve in `I02V01-VER.EX01.xml`: `<ConnectionPoints FlowIn="1" FlowOut="2"
NumPoints="3">` with two process nodes (at least 23 of the 130 `ConnectionPoints` carry both). `Node@Flow` is not
used by any of the 35 examples. A `PipeFlowArrow` graphical element appears 14 times.

**Interpretation.** Direction information available to an analyser, from strongest to weakest:
1. segment `Connection` order `FromID` to `ToID` (spec "start"/"end");
2. `ConnectionPoints@FlowIn/@FlowOut` on components that have a defined direction (valves with a
   flow direction, check valves, pumps);
3. `FlowDirection` = `DualFlowPipingNetworkSegment` (flow can go either way);
4. `PipeFlowArrow` graphics (presentation only).
The spec does not define a consistency rule across these.

Rule candidates:
| Candidate | Basis | Tag |
|---|---|---|
| `FlowIn` and `FlowOut` (when present) are different and in range | XSD types; the semantic constraint is Interpretation | `practice` |
| Along a segment, consecutive items' `FlowIn`/`FlowOut` agree with `FromID`→`ToID` | Not stated by the spec | `practice` (heuristic, off by default) |
| Segment with `DualFlow` should not be reported for opposing direction | Spec 8.54.4 | `standard` (exemption) |
| Check valve against flow | Engineering practice | `practice` (heuristic) |

### 2.8 Nodes and ConnectionPoints on PipingComponents

**Spec says.** The `Nodes` of a `PipingNodeOwner` are "grouped in a single `<ConnectionPoints>`
element"; the first `<Node>` is the owner itself, has no `Type`, and is irrelevant; "The Nodes
attribute of PipingNodeOwner is not ordered ... a PipingNodeOwner in DEXPI does not have a first or
second PipingNode"; indices "are an implementation detail ... and they do not carry any additional
semantics." (Spec 8.58.2 p. 879-880). Interpretation: the KG should model `PipingNode` as a
first-class node keyed by its `Node@ID`, not by index, and keep the index only as provenance.

### 2.9 Off-page connectors and property breaks

**Spec says.** `<PipeOffPageConnector>` and `<PropertyBreak>` are segment items (Spec 8.54.11);
`FlowIn/FlowOutPipeOffPageConnector` subclasses at spec 8.24, 8.27. `<SignalOffPageConnector>` is
allowed in `<ProcessInstrumentationFunction>` (Proteus changelog 4.0.1 to 4.1 [PROTEUS-GH]).
`PipeOffPageConnectorReference` links a connector to its counterpart on another drawing
(XSD L2123: `PipeOffPageConnectorReference` 0..1).

**Ex.** `PipeOffPageConnector` 9 times and `PipeOffPageConnectorReference` 2 times in the 35 files
(`C01V04`, `C02V03`, `C03V04`, `P02V01`).

Rule candidates: off-page connector without a reference (cross-drawing continuity). Basis: the
cross-reference purpose in the spec; an unresolved reference may legitimately point to a drawing not in
the file set. Tag: `practice`.

### 2.10 Instrumentation model

**Spec says** (Spec chapter 9, [SPEC13] p. 913-1017):
- `<ProcessInstrumentationFunction>` (PIF): "A requirement for instrumentation and/or control
  structures relating to Process Engineering." ComponentClass `ProcessInstrumentationFunction`, URI
  `http://sandbox.dexpi.org/rdl/ProcessInstrumentationFunction`. It has composition children
  `ActuatingElectricalFunctions`, `ActuatingFunctions`, `ProcessSignalGeneratingFunctions`,
  `SignalConnectors` (`SignalOffPageConnector`), `SignalConveyingFunctions` (Spec 9.22 p. 970-973); the
  XML children are nested inside the `<ProcessInstrumentationFunction>`.
- `<InstrumentationLoopFunction>` (ILF): "An identified collection of related
  ProcessInstrumentationFunctions that interact for a known purpose" (Spec 9.15.1 p. 946).
  Membership is by `Association`: owner `Type="is a collection including"`, opposite `Type="is a
  part of"` (Spec 9.15.3 p. 949).
- `SignalConveyingFunction` and `SignalLineFunction`: implemented as `<InformationFlow>`
  (ComponentClass `SignalConveyingFunction` or `SignalLineFunction`, URI under
  `http://sandbox.dexpi.org/rdl/`). The ends are by `Association`: `Source` as "has logical start" /
  opposite "is logical start of"; `Target` as "has logical end" / opposite "is logical end of"
  (Spec 9.26.6 p. 1001, 9.26.7 p. 1002). Source and target types are
  `SignalConveyingFunctionSource`/`Target`; the target example in the spec is a
  `ProcessInstrumentationFunction`, the source example an `ActuatingFunction` (spec examples).
- `ProcessSignalGeneratingFunction` (the sensor side): its `SensingLocation` is "implemented using
  Proteus `<Association>` elements", `Type="is located in"`, opposite `Type="is the location of"`; the
  spec example uses a `Nozzle` as location (Spec 9.23.3 p. 988-989). `SensingLocation` is a supertype of
  `Nozzle`, `PipingNetworkSegment` and others (Spec 8.54.1 supertypes, 7.107.1).
- `ActuatingSystem` and `ProcessSignalGeneratingSystem` realise functions: `Association`
  `fulfills` / `is fulfilled by`; `OperatedValveReference` `refers to` / `is referenced by` a valve
  (Ex: `I02V01-VER.EX01.xml`).
- Identifiers: `ProcessInstrumentationFunctionNumber` ("A unique identifier for the
  ProcessInstrumentationFunction. If [it] is part of a InstrumentationLoopFunction, the identifier
  ... usually contains the identifier of the InstrumentationLoopFunction", Spec 9.22.11 p. 979);
  `InstrumentationLoopFunctionNumber` (Spec 9.15.2 p. 948).

**XSD.** `ProcessInstrumentationFunction` (L1920) extends `PlantItem` with children
`ActuatingFunction`, `ProcessSignalGeneratingFunction`, `InformationFlow`, `SignalOffPageConnector`,
`ActuatingElectricalFunction`. `InformationFlow` (L2077) allows an optional `Connection`, a
`CenterLine`, components and symbols. `Association@Type` is an enumeration of 53 values (L478; recounted in `dexpi-class-tables.md`, which corrects an earlier count of 50),
including all those above.

**Ex.** Signal lines are `<InformationFlow>` children of `<ProcessInstrumentationFunction>` with
Associations only (no `Connection`): `I02V01-VER.EX01.xml`. In the 35 files: 39 PIFs, 26 ILFs, 49
`InformationFlow`, 22 `ProcessSignalGeneratingFunction`, 10 `ActuatingFunction`. Association types
seen: "is a part of"/"is a collection including" (58 pairs), "has/is logical start"
(49 pairs), "has/is logical end" (46 pairs: 3 signal lines lack a logical end), "is the location of"
/"is located in" (42 pairs), "fulfills"/"is fulfilled by" and "refers to"/"is referenced by" (10 pairs
each). PIF numbers are structured, for example `ProcessInstrumentationFunctionNumber` "275003A"
with Category "ICSA" and `ProcessInstrumentationFunctions` "I(Z)".

Interpretation: associations are written on **both** sides (forward and inverse) in the examples. The
spec's examples show both sides too. A checker should test that the inverse exists.

Rule candidates:
| Candidate | Basis | Tag |
|---|---|---|
| `Association@ItemID` resolves | `xsd:IDREF` | `standard` |
| Each association has its inverse on the target (for example "has logical start" on A pointing at B, "is logical start of" on B pointing at A) | Examples only: the spec examples (9.26.6, 9.23.3, 9.15.3) and all official examples show both sides. Spec 3.5 "Reference Attributes" is one sentence, "Most reference attributes are implemented using `<Association>` elements", and says nothing about inverses or about a "must" (re-checked in review 006, spot-check 5) | `practice` (convention seen in the examples, not normative; consistent with section 6) |
| Association types are from the XSD enumeration | XSD L478 | `standard` |
| Signal line (`InformationFlow`) has a logical start and a logical end | Spec multiplicity `Source 0..1`/`Target 0..1` allows absence; 3 examples lack a logical end | `practice` |
| PIF is a member of an ILF | Multiplicity not mandatory (spec 9.15.3: `ProcessInstrumentationFunctions *` and opposite 0..1) | `practice` |
| PIF/PSGF not linked to a process element (no `SensingLocation` association, no signal line) | The brief's "instrumentation functions not linked to a process element" | `practice` (for `SensingLocation`: the spec allows 0..1) |
| `SensingLocation` target is a legal `SensingLocation` type (Nozzle, PipingNetworkSegment, ...) | Spec 9.25 `SensingLocation` | `standard` (needs type list) |
| PIF number structure vs loop number (PIF number contains ILF number) | Spec 9.22.11 says "usually" | `practice` |

### 2.11 Identifiers and tag numbers

**Spec says.** `TaggedPlantItem` (abstract; subtypes `Equipment`, `TaggedColumnSection`) has four
optional string attributes: `TagName`, `TagNamePrefix`, `TagNameSequenceNumber`, `TagNameSuffix`
(Spec 7.147 p. 676-680). Examples in the spec: tag "P4714-A" has prefix "P", sequence number
"4714", suffix "A". Each is a DEXPI generic attribute with names `TagNameAssignmentClass`,
`TagNamePrefixAssignmentClass`, `TagNameSequenceNumberAssignmentClass`,
`TagNameSuffixAssignmentClass` and `AttributeURI="http://sandbox.dexpi.org/rdl/<Name>"`. `Nozzle`
and `Chamber` carry `SubTagName` (Spec 7.107.7 p. 542). Spec does not say that `TagName` must be the
concatenation of the three parts, and gives no separator rule ("P4714-A" contains a hyphen that no
part carries). `PlantItem` also has an XML attribute `@TagName` (XSD L1360) distinct from the DEXPI
generic attribute.

**Ex.** Of 70 `Equipment` elements in the 35 files, 32 have `TagNameAssignmentClass` (18 with prefix
and sequence, 9 also with suffix, 5 with only the full tag), 38 have none. Example values: "P-4713"
(prefix "P", number "4713", so the "-" separator is in `TagName` only), "V15", "K 2750" (space
separator; empty suffix). The XML attribute `@TagName` is not used in any of the 35 files.

Other identifiers: `PersistentID` child (`@Identifier` required, `@Context` optional; XSD L551-557);
instrument numbers (section 2.10); `SegmentNumber`, `LineNumberAssignmentClass`, `FluidCode`,
`PipingClassCode` on `PipingNetworkSegment`/`PipingNetworkSystem` (Spec 8.54, 8.56).

Rule candidates:
| Candidate | Basis | Tag |
|---|---|---|
| Duplicate `TagName` among `TaggedPlantItem`s within a drawing/file | Brief category B ("duplicate or missing tag numbers"); spec: a tag number is a "tag number of the TaggedPlantItem" (7.147.2) and implies identification, but no uniqueness statement was found | `practice` (UNVERIFIED as standard; do not tag `standard`) |
| Missing `TagName` on equipment | Multiplicity 0..1 in spec; 38 of 70 equipment items in the official examples have none | `practice` |
| `TagName` equals prefix + separator + sequence + suffix | Spec gives only an example; separators vary in examples | `practice` (configurable, never exact concatenation) |
| `TagName` matches a configurable regex | Brief category D | `practice` (configurable convention) |
| If prefix/sequence/suffix are given, `TagName` contains each as a substring | Weak consistency check; not stated by the spec | `practice` |
| `PersistentID@Identifier` present on exported items | XSD optional | `practice` (FAIR metadata, category E) |

### 2.12 Generic attributes (the predefined data attribute mechanism)

**Spec says** (Spec 3.3 p. 21-25).
- Predefined data attributes "are implemented as Proteus `<GenericAttribute>` elements", grouped in
  `<GenericAttributes>`, whose "required Number attribute ... gives the number of `<GenericAttribute>`
  elements"; "In order to give values for the predefined data attributes, the Set attribute must
  have the value "DexpiAttributes". For any parent element, there must be at most one
  `<GenericAttributes>` child with Set="DexpiAttributes". [It] must not contain other content than
  the predefined data attributes". Other containers are allowed; `Set="CustomAttributes"` is
  reserved by DEXPI.
- XML attributes of a `GenericAttribute` by type:
  - enumeration: `Name`, `AttributeURI`, `Value` and `ValueURI` (both omitted for null),
    `Format="anyURI"`;
  - integer: `Name`, `AttributeURI`, `Value`, `Format="integer"`;
  - multi-language string: `Name`, `AttributeURI`, `Value`, `Format="string"`, `Language`;
  - physical quantity: `Name`, `AttributeURI`, `Value`, `Units`, `UnitsURI`, `Format="double"`;
  - string: `Format="string"`; URI: `Format="anyURI"`.
  - Null is expressed by omitting `Value` (and `Units`/`ValueURI`).
- Custom attributes: `GenericAttributes Set="CustomAttributes"`; each `GenericAttribute` needs
  `Type` and `TypeURI` (Spec 3.4 p. 25).
- Spec 4.3.1-style statement: "an exporting tool [that] does not support the attribute ... should
  contain no value", whereas a supported attribute with unknown value "should contain the null
  value" (Spec 2.2 p. 20, nullable types).

**XSD.** `GenericAttribute` (L1112): `Name` required; `Value`, `DefaultValue`, `Units`, `Format`,
`AttributeURI`, `ValueURI`, `UnitsURI`, `Language`, `Type`, `TypeURI` optional. `Format` is the
enumeration {string, byte, short, integer, long, ulong, float, double, anyURI} (L36-46). **`Units` is
unconstrained text** (`<xsd:attribute name="Units">` with only the documentation "This reference the
EPISTLE Reference Data Library (ERDL) Units of measure", L48-52). `GenericAttributes@Number` required (L1100).

**Ex.** `Number` equals the child count in every one of the 498 `GenericAttributes` of the 35 files
(the XSD cannot check this). `Set` values: `DexpiAttributes` (493), `DexpiCustomAttributes` (5). The
latter differs from the spec's reserved `CustomAttributes` (Interpretation: either the example
generator predates the final text, or the spec is stricter than practice; UNVERIFIED which).
`Units` values seen: `Bar`, `DegreeCelsius`, `Millimetre`, `Metre`, `Kilowatt`, `MetreSquared`,
`MetreCubed`, `MetreCubedPerHour`, `ReciprocalMinute`, `Percent`.

Rule candidates:
| Candidate | Basis | Tag |
|---|---|---|
| `GenericAttributes@Number` equals the number of `GenericAttribute` children | Spec 3.3 p. 21 ("gives the number") | `standard` |
| At most one `GenericAttributes Set="DexpiAttributes"` per parent | Spec 3.3 p. 22 | `standard` |
| `GenericAttribute@Format` fits the attribute type (for example "double" for physical quantities) | Spec 3.3.1-3.3.6 | `standard` (needs attribute-to-type table) |
| `Units` present together with `UnitsURI` when `Value` present and Format is "double" | Spec 3.3.4 p. 24 | `standard` |
| `Units` is a legal unit literal for the attribute's quantity | Spec: unit enumerations in the Core/PhysicalQuantities package; XSD does not constrain | `standard` (needs the unit tables; see section 4) |
| Enumeration `Value` is a legal literal for `Name` | Spec chapter 10 style enumerations; XSD does not constrain | `standard` (needs enumeration tables) |
| `Set="CustomAttributes"` instead of `DexpiCustomAttributes` | Spec 3.4 p. 25 versus the official examples | `practice` (accept both; informational) |
| Attribute `Name` unknown for the owning class | Spec class chapters | `standard` (needs tables) |

### 2.13 Metadata

**Spec says.** `MetaData` is "A container for meta data about a DexpiModel" (Spec 5.2.1 p. 45); its
50 optional data attributes include `DrawingName`, `DrawingNumber`, `RevisionNumber`,
`CreationDateRepresentation`, `LastModificationDateRepresentation`, `ApprovalDateRepresentation`,
`ApproverName`, `CheckerName`, `CreatorName`, `DesignerName`, `DrafterName`, `SheetNumber`,
`TotalNumberOfSheets`, `ProjectName`, `ProjectNumber`, `FileName`, `Confidentiality`, plus plant
hierarchy names and codes (Enterprise, Site, IndustrialComplex, ProcessPlant, PlantArea,
PlantSection, PlantSystem, PlantTrain, Unit, ProcessCell). All are 0..1; the date attributes are
strings ("...Representation") not `xsd:date`. In Proteus it is a `<MetaData>` element directly under
`<PlantModel>` (XSD L1306, `maxOccurs=1`); each attribute is a generic attribute with name
`<Attribute>AssignmentClass`.

**Other places metadata sits** (XSD): `Drawing` has required `Name` and `Type` (fixed "PID"),
optional `Revision`, `RevisionURI`, `Title`, `Size`, `SizeURI`, `Orientation` (L1000-1030);
`PlantInformation` has `Date`, `Time`, `OriginatingSystem`, `OriginatingSystemVendor`,
`OriginatingSystemVersion`, `ProjectName`, `ProjectCode`, `CompanyName` (section 2.2);
`PlantItem` has optional `Revision`, `Status` (Current/Deleted/Modified/New) (L1376-1385).

**Ex.** `MetaData` occurs in 1 of 35 files (`C01V04-VER.EX01.xml`, with `DrawingNumber`,
`RevisionNumber`, `CreationDateRepresentation`, `DrawingName`). `Drawing` occurs in 3 files (C01 to C03),
for example `<Drawing Name="DEXPI Example C01" Type="PID">`; none has `Revision`. Interpretation: public
fragments rarely carry metadata, so category-E rules (drawing number, revision, dates, originating
system) must be configurable and low-severity, and "missing" is a FAIR finding, not a conformance
finding.

Rule candidates:
| Candidate | Basis | Tag |
|---|---|---|
| `MetaData` element present | Spec: 0..1 in `ConceptualModel` | `practice` (FAIR/metadata) |
| `DrawingNumber` and `RevisionNumber` present | Spec: both 0..1 | `practice` |
| `Drawing@Name` and `@Type="PID"` present when a `Drawing` exists | XSD required | `standard` |
| Export `Date`/`Time` valid and not in the future | XSD types; spec 4.3.4 | `standard` for syntax; the "not in the future" test is `practice` |
| `OriginatingSystem` present | XSD required | `standard` |
| Date representations in `MetaData` parse as ISO 8601 | Spec types them as free strings | `practice` |

### 2.14 Enumerations and units

**Spec says.** DEXPI enumerations are classes of the form `...Classification` with literals; each
literal has an RDL name and URI (Spec 3.3.1). Units are RDL references: "Units: RDL reference for
unit: name in camel-case" with `UnitsURI` (Spec 3.3.4 p. 24). Example: `Millimetre`,
`http://data.posccaesar.org/rdl/RDS1357739` for an `InsulationThickness` of 40 mm. The nominal
diameter is not a unit-bearing quantity but a string family: `NominalDiameterNumericalValueRepresentation`
("25"), `NominalDiameterRepresentation` ("DN 80" in the 2.0 reference), `NominalDiameterTypeRepresentation`
("DN"), plus an enumeration `NominalDiameterStandard` (Spec 8.54 attribute list, 8.57.2 p. 876).
The machine-readable unit table is the spreadsheet `UoM_DEXPI_1.3_SPEC.ods` in the Specification
repository, under `src/model/Core/PhysicalQuantities/` (listed in the repo tree; not parsed here).

**XSD** (Proteus-4.1.1rc1): `PlantInformation@Units` is `LengthUnitsType` with 50 literals incl.
`mm`, `cm`, `dm`, `m`, `km`, `in`, `ft`, `yd` and RDL names such as `Millimetre`, `Inch` (L108);
`UnitsOfMeasure` attributes use `AreaUnitsType` (L48 context), `AngleUnitsType`, `LengthUnitsType`,
`TemperatureUnitsType`, `PressureUnitsType`, `VolumeUnitsType`, `MassUnitsType` (L330-372). Those
types are not applied to `GenericAttribute@Units`.

**Ex.** `PlantInformation@Units="mm"` in all 35 files. Generic attribute units are RDL names
(section 2.12).

Rule candidates: see section 2.12 (`Units` literal, enumeration literal). Needs a table derived from the
spec. Status: **not built** (see handoff next steps).

---

## 3. What the XSD cannot check (summary for the conformance rules)

| Fact | Where |
|---|---|
| Resolution of `Connection@FromID`/`@ToID` | XSD L911 (xsd:string) |
| Validity of `FromNode`/`ToNode` as an index into the target's nodes, and that it is a process node | Spec 8.54.27, 8.58.2, 8.57.1 |
| `GenericAttributes@Number` equals child count; one `DexpiAttributes` set per parent | Spec 3.3 |
| `Units`, enumeration values, attribute names per class | Spec class chapters; XSD L48 |
| Presence of `ComponentClass`/`ComponentClassURI` and that the tag matches the class | Spec 3.2 vs XSD L1364 (optional) |
| `Application`, `ApplicationVersion` presence | Spec 4.3.1 ("required by DEXPI") vs XSD (optional) |
| Inverse association presence (practice only: spec 3.5 says nothing about inverses; examples show both sides) | Examples only; not a conformance rule |

---

## 4. DEXPI 1.3 to 2.0: what is known

Verified differences (sources in brackets):

1. **Serialisation.** 1.3: Proteus XML (`PlantModel`, XSD 4.1/4.1.1). 2.0: DEXPI XML (root `Model`; `Import`
   elements; generic `Object`, `Components`, `Data`, `References` elements driven by a metamodel; IDs
   unique per file; IDREFs written `#id`; XSD `DEXPI_XML_Schema.xsd`, about 29 kB) [SPEC201] section 2.1.
   The XSD is a schema for the metamodel; domain classes (Pump, Nozzle, ...) are *not* XSD element names
   but `type="Plant/Piping.PipingNetworkSegment"` values in `Object` elements, so XSD validity says
   little about plant content. Inference from XSD plus `reference_pid.xml` (validates against the XSD,
   checked 2026-10-07).
2. **Scope.** 2.0 packages Core, Plant (the P&ID model, "P&ID Specification 1.4" content) and Process
   (the PFD/BFD model; a separate DEXPI Process Specification 1.0 dates from 2020-09 [DEXPIORG-SPECS]). [DEXPIORG-SPECS] states that 2.0 "includes P&ID Specification 1.4
   and Process Specification". [SPEC201] contents.
3. **Root structure.** 2.0: `Core/EngineeringModel` object with `ConceptualModel` (a `Plant/PlantModel`
   with `ActuatingSystems`, `InstrumentationLoopFunctions`, `MetaData`, `PipingNetworkSystems`,
   `ProcessInstrumentationFunctions`, `TaggedPlantItems`, ...), `Diagram`, `ShapeCatalogues`, and data
   `ExportDateTime`, `OriginatingSystemName`, `OriginatingSystemVendorName`, `OriginatingSystemVersion`
   (observed in `reference_pid.xml`). In 1.3 the same data are `PlantInformation` XML attributes
   (section 2.2).
4. **Connectivity.** 2.0: `PipingConnection` (`Pipe`) objects carry explicit
   `References property="SourceItem|SourceNode|TargetItem|TargetNode"` with `#id` values; a
   `PipingNetworkSegment` has the same four references (observed in `reference_pid.xml`
   segment `PipingNetworkSegment1`). In 1.3 the segment's pair is `Connection@FromID/ToID` and a
   `Pipe` is an anonymous `<CenterLine>`. 2.0.1 makes the opposite upper multiplicities of
   `SourceItem`/`TargetItem` unlimited (was 1) [SPEC201] changelog section 4.3. Nodes have no
   positional index: references are by id, so the "node index" problem disappears.
5. **Renames/new classes.** Proteus 4.2 renamed `ProcessSignalGeneratingSystem` to `MeasuringSystem`
   (XSD 4.2 header [PROTEUS-GH]); 2.0 uses `MeasuringSystems` in `PlantModel` (SPEC201 PlantModel
   attribute list). 2.0.1 adds `ProcessSafetyFunction` (subclass of `ProcessInstrumentationFunction`),
   moves `Heater.TubeBundle`, refines `Nozzle` into `AccessNozzle`, `InstrumentNozzle`, `ProcessNozzle`
   in the reference P&ID (observed: 17 `ProcessNozzle` objects), renames `PercentageUnit` to
   `RatioUnit` [SPEC201] changelog.
6. **Graphics.** Informative in 1.3, normative in 1.4, usable for PFD/P&ID in 2.0 [SPEC201] 3.1.4.
7. **Proteus end of life.** "Future versions ... will skip support for Proteus Schema" [SPEC201] 3.1.4.
8. **License.** 1.3, 1.4, 2.0.1 specs are CC BY 4.0 (license page of each PDF).

`UNVERIFIED` or not examined: the full 1.3 to 1.4 change list (only the Proteus 4.2 mapping, Graphics and
MeasuringSystem rename are verified); whether any 2.0 class is a hard rename of a 1.3 class beyond the
above; the 1.2 spec text (Proteus pairing for 1.2 is inferred from example files only); the 1.3.1
release note (not found in the Specification repo; only the TrainingTestCases README mentions it).

Design implications (Interpretation, for the canonical model):
- Make the canonical model use stable ids and explicit source/target node references, as 2.0 does,
  and let the 1.3 reader resolve `FromNode`/`ToNode` indices into node ids at read time.
- Treat the XML ID of both formats as provenance, not identity.
- A "2.0 reader" is a different reader for a different schema, not an extension of the Proteus reader.
  What they share is the class model (names of classes and attributes) which the DEXPI spec defines
  once, with a Proteus mapping (1.x) and a DEXPI XML mapping (2.x).

---

## 5. ISO 15926 background (overview only)

- DEXPI states that its data model "is based on the ISO 15926 standard" and "aligned with other
  projects in the global ISO 15926 community" ([SPEC201] section 1.3; the same text in [SPEC13]
  chapter 1).
- ISO 15926 is a standard for integration of life-cycle data of process plants; Part 2 is a generic
  conceptual data model, and ISO/TS 15926-4 is the reference data library (RDL) of classes and
  properties [ISO15926-WIKI]. POSC Caesar Association maintains the RDL and its URI scheme
  (`http://data.posccaesar.org/rdl/RDS...`) [ISO15926-WIKI], which is the origin of the
  `ComponentClassURI` values in section 2.4. Interpretation: the `RDS` identifiers are persistent
  ids of RDL classes; a KG could map them to `owl:Class` IRIs without minting its own.
- The `sandbox.dexpi.org` URIs are DEXPI's own extension of the RDL for classes missing in the POSC
  Caesar RDL (Interpretation from the examples; the specs call them "RDL references").
- Not examined: ISO 15926 Parts 7/8/9 (Facades, RDF/OWL), and ISO/TS 15926-4's licensing. The
  Wikipedia summary is a secondary source; replace it with ISO preview pages if the KG ADR cites
  ISO 15926 as `standard`.

---

## 6. Rule-candidate roll-up

`standard` candidates (all backed by a section above): root and `PlantInformation` required
attributes and fixed values; XSD validation per `SchemaVersion`; ID uniqueness and NCName; IDREF
resolution for `Association@ItemID`; `FromID`/`ToID` resolution (spec narrowing of an XSD string);
`FromNode`/`ToNode` index and process type; `CenterLine` separation; `GenericAttributes` rules
(`Number`, one `DexpiAttributes` set, `Format`/`Units` fit); `Date`/`Time` without time zone;
`Drawing` required attributes; Association type vocabulary. Every `standard` entry here has a normative
locator (spec section or XSD line) and no open UNVERIFIED condition; entries that have one are `practice`.

`practice` candidates: unconnected nozzle, equipment without nozzles, open-ended segment, segments
without connections, disconnected sub-networks, flow-direction consistency, check valve against
flow, duplicate/missing tag numbers, tag format, tag consistency with prefix/sequence/suffix,
instrument loop membership, signal line ends, presence of `ComponentClass`/`ComponentClassURI` (spec 3.2 says "Most classes", not all; promote for the mapped classes once the class table exists), `FromNode` presence, inverse-association presence, PIF/PSGF not linked to process, metadata presence
(drawing number, revision, dates), `Set="DexpiCustomAttributes"`, off-page connector references,
URI host family.

Do **not** tag as `standard`: duplicate tag numbers (no uniqueness statement found; UNVERIFIED),
inverse-association presence (spec 3.5 does not mention inverses; examples only).
`ApplicationVersion` and `SchemaVersion` value checks **are** `standard` (spec 4.3.1 fixes "1.3" and
"4.1"); the official examples' "1.3.1" and "4.1.1" are documented deviations, not grounds for `practice`.

---

## 7. Sources used in this digest

| Key | Reference | URL | Accessed |
|---|---|---|---|
| SPEC13 | DEXPI Initiative, *DEXPI P&ID Specification, Version 1.3*, released June 1, 2021 (PDF, 1,222 pages, CC BY 4.0). Blob in the Specification repo at commit `fef459bf3f8232840cea44096e688b41582dabc0`. The brief names Theißen and Wiedau as editors; the PDF lists them only among contributors, so the editor attribution is UNVERIFIED | https://gitlab.com/dexpi/Specification/-/raw/fef459bf3f8232840cea44096e688b41582dabc0/builds/PDF/DEXPI-PID-Specification-1.3.pdf | 2026-10-07 |
| SPEC14 | DEXPI e.V., *DEXPI P&ID Specification, Version 1.4*, December 12, 2024 (PDF, CC BY 4.0) | https://gitlab.com/dexpi/Specification/-/raw/master/builds/PDF/DEXPI_PID_Specification_1.4.pdf | 2026-10-07 |
| SPEC201 | DEXPI e.V., *DEXPI Specification, Release 2.0.1*, Sep 30, 2026 (PDF, CC BY 4.0) | https://dexpi.org/wp-content/uploads/2026/09/DEXPI_Specification_2.0.1.pdf | 2026-10-07 |
| DEXPIORG-SPECS | DEXPI e.V., "Specifications" page | https://dexpi.org/specifications/ | 2026-10-07 |
| GL-SPEC-REL | GitLab releases API of `dexpi/Specification` (tags V1.2 to V2.0.1) | https://gitlab.com/dexpi/Specification/-/releases ; https://gitlab.com/api/v4/projects/dexpi%2FSpecification/releases | 2026-10-07 |
| GL-TTC | `dexpi/TrainingTestCases`, commit `a23d61e2e089eb2ca464cd552f9ae580a2785963`; `dexpi 1.3/README.md`, root `LICENSE` | https://gitlab.com/dexpi/TrainingTestCases | 2026-10-07 |
| PROTEUS-GH | ProteusXML, `proteusxml` repository: `ProteusPIDSchema 4.0.1/4.1/4.1.1 release candidate 1/4.2.xsd`, README, changelogs, commit history; HEAD `d00e5b55f6720aa7b47501c61fd62675c4538a8d` (2025-02-04); RC1 added in `46725aea8c90f74b3e6bf71bd8aee14bf4277982` (2022-09-09) | https://github.com/ProteusXML/proteusxml | 2026-10-07 |
| ISO15926-WIKI | "ISO 15926", Wikipedia (secondary) | https://en.wikipedia.org/wiki/ISO_15926 | 2026-10-07 |
| DEXPI2-XSD | `DEXPI_XML_Schema.xsd` and `reference_pid.xml`, tag V2.0.1 of `dexpi/Specification` (commit `eef0f0c6e8edfe84582e7a45d109c396bdc544f8`) | https://gitlab.com/dexpi/Specification/-/tree/V2.0.1/src/documentation/_static | 2026-10-07 |
