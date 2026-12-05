# Rule fixtures

One folder per catalogue rule, `tests/fixtures/rules/<rule identifier>/`, with a positive fixture
(the rule fires) and a negative fixture (the rule does not fire). The catalogue entry of each rule
names both in its `fixtures` field and marks them `planned` or `present`; the meta-test
`tests/rules/test_rule_fixtures.py` runs every `present` pair through the rule engine.

All fixtures are hand-written synthetic files or minimal edits of the synthetic files in
`tests/fixtures/synthetic/` or the public examples in `tests/fixtures/public/`. None is derived from any private data. Each fixture starts with a comment (or a `comment` key) that says
what it is and, for an edited copy, which file it was copied from.

## Fixture formats

The suffix of the fixture path selects the loader (decision record 0011, section 11).

| Suffix | Subject of the rules | Status of the loader |
|---|---|---|
| `.xml` | `source-file` and `model` rules; also usable for knowledge graph rules, because the harness builds the graph from the file | supported |
| `.kg.json` | builder faults and other knowledge graph rules that need a defective graph | supported |
| `.yaml` | mutated knowledge graph schemas (`kg-schema` rules, run-scoped) | supported (brief 047) |
| `.ttl` | `rdf-view` rules | supported (brief 047) |
| `.json` | run metadata (`run-metadata` rules, run-scoped) | supported (brief 047) |

A `present` fixture with an unsupported suffix makes the meta-test fail with a message that names the
missing loader (in `tests/rules/rules_support.py`). Each loader has a self-test with a throwaway rule in
`tests/rules/test_fixture_formats.py`. A `.yaml`, `.ttl` or `.json` fixture is a file with an empty
knowledge graph (it carries the schema, triples or metadata under test) and the DEXPI version `1.4`;
the findings of a run-scoped rule are at `run:`, so a sidecar names `"file": "run:"`.

### The `.yaml` format (mutated schema)

An overlay on the packaged knowledge graph schema. Sections `datatypes`, `enumerations`,
`properties`, `classes` and `relationships` are lists of entries with a `name`; `schema` and
`conventions` are mappings.

```yaml
comment: the class Equipment gets a label in capitals
dexpiVersion: "1.4"            # optional; default 1.4
remove:                        # delete entries by name
  classes: [Nozzle]
add:                           # append entries
  classes:
    - {name: Extra, label: extra, definition: "An extra is a thing that is extra"}
replace:                       # overwrite keys of the entry with the same name
  classes:
    - {name: Equipment, label: LOUD equipment}
  schema: {rdf_prefix: zz}     # a mapping section: keys overwritten
```

A file with a top-level `schema` key is read as a complete schema instead. Nothing is checked against
the integrity rules of the schema loader beyond its structure checks, so a fixture may be defective.

### The `.ttl` format (RDF view)

A Turtle file. The harness parses it with `rdflib` (a development dependency) and gives the rule the
triples in the N-Triples form of the exporter's `rdf_view()` (`<iri>`, `"text"`, `"text"^^<datatype>`,
`"text"@language`), sorted by subject, predicate and object. A rule must not depend on the order.

```turtle
@prefix ex: <http://example.org/> .
ex:a ex:p "bad" .
```

### The `.json` format (run metadata)

```json
{"comment": "no licence", "dataLicense": null, "analyserVersion": ""}
```

Keys: `analyserVersion`, `schemaVersion`, `dexpiVersions` (list), `toolLicense`, `dataLicense` (text or `null`),
`buildTimestamp` (text or `null`), `configHash`. An absent key gets a complete valid default
(version `0.1.0`, the packaged schema version, `["1.4"]`, tool licence `Apache-2.0`, data licence `CC-BY-4.0`, no timestamp); a missing text is
the empty string and a missing licence is `null`. The rule reads it as `ctx.kg.run`.

### The `.kg.json` format

```json
{
  "comment": "what the fixture shows",
  "sourceFile": "KG-STRUCT-009/positive.kg.json",
  "dexpiVersion": "1.4",
  "nodes": [
    {"iri": "https://example.org/fixture/n1", "label": "Equipment",
     "xpath": "/PlantModel[1]/Equipment[1]", "elementId": "Vessel-1", "line": 6,
     "properties": {"tagName": "V-101"}}
  ],
  "edges": [
    {"iri": "https://example.org/fixture/e1", "type": "HAS_NOZZLE",
     "source": "https://example.org/fixture/n1", "target": "https://example.org/fixture/n2",
     "xpath": "/PlantModel[1]/Equipment[1]/Nozzle[1]", "properties": {}}
  ]
}
```

`sourceFile` is the file name that findings report. `dexpiVersion` is `1.3` or `1.4` (default
`1.4`). Node and edge IRIs are free text, so that malformed IRIs can be tested. `xpath` (default
`/PlantModel[1]`), `elementId`, `line` and `elementType` become the provenance of the node or edge.
The loader does not check the graph against the schema: a fixture may describe a defective graph.

## The sidecar `<fixture>.expected.json`

Every present fixture has a sidecar named after the fixture file plus `.expected.json`, for example
`positive.xml.expected.json`.

```json
{
  "ruleId": "DEXPI-CONF-010",
  "findings": [
    {"line": 10, "xpath": "/PlantModel[1]/Drawing[2]", "messageContains": "no Name attribute"}
  ]
}
```

- `ruleId` must equal the rule that owns the folder.
- `findings` lists the findings of that rule in the engine's finding order (file, severity,
  rule identifier, line, XPath). A negative fixture has an empty list; a positive fixture lists at
  least one. The number of entries is the expected count.
- An entry may name any of `file`, `line`, `column`, `xpath`, `elementId` and `iri` (compared with
  the finding's `location`), `messageContains` (a fragment of the message) and `evidence` (a subset
  of the evidence object). Fields that an entry omits are not compared.
- Findings of other rules are ignored, so a fixture may trip another rule as long as the rule under
  test behaves as stated. No `internal-error` finding may occur.

## Fixture configuration

A catalogue fixture entry may carry a `config` object with the settings under which the fixture is
run, in the structure of the TOML configuration file (for example
`{"rules": {"parameters": {"KG-STRUCT-018": {"max_degree": 2}}}}`). The harness always switches the
rule under test on, so rules that are disabled by default can be tested.

## Rules that need the XML schema definition files

Fixtures of `xsd` layer rules are skipped, with a visible reason, when `.cache/proteus-xsd/` is
empty (run `make xsd`).
