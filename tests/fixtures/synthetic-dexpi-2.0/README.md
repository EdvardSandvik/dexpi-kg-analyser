# Synthetic DEXPI 2.0.1 fixtures (DEXPI XML)

Hand-written DEXPI XML files for the tests of the DEXPI 2.x reader (`src/dexpi_kg/readers/dexpi_xml/`, `tests/readers/test_dexpi_xml_*.py`). The class names, properties and enumeration literals come from the DEXPI 2.0.1 model files (`src/dexpi_kg/readers/dexpi_xml/data/classes_2_0_1.json`), and the structure follows the official reference P&ID (`tests/fixtures/public/dexpi-2.0.1/reference_pid.xml`).

The folder sits beside `tests/fixtures/synthetic/`, not inside it, because the checks of that folder (`tests/fixtures_tests/test_synthetic_fixtures.py`) expect a Proteus `PlantInformation` header in every file.

The missing-import, path-escape and remote-import cases are built in `tests/readers/test_dexpi_xml_imports.py` from `extension/plant.xml`.

All files outside `broken/` are valid against the DEXPI 2.0.1 schema except `model-file.xml`, which is a model file and not a plant. `complete-plant.xml` has no unresolved reference. Most variants of a mapping branch are built in the tests from `complete-plant.xml` by text replacement.

| File | Content | Expected result |
|---|---|---|
| `complete-plant.xml` | A small plant with metadata (a multi-language string, an undefined value), a plant section, a note, a tank (two persistent identifiers, a chamber, a physical quantity, a nozzle), a pump (an impeller), a piping network system with two segments: one has two pipes, a direct piping connection, a globe valve and a property break and is dual flow, and its connections are not in chain order; the other ends at a flow-out pipe off-page connector with a reference by number. Also a process instrumentation function with an actuating function, a signal generating function, a signal off-page connector and two signal lines; an instrumentation loop function without an id; an actuating system (a controlled actuator, an operated valve reference without an id); a measuring system; the diagram; and a shape catalogue | status ok, no findings |
| `patch-release.xml` | `complete-plant.xml` importing the models of a release 2.0.7 | status ok, a version note |
| `model-file.xml` | A DEXPI XML model file (a package with a class, no objects) | status unsupported-version (`dexpiXmlModelFile`) |
| `broken/missing-reference-target.xml` | A nozzle's `Chamber` reference and a pipe's `TargetNode` name ids that no object has | status ok, two unresolved references (`notFound`) |
| `broken/duplicate-id.xml` | The pump has the id `Tank1` of the tank | status ok, the second key is `id:Tank1~2` |
| `broken/unknown-type.xml` | An object of class `Plant/Equipment.Teleporter`, which the 2.0.1 model does not declare, and a reference to it | status ok, the object is unmapped, the reference is unresolved (`targetNotModelled`) |
| `broken/not-well-formed.xml` | `complete-plant.xml` cut off in the middle | status failed, a parse finding |
| `broken/no-engineering-model.xml` | The top-level object is a `Core/Note`, not a `Core/EngineeringModel` | status partial, a parse finding (`noEngineeringModel`), no entities |
| `broken/unknown-release.xml` | The imports name release 3.0 | status unsupported-version (`unknownDexpiXmlRelease`) |
| `graphics/small-pid.xml` | A tank with a nozzle, a piping system with one segment (a pipe and a globe valve) and a diagram that draws them: a border, a free text, a tank symbol (polygon and two elliptical arcs), a nozzle symbol, a tag label whose text is built from its template, a line label, a connector line between two piping node positions, a valve symbol turned, scaled and mirrored with its label, a dashed line, a circle and a hatched turned ellipse. Written by the helpers of `tests/drawing/dexpi_xml_helpers.py`; the drawing tests (`tests/drawing/test_dexpi_xml_drawing*.py`) | reader status ok; three minor rule findings (DEXPI-CONF-031 on the segment, META-FAIR-001, META-FAIR-013); drawn whole except the counted hatch and the template-built text |
| `extension/plant.xml` | `complete-plant.xml` importing `plant.ext.xml` (prefix `X`), with a `X/CustomEquipment` that has a nozzle, a `X/Piping.CustomFitting` item, and a class-extension data property and reference on the globe valve | status ok, no findings, nothing unmapped (R-17) |
| `extension/plant.ext.xml` | The extension model: a concrete class under `ProcessEquipment`, an abstract and a concrete class in a package under `PipeFitting`, a `ClassExtension` of `GlobeValve` | a model file (read through the import); analysed as a folder, it is `skipped` with a note naming `plant.xml` (R-18) |
