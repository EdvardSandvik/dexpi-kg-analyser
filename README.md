# dexpi-kg-analyser

**Finds faults in DEXPI files and shows you exactly where they are.**

DEXPI is the open standard for exchanging piping and instrumentation diagrams (P&IDs) between engineering
tools. An exported file can open without complaint and still hold broken references, duplicate identifiers
and pipes that connect to nothing. This tool reads the file, builds a knowledge graph of the plant, and
checks both against a catalogue of 100 documented rules.

![One finding in the side-by-side view: the pipe on the drawing, the same pipe in the knowledge graph, and its lines in the XML file](docs/images/finding-C01V04.png)

*One finding, three views: on the drawing, in the graph, and in the XML.*

## What you get

- **Findings you can check.** Each one gives the rule, the severity, the file and line, the reason, and the
  specification or source behind it.
- **The drawing, graph and XML, linked.** Click an element in one view and go to it in the others.
- **Causes, not only counts.** Findings with the same pattern from the same export tool are grouped, so one
  export error reads as one problem.
- **A graph to keep.** Export to Turtle (RDF), GraphML and Neo4j.
- **Local by design.** Files are analysed on your own computer and are not sent anywhere. The result pages
  work offline.

A finding, from a deliberately broken test file:

```text
DEXPI-CONF-021   important   dangling-item-id.xml, line 11
Association@ItemID 'Missing-1' on 'Vessel-1' matches no element ID in the file.
Fix: Point ItemID at the XML ID of an existing DEXPI object or remove the association.
```

## Quick start

You need Python 3.11 or later, [uv](https://docs.astral.sh/uv/), Git and Make.

```sh
git clone https://github.com/EdvardSandvik/dexpi-kg-analyser.git
cd dexpi-kg-analyser
uv sync        # install
make xsd       # fetch the DEXPI 1.x schemas, once
```

**In the browser.** Drop in your files and read the results:

```sh
uv run dexpi-kg serve
```

**On the command line.** This analyses the public DEXPI reference P&ID, which is in the repository:

```sh
uv run dexpi-kg analyse tests/fixtures/public/dexpi-1.3/C01V04-VER.EX01.xml --out out/C01V04
```

```text
Analysed 1 file(s): 6 finding(s) (critical 0, important 0, minor 6); 60 output file(s) written to out/C01V04.
The findings have 4 cause(s): defect 0, unclassified 4, expected 0 (see Causes in report.html).
```

Open `out/C01V04/report.html` and follow the links from there. Give a folder instead of a file to analyse
every `.xml` file in it. To stop a pipeline on serious findings, add `--fail-on important`.

## What it checks

| Category | Rules | Examples |
|---|---:|---|
| [DEXPI conformance](docs/rules/category-a-dexpi-conf.md) | 46 | schema validity, class names, references that do not resolve, connections with a missing end |
| [Knowledge graph structure](docs/rules/category-c-kg-struct.md) | 18 | orphans, dangling references |
| [Names and identifiers](docs/rules/category-d-name-id.md) | 23 | missing, duplicate or badly formed tags |
| [Metadata](docs/rules/category-e-meta-fair.md) | 13 | missing revision, creation date or export tool |

It reads DEXPI 1.3 and 1.4 (Proteus XML) and DEXPI 2.0 and 2.0.1 (DEXPI XML). Some rules apply only to
certain versions. The [rule list](docs/rules/index.md) gives every rule with its severity and sources.

## What it does not do

- **It does not judge the engineering.** Whether a valve is needed or a line is sized right is your call.
  The tool reports what is wrong in the file, whatever the drawing is for.
- **It does not catch everything.** No findings means that no rule fired, not that the file is correct.
- **It does not read all of DEXPI 2.0.** Process models (block and process flow diagrams) are left out.

The example files in this repository are public teaching examples, not drawings of real plants. For the
details, see [known limitations and next steps](docs/limitations.md).

## Documentation

| Read | For |
|---|---|
| [User guide](docs/usage.md) | outputs, options, configuration, causes, the browser interface, use from Python |
| [Views](docs/visualisation.md) | the drawing, graph, side-by-side and XML pages |
| [Rules](docs/rules/index.md) | every rule, with severity and sources |
| [Graph schema](docs/kg-schema.md) | node and relationship types |
| [Architecture](docs/architecture.md) | how the code is built, and the decisions behind it |
| [Performance](docs/performance.md) | benchmark results for large files |
| [Changelog](CHANGELOG.md) | what changed, including what is newer than version 1.1.0 |

## Contributing and help

Report a problem or ask a question in the
[issues](https://github.com/EdvardSandvik/dexpi-kg-analyser/issues). Do not attach confidential drawings:
the repository is public. Report a
security problem privately, as [SECURITY.md](SECURITY.md) describes. To change the code, start with
[CONTRIBUTING.md](CONTRIBUTING.md).

## Background and licence

Built by Edvard Sandvik for a project thesis at NTNU, 2026. The thesis results use
[version 1.1.0](docs/releases.md). To cite the tool, use [CITATION.cff](CITATION.cff).

Licensed under [Apache-2.0](LICENSE). Third-party licences are in [docs/licenses.md](docs/licenses.md).
