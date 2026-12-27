# Known limitations and next steps

**Input and reading**

- **DEXPI 2.0 is read without its Process model.** DEXPI 2.0 and 2.0.1 files (DEXPI XML, root element
  `Model`) are read into the same knowledge graph and drawing as 1.x files. The `dexpi-xml-2` reader is
  described in the amendment of 2026-12-19 to architecture decision record 0003, and the 2.0 graphics in the
  amendment of 2026-12-20 to record 0012. These are left out:
  - the Process package (PFD/BFD content) is counted but not mapped;
  - 29 of the 100 rules do not apply to 2.0 files, because they check Proteus constructs that 2.0 does
    not have or that another rule covers there (`rules/README.md`, "DEXPI 2.0"); nine rules check 2.0
    files against the 2.0.1 class model instead (DEXPI-CONF-039 to -047);
  - no rule judges the 2.0 drawing (`Diagram`) yet.
- **Not everything is mapped.** These are counted as unmapped in the mapping coverage of the run, never
  silently lost:
  - the plant-data elements of `PlantItem`, such as `NominalDiameter`, `Description`, `Weight` and
    `Rating`, and administrative elements (`History`, `Identifier`, `Transaction`, `Remark`);
  - the second and later `PersistentID` elements of an element (only the first is kept);
  - `Note` (DEXPI 1.4);
  - the electrical actuating system classes (`ActuatingElectricalSystem` and its components;
    `ActuatingElectricalFunction` is mapped).

  Proteus XML attributes of plant items such as `Status`, `Revision`, `Specification`, `StockNumber`
  and the `TagName` attribute (read only to find tags shared by several items), and `Node@Name`, are not
  copied into the knowledge graph.
- **Classes of the other DEXPI version are accepted.** A DEXPI 1.4 class name or spelling in a DEXPI 1.3
  file (or the reverse) is not reported, because the official examples themselves use the other version's
  spellings (user decision of 2026-10-10; rule DEXPI-CONF-017 in `docs/rules/`).
- **Display names have no language tag.** Display names copied from input files are written as plain
  literals, because their language is unknown. Only the knowledge graph schema's own terms carry a language
  tag (rule NAME-ID-021).

**Drawing and source views**

- **A piping route covers one file, and its order rests on file order where the file states only the ends.**
  The route between two piping elements (equipment, nozzle, component, pipe or off page connector; `drawing.html`, `graph.html`) never continues on another drawing; it
  lists the off page connectors reachable from each end when there is no route. DEXPI 1.3 does not state the
  order of the items inside a piping network segment explicitly: the connection of a segment names only its two
  ends, so the order of items between them is the order of the elements in the file. Each segment in the list
  says how far its order is stated (`orderEvidence`: `stated`, `fileOrder`, `unknown`, `contradicted`); check a
  `fileOrder` segment on the drawing. The route follows the flow the file states (it goes against the flow only
  when no route along it joins the two ends, and then says so); among such routes it is the one with the fewest
  steps, and longer routes may exist.
- **A piping network segment cannot be a route start or end.** The route finder runs between the elements on a
  piping connection (equipment, nozzle, component, pipe or off page connector). A segment only holds such elements,
  so its panel offers no "Route starts here" or "Route ends here" and says "No route possible: this element is not on
  a piping connection in this file." To route from or to a segment, pick a pipe or a component in it.
- **Few public files have graphics.** Only 3 of the 35 public DEXPI 1.3 examples (C01V04, C02V03, C03V04)
  carry drawing information; the other 32 get a notice instead of a drawing
  (`docs/research/proteus-graphics.md`). No public DEXPI 1.4 file was available, so the drawing of 1.4 files
  is built from the specification and schema only.
- **Labels that are not bound to their items cannot be checked.** When a tool writes a tag label as free
  text on the sheet instead of binding it to its plant item, the drawn tag cannot be compared with the tag
  in the model, and the analyser does not try.
- **Literal backslash-n texts are not reported**. A drawing text that
  holds the two characters `\` and `n` instead of a line break is drawn exactly as written, and counted in
  the drawing page's notice, but no rule reports it (user decision of 2026-10-20).
- **Text width in the drawing view.** Texts are drawn with a fallback font when the font the file names
  (for example Calibri) is not available in the browser. A wider fallback font can make neighbouring texts
  overlap; the position and size of each text are as the file gives them.
- **Line numbers.** The line of an element in findings and in the XML view is the first line of its start
  tag, taken from the file's text (architecture decision record 0008, amendment of 2026-10-19). When the
  text cannot be scanned or does not match the parsed tree (for example a UTF-32 file), the lines fall back
  to the XML parser's, which can be off by one or stuck at 65 535 above line 65 535; the file's
  `versionNote` in `findings.json` then says so.

**Exports and performance**

- **Neo4j import tested on one version.** On 2026-12-26 the export was imported with `import.sh` into Neo4j
  5.26.35 Community (the Docker image `neo4j:5.26-community`). Nodes, relationships, labels, relationship
  types and every property value matched the source graph for the 35 public DEXPI 1.3 files (combined: 865
  nodes, 1 527 relationships), the public DEXPI 2.0.1 reference diagram (214 nodes, 443 relationships) and the
  synthetic 1.3 and 1.4 files. Not tested: the Enterprise edition,
  Windows, very large graphs and a real DEXPI 1.4 file (none is public). The import needs an empty or
  non-existent database (`neo4j/README.txt` says how to replace one).
- **No SARIF output.** Findings in SARIF (Static Analysis Results Interchange Format), for code-review
  tools, were a "should" requirement (FR-EXP-006) and are not produced in version 1.
- **Large files.** The 50 000-item benchmark plant takes about 93 seconds and 2.7 GB, close to the 120
  second limit; the rule and export stages take most of it. `source.html` is about 1.3 times the size of
  the input file, and `graph.html` above 5 000 nodes shows only the nodes with findings and their
  neighbours.

**Local user interface**

- **Script policy of the output pages.** For an output page (`report.html`, `graph.html`, `drawing.html`,
  `view.html`, `source.html`) the server allows by hash every inline script the page holds, not a fixed
  list taken from the page templates. The protection against a script written into a page from a DEXPI
  file therefore rests on the escaping of the pages (which is tested), not on the policy; the server is
  reachable from the same computer only (user decision of 2026-10-21, review 097 finding m1).

**Rules and evaluation**

- **The analyser's own export has no dataset description.** Every run reports one minor META-FAIR-013
  finding: the knowledge graph the analyser writes carries no dataset description (title, licence,
  publisher). The finding is kept on purpose as a known limitation (user decision of 2026-10-21, review
  097 finding m7).

- **Open questions:** logical ends of a wrong class get no finding in DEXPI 1.x files; one systematic
  export error still gives one finding per occurrence, although the report groups them into one cause (see
  `docs/usage.md`, "Causes of findings"); drawing symbols that carry relations are not graph nodes.
- **Heuristic rules are minor.** Every heuristic rule has severity minor by default (requirement
  FR-RUL-003); raise it per project in the configuration file if needed.

## Recommended next steps

1. Reading the Process package of DEXPI 2.0, and a DEXPI 1.4 example file to test the 1.4 reading and
   drawing on.
2. New evaluation data that the rules have not seen, for a blind figure of the current catalogue.
3. A rule for logical ends of a wrong class in DEXPI 1.x files (DEXPI-CONF-046 checks 2.0 files).
4. Map the remaining DEXPI classes (`ActuatingElectricalSystem`, `Note`) and the plant-data elements.
5. Decide whether literal backslash-n texts and unbound labels should be reported.
