# Public DEXPI examples: inventory and fixture recommendation

Date: 2026-10-07.

Scope: public example files from official DEXPI sources and from the pyDEXPI test data. Every
entry states its license or "unclear". Counts come from my own parsing of the downloaded files on
2026-10-07 (lxml); they are descriptive statistics, not part of any spec.

## 1. Summary

| Source | Content | DEXPI version | License | Downloaded? |
|---|---|---|---|---|
| DEXPI TrainingTestCases, `dexpi 1.3/example pids/` | 35 Proteus XML files (+ pptx/svg/png/pdf/xlsm companions) | 1.3.1 (`ApplicationVersion="1.3.1"`, Proteus 4.1.1) | CC BY 4.0 (repo-wide `LICENSE`) | **Yes, all 35 XML** to `tests/fixtures/public/dexpi-1.3/` |
| DEXPI TrainingTestCases, `dexpi 1.2/example pids/` | 185 XML files across ~45 cases, many vendor-specific variants | 1.2 (Proteus 4.0.1; 1 file 4.1.1) | CC BY 4.0 (repo-wide `LICENSE`) | No (about 24 MB; out of scope, see 3) |
| DEXPI Specification repo, `reference_pid.xml` (tag V2.0.1) | The DEXPI Reference P&ID in DEXPI XML | 2.0.1 | CC BY 4.0 by the spec's license statement; no file-level notice | **Yes** to `tests/fixtures/public/dexpi-2.0.1/`, caveat noted |
| pyDEXPI repo `data/C01V04-VER.EX01.xml` | A copy of the DEXPI reference P&ID (1.3) | 1.3.1 | The file is "(c) DEXPI e.V." per the pyDEXPI README; the repo is AGPL-3.0 (code). Same bytes as the TrainingTestCases file (size 445,726) | No (duplicate of TTC C01V04) |
| pyDEXPI `data/dexpi_sample_patterns/*.pkl, *.json` | Pickled synthetic-generation patterns | n/a (pickle) | AGPL-3.0 (repo) | No (pickles are not DEXPI files; also unsafe to load) |
| `dexpi/dexpi-verificator`, `dexpi/dexpi-viewer`, `dexpi/public-verificator` | Placeholder or empty projects; no test data found | n/a | none stated | No |
| `dexpi/public-opc-ua` | "Documents for DEXPI - OPC UA collaboration" (not examined) | n/a | UNVERIFIED | No |

Primary source: https://gitlab.com/dexpi/TrainingTestCases (project description: "Lots of example
PIDs, many with DEXPI reference solutions and vendor uploads.").
- Pinned commit for everything below: `a23d61e2e089eb2ca464cd552f9ae580a2785963`
  (2024-10-17, merge of MR !35 "Add license"; head of `master` at download time).
- Repository root files: `LICENSE`, `README.md`, directories `dexpi 1.2`, `dexpi 1.3`.
- License text (quoted from the root `LICENSE` file, first lines): "Attribution 4.0 International ...
  Creative Commons Corporation ("Creative Commons") is not a law firm and does not provide legal
  services or legal advice." This is the full CC BY 4.0 legal code. A copy sits in
  `tests/fixtures/public/dexpi-1.3/LICENSE-CC-BY-4.0.txt`.
- Caveat on provenance: the repo has one license file for all contents. Some cases are named after
  contributing companies (C02 "BASF", C03 "Equinor", C08 "Covestro") and the 1.2 directory holds
  "vendor uploads" (file name codes AVV, HEX, ING, SAG, VER, DXI, i.e. different exporting vendors or
  parties; the 1.2 folder README says the interfaces "have been tested by an external party (plants
  and bytes gmbh)"). No per-file license or third-party notice exists. I treat the repo-wide CC BY 4.0
  as applicable; flagged for the user in the handoff.
- The 1.2 folder README says the test cases serve vendor import/export certification: "After passing a
  minimum of certification points, a DEXPI certification is submitted to a software vendor" ([GL-TTC]
  `dexpi 1.2/example pids/readme.md`).

## 2. DEXPI 1.3 examples (downloaded)

All 35 files: root `PlantModel`, `PlantInformation` with `Application="Dexpi"
ApplicationVersion="1.3.1" SchemaVersion="4.1.1" Discipline="PID" Is3D="no" Units="mm"`, exporter
`OriginatingSystem="P&ID Toolbox"` (pnb plants & bytes GmbH). They validate against the Proteus
`4.1.1 release candidate 1` XSD with 0 errors (checked with lxml on 2026-10-07; see the digest section
1.3) and not against 4.1 or 4.2.
Numbers below: Eq = `Equipment`, Noz = `Nozzle`, PNS = `PipingNetworkSystem`, Seg =
`PipingNetworkSegment`, PC = `PipingComponent`, PIF = `ProcessInstrumentationFunction`, ILF =
`InstrumentationLoopFunction`, IF = `InformationFlow` (signal lines), OPC = `PipeOffPageConnector`,
Meta = `MetaData`, Dr = `Drawing`, PSI = `PlantStructureItem`. Size in bytes.

| File (all under `tests/fixtures/public/dexpi-1.3/`) | Case (TTC folder) | Size | Eq | Noz | PNS | Seg | PC | PIF | ILF | IF | OPC | Meta | Dr | PSI |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `C01V04-VER.EX01.xml` | C01 DEXPI Reference P&ID | 445,726 | 21 | 21 | 11 | 23 | 27 | 6 | 4 | 6 | 4 | 1 | 1 | 0 |
| `C02V03-VER.EX02.xml` | C02 Process Column (BASF) | 157,666 | 8 | 11 | 4 | 9 | 13 | 4 | 0 | 4 | 2 | 0 | 1 | 5 |
| `C03V04-VER.EX02.xml` | C03 Piping (Equinor) | 68,507 | 0 | 0 | 3 | 5 | 16 | 2 | 0 | 1 | 2 | 0 | 1 | 6 |
| `E01V02-VER.EX01.xml` | E01 Tank | 4,610 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `E02V02-VER.EX01.xml` | E02 Tank with Nozzles | 12,280 | 3 | 5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `E03V01-VER.EX01.xml` | E03 Pump With Nozzles | 3,113 | 2 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `E04V01-VER.EX01.xml` | E04 HeatExchanger With Nozzles | 2,728 | 1 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `E05V01-VER.EX01.xml` | E05 Pump With Nozzles And HeatExchanger With Nozzles | 3,978 | 2 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `E06V01-VER.EX01.xml` | E06 Pump, HeatExchanger, Nozzles Connected With PNS | 6,288 | 2 | 6 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `E07V01-VER.EX01.xml` | E07 PressureVessel with ColumnSections | 5,175 | 5 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `E08V01-VER.EX01.xml` | E08 ProcessColumn with ColumnSections | 4,263 | 5 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `E09V01-VER.EX01.xml` | E09 Tank with equipment bar | 1,367 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `E11V01-VER.EX01.xml` | E11 Heat Exchanger with Chambers and Equipment Bar | 4,650 | 3 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `E12V01-VER.EX01.xml` | E12 Heat Exchanger with Chambers, Nozzles and Equipment Bar | 11,286 | 3 | 4 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `E13V01-VER.EX01.xml` | E13 Tank with Plant Structure Information | 2,924 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 4 |
| `E14V01-VER.EX01.xml` | E14 Tank with Standard Plant Structure Information | 3,588 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 5 |
| `I01V01-VER.EX01.xml` | I01 Measurement | 4,918 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| `I02V01-VER.EX01.xml` | I02 Control | 5,106 | 0 | 0 | 1 | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| `I03V01-VER.EX01.xml` | I03 Measurement and Control | 7,212 | 1 | 1 | 2 | 2 | 2 | 1 | 1 | 2 | 0 | 0 | 0 | 0 |
| `I04V01-VER.EX01.xml` | I04 Measurement and Control | 7,477 | 0 | 0 | 2 | 2 | 2 | 1 | 1 | 2 | 0 | 0 | 0 | 0 |
| `I05V01-VER.EX01.xml` | I05 Two flow indications and flow ratio control in CCR | 12,267 | 0 | 0 | 2 | 2 | 1 | 4 | 1 | 6 | 0 | 0 | 0 | 0 |
| `I06V01-VER.EX01.xml` | I06 CCR flow indication and high alarm, flow control, control valve | 12,311 | 0 | 0 | 1 | 1 | 1 | 3 | 3 | 6 | 0 | 0 | 0 | 0 |
| `I07V01-VER.EX01.xml` | I07 Local and CCR pressure indic., alarm and safety switch | 9,990 | 0 | 0 | 1 | 1 | 0 | 3 | 3 | 4 | 0 | 0 | 0 | 0 |
| `I08V01-VER.EX01.xml` | I08 Local pressure indication, CCR pressure indication, alarms and switches | 13,989 | 0 | 0 | 1 | 1 | 0 | 4 | 4 | 6 | 0 | 0 | 0 | 0 |
| `I09V01-VER.EX01.xml` | I09 Measurement | 4,134 | 1 | 1 | 0 | 0 | 0 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| `I10V01-VER.EX01.xml` | I10 Measurement | 3,560 | 0 | 0 | 1 | 1 | 0 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| `I11V01-VER.EX01.xml` | I11 Measurement | 4,308 | 0 | 0 | 1 | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| `I12V01-VER.EX01.xml` | I12 Control | 5,122 | 0 | 0 | 1 | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 |
| `I13V01-VER.EX01.xml` | I13 Measurement | 7,321 | 0 | 0 | 2 | 3 | 3 | 2 | 1 | 2 | 0 | 0 | 0 | 0 |
| `I14V01-VER.EX01.xml` | I14 Measurement | 5,847 | 0 | 0 | 1 | 1 | 1 | 2 | 1 | 2 | 0 | 0 | 0 | 0 |
| `I15V01-VER.EX01.xml` | I15 Measurement | 6,339 | 1 | 2 | 0 | 0 | 0 | 1 | 1 | 2 | 0 | 0 | 0 | 0 |
| `P01V01-VER.EX01.xml` | P01 Pipe FromTo Nozzles | 3,684 | 2 | 2 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `P02V01-VER.EX01.xml` | P02 Pipe From OPC to Nozzle | 4,259 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 1 | 0 | 0 | 0 |
| `P03V01-VER.EX01.xml` | P03 Pipe With Edge | 2,903 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `P04V01-VER.EX01.xml` | P04 Pipe With Intersection | 4,651 | 1 | 2 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

Total: 35 XML files, 912 kB. Companion files in the TTC `dexpi 1.3` folders (not downloaded): `.pptx`
sources for every case, `.svg`/`.html`/`.png` renderings for C01 to C03, `.pdf` for P03/P04 and for the C08
"Two connected P&IDs (Covestro)" case. C08 has no Proteus XML in the 1.3 folder (only spreadsheets
`COV Drawing List.xlsm`, `COV Equipment List.xlsm`, `COV Instrument List.xlsm`, `COV Line List.xls`,
`COV PCS ...xlsm`, `COV Plant Items.xlsm`, `COV Valve List.xlsm` and two PDFs), so it cannot serve as a
parser fixture. The 1.3 cases C04, C05 and C06 have no XML (only `.pptx` and, for C05, a readme: "A complete example
with Pump and Tank and control loop"); case numbers C07 and E10 do not exist in the 1.3 folder.

### What the examples exercise (feature coverage)

| Feature (digest section) | Files |
|---|---|
| Equipment, no nozzles (2.5) | E01, E09, E11, E13, E14 |
| Equipment with nozzles, no piping (2.5) | E02 to E05, E07, E08, E12 |
| Nozzle to nozzle `Connection` with `FromNode`/`ToNode` (2.6) | E06, P01 |
| Segment with items and `CenterLine`s (2.6) | P03, P04, I01 to I14 |
| Intersection / tee (PipeTee, node index 2 to 4) (2.6, 2.8) | P04, C01 |
| `PipeOffPageConnector` and reference (2.9) | P02, C01 to C03 |
| Equipment hierarchy: chambers, column sections, equipment bar (2.5) | E07, E08, E09, E11, E12 |
| `PlantStructureItem` (plant hierarchy) | E13, E14, C02, C03 |
| `MetaData` (2.13) | C01 only |
| `Drawing` (2.13) | C01, C02, C03 |
| Measurement loop: PIF + signal line + sensing location (2.10) | I01, I09, I10 to I15 |
| Control loop: actuating system, operated valve reference (2.10) | I02 to I08, I12 |
| Multiple PIFs per loop, flow ratio control, alarms and switches (2.10) | I05 to I08 |
| Custom attributes (`Set="DexpiCustomAttributes"`, 5 occurrences) (2.12) | C02 (4 sets), I04 (1 set) |
| Equipment `TagName`, prefix, sequence, suffix, separators "-" and " " (2.11) | E06, I15, C02 and others |

### Properties relevant for rule design (measured on these 35 files)

- 0 dangling `Connection@FromID/@ToID`, 0 dangling `Association@ItemID`, 0 `Number` mismatches. So these
  files are positive material for "all references resolve" rules and cannot trigger the negatives.
- 43 of 74 nozzles are not a `Connection` endpoint; 38 of 70 equipment items have no tag name;
  10 of 59 connections have only one end; 3 signal lines lack a logical end. These are official
  reference files: "unconnected nozzle", "equipment without tag", "open-ended segment" and "signal line
  without end" rules will fire on them. Interpretation: that is correct behaviour for `practice` rules
  but they must be low severity and the examples must be recorded as expected positives in the rule
  fixtures (not as clean negatives).

- Negative (rule-triggering) fixtures cannot come from these files; they need hand-written synthetic
  mutations, built from these files as templates (for example duplicate an `ID`, break a
  `FromID`, change `FromNode` to 0 or 99, remove `UnitsOfMeasure`, set `Is3D="yes"`).

## 3. DEXPI 1.2 examples (listed, not downloaded)

Location: `dexpi 1.2/example pids/` in the same commit. 185 XML files in about 45 case folders
(C01 to C06, E01 to E14, I01 to I12, P01 to P04), each with several variants named by an exporter code
(`...-AVV.EX01`, `-HEX.EX02`, `-ING.EX01`, `-SAG.EX01`, `-VER.EX01`, `-DXI.EX01`). `SchemaVersion` is "4.0.1"
in 173 files, "3.3.3" in 1, "4.1.1" in 1 (`ApplicationVersion` 1.3.1), and absent from the first 3 kB
of 10. Total about 24 MB (above the budget for fixtures). License: CC BY 4.0 (repo-wide).
The variants are the only public evidence in this set of multi-vendor export differences (the AVV, HEX,
ING, SAG and DXI variants are exports from different tools; UNVERIFIED which vendor is which, the
naming convention file `formalized_testcase_naming.txt` only gives a pattern `<D>xxVxx-<VENa>.EXxx-...`).
Recommendation: DEXPI 1.2 is out of the brief's scope (1.3 primary). If a later phase wants
multi-vendor robustness tests, download a small subset (for example one
case such as `P01` in all variants) from the pinned commit.

## 4. DEXPI 2.0.1 reference P&ID (downloaded)

`tests/fixtures/public/dexpi-2.0.1/reference_pid.xml`, 1,481,865 bytes, from tag V2.0.1 (commit
`eef0f0c6e8edfe84582e7a45d109c396bdc544f8`, blob `c49b53bf2dede5ab525bf2d67893ffc73ec76ee4`). It is the
reference P&ID of spec section 4.2, in DEXPI XML. Root `<Model name="example"
uri="http://www.example.org">` with two `Import`s (`Core` and `Plant`, sources
`https://data.dexpi.org/models/2.0.1/Core.xml` and `.../Plant.xml`) and one `Core/EngineeringModel`
object. It validates against `vendor/dexpi/dexpi-2.0.1/DEXPI_XML_Schema.xsd`. Content (counts from my
parse): 1,612 `Object` elements of 71 distinct types, among them 29 `Pipe`, 23 `PipingNetworkSegment`,
11 `PipingNetworkSystem`, 62 `PipingNode`, 17 `ProcessNozzle`, 5 `BallValve`, 5 `PipeTee`,
4 `ProcessInstrumentationFunction`, 4 `InstrumentationLoopFunction`, 3 `ActuatingSystem`, 3
`MeasuringLineFunction` and diagram objects (190 `PolyLine`, 245 `Text`, 185 `RepresentationGroup`).
License: CC BY 4.0 by the spec's license statement; no file-level notice (open point for the user).
The import URLs point to `data.dexpi.org`, which did not resolve from my environment (HTTP status 000
for `Core.xml`, `Plant.xml`, `Process.xml` on 2026-10-07; this could be a temporary or an environment
problem). A reader must not try to fetch imports.

This file appears to be the same plant as the 1.3 `C01V04`: both have 23 piping network segments, 11 piping
network systems and 5 tees, and the string "75HB13" occurs 57 times in each. The 2.0.1 changelog says
only the nozzle types of the reference P&ID were refined (to `AccessNozzle`, `InstrumentNozzle`,
`ProcessNozzle`). That would make a 1.3 to 2.0 canonical-model equivalence test possible (same plant in
two serialisations). Interpretation: I counted a few entity kinds and did not compare entity by entity.

## 5. pyDEXPI test data

Repository https://github.com/process-intelligence-research/pyDEXPI (AGPL-3.0; see
decision record 0008). The `data/` directory contains one DEXPI file,
`C01V04-VER.EX01.xml` (445,726 bytes, identical size to the TTC file; the README credits it "(c) DEXPI
e.V." and links to the TTC C01 folder), plus `dexpi_sample_patterns/` with pickled (`.pkl`) and `.json`
pattern definitions for synthetic generation. The `tests/` directory has no XML fixtures other than that
file (my listing of the repo tree on 2026-10-07 shows `tests/conftest.py` and test modules for
loaders/exports; the fixtures are generated in code, UNVERIFIED in detail). Nothing here adds license-cleared DEXPI
samples; do not take the pickles (AGPL and unsafe deserialisation).

## 6. Other official artefacts examined

- `dexpi/Specification`: contains the Specification sources and `DEXPI_PID_Specification_1.4.pdf`
  under `builds/PDF` and the 2.0.1 schema and reference P&ID (section 4).
- `dexpi/GraphicBuilder` ("GraphicBuilder Software to visualize the graphical part of ProteusXML")
  and `dexpi/dexpi-viewer`, `dexpi/dexpi-verificator`, `dexpi/public-verificator`: not examined
  beyond the README placeholders (verificator and viewer READMEs are the GitLab template). No test data
  found. The 2018 `public-verificator` project name suggests prior art for a conformance checker;
  nothing public found (UNVERIFIED).
- ProteusXML repo: schemas only, no example files (tree listing, 2026-10-07).
- Vendor sites or the DEXPI certificates page (`https://dexpi.org/certificates/`, referenced by the
  1.2 README) were not examined.

## 7. Recommendation for Phase 3 fixtures

Use as **regression and golden fixtures** (positive material, unmodified):

| Priority | File | Why |
|---|---|---|
| 1 | `C01V04-VER.EX01.xml` (446 kB) | The reference P&ID: broadest feature coverage (equipment, nozzles, piping, instruments, metadata, drawing, off-page connectors); same content as the 2.0.1 reference P&ID, so a cross-version test is possible; also used by pyDEXPI so results can be compared with it (comparison only, not a dependency) |
| 2 | `C02V03-VER.EX02.xml` (158 kB), `C03V04-VER.EX02.xml` (69 kB) | Real-looking cases from two companies: process column with plant structure; piping-only with off-page connectors |
| 3 | `E06V01-VER.EX01.xml`, `P01V01-VER.EX01.xml` | Smallest nozzle-to-nozzle connections: minimal topology graph |
| 4 | `P04V01-VER.EX01.xml`, `P03V01-VER.EX01.xml`, `P02V01-VER.EX01.xml` | Tee / intersection, centre-line edge, off-page connector |
| 5 | `I01`, `I02`, `I03`, `I06`, `I08` | Measurement, control and multi-function loop instrumentation (signal lines, sensing location, actuating system) |
| 6 | `E07V01`, `E12V01`, `E13V01`, `E14V01` | Chambers/column sections/equipment bar; plant structure |
| 7 | `tests/fixtures/public/dexpi-2.0.1/reference_pid.xml` | For the 2.0 extension point: format detection and a smoke test of the (future) 2.x reader; size 1.5 MB is acceptable but exclude from fast test selections |

The whole set (35 + 1 files, 2.4 MB) is small enough to run in CI as a parametrised
"parses without crash and validates against the XSD" test.

Build the negative fixtures synthetically (section 2, last bullet). Do not rely on the official files to
trigger conformance rules. They are, by design, well-formed examples (all 35 validate).

Do not use for Phase 3: DEXPI 1.2 examples (different schema, out of scope, 24 MB) and the C08 case (no XML).

## 8. Sources

| Key | Reference | URL | Accessed |
|---|---|---|---|
| GL-TTC | DEXPI e.V., `dexpi/TrainingTestCases`, GitLab project, commit `a23d61e2e089eb2ca464cd552f9ae580a2785963`; files `LICENSE`, `README.md`, `dexpi 1.2/README.md`, `dexpi 1.3/README.md`, `dexpi 1.2/example pids/readme.md` | https://gitlab.com/dexpi/TrainingTestCases | 2026-10-07 |
| GL-PROJECTS | GitLab group `dexpi` project list (API) | https://gitlab.com/api/v4/groups/dexpi/projects?include_subgroups=true | 2026-10-07 |
| DEXPI2-XSD | see the digest | https://gitlab.com/dexpi/Specification | 2026-10-07 |
| PYDEXPI-GH | pyDEXPI repository (README, tree, LICENSE) | https://github.com/process-intelligence-research/pyDEXPI | 2026-10-07 |
