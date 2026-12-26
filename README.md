# dexpi-kg-analyser

Builds a knowledge graph from DEXPI (Data Exchange in the Process Industry) piping and instrumentation
diagram files and analyses the file and the graph for faults. It reads DEXPI 1.3 and 1.4 files in their
Proteus XML (Extensible Markup Language) serialisation, and DEXPI 2.0 and 2.0.1 files in DEXPI XML (see
"Known limitations" for what 2.0 reading leaves out).

The analysis reports:

- DEXPI and XML conformance problems (schema validity, class names and addresses, references that do not
  resolve, connections with a missing end, and so on),
- naming and identifier problems (missing, duplicate or badly formed tags and identifiers),
- knowledge graph quality pitfalls (orphans, dangling references, naming violations, and so on),
- gaps in metadata, provenance and FAIR-readiness (findable, accessible, interoperable, reusable).

Each finding has a rule identifier, a severity (critical, important or minor), a location (file, line,
XML path, graph node), a message, a rationale and the source that justifies the rule. The rules are listed
in `docs/rules/` (generated from `rules/catalogue.yaml`).

**What it does not do.** The analyser reports only faults that can be traced in the file or in the
knowledge graph built from it: a fault that is wrong whatever the drawing is for. It does not judge the
engineering design (whether a valve is needed, whether a line is sized right, whether an open pipe end is a
vent or a mistake). This is a user principle of 2026-10-08.

> **Status:** version 1.1.0 (2026-12-05).

## About this repository

This repository is the public release of the analyser built for the project thesis *Prosjektoppgave*
(NTNU, 2026). It holds one snapshot commit per version that the thesis refers to:

| Tag | Version | What it is |
|---|---|---|
| `v0.9.0-rules-frozen` | 0.9.0 | The rule freeze: rule catalogue 1.4.0 with 87 active rules |
| `v1.0.0` | 1.0.0 | Release of 21 October 2026: rule catalogue 1.11.0 with 91 active rules |
| `v1.1.0` | 1.1.0 | The version used for the results in the thesis: rule catalogue 1.11.0, knowledge graph schema 0.4.0 and the piping route finder |

The work was done in a private development repository. Its process records (the original brief, the
journal, the briefs, handoff notes and reviews of the software agents that helped build the analyser)
are not published. References to them in this repository, such as "brief 076", "review 080" or "journal
2026-10-08", point to those records; the decision they name is stated where it is used.

To cite the analyser, use `CITATION.cff` (GitHub shows it as "Cite this repository").

## Installation

You need Python 3.11 or later and [uv](https://docs.astral.sh/uv/).

```sh
uv sync                       # creates .venv/ with the analyser and its dependencies
.venv/bin/dexpi-kg --version
make xsd                      # fetch the Proteus XML schemas into .cache/proteus-xsd/ (needs the network once)
```

`make xsd` is needed for schema validation (rule DEXPI-CONF-001). Without the schemas the analyser still
runs, but the file is not validated and its entry in `findings.json` says so (`"xsd": "skipped"`). The
schemas are looked for in `.cache/proteus-xsd/` below the working folder, in the folder named by the
environment variable `DEXPI_KG_XSD_DIR`, or in the `[xsd]` table of the configuration file.

For developers: `make check` runs lint, type checks and the tests (it fails when the schema cache is
missing, so that tests that need it cannot skip silently; `make check ALLOW_MISSING_XSD=1` allows it on
purpose). See `CONTRIBUTING.md`.

## Example: analysing a public DEXPI example

The repository holds the 35 public DEXPI 1.3 example files in `tests/fixtures/public/dexpi-1.3/`.
`C01V04-VER.EX01.xml` is the DEXPI reference piping and instrumentation diagram, one of the three examples
with drawing information. Analyse it with:

```sh
.venv/bin/dexpi-kg analyse tests/fixtures/public/dexpi-1.3/C01V04-VER.EX01.xml --out out/C01V04
```

The tool prints two lines and exits with code 0 (the run below took about 2 seconds):

```text
Analysed 1 file(s): 6 finding(s) (critical 0, important 0, minor 6); 60 output file(s) written to out/C01V04.
The findings have 4 cause(s): defect 0, unclassified 4, expected 0 (see Causes in report.html).
```

The six findings (default rule pack, rule catalogue of 2026-10-20) are:

| Rule | Severity | Findings | What |
|---|---|---:|---|
| DEXPI-CONF-031 | minor | 4 | a piping segment's `Connection` names a nozzle at one end and nothing at the other |
| META-FAIR-004 | minor | 1 | the `Drawing` has no `Revision` attribute |
| META-FAIR-013 | minor | 1 | the analyser's own export has no descriptive dataset metadata (a check of the output, not of the input) |

The file is valid against its schema (`"xsd": "validated"`, 0 violations). Every input element is mapped
or counted: 1 400 mapped, 3 357 graphics elements, 459 shape-catalogue elements out of scope, 0 unmapped
(`mappingCoverage` in `findings.json`). The numbers can change when rules change; the rule catalogue
version is printed in `report.html`.

### What the output folder holds

| File | What it is |
|---|---|
| `report.html` | The findings report: summary by severity, category and kind, the causes of the findings (see "Causes of findings"), then every finding with its message, location, rationale and source. Each finding links to the other views (see "The views and their links"). |
| `findings.json` | The same findings in machine-readable form, with the configuration, the tool and catalogue versions and, per file, the DEXPI version, the schema validation result and the mapping coverage. The format is described by `src/dexpi_kg/schemas/findings.schema.json`. |
| `graph.html` | The interactive knowledge graph, with the findings highlighted; works offline (`docs/visualisation.md`, "The graph page"). |
| `drawing.html` | The file's own piping and instrumentation diagram, drawn from the Proteus graphics in the file (or, for a DEXPI 2.0 file, its `Diagram`), with the element of a finding highlighted (`docs/visualisation.md`, "Drawing view"). |
| `view.html` | Side by side: the drawing (left) and the knowledge graph (right) at the same element, with the element's XML lines below (`docs/visualisation.md`, "Side-by-side view"). |
| `source.html` | The XML source view: the input file's text with line numbers, opened at an element's lines, with search and "go to line" (`docs/visualisation.md`, "XML source view"). It holds a full copy of the input file's text. |
| `kg.ttl` | The knowledge graph in Turtle (Resource Description Framework). |
| `kg.graphml` | The knowledge graph in GraphML (Graph Markup Language), for general graph tools. |
| `neo4j/` | Import files for the Neo4j graph database: one comma-separated values file per node label (21 here) and per relationship type (28 here), `import.sh` with the `neo4j-admin database import full` command, `manifest.json` (licence, versions, counts) and `README.txt`. Tested on Neo4j 5.26 (see "Known limitations"). |

The schema of the knowledge graph is in `docs/kg-schema.md` (generated); the decisions behind the outputs
are in architecture decision record 0009 (`docs/adr/0009-output-formats.md`).

![Side-by-side view of C01V04: the drawing and the knowledge graph at the same element (nozzle N3 of heat exchanger H1007), with the element's XML lines below](docs/images/view-C01V04.png)

![The drawing page of C01V04 with the piping network segment of a minor finding in focus: outlined, boxed and crossed by the two fading lines to the sheet edges, its neighbours in black, and the links to the other views in the header and the panel](docs/images/drawing-C01V04-highlight.png)

![XML source view of C01V04: the lines of a piping network segment highlighted](docs/images/source-C01V04.png)

### The views and their links

Every page offers the same set of links to the other views of the same element: **Report, Graph,
Drawing, Side by side, XML**. "Report" opens the element's findings in `report.html`, "Graph" the node in
`graph.html`, "Drawing" the element in `drawing.html`, "Side by side" both in `view.html`, and "XML" the
element's lines in `source.html`. A view that was switched off (see below) is left out of the set. A
click on an element in the drawing or in the graph of the side-by-side view selects the same element in
the other pane. Details: `docs/visualisation.md`, "Links between the views".

### Causes of findings

Many findings often have one cause: an export tool that writes no revision number gives one finding per
sheet. After the rules have run, the analyser groups the findings into causes (architecture decision
record 0013, `docs/adr/0013-finding-causes.md`). A cause is the findings of one rule with the same pattern
(the evidence fields that `rules/causes.yaml` names for the rule, such as which end of a segment is
missing) from the same exporting tool (originating system, vendor and version in the file header). It
works alike for DEXPI 1.3, 1.4 and 2.0 files and for runs that mix them: a DEXPI 1.3 file and its 2.0
conversion give the same causes.

`report.html` shows the causes after the summary and before the list of findings, the ones that need
work first: per cause the number of findings, a badge (`defect`, `unclassified` or `expected`) and a
sentence that says what the findings have in common; opened, the reason and source of the
classification and the findings themselves with their links to the other views. `findings.json` holds
them under `causes`, and each finding names its `causeId`, a hash of the cause's signature that stays
the same across runs, files and DEXPI versions. A cause never hides a finding: every finding stays in
the list and in every count, with its severity.

A cause is `unclassified` unless something classifies it:

- a built-in recogniser: a signal line whose open end lies next to an instrument supply text such as
  `IA`, `AS`, `A/S` or `HS-70 psig` is drawn so by ISA-5.1 (the supply has no element on the P&ID), so
  those DEXPI-CONF-035 findings form their own cause, `expected`, with the source (`AS`, `SS` and `WS`
  are forms of the 1984 edition that the 2009 table does not list; see `docs/sources.md`, `isa-51-1984`);
- your own known-causes file, given with `--known-causes FILE` (or `known_causes` in the `[causes]`
  table of the configuration file). Its first matching entry wins:

```yaml
version: 1
causes:
- rule: META-FAIR-002                         # or cause_id: C-0123456789abcdef
  evidence: {missingItems: [revisionNumber, drawingName]}
  origin: {vendor: Example Software}          # optional: system, vendor, version
  classification: defect                      # defect, expected or unclassified
  reason: The export tool writes no revision number and no drawing name.
- rule: DEXPI-CONF-035
  recognised: {openEnd: instrument-supply}
  classification: expected
  reason: Supplies are drawn as open lines by our drawing standard.
  source: Project drawing standard, section 4.2   # required for expected
supply_texts: [HYD/S, HYD/R]                  # more texts the supply recogniser accepts
```

The format is `src/dexpi_kg/schemas/known-causes.schema.json`; an error in the file gives exit code 2.
The synthetic files in `tests/fixtures/synthetic-causes/` show each pattern in both DEXPI versions:

```sh
.venv/bin/dexpi-kg analyse tests/fixtures/synthetic-causes --out out/causes
```

gives 38 findings in 8 causes; for example the two signal lines per sheet at `A/S` and `HS-70 psig`
are one `expected` cause of 8 findings across the four files. The public DEXPI reference P&ID in both versions
(`C01V04-VER.EX01.xml` and `reference_pid.xml` in one folder) gives 11 findings in 4 causes, three of
them shared by the 1.3 and the 2.0.1 file under the same identifier.

### Several files

Give a folder instead of a file to analyse every `.xml` file in it (any letter case):

```sh
.venv/bin/dexpi-kg analyse tests/fixtures/public/dexpi-1.3 --out out/examples
```

The output folder is laid out by the number of graphs that were built, not by the number of input files:

- One graph gives its outputs (`kg.ttl`, `kg.graphml`, `neo4j/`, `graph.html`, `drawing.html`,
  `view.html`, `source.html`) directly in the output folder. That is the case for a single input file,
  and also whenever `--combined` is given.
- Several graphs give the outputs of each in `graphs/<file>/`, named by the path of the file relative to
  the input folder.
- A file that gives no graph is not counted. For example, a folder with one valid file and one empty file
  gives one graph, so its outputs go directly in the output folder, and the empty file appears only in the
  findings.
- `--combined` builds one graph for all files instead of one per file. There is then one `graph.html`
  for all files, and the drawing, side-by-side and XML pages of each file go into `drawings/<file>/`.
- `findings.json` and `report.html` are always directly in the output folder.
- Existing files with the same name are overwritten. Other files in the folder are left in place.
- Nothing is written outside the output folder. The tool refuses to write through a symbolic link that
  leaves the folder it writes to, through a symbolic link that points to nothing, and through a symbolic
  link at the name of a file it writes (even if the link stays inside the output folder). The report
  names, the graph folders, the drawing pages and the XML source pages are checked before the first
  write, so such a refusal leaves no new output. A refusal at a file inside a graph folder is found only
  when that file is written, so the reports and earlier graphs can already be on disk.

This layout is a user decision of 2026-10-09 (architecture decision record 0009).

## Commands and options

| Command | What it does |
|---|---|
| `dexpi-kg analyse PATH --out DIRECTORY` | Reads the files, builds the knowledge graphs, runs the rules and writes all the outputs above. |
| `dexpi-kg build-kg PATH --out DIRECTORY` | Builds the knowledge graphs and writes only the exports and `graph.html` (without findings, drawing, side-by-side or XML pages). |
| `dexpi-kg rules list` | Lists every rule of the catalogue with its category, kind, severity, whether the chosen pack selects it and whether it is implemented. |
| `dexpi-kg serve` | Starts the local user interface (below). |

Options of `analyse`:

| Option | Effect |
|---|---|
| `--rules PACK` | Rule pack: `default`, `conformance`, `kg-quality`, `minimal` or `full` (default `default`; `full` adds the rules that are off by default, such as the tag-pattern rule NAME-ID-019). |
| `--config FILE` | Configuration file (below). Command-line options override it, and it overrides the defaults. |
| `--fail-on SEVERITY` | Exit with code 1 when a finding has this severity or a more severe one (`critical`, `important`, `minor`). By default findings do not change the exit code. |
| `--known-causes FILE` | Classify causes of findings from a YAML file (see "Causes of findings"). It explains and ranks findings and never removes one. |
| `--no-drawing` | Leave out `drawing.html` and `view.html`, and the "Drawing" and "Side by side" links. |
| `--no-source` | Leave out `source.html`, and the "XML" links. Use it when the output is shared and the input file's text should not be copied into it. |
| `--combined` | Build one knowledge graph for all files. |
| `--no-timestamp` | Leave the build timestamp out of every output, so that repeated runs give byte-identical files. |

Exit codes: **0** success; **1** a finding at or above the `--fail-on` severity; **2** a usage or
configuration error (including a malformed `SOURCE_DATE_EPOCH`); **3** an internal error finding, reported
after all outputs are written (it takes precedence over 1). A malformed input file never stops the run: it
gives a `parse` finding and the analyser goes on with the other files.

### Configuration

The configuration is a TOML (Tom's Obvious Minimal Language) file given with `--config`. Precedence:
command line, then the file, then the defaults. Every key is optional. An example that runs on the example
above (it exits with code 1, because the overridden findings are now important):

```toml
[rules]
pack = "default"
disable_categories = ["E"]          # categories A, C, D, E (docs/rules/)

[rules.overrides.DEXPI-CONF-031]
severity = "important"              # or: enabled = false

[output]
fail_on = "important"
graph_node_limit = 5000             # above this many nodes graph.html shows only findings and neighbours
drawing = true                      # false is the same as --no-drawing
source = false                      # the same as --no-source
```

The other tables are `[rules.parameters.<rule>]` (parameters of a rule, for example the tag pattern of
NAME-ID-019, listed in the rule's page in `docs/rules/`), `[xsd]` (`dir`, or `paths` per schema version),
`[limits]` (`max_file_bytes`, default 500 000 000; `max_xsd_violations`, default 1 000; `max_depth`),
`[export]` (`data_license`, the licence written into the exports) and `[causes]` (`known_causes`, the
known-causes file, relative to the configuration file). Errors in the file name the setting and
give exit code 2. The requirements are FR-CFG-001 to FR-CFG-005 in `docs/requirements.md`.

## Local user interface

`dexpi-kg serve` starts a small web server on this computer and opens the browser on a home screen, so the
analyser can be used without the command line (architecture decision record 0012, requirements FR-UI-001
and FR-UI-002):

```sh
.venv/bin/dexpi-kg serve                     # free port, opens the browser
.venv/bin/dexpi-kg serve --port 8765 --no-browser --work-dir ./my-runs --max-upload-mb 500
```

- Choose or drop one or more DEXPI files (`.xml`), choose the rule pack (`default` or `full`) and start
  the analysis. The run page then shows the pages of the output folder (`report.html`, `view.html`,
  `drawing.html`, `graph.html`, `source.html` and any other page the analysis wrote), with the analyser's
  messages and exit status. The links between the views work inside the run page.
- Every run is stored in `<working folder>/runs/<date>-<time>-<random>/`: the uploaded files in `input/`,
  the outputs of `dexpi-kg analyse` in `out/` (laid out as in "Several files" above) and a summary in
  `run.json`. The home screen lists the earlier runs and can delete them.
- The working folder is `~/.dexpi-kg` (the folder `.dexpi-kg` in your home folder) unless `--work-dir`
  names another; the server never writes to the current folder on its own.
- Options: `--port N` (default: chosen by the operating system), `--work-dir DIRECTORY`, `--no-browser`
  (only print the address), `--max-upload-mb N` (default 200, for all files of one run together). Stop the
  server with Ctrl+C.
- Security: the server listens on `127.0.0.1` only and answers only requests addressed to
  `127.0.0.1:<port>` or `localhost:<port>` (against Domain Name System (DNS) rebinding). Uploads and
  deletions need the random session token of the home screen and must come from the server's own origin.
  Only files inside the runs' `out/` folders are served, with path traversal and symbolic links refused.
  Every response carries a strict `Content-Security-Policy` (inline scripts only by hash, nothing from
  another address; for the analyser's output pages, see "Known limitations") and `X-Content-Type-Options: nosniff`. The XML security settings are those of `analyse`, and
  nothing is sent to another address. No dependency beyond the Python standard library is added.

![Home screen of the local user interface](docs/images/ui-home.png)

![Run page with the report of a public example and the links to its pages (report, side-by-side view, drawing, graph and XML source)](docs/images/ui-run.png)

## Library use

The same pipeline is available from Python (`src/dexpi_kg/api.py`, requirement FR-API-001). `analyse`
works in memory and writes nothing; `write_outputs` writes the output folder as the command does:

```python
from pathlib import Path
from dexpi_kg.api import analyse, write_outputs

result = analyse(Path("tests/fixtures/public/dexpi-1.3/C01V04-VER.EX01.xml"))
print(len(result.findings))  # 6
write_outputs(result, Path("out/C01V04"))  # returns the paths written
```

## Benchmark and property tests

`make bench` writes synthetic plants of 50 000 and 100 000 plant items into `.cache/bench/` (git-ignored),
runs the whole pipeline on each and prints the wall time and peak memory per stage, with the rule stage as
its own stage and the ten slowest rules listed. It exits with a non-zero code when 50 000 items take more
than 120 seconds or 4 GB, or when the time for 100 000 items is more than 2.5 times that for 50 000
(requirements NFR-PERF-001 and NFR-PERF-002). It takes about six minutes and is not part of `make check`.
The generator is `scripts/gen_bench_plant.py`: the same item count and seed give a byte-identical file. On
Windows the peak memory is reported as not available and the memory limit is not asserted.

The last recorded run (handoff 090, 2026-10-19, all outputs including the drawing and XML pages): 50 000
items in 92.7 seconds with a peak of 2.71 GB; 100 000 items in 185.5 seconds with a peak of 4.63 GB; ratio
2.00. All thresholds passed, but 50 000 items use about three quarters of the time limit.

`make check` also runs Hypothesis property tests of the knowledge graph builder
(`tests/kg/test_kg_properties.py`, 40 generated plants per property): determinism, no dangling edges,
every node typed, full provenance and an origin on every edge.

## Known limitations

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
  "Causes of findings"); drawing symbols that carry relations are not graph nodes.
- **Heuristic rules are minor.** Every heuristic rule has severity minor by default (requirement
  FR-RUL-003); raise it per project in the configuration file if needed.

## Recommended next steps

1. Reading the Process package of DEXPI 2.0, and a DEXPI 1.4 example file to test the 1.4 reading and
   drawing on.
2. New evaluation data that the rules have not seen, for a blind figure of the current catalogue.
3. A rule for logical ends of a wrong class in DEXPI 1.x files (DEXPI-CONF-046 checks 2.0 files).
4. Map the remaining DEXPI classes (`ActuatingElectricalSystem`, `Note`) and the plant-data elements.
5. Decide whether literal backslash-n texts and unbound labels should be reported.

## Repository map

| Path | What |
|---|---|
| `src/dexpi_kg/` | Library and command-line tool (`docs/architecture.md` lists the components) |
| `rules/catalogue.yaml` | Single source of truth for the analysis rules; `docs/rules/` is generated from it |
| `rules/causes.yaml` | Which evidence fields of each rule form the pattern of a cause of findings (decision record 0013) |
| `tests/` | Tests, fixtures and golden files; `tests/fixtures/public/` holds the public DEXPI examples |
| `vendor/dexpi/` | Vendored public DEXPI 2.0.1 files with their origin (`SOURCE.md`) |
| `scripts/` | Generators, the benchmark, the schema fetcher |
| `docs/` | Requirements, architecture, architecture decision records, research, sources, licences |

## Licence

Apache-2.0 (`LICENSE`). The licences of the dependencies, vendored files and public example files are in
`docs/licenses.md`.
