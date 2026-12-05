# Synthetic DEXPI fixtures

Hand-written Proteus XML files, built from the DEXPI class tables (`src/dexpi_kg/spec/dexpi_1_3.yaml`, `src/dexpi_kg/spec/dexpi_1_4.yaml`, `docs/research/dexpi-class-tables.md`) and modelled on the structure of the public DEXPI 1.3 examples (`tests/fixtures/public/dexpi-1.3/`). They exist because no official DEXPI 1.4 example is in the repository (requirement FR-ING-012).

All files in this folder are valid against the Proteus XML Schema Definition (XSD) that matches their `SchemaVersion`, with the in-memory `Symbol` patch described in `docs/research/proteus-xsd-spike.md`. `tests/fixtures_tests/test_synthetic_fixtures.py` checks this, and skips when the schema cache (`make xsd`) is empty. Every file is free of unresolved references: each association target and each connection end exists in the same file.

Header values: the 1.4 files declare `SchemaVersion` "4.2" (the value the published 4.2 XSD fixes; the 1.4 specification text says "4.2.0", known deviation KD-5) and `ApplicationVersion` "1.4". The 1.3 files declare `ApplicationVersion` "1.3" (the value the specification fixes, not the "1.3.1" of the public examples) and `SchemaVersion` "4.1.1" or "4.1".

## DEXPI 1.4 (`dexpi-1.4/`, Proteus 4.2)

| File | Entity kinds covered | Notes |
|---|---|---|
| `dexpi-1.4/complete-plant.xml` | metadata, plant structure item (plant section), equipment (a vessel and a pump) with four nozzles, piping network system and segment with one globe valve and two connections, pipe (centre line), piping nodes, actuating system, measuring system (1.4 only), instrumentation loop function, process instrumentation function, process signal generating function, actuating function, signal conveying function (information flow), signal off-page connector (1.4 tag) | The small plant of the brief. Counterpart of `dexpi-1.3/complete-plant.xml`. |
| `dexpi-1.4/kind-metadata-plant-structure.xml` | metadata, plant structure item | The plant section has no association, so the file has no reference. |
| `dexpi-1.4/kind-drawing.xml` | drawing | One drawing of type "PID" with a presentation element. |
| `dexpi-1.4/kind-equipment-chamber.xml` | equipment (vessel, pump), chamber (nested equipment element), nozzle, piping node | The chamber is a nested `Equipment` element with component class `Chamber`. |
| `dexpi-1.4/kind-nozzle-subclasses.xml` | nozzle with the four 1.4-only subclasses: access nozzle, process nozzle, instrument nozzle, custom nozzle, next to the plain nozzle | All five are `<Nozzle>` elements; only `ComponentClass` and `ComponentClassURI` differ. The instrument nozzle carries component class `ProcessNozzle` with a different URI, as the 1.4 specification prints it (dexpi-class-tables.md, section 3, "Spec oddities"). |
| `dexpi-1.4/kind-piping.xml` | piping network system, piping network segment, piping component (globe valve), property break, pipe off-page connector (flow out and flow in), pipe (centre line), piping node, connection | Equipment with nozzles is included so that the connections resolve. |
| `dexpi-1.4/kind-instrumentation.xml` | instrumentation loop function, process instrumentation function, process signal generating function, actuating function, signal conveying function; with the measuring system and actuating system they point to | |
| `dexpi-1.4/kind-actuating-system.xml` | actuating system, actuating system components (controlled actuator, operated valve reference) | The operated valve reference points at the valve in the piping line of the file. |
| `dexpi-1.4/kind-measuring-system.xml` | measuring system and measuring system component (measuring element), 1.4 only | Proteus 4.2 tag `MeasuringSystem`, renamed from `ProcessSignalGeneratingSystem` (4.1.1). |
| `dexpi-1.4/kind-signal-off-page-connector.xml` | signal off-page connector, 1.4 only | Tag `SignalOffPageConnector` inside a process instrumentation function. |

## DEXPI 1.3 (`dexpi-1.3/`, Proteus 4.1.1 and 4.1)

| File | Entity kinds covered | Notes |
|---|---|---|
| `dexpi-1.3/complete-plant.xml` | same plant as `dexpi-1.4/complete-plant.xml` | `SchemaVersion` "4.1.1" (the schema of the public examples). |
| `dexpi-1.3/complete-plant-schema-4.1.xml` | same plant | `SchemaVersion` "4.1", the value the 1.3 specification fixes (known deviation KD-1); validates against the 4.1 schema. |

### What differs between the 1.3 and 1.4 complete plant

The two files hold the same plant with the same identifiers, tag names, connections and associations. The canonical content is expected to be equal except for the following, all caused by the version:

1. The header values (`SchemaVersion`, `ApplicationVersion`) and the detected version family (`1.3` versus `1.4`).
2. The measuring system is written with the 1.3 tags `ProcessSignalGeneratingSystem` and `ProcessSignalGeneratingSystemComponent` and the component class `PrimaryElement` (1.3), and with `MeasuringSystem`, `MeasuringSystemComponent` and `MeasuringElement` (1.4). The tables rename these classes (class tables, section 4.2, an interpretation of parallel names).
3. The spelling of the plant section component class: `PlantSectionIso102092012` (1.3 table) versus `PlantSectionIso10209-2012` (1.4 table).
4. The signal off-page connector uses the tag `SignalOffPageConnector` in both files, because that is the element in the Proteus XSD. The 1.3 specification text names the tag `InformationFlowOffPageConnector`, which the 4.1.1 XSD does not contain (class tables, section 4.2); the XSD wins for validation.
5. The nozzles are plain `Nozzle` elements in both files, so that they are the same; the 1.4 subclasses are covered by `dexpi-1.4/kind-nozzle-subclasses.xml`.
