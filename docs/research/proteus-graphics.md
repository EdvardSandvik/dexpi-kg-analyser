# What the Proteus graphics hold: basis for the drawing view

Date: 2026-10-18.

How to read this note.
- "Spec says" statements quote or closely paraphrase a source and give a citation. Everything marked `practice` is inferred from the public example files, not from a specification. `UNVERIFIED` marks what neither source settles.
- Source keys are defined in section 8. Page numbers are the printed page numbers of the PDFs. Schema citations are `file:line` in `ProteusPIDSchema 4.1.1 release candidate 1.xsd` (called **Proteus 4.1.1**; the file is in `.cache/proteus-xsd/4.1.1/`, fetched by `make xsd` from the pinned commit in `docs/research/proteus-xsd-spike.md`).
- "The 35 examples" are the DEXPI 1.3 files in `tests/fixtures/public/dexpi-1.3/`. "The 2.0.1 reference" is `tests/fixtures/public/dexpi-2.0.1/reference_pid.xml`. No DEXPI 1.4 (Proteus 4.2) example file exists in the repository, so 1.4 is covered from the specification and the schema only.
- All counts come from my own parsing (lxml) on 2026-10-18 with throw-away scripts outside the repository. I also wrote a throw-away prototype renderer (outside the repository, not to be reused as code) to test the coordinate conventions in section 2 on the three files that have graphics; its results are quoted where they settle a question.

## Summary

1. **Only 3 of the 35 examples carry graphics:** `C01V04` (DEXPI reference P&ID), `C02V03` (process column) and `C03V04` (piping). The other 32 have no `Drawing`, no `Position`, no primitive and no shape catalogue; their 31 `CenterLine` elements are empty (`NumPoints="0"`). For these 32 files the drawing view can show nothing but the notice (section 4).
2. **The constructs that occur** are few: `Drawing` with `Extent`, one `DrawingBorder`, one `ShapeCatalogue` per file, `Position` (`Location`, `Axis`, `Reference`), `Scale`, `Presentation`, `PolyLine`, `Shape` (closed polygon), `Circle`, `TrimmedCurve` (arc of a circle), `Text`, `Label`, `Symbol`, `CenterLine`, and the annotation items `PipeFlowArrow`, `PipeSlopeSymbol`, `InsulationSymbol`. `Line`, `Ellipse`, `BsplineCurve`, `CompositeCurve`, surfaces, multi-line `String` elements, `Layer` and `Color` attributes do not occur at all (section 1).
3. **Coordinates:** Proteus has the y axis pointing up and angles counted anti-clockwise (specification 1.4 section 13.1.2, p. 1171). A catalogue symbol is drawn by mirroring (if `Axis Z = -1`), scaling, rotating to the `Reference` direction and moving to `Location`. Only primitives inside the shape catalogue are in symbol-local coordinates; every other primitive (labels, texts, centre lines, node positions, the border) is in absolute drawing coordinates. I verified these rules against the 2.0.1 reference, which is the same plant as `C01V04` in the DEXPI 2.0 format: all 52 comparable symbol placements match exactly (section 2.4).
4. **Units are not reliable:** all 35 files say `Units="mm"`, but `C02V03` and `C03V04` are drawn in metres (an A3 sheet is `0.42 × 0.297`). The renderer must take the drawing size from `Drawing/Extent` and keep all lengths (line weights, text heights) in the file's own units (section 2.1).
5. **Locating findings:** equipment, nozzles, piping components, instrumentation functions and off-page connectors are placed symbols (bounding box from the transformed catalogue symbol); piping segments and signal lines are polylines (`CenterLine`); loops, actuating functions, signal-generating functions and most sub-equipment have no graphics of their own and must borrow from a parent, a child or a label (section 3).

---

## 1. Elements and primitives

### 1.1 Occurrence table (all 35 examples)

Counts of elements per file. "catalogue entries" = children of `ShapeCatalogue`; "placed symbols" = elements outside the catalogue with both a `ComponentName` that names a catalogue entry and a `Position`; "CenterLine with points / empty" = `CenterLine` elements with at least two `Coordinate` children / with none; "ComponentName unresolved" = `ComponentName` values outside the catalogue that name no catalogue entry. `Position` counts include those of `Text`, `Circle`, `Node` and `Label`.

| File | Drawing | Extent | DrawingBorder | ShapeCatalogue | Position | Scale | Presentation | PolyLine | Shape | Circle | TrimmedCurve | Text | Label | Symbol | PipeFlowArrow | PipeSlopeSymbol | InsulationSymbol | catalogue entries | placed symbols | CenterLine with points / empty | ComponentName unresolved |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `C01V04-VER.EX01.xml` | 1 | 1 | 1 | 1 | 422 | 58 | 486 | 190 | 0 | 15 | 6 | 245 | 61 | 0 | 10 | 2 | 2 | 24 | 62 | 35 / 0 | 0 |
| `C02V03-VER.EX02.xml` | 1 | 1 | 0 | 1 | 149 | 32 | 132 | 46 | 7 | 4 | 4 | 63 | 37 | 5 | 2 | 2 | 2 | 14 | 32 | 11 / 0 | 0 |
| `C03V04-VER.EX02.xml` | 1 | 1 | 0 | 1 | 54 | 14 | 54 | 22 | 11 | 4 | 0 | 12 | 6 | 1 | 2 | 2 | 0 | 13 | 15 | 4 / 0 | 0 |
| `E01V02-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 |
| `E02V02-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 |
| `E03V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 |
| `E04V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 |
| `E05V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 |
| `E06V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 1 | 0 |
| `E07V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 |
| `E08V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 |
| `E09V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 |
| `E11V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 |
| `E12V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 |
| `E13V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 |
| `E14V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 |
| `I01V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 |
| `I02V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 2 | 0 |
| `I03V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 2 | 0 |
| `I04V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 4 | 0 |
| `I05V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 3 | 0 |
| `I06V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 2 | 0 |
| `I07V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 1 | 0 |
| `I08V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 1 | 0 |
| `I09V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 |
| `I10V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 1 | 0 |
| `I11V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 2 | 0 |
| `I12V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 2 | 0 |
| `I13V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 3 | 0 |
| `I14V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 2 | 0 |
| `I15V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 |
| `P01V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 1 | 0 |
| `P02V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 1 | 0 |
| `P03V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 1 | 0 |
| `P04V01-VER.EX01.xml` | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 2 | 0 |
| **Total** | 3 | 3 | 1 | 3 | 625 | 104 | 672 | 258 | 18 | 23 | 10 | 320 | 104 | 6 | 14 | 6 | 4 | 51 | 109 | 50 / – | 0 |
rare/absent: {'Line': 0, 'Ellipse': 0, 'BsplineCurve': 0, 'CompositeCurve': 0, 'String': 0, 'PipeConnectorSymbol': 0, 'SignalConnectorSymbol': 0, 'SignalOffPageConnector': 0, 'ScopeBubble': 0, 'PropertyBreak': 0, 'Surface': 0}

Constructs listed in the brief or the schema that occur **0 times** in the 35 examples: `Line`, `Ellipse`, `BsplineCurve`, `CompositeCurve`, any `Surface`, the `String` child of `Text` (multi-line text), `PipeConnectorSymbol`, `SignalConnectorSymbol`, `SignalOffPageConnector`, `ScopeBubble`, `PropertyBreak`, and the `Presentation` attributes `Layer` and `Color`. `Text@SlantAngle`, `Text@NumLines` and `Text@ItemID`/`@DependantAttribute` (the attribute form of the attribute binding) also never occur.

### 1.2 What each construct is and where it occurs

| Construct | Schema (Proteus 4.1.1) | Where it occurs in the examples | How rare |
|---|---|---|---|
| `Drawing` | child of `PlantModel`; `Presentation` (required), `Extent` (0..1), then a free choice of components, curves, texts, `DrawingBorder`, `Symbol`, `Label`, annotation items; `Name` and `Type="PID"` required; optional `Size`, `Orientation`, `Title`, `Revision` (L1000-1039) | `C01`, `C02`, `C03` only; always `Name`, `Type`, a white `Presentation` and an `Extent`; never `Size`, `Orientation` or `Title` | 3 files |
| `Extent` (`Min`, `Max`) | optional on many elements (L1091) | only on the 3 `Drawing`s: `C01` 0..420 × 0..297 (A3 in mm), `C02` 0..0.42 × 0..0.297 (A3 in metres), `C03` 0..0.24 × 0..0.125 | 3 |
| `DrawingBorder` | child of `Drawing`; curves, texts, labels (L1041) | `C01` only: 42 `PolyLine` and 40 `Text` (frame, grid letters and numbers, title block) | 1 file |
| `Presentation` | attributes `Layer`, `Color`, `LineType`, `LineWeight` (all strings) and `R`, `G`, `B` (double in 0..1) (L1468-1478, colour type L395) | on every curve and text; `R`/`G`/`B` always set; `LineType` and `LineWeight` set on curves, absent on texts; values: `LineType` 0 (346 times) and 2 (3 times, `C01`); `LineWeight` 0.2 to 0.6 in `C01` (mm), 0.00008 to 0.001 in `C02`/`C03` (metres) | 672 |
| `Position` (`Location`, `Axis`, `Reference`) | sequence of three required vectors (L1458); `Axis` documented as "a normalised vector defining the direction in Global space of the local Z axis" (L741-744); `Reference` and `Location` have no documentation | on placed items (equipment, nozzles, piping components, instrumentation functions, actuating system components, off-page connectors, annotation items), on every `Text`, every `Circle`, 173 `Node`s and 1 `Label` | 625 |
| `Scale` | `X`, `Y` required, `Z` optional (L1488) | on 104 placed items; missing on 4 placed instrumentation-function symbols (meaning 1, see 2.4); values 0.0001 to 5; non-uniform on 33 (for example nozzles `0.8 × 0.4`, the tank `1.5 × 1.7`); one `0 × 0` in `C02` and five `0.0001 × 0.0001` tees in `C01`, which make the symbol invisible | 104 |
| `PolyLine` | `Presentation`, optional `Extent`, `Coordinate` 2..n, `NumPoints` required (L1440) | the main primitive: catalogue symbols, labels, border, one inline equipment line | 258 |
| `Shape` | closed polygon: `Presentation`, `Coordinate` 1..n, `NumPoints`, `Filled` = `Solid`/`Hatch` (L1496) | `C02`, `C03`; the last coordinate repeats the first; `Filled="Solid"` on 9 of 18 | 18 |
| `Circle` | `Presentation`, `Position` (the centre and the start direction), `Radius`, `Filled` (L870) | catalogue symbols (valves, pumps, actuators, bubbles) and inside `TrimmedCurve`; `Filled="Solid"` on 6 | 23 |
| `TrimmedCurve` | one `Circle` or `Ellipse`, `StartAngle`, `EndAngle` (L1627) | 10, always around a `Circle`; dished vessel heads and instrument bubbles in the catalogue | 10 |
| `Ellipse`, `Line`, `BsplineCurve`, `CompositeCurve` | L1064, L1152, L752, L896 | none | 0 |
| `Text` | `String` attribute or `String` children or `TextStringFormatSpecification`; `Font`, `Width`, `Height` required; `Justification` (9 values, default `LeftBottom`); optional `TextAngle`, `SlantAngle` (L1525-1580) | 320 texts, all single-line in `String`; `Font="Calibri"` always; `Width="0"` always; `Height` 2.5 to 4.5 (mm) or 0.002 to 0.005 (m); `Justification` `CenterCenter` 177, `CenterBottom` 65, `LeftBottom` 63, `LeftTop` 9, `RightTop` 3, `LeftCenter` 2, `CenterTop` 1; `TextAngle` 90 on 28 texts, otherwise absent | 320 |
| Text bound to attributes | `TextStringFormatSpecification` with `ObjectAttributesReference` (`ItemID`, `DependantAttribute`, `DependantAttributeContents`) (L1592-1615) | 194 texts; 192 name an `ItemID` (the plant item whose attribute the text shows), 2 are literal only. In every case the `String` attribute already holds the rendered value, so the renderer can print `String` and use `ItemID` only for linking | 194 |
| `GenericAttributes` text | `GenericAttributes` are data, not graphics; text bound to them is the `TextStringFormatSpecification` above | the 51 catalogue entries each carry one `SymbolRegistrationNumberAssignmentClass` (ISO 10628 symbol number); nothing to draw | n/a |
| `Label` | an annotation item (L2103): `Position`, `Scale`, curves, `Text`, `Symbol`, ... | 104 labels under equipment (23), nozzles (28), piping components (20), piping network systems (15), instrumentation functions (8), actuating systems and components (6), segments (3), the drawing (1); their `ComponentClass` names the 1.4 label classes (`NozzleStandardLabel` 28, `PipingNetworkSystemLabel` 15, `ValveLabel` 13, `EquipmentTagNameLabel` 7, `EquipmentBarLabel` 7, `ProcessInstrumentationFunctionLabel` 8 and others; 15 labels in `C02` have no class) | 104 |
| `Label` children | as above | `Text` 275, `PolyLine` 111 (equipment bars are tables drawn as polylines and texts), `Shape` 9, `Position` 1 + `Scale` 1 + `ComponentName` 1 (one label in `C03` placed as a catalogue symbol) | |
| `ShapeCatalogue` | child of `PlantModel`; entries are elements of the plant item types (`Equipment`, `Nozzle`, `PipingComponent`, ...) or `Symbol`, `Label`, annotation items, each with a `ComponentName`; `Name` required, `Units` optional (L2029-2075) | one per graphics file, 24 / 14 / 13 entries; never a `Units` attribute; entries carry only primitives and one `GenericAttributes`, no `Position` | 3 (51 entries) |
| `ComponentName` reference | optional attribute of `PlantItem` (L1366) and of `AnnotationItem` (L716) | 109 placed symbols resolve to the catalogue; 0 unresolved; resolution must be by `ComponentName` alone, not by element name: in `C03` a `Label` uses the catalogue entry `ACTUATING_SYSTEM_LABEL_SHAPE`, which is an `ActuatingSystemComponent` entry | 109 |
| `CenterLine` | `Presentation`, optional `Extent`, `Coordinate` 0..n, `NumPoints` (L846-868); documented as "the locus of the CenterLine for a PipingSegment. For 2D (PID Pipelines and Instrument Signal lines) There will be one CenterLine for each graphical segment." | 50 drawn centre lines (39 under piping network segments, 11 under signal lines `InformationFlow`) in the 3 graphics files; 31 empty ones (`NumPoints="0"`) in 17 of the other files | 81 |
| Nozzles | a `Nozzle` placed by `Position` + `Scale` + `ComponentName` (`NOZZLE_SHAPE`, `MANHOLE_SHAPE`) like other symbols, with node positions | 28 placed nozzles, all in the 3 graphics files | 28 |
| Flow arrows | `PipeFlowArrow` annotation item (L2163) | 10 placed under piping network segments, `DIRECTION_OF_FLOW_SHAPE_FOR_PRIMARY_SEGMENT` / `_SECONDARY_SEGMENT` | 10 placed |
| `Symbol` | annotation item (L2195) | 4 signal-line arrows (`INFORMATION_FLOW_ARROW`) under `InformationFlow` in `C02`, 1 free symbol under `Drawing` in `C03` (with its own absolute primitives), 1 catalogue entry | 6 |
| `PipeSlopeSymbol`, `InsulationSymbol` | annotation items | 3 + 2 placed under segments | 5 placed |
| `Node` `Position` | `Node` may hold a `Position` (L1199-1205) | 173 node positions on nozzles, piping components, instruments and off-page connectors in the 3 graphics files; absolute coordinates | 173 |

**Interpretation.** A renderer that handles `PolyLine`, `Shape`, `Circle`, `TrimmedCurve` around a `Circle`, `Text` (single line, nine justifications, rotation) and placed catalogue symbols draws everything in the public examples. `Ellipse` and `TrimmedCurve` around an `Ellipse` are specified (section 2.5) and cheap to add; `BsplineCurve`, surfaces and multi-line text are absent and can be left out with a counted "not drawn" notice.

### 1.3 DEXPI 1.4 (Proteus 4.2)

The Proteus 4.2 schema differs from 4.1.1 only by the renaming of `ProcessSignalGeneratingSystem` to `MeasuringSystem` (and its component), the new annotation item `Note`, and the fixed `SchemaVersion` value (diff of the two cached schema files; header of the 4.2 file). No graphics element changed. A 1.4 file is therefore rendered by the same code, plus `Note` as one more annotation item. Spec 1.4 makes the graphics package normative (section 13.1, p. 1169) and gives Proteus mappings for four primitives only: `Ellipse`/`Circle` (13.20), `EllipseArc` = `TrimmedCurve` (13.21), `PolyLine`/`Line` (13.62) and `Polygon` = `Shape` (13.63). It gives no Proteus mapping for `Text`, `ShapeUsage` (the placed symbol), `Label` or `Diagram`; for those, the conventions in section 2 rest on the schema and on practice.

### 1.4 DEXPI 2.0.1 (DEXPI XML)

The 2.0.1 reference does not use Proteus. Its diagram is a tree of `Core/Diagram.*` objects: 1 `Diagram`, 1 `Border`, 185 `RepresentationGroup`, 87 `Static`, 62 `ShapeUsage`, 24 `Shape` in 1 `ShapeCatalogue`, 190 `PolyLine`, 9 `Ellipse`, 6 `EllipseArc`, 35 `ConnectorLine`, 245 `Text` (with 137 `TextTemplate`, 184 `AttributeRepresentation`, 55 `LiteralText`), 65 `PipingNodePosition`, 39 `InstrumentationNodePosition`, 8 `PipeFlowArrow`, 1 `PipeSlopeSymbol`, 1 `InsulationSymbol` and 60 label objects of 13 label classes (1,398 diagram objects in all). Its coordinates have the y axis pointing down and angles clockwise (spec 2.0.1 section 3.1.4 "Coordinate System", p. 124-125), and the specification defines an SVG mapping for every primitive. Each `RepresentationGroup` names the conceptual object it shows (`Represents`), so locating a finding is a direct lookup in 2.0.1. A 2.0.1 renderer is a separate, simpler reader of the same drawing model; this note concentrates on Proteus, which is what the analyser reads today.

---

## 2. Coordinates

### 2.1 Units

- **Spec says.** `PlantInformation@Units` is required, of type `LengthUnitsType` (`mm`, `cm`, `dm`, `m`, `km`, `in`, `ft`, `yd`) (Proteus 4.1.1 L1300, L108-120); the schema does not say that it applies to the drawing. `ShapeCatalogue@Units` is an optional free string (L2071). The 1.3 graphics package gives point coordinates, radii and semi-axes "in mm" (spec 1.3 sections 13.2.4, 13.12.2, 13.12.3, p. 1184-1194; informative). Spec 1.4 says "Lengths are dimensionless. In the examples, we assume they are in millimeters." (section 13.1.2, p. 1171) and lists no DEXPI value for `PlantInformation@Units` (section 4.3 `DexpiModel`, Proteus implementation, p. 46).
- **Practice.** All 35 files declare `Units="mm"`. `C01V04` is drawn in millimetres (`Extent` 420 × 297, text height 2.5 to 4.5, line weight 0.2 to 0.6). `C02V03` and `C03V04` are drawn in **metres** (`Extent` 0.42 × 0.297 and 0.24 × 0.125, text height 0.002 to 0.005, line weight 0.00008 to 0.001), so their `Units` attribute is wrong for the drawing. No catalogue has a `Units` attribute.
- **Consequence.** The renderer should not convert by `Units`. It should use the file's own numbers as SVG user units, take the canvas from `Drawing/Extent`, and treat line weights and text heights as lengths in the same units. A practical point from the prototype: one SVG rasteriser (`rsvg-convert`) drew text with a font size of 0.002 user units as garbage, so it is safer to multiply all coordinates by a constant factor (for example ×1000 when the extent is smaller than 10 units) before writing the SVG (`practice`). Whether a mismatch between `Units` and the drawing size should become a finding is a rule question, not a renderer one.

### 2.2 Canvas, origin and y direction

- **Spec says.** "In Proteus Schema, the vertical axis [points] to the top, and angles are measured anti-clockwise." (spec 1.4 section 13.1.2, p. 1171; same sentence in spec 2.0.1 section 3.1.4, p. 124-125). The DEXPI model itself (1.4 graphics package, 2.0.1) uses y down and clockwise angles. The spec examples map a Proteus `Location Y="-20"` to SVG `y = 20` (spec 1.4 section 13.20.3, p. 1193), that is, a plain sign change.
- **Practice.** The 3 drawings have `Extent/Min = (0, 0)`. The 2.0.1 reference, which is the `C01V04` plant in DEXPI XML, has every symbol at `y_2.0 = 297 − y_Proteus` (52 of 52 comparable placements; section 2.4). So the Proteus origin is the lower-left corner of the sheet, and the conversion to SVG is `x_svg = x`, `y_svg = (Min.Y + Max.Y) − y`, with the SVG `viewBox` = `Min.X Min.Y (Max.X − Min.X) (Max.Y − Min.Y)`.
- **Background colour.** `Drawing/Presentation` is white (`R=G=B=1`) in all three files; spec 1.4 `Diagram.BackgroundColor` (section 13.19, p. 1189) is its model counterpart.
- **Missing extent** (`UNVERIFIED` as to intent; the schema allows it, L1005): a renderer should fall back to the bounding box of everything drawn.

### 2.3 Colour, line weight and line type

- **Colour.** `R`, `G`, `B` are doubles in [0, 1] (Proteus 4.1.1 L395-400). The spec examples map Proteus `G="0.498"` to SVG `#007fff` (spec 1.4 section 13.62.3, p. 1236-1237), that is, `round(255 × value)`. The examples use black, `#808000` (piping, 0.50196 = 128/255), `#008000` (instrumentation), `#800000` (equipment), `#0000ff` (signal lines) and white.
- **Line weight.** `LineWeight` is a string in the schema; the spec examples map `LineWeight="2"` to `stroke-width="2mm"` (spec 1.4 sections 13.62.3 and 13.87.3, p. 1236, 1268), so it is a length in drawing units. Texts have no `LineWeight`.
- **Line type.** The schema leaves `LineType` as a free string. The spec examples pair Proteus `LineType` values with DEXPI dash styles: `0` = `Solid`, `1` = `Dot`, `2` = `Dash`, `4` = `LongDashShortDash` (spec 1.4 sections 13.20.3, 13.21.3, 13.62.3, 13.63.3, p. 1193-1243). No example shows `3` or `5` to `7`; mapping them to the remaining styles in the order of the `DashStyle` enumeration (`3` = `LongDash`, `5` = `ShortDash`, `6` = `LongDashShortDashShortDash`, `7` = `DashShortDash`) is a guess, `UNVERIFIED`. The dash patterns are given in multiples of the stroke width (spec 1.4 section 13.17.2, p. 1187-1188; for example `Dash` with round caps = `[5, 7]`). The public files use only `0` and `2` (`2` on the 3 signal-line centre lines in `C01`).
- **Caps, joins and stroke scaling.** The spec's SVG mappings use round caps and joins and `vector-effect="non-scaling-stroke"` so that a symbol's line weight is not scaled with the symbol (spec 1.4 section 13.1.3, p. 1171). Interpretation: inside a placed catalogue symbol, the line weight is meant to stay as written, not to be multiplied by `Scale`. The prototype multiplied it by the scale and the result still looked right because scales are close to 1 for most symbols; follow the spec.
- **Fill.** `Filled="Solid"` fills with the stroke colour, `Hatch` with a hatch pattern, absent = no fill (spec 1.4 `FillStyle` section 13.25 and the SVG mappings; `Hatch` does not occur in the examples).

### 2.4 Placing a catalogue symbol (`Position`, `Scale`, `ComponentName`)

**Spec says.** `Axis` is "a normalised vector defining the direction in Global space of the local Z axis of the object it is contained in" (Proteus 4.1.1 L741-744). `Reference` and `Location` have no documentation in the schema. In the spec's Proteus examples a DEXPI rotation of 35° clockwise (y down) becomes `Reference = (0.819, −0.574, 0)` = (cos 35°, −sin 35°) in Proteus (spec 1.4 section 13.20.3, p. 1193), so `Reference` is the direction of the local x axis. Spec 1.4 and 2.0.1 describe the placed symbol (`ShapeUsage`) by `Position`, `Rotation`, `ScaleX`, `ScaleY` and `IsMirrored` (spec 1.4 section 13.77, p. 1257-1259) but give **no Proteus mapping** for it and no definition of the order of the operations.

**Practice (verified).** Matching the `C01V04` items to the `ShapeUsage` objects of the 2.0.1 reference by their identifiers (`CentrifugalPump-1` ↔ `#CentrifugalPump1`) gives, for all 52 placed symbols that exist in both:
- `Location` = `Position` with the y flip of 2.2 (52 of 52);
- the angle of `Reference`, measured anti-clockwise, `θ = atan2(Ry, Rx)`, equals `(360 − Rotation) mod 360` of 2.0.1 (0 ↔ 0: 26; 180 ↔ 180: 8; 90 ↔ 270: 14; 270 ↔ 90: 3);
- `Axis = (0, 0, −1)` occurs once (the spring-loaded safety valve) and is the only item with `IsMirrored = true`; all others have `Axis = (0, 0, 1)` and `IsMirrored = false`;
- `Scale X/Y` equals `ScaleX/ScaleY` (48 of 48); the 4 placed items without a `Scale` have `ScaleX = ScaleY = 1` in 2.0.1.

**Which axis is mirrored (practice, one case).** The mirrored safety valve's catalogue symbol has its inlet at local (0, −5) and its outlet at local (+5, 0). The instance (scale 0.4, at (269, 203)) has its inlet node at (269, 201) and its outlet node at (267, 203): the local x axis is reversed, the y axis is not. So `Axis Z = −1` means "negate local x before rotating". With a single unrotated example, the order of mirroring and rotation cannot be distinguished; mirroring first (in the symbol's own frame) is the natural reading, `UNVERIFIED`.

**The transform.** For a point (x, y) of a catalogue primitive, in Proteus coordinates:

```
p1 = (m · x, y)            m = −1 if Axis.Z < 0, else 1     (mirror, practice)
p2 = (Sx · p1.x, Sy · p1.y) Scale, default 1                (practice)
p3 = rotate(p2, θ)          θ = atan2(Reference.Y, Reference.X), anti-clockwise (spec example + practice)
p  = p3 + Location
```

then the y flip of 2.2. Non-uniform scale is applied in the symbol frame, before rotation: nozzles are `0.8 × 0.4` and are rotated by 90° and 270°, and the prototype drew them correctly in this order (`practice`; the other order was not tried). A circle under a non-uniform scale becomes an ellipse.

**Lookup.** `ComponentName` on the instance names the catalogue entry with the same `ComponentName`; the element type of the entry need not match (one `Label` uses an `ActuatingSystemComponent` entry in `C03`). Names are unique within each catalogue (`practice`). If a name is not found, the renderer should draw a placeholder (for example a small cross at `Location`) and count it.

**Prototype check.** With these rules the prototype rendered `C01V04`, `C02V03` and `C03V04` with every symbol in place (109 symbols placed, 0 missing). 95 of 100 centre-line end points lie exactly on a node position of a placed item (C01 66 of 70, C02 21 of 22, C03 8 of 8); the other 5 were not examined (`UNVERIFIED`; candidates are free pipe ends and the tees drawn at scale 0.0001).

### 2.5 Primitives inside and outside symbols

- **Relative or absolute.** Only primitives that are children of a `ShapeCatalogue` entry are in symbol-local coordinates (origin = the symbol's insertion point). Every primitive outside the catalogue is in absolute drawing coordinates, even when it is a child of a placed item: the labels' polylines and texts (for example a pump at (84, 143) has its tag text at (84, 152.765) and its equipment bar at x 6 to 96, y 6 to 32), the one inline equipment line of `Tank-1` in `C01`, centre lines, node positions, the border, and the free `Symbol` under `Drawing` in `C03` (`practice`, all 3 files; the schema is silent). A child `Position` (on `Text`, `Circle`, `Label`) is therefore not composed with the parent's `Position`.
- **`PolyLine`** (and `Line`): open polyline through the coordinates (spec 1.4 section 13.62.2-13.62.3, p. 1234-1237). `NumPoints` equals the number of `Coordinate`s in all examples.
- **`Shape`**: a closed polygon; in the spec example the Proteus `Shape` repeats the first point (`NumPoints="5"` for a 4-point polygon, spec 1.4 section 13.63, p. 1241); same in the examples.
- **`Circle`**: centre = `Position/Location`, `Radius` in drawing units (spec 1.4 section 13.20.3: an ellipse with equal axes may be written as `Circle`). `Axis`/`Reference` of a full circle do not change its look; they matter in a `TrimmedCurve`.
- **`Ellipse`**: `PrimaryAxis` along `Reference`, `SecondaryAxis` perpendicular; rotation from `Reference` (spec 1.4 section 13.20.3, p. 1193).
- **`TrimmedCurve`**: an arc of its `Circle` or `Ellipse`. "Proteus uses the actual start and end angles with respect to the underlying ellipse ... the orientation of angles in Proteus is anti-clockwise" (spec 1.4 section 13.21.3, p. 1202). In the spec example the DEXPI arc from 305.56° to 9.39° clockwise becomes Proteus `StartAngle="350.61" EndAngle="54.44"`, that is, the arc runs anti-clockwise from `StartAngle` to `EndAngle`, angles measured from the curve's own `Reference` direction. The prototype draws the vessel heads and instrument bubbles of the examples correctly with this rule.
- **`Text`**: anchor point = `Position/Location` (absolute, or symbol-local if the text sits in a catalogue entry, which never happens in the examples). `Justification` names which point of the text box sits on the anchor: `Left`/`Center`/`Right` horizontally, `Top`/`Center`/`Bottom` vertically, default `LeftBottom` (Proteus 4.1.1 L1558-1572). `Height` is the text height in drawing units; `Width="0"` in all examples (no width constraint, `UNVERIFIED` as to the meaning of 0). `TextAngle` rotates anti-clockwise in degrees around the anchor (practice: the 28 texts with 90, among them the vertical pipe labels, read bottom to top in the rendering, as in the reference drawings). `SlantAngle` (italic slant) never occurs. Font `Calibri` is not available everywhere; a metric-compatible fallback (Carlito) or a generic sans-serif is needed, and text widths will differ slightly. In SVG terms (practice): `text-anchor` start/middle/end and `dominant-baseline` text-after-edge/central/text-before-edge for bottom/center/top, `transform="rotate(−TextAngle x y)"` after the y flip. **Note (brief 083 part 2, recorded in brief 086):** the renderer does not use `dominant-baseline`. It places the baseline itself, one text height below the anchor for `Top`, half a height for `Center` and on the anchor for `Bottom`, measured in the text's own direction (`geometry.baseline_drop`), because that is where the two stored reference pictures put it and because renderers support `dominant-baseline` unevenly; see `docs/visualisation.md`, "Compared with the reference pictures". The schema allows line breaks in `String` and multi-line `String` children (L1527-1540); neither occurs.
- **Attribute-bound text.** A `Text` with `TextStringFormatSpecification` already carries the rendered value in `String` in all 194 cases; the renderer prints `String`. The `ObjectAttributesReference@ItemID` tells which plant item the text belongs to (useful for linking a label to an element even when the label is not its child).

### 2.6 Centre lines

- **Spec says.** One `CenterLine` per graphical segment of a pipe or signal line (Proteus 4.1.1 L846-852). A `PipingNetworkSegment` or `InformationFlow` may hold several.
- **Practice.** Coordinates are absolute; where a segment has several centre lines they form one chain (end of one = start of the next in the cases I looked at; not checked for all); each centre line has its own `Presentation` (colour, weight, type), so a segment can change style along its length. 39 piping and 11 signal centre lines are drawn; their `NumPoints` is 2 (35), 3 (13) or 4 (2). Flow arrows, slope and insulation symbols are separate placed annotation items under the segment, not part of the centre line.

---

## 3. Which model elements can be located on the drawing

Counted on the 3 graphics files (elements outside the shape catalogue). "Symbol" = a `Position` and a `ComponentName` that resolves; "label/text" = a `Label` child, or a `Text` elsewhere whose `ObjectAttributesReference@ItemID` names the element; "node positions" = `ConnectionPoints/Node/Position`.

| Element (Proteus) | How it appears | Count | Bounding box |
|---|---|---|---|
| `Equipment` (top level) | symbol + label (tag text, equipment bar) | 7 of 7 top-level items have a symbol (plus 1 nested column section in `C02`) | transformed catalogue symbol |
| `Equipment` (sub-equipment: chambers, column sections, displacers) | no own graphics; 13 appear only through label texts that name them (`ItemID`), 1 has nothing | 14 | union of the texts that name it, else the parent equipment's box (`practice`) |
| `Nozzle` | symbol + label + node positions | 28 of 28 | transformed symbol; the process node position is the connection point |
| `PipingComponent` (valves, reducers, tees, flanges, ...) | symbol + node positions, 16 also with a label | 37 of 37 | transformed symbol; tees are drawn at scale 0.0001 in `C01` (invisible), so use the node positions or a minimum box size around `Location` |
| `PipingNetworkSegment` | `CenterLine` polylines; flow arrows, slope and insulation symbols as children | 33 of 37 drawn; 4 have no centre line | union of its centre-line points (plus its annotation symbols), with a minimum width so a horizontal line has a clickable area |
| `PipingNetworkSystem` | no own geometry; 15 have labels | 18 | union of its segments |
| `InformationFlow` (signal line) | `CenterLine`, 2 with arrow `Symbol`s | 11 of 11 | union of centre-line points |
| `ProcessInstrumentationFunction` | symbol (instrument bubble) + label + node positions | 8 of 8 | transformed symbol |
| `ActuatingSystemComponent` | symbol (actuator) + node positions, 3 with labels | 4 of 8 | transformed symbol; the other 4 have nothing |
| `ActuatingSystem` | 3 have a label (actuating system number), 1 nothing | 4 | label box, else union of its components |
| `ActuatingFunction`, `InstrumentationLoopFunction`, `ProcessSignalGeneratingFunction` | nothing | 4, 4, 5 | none of their own; borrow: a loop from its instrumentation functions, a signal-generating function from its parent instrumentation function or its sensing location, an actuating function from the actuating system (`practice`; these links come from the model, not the graphics) |
| `PipeOffPageConnector` | symbol + node positions (one with its own texts) | 4 of 4 | transformed symbol |
| `Label` | absolute polylines and texts | 104 | union of its primitives; text box estimated from `Height`, string length and an average character width (`practice`, about 0.6 × height per character for Calibri, `UNVERIFIED`) |
| `Drawing`, `DrawingBorder` | frame and title block | 1 | `Extent` |

**Bounding box of a placed symbol.** Transform every point of the catalogue primitives with 2.4 and take min/max; for a circle or arc use its centre ± radius (after scaling) or sample the arc. `Extent` on a placed item would be a ready-made box (the schema allows it in `PlantItem`, L1334), but it **never occurs** on items in the examples, so the box must be computed. The highlight should be the box grown by a margin (a few drawing units, or a fraction of the drawing's diagonal), so that small symbols stay visible.

**Linking finding to drawing.** Findings point at Proteus `ID`s. Every element in the table carries an `ID`; labels, centre lines and catalogue primitives inherit the `ID` of the plant item they belong to (their nearest ancestor with an `ID`, except inside the shape catalogue). A finding on an element with no geometry should fall back to the nearest ancestor (or the borrowing rule above) and say so in the view ("shown at the parent equipment"). A finding on an element of a file without graphics cannot be shown (section 4).

**DEXPI 2.0.1.** `RepresentationGroup.Represents` gives the conceptual object for each part of the drawing (spec 2.0.1 section 3.1.4, p. 123-124), so the box is the union of the group's elements; no borrowing rule is needed for elements that have a group.

---

## 4. Files with little or no graphics

- **No graphics at all (32 of 35):** `E01V02` to `E05V01`, `E06V01`, `E07V01`, `E08V01`, `E09V01`, `E11V01` to `E14V01`, `I01V01` to `I15V01`, `P01V01` to `P04V01`. They have no `Drawing`, no `ShapeCatalogue`, no `Position`, no `Label`, no primitive. 17 of them hold 31 `CenterLine` elements with `NumPoints="0"`. There is nothing to draw: no positions exist from which even a schematic could be placed without inventing a layout, and the user ruled out a fallback to the graph.
- **Partial graphics (3 of 35):** all three graphics files are complete in the sense that every `ComponentName` resolves and every placed item has a position. What is missing is semantic, not graphical: some elements have no geometry of their own (section 3: 4 segments without a centre line, 2 in `C02` and 2 in `C03`, 14 sub-equipment items, 4 actuating system components, the loops and functions), and `C02`/`C03` declare the wrong unit. `C02` and `C03` have no border.
- **What the drawing view can show:**
  - with no `Drawing` and no `Position` anywhere: an empty sheet with the notice, for example "This file contains no drawing information (no Proteus graphics). Nothing to show.", plus the file's counts of model elements so the user sees the file was read;
  - with graphics: everything drawn, and a short notice that lists what could not be placed, for example "3 elements with findings have no position on the drawing: …";
  - a degenerate case to handle without crashing: `Drawing` present but no `Extent` (use the bounding box of what is drawn), a `ComponentName` without catalogue entry (placeholder cross), empty centre lines inside a drawing (skip, count).
- **2.0.1 reference:** full graphics (section 1.4).
- **Interpretation for the user decision "the drawing view is always shown".** In the public set the normal case is the opposite of the expectation recorded in the journal (2026-10-12): 32 of 35 public examples are test cases for the model only and carry no graphics. Real exports from P&ID tools (the three `C` files, the 2.0.1 reference) do carry graphics. The architecture decision record should say this plainly, so that an empty view on the training cases is not read as a renderer fault.

---

## 5. Reference pictures

Upstream companions in `dexpi 1.3/example pids/` of the TrainingTestCases repository at the pinned commit `a23d61e2e089eb2ca464cd552f9ae580a2785963` (listed through the GitLab API on 2026-10-18; license CC BY 4.0, repository-wide, see `tests/fixtures/public/dexpi-1.3/SOURCE.md`):

| Example | Companion (size in bytes, git blob) | Stored in the repository? |
|---|---|---|
| `C01V04-VER.EX01.xml` | `C01V04-VER.EX01.svg` (79,543, `f2e84c0e…`), `C01V04-VER.EX01.html` (542,684, `699326f5…`) | **No.** Not downloaded. |
| `C02V03-VER.EX02.xml` | `C02V03-VER.EX02.svg` (36,988, `583741ed…`), `C02V03.png` (83,323), `C02V03-VER.EX02.html` | **Yes:** `tests/fixtures/public/dexpi-1.3/reference-images/C02V03-VER.EX02.svg` |
| `C03V04-VER.EX02.xml` | `C03V04-VER.EX02.svg` (13,397, `c5bd8de0…`), `C03V04.png` (56,022), `C03V04-VER.EX02.html` | **Yes:** `tests/fixtures/public/dexpi-1.3/reference-images/C03V04-VER.EX02.svg` |
| `P03V01-VER.EX01.xml` | `P03V01.pdf` (77,921) | No (listed only; the XML has no graphics, so the PDF shows a drawing the file cannot reproduce) |
| `P04V01-VER.EX01.xml` | `P04V01.pdf` (78,212) | No (same reason) |
| C08 (no XML in the 1.3 folder) | `UER-1234567.pdf` (108,975), `UER-1234567_bw.pdf`, `UER-2345678.pdf`, `UER-2345678_bw.pdf` | No (no XML to compare with) |

No other 1.3 case has a picture. The source, license and attribution of the two stored files are in `tests/fixtures/public/dexpi-1.3/reference-images/SOURCE.md`. Both contain no script, no external link and no embedded image.

**What the reference SVGs are (practice).** They are written with the class names of the DEXPI graphics model (`RepresentationGroup`, `RepresentationTypeGroup`, label classes as SVG classes), y axis down, coordinates multiplied by 5000 (the 0.24 m wide `C03` becomes 1200 units). The tool that wrote them is not named (`UNVERIFIED`). Rendered side by side with the prototype of section 2, `C02V03` and `C03V04` match in every symbol, line and text position; the visible differences are text size and the vertical placement of `CenterCenter` text in boxes (the reference sits texts slightly lower). This supports the conventions of section 2 and gives the viz-developer a target for a visual comparison test.

---

## 6. Prior art (design only; no code is reused)

| Project | What it is | Licence | Status |
|---|---|---|---|
| DEXPI GraphicBuilder, https://gitlab.com/dexpi/GraphicBuilder (mirror https://github.com/DEXPI/GraphicBuilder) | The DEXPI organisation's Java tool "to visualize the graphical part of ProteusXML"; PNG and SVG export, an HTML image map, a GUI (release 1.1, 2018-01-05) | **None found**: no licence file in either repository, GitHub reports no licence. Without a licence, all rights are reserved; the code may not be reused (and our user decision excludes reuse anyway) | GitHub mirror archived; last source commit on GitLab 2019-03-28 ("Drawing ellipses is still not functional") |
| pyDEXPI `pydexpi/loaders/svg_loader.py`, https://github.com/process-intelligence-research/pyDEXPI | Python SVG renderer for the DEXPI graphics **model** (`Diagram`, `RepresentationGroup`, `ShapeUsage`, `Ellipse`, `EllipseArc`, `Text`, ...); renders a whole diagram, a single component, a symbol, with optional node-position markers | AGPL-3.0 | Active (file changed 2026-04-14). Its Proteus loader does **not** read drawing information ("Drawing information are currently not parsed", README) |
| ProteusXMLDrawing, https://github.com/vegarringdal/ProteusXMLDrawing | Browser (TypeScript, Paper.js) viewer for Proteus files from the TrainingTestCases, with an element list and XSD validation | GPL-3.0 | Experiment; last push 2024-06-13 |
| The user's earlier recovery-relation review app (TypeScript, no licence; design reference only, user decision 2026-10-18) | A browser tool that draws a Proteus drawing as SVG next to a Cytoscape.js knowledge graph panel, for reviewing proposed relations between two elements | None | Examined by the project author on 2026-10-18 (source folders for the renderer, graph panel, types and configuration only). Own-words summary: it places catalogue symbols with a position, axis, reference and scale transform and draws polylines, circles, arcs around a circle, ellipses and texts with justification, with colour, line weight and four dash patterns from the presentation; it boxes elements from their extents and falls back to the drawing extent; the screen is split about 60/40 between drawing and graph; the whole drawing is drawn faded, the two elements in focus in two colours and their neighbours within two steps in grey; it zooms to the union of the two boxes plus a margin, with wheel zoom around the cursor and drag to pan; the graph panel shows the neighbourhood with focus nodes enlarged and edge styles per relation kind. Its proposed-relation rules and the accepting, rejecting and storing of relations are out of scope (user). |

What their designs show about the hard parts (my reading of their structure, documentation and comments; no code copied):

1. **Symbol placement is a transform stack, not coordinate rewriting.** GraphicBuilder documents that, for shape catalogue objects with relative coordinates, it shifts and rotates the drawing's coordinate system to the object's position and scale ("setScaleAnglePos") and resets it afterwards, instead of transforming every point; pyDEXPI emits an SVG group with `translate`, `rotate` and `scale` per placed symbol. For SVG output the group transform is the natural choice, and it keeps the symbol's primitives reusable (`<symbol>`/`<use>` is possible).
2. **Mirroring is the subtle case.** pyDEXPI mirrors by negating the x scale before rotating; the ProteusXMLDrawing notes read `Axis Z = −1` as a flip about the y axis (that is, x negated) and list it as uncertain. Both agree with the one public case in section 2.4. GraphicBuilder's placement call takes reference, scale and position only, so it apparently ignores `Axis` (`UNVERIFIED`; I read two of its classes).
3. **Text is the least specified part.** ProteusXMLDrawing reports that text alignment needed several rounds, uses `Extent` when present to size text, and does not support `SlantAngle`; pyDEXPI maps the nine alignments to `text-anchor` plus a vertical baseline, as in section 2.5. The font is not portable (Calibri).
4. **Do not demand what files do not carry.** GraphicBuilder reports a missing item `Extent` or `Scale` as an error; the public examples never have item extents and sometimes omit `Scale`, so a renderer must compute boxes and default the scale to 1.
5. **Clickable areas need padding.** ProteusXMLDrawing lists "make a box behind lines/shapes, so it is easier to click" as an open point; GraphicBuilder builds an image map from element areas for hover information. Our highlight boxes (section 3) need a minimum size for the same reason.
6. **A visual regression test against reference pictures** is part of GraphicBuilder's design (an image comparison test harness). The two stored reference SVGs make the same possible for us.
7. **Unsupported constructs are noted, not guessed.** Both ProteusXMLDrawing (`BsplineCurve`, `CompositeCurve`, hatch) and GraphicBuilder (ellipses) left constructs out that no sample used; the public examples confirm those are absent (section 1.1).

---

## 7. What the renderer must do

Ordered by how much of the public drawings each item covers. Coverage is measured on the prototype's output for the three graphics files: 786 SVG elements in all, of which 420 polylines (centre lines, symbol and label lines, arcs), 320 texts, 25 circles and 21 polygons. Items 1 and 2 are needed before anything is visible at all.

1. **Detect whether there is anything to draw, and say so** (35 of 35 files). If there is no `Drawing` and no `Position` anywhere (32 of 35 public files), render an empty sheet with a short notice and the model counts; no fallback to the graph (user decision). Otherwise list, in the notice, what could not be drawn (unresolved `ComponentName`s, unsupported primitives, elements with findings but no geometry).
2. **Set up the sheet from `Drawing/Extent`** (3 of 3 graphics files): `viewBox` from `Min`/`Max`, y flipped (`y_svg = Min.Y + Max.Y − y`), white background from `Drawing/Presentation`, file units used as they are (do not trust `PlantInformation@Units`: 2 of 3 files are in metres while declaring millimetres), with a constant scale-up for tiny extents so text renders. Fall back to the bounding box of the content if `Extent` is missing.
3. **Polylines with presentation** (about 53% of drawn elements, all 3 files): `PolyLine` and `CenterLine` coordinates; colour from `R`/`G`/`B` × 255; `LineWeight` as stroke width in drawing units; `LineType` 0 solid and 2 dashed (the only two used), with 1 and 4 from the spec examples and the rest `UNVERIFIED`; round caps and joins; skip `CenterLine`s with fewer than two points.
4. **Texts** (41% of drawn elements, all 3 files): print `String` at `Position/Location` with the nine `Justification` values (default `LeftBottom`), `Height` as font size, `TextAngle` anti-clockwise (90 on 28 texts), a Calibri-compatible fallback font, escaped content. Ignore `Width="0"`. Use `ObjectAttributesReference@ItemID` only to link text to its plant item.
5. **Placed catalogue symbols** (109 placements: all equipment, nozzles, valves and other piping components, instrument bubbles, actuators, off-page connectors, flow arrows, slope and insulation symbols): look up `ComponentName` in the `ShapeCatalogue` (by name only, any element type), then apply mirror (`Axis Z < 0` → negate local x), scale (`Scale`, default 1, non-uniform allowed), rotation (angle of `Reference`, anti-clockwise) and translation (`Location`), most simply as an SVG group transform. Draw a placeholder for a name that is not found. Do not scale the line weight with the symbol (`vector-effect: non-scaling-stroke`, spec 1.4 section 13.1.3).
6. **Everything outside the catalogue is absolute** (all labels, equipment bars, the border, free symbols, inline lines): never compose a child's `Position` with its parent's.
7. **Circles and arcs** (25 circles, 10 arcs, inside 13 of 51 catalogue symbols): `Circle` at its `Position` with `Radius`; `TrimmedCurve` as an arc running anti-clockwise from `StartAngle` to `EndAngle`, measured from the circle's `Reference`; `Filled="Solid"` filled.
8. **Closed polygons** (`Shape`, 21 drawn, in `C02`/`C03`): closed, filled when `Filled="Solid"`.
9. **Bounding boxes and identifiers for "Show in drawing"**: every drawn element tagged with the `ID` of the plant item it belongs to (nearest ancestor with an `ID` outside the catalogue); boxes computed from the transformed geometry (item `Extent` never occurs); a minimum box size and margin; for elements without geometry, a borrowing rule (parent, children, labels; section 3) and a visible "shown at …" note.
10. **Rare or absent constructs, cheap to add from the spec**: `Ellipse` and `TrimmedCurve` around an `Ellipse` (spec 1.4 sections 13.20-13.21), `Line`, `Hatch` fill, the `Note` annotation item of Proteus 4.2. Constructs with no public sample (`BsplineCurve`, `CompositeCurve`, surfaces, multi-line `String` children, `SlantAngle`, `Layer`): count and report as "not drawn" rather than guess.
11. **Determinism and safety** (all files): stable element order (document order), fixed number formatting, escaped text and attribute values, no external references in the SVG; a visual comparison test against the two stored reference SVGs (`C02V03`, `C03V04`).

Not needed for the public files but worth a decision in the architecture decision record: rendering DEXPI 2.0.1 diagrams (the 2.0.1 reference is the only public 2.0 file; its graphics model has its own, fully specified SVG mapping, section 1.4).

---

## 8. Sources

| Key | Reference | Location | Accessed |
|---|---|---|---|
| SPEC13 | DEXPI Initiative, *DEXPI P&ID Specification, Version 1.3*, June 1, 2021, chapter 13 "Package Graphics" (informative), p. 1183-1198; section 4.3 p. 40-43. CC BY 4.0 | https://gitlab.com/dexpi/Specification/-/raw/fef459bf3f8232840cea44096e688b41582dabc0/builds/PDF/DEXPI-PID-Specification-1.3.pdf | 2026-10-18 |
| SPEC14 | DEXPI e.V., *DEXPI P&ID Specification, Version 1.4*, December 12, 2024, chapter 13 "Package Graphics" (normative), p. 1169-1277, in particular 13.1.2-13.1.3 (p. 1171), 13.13 Color, 13.17 DashStyle, 13.19 Diagram, 13.20 Ellipse, 13.21 EllipseArc, 13.62 PolyLine, 13.63 Polygon, 13.75-13.77 Shape, ShapeCatalogue, ShapeUsage, 13.87 Stroke, 13.91-13.92 Text, TextAlignment; section 4.3 p. 46. CC BY 4.0 | https://gitlab.com/dexpi/Specification/-/raw/master/builds/PDF/DEXPI_PID_Specification_1.4.pdf | 2026-10-18 |
| SPEC201 | DEXPI e.V., *DEXPI Specification, Release 2.0.1*, Sep 30, 2026, section 3.1.4 "Diagram" (introduction and coordinate system p. 123-125; `ShapeUsage` p. 108-110). CC BY 4.0 | https://dexpi.org/wp-content/uploads/2026/09/DEXPI_Specification_2.0.1.pdf | 2026-10-18 |
| PROTEUS-411 | ProteusXML, `ProteusPIDSchema 4.1.1 release candidate 1.xsd`, commit `d00e5b55f6720aa7b47501c61fd62675c4538a8d` (cached by `make xsd`) | https://github.com/ProteusXML/proteusxml | 2026-10-08 (fetch), read 2026-10-18 |
| PROTEUS-42 | ProteusXML, `ProteusPIDSchema 4.2.xsd`, same commit | as above | as above |
| GL-TTC | DEXPI e.V., TrainingTestCases, commit `a23d61e2e089eb2ca464cd552f9ae580a2785963`, `dexpi 1.3/example pids/` tree and the two reference SVGs. CC BY 4.0 | https://gitlab.com/dexpi/TrainingTestCases | 2026-10-18 |
| GB | DEXPI, GraphicBuilder: repository metadata, tree, README, `GraphicFactory.java` and `GraphicBuilder.java` (read for design only) | https://gitlab.com/dexpi/GraphicBuilder ; https://github.com/DEXPI/GraphicBuilder | 2026-10-18 |
| PYDEXPI-SVG | Process Intelligence Research, pyDEXPI, `README.md` and `pydexpi/loaders/svg_loader.py` (read for design only). AGPL-3.0 | https://github.com/process-intelligence-research/pyDEXPI | 2026-10-18 |
| PXD | V. Ringdal, ProteusXMLDrawing, `README.md` and file list (read for design only). GPL-3.0 | https://github.com/vegarringdal/ProteusXMLDrawing | 2026-10-18 |
