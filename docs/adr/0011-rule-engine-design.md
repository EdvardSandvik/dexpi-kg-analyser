# 0011. Rule engine: catalogue-driven rules, four layers, isolated execution, deterministic findings

- Status: accepted (Phase 2 gate approved by the user, 2026-10-08; reviews 025, 031)
- Date: 2026-10-07; revised 2026-10-08 (brief 028: category B dropped, review 025 conditions M2, M3 and the rule
  findings applied)
- Deciders: the project author; user (decided the
  configuration file format, TOML, on 2026-10-08; FR-CFG-001)

## Context

Brief §8.1 makes `rules/catalogue.yaml` the single source of truth for every rule; brief §9 asks for findings
that are deterministic, errors that never crash the run, and performance for tens of thousands of elements.
Requirements: FR-RUL-001 to FR-RUL-012 (engine and catalogue), FR-RUL-A1 to FR-RUL-E2 (what is checked),
FR-CFG-001 to FR-CFG-006 (configuration), FR-REP-001 to FR-REP-005 (findings), FR-CLI-002 (exit codes),
NFR-DET-001, NFR-PERF-001.

Constraints from the earlier ADRs:

- ADR-0003 and ADR-0004: one version-neutral canonical model and a NetworkX-based `KnowledgeGraph` wrapper with
  named projections; the class table of the declared DEXPI version is available (brief 018).
- ADR-0007: provenance is reached through one accessor; the Turtle export has a reifier form that rule
  KG-STRUCT-019 must exempt.
- ADR-0008: the reader parses each file once into an lxml tree that is held in memory for the file (stage 2;
  `iterparse` is used only for the sniff, and a two-pass design is a measured fallback for very large files).
  The raw XML layer is therefore served from the tree and an index of IDs and element order.
- ADR-0009: the finding object (its field names are canonical for findings), the sort order and the reserved
  rule IDs; `docs/architecture.md` §4 leaves open whether an `internal-error` finding alone gives exit code 3
  (decided in section 5).
- FR-RUL-007: only category A rules may use the raw XML or the XSD result.

The catalogue has 86 active rules (and two withdrawn rules, DEXPI-CONF-006, brief 067, and KG-STRUCT-006, brief 078) in four categories, A (DEXPI-CONF), C (KG-STRUCT), D (NAME-ID) and E (META-FAIR);
the handoff note gives the counts. There is no category B: on 2026-10-08 the user dropped the P&ID topology
rules (`PID-TOPO-*`, FR-RUL-B1 to B3) because the analyser flags faults that can be traced in the file or in
the knowledge graph it builds and does not judge engineering design. The topology stays in the KG for queries
and visualisation. The other categories are not renumbered. The catalogue fixes *what* is checked and on what
source; this ADR fixes how the engine runs it.

## Options considered

**Where the rule definition lives**

1. *Metadata in code* (a decorator carries id, severity, sources). The documentation and the catalogue test
   would have to import the rules, and the catalogue could drift from the code.
2. *Metadata in the catalogue, detection in code.* The catalogue is data (YAML, validated by a JSON Schema);
   code registers one function per rule ID; a test checks that the two sets are equal.
3. *Fully declarative rules* (SHACL shapes or SPARQL strings in the catalogue). SHACL-Core cannot express all
   constraint types (Ferranti et al. 2024: 26 of 32 Wikidata types, single-value and distinct-value only
   partially), SPARQL covers all of them but would force every DEXPI-table lookup (class ancestors, enumeration
   literals, unit tables) and every canonical-model check (unresolved references, `<Connection>` ends, XML child
   order) into a query language over a graph that does not hold them.

**How a rule sees the data**

a. *Every rule gets everything* (tree, model, KG). Simple, but it breaks FR-RUL-007 and makes the cost of a rule
   unbounded.
b. *A context per layer* that exposes only what the layer allows (section 3).

**What a rule reports**

i. *Findings with all fields* built by each rule. Each rule would repeat severity and source logic and could
   disagree with the catalogue.
ii. *A violation* (message, location, evidence) from the rule; the engine adds everything that comes from the
    catalogue and the configuration.

## Decision

Option 2, b and ii.

### 1. Catalogue as data

`rules/catalogue.yaml` is loaded once and validated against `rules/catalogue.schema.json`
(`tests/test_rule_catalogue.py` checks the policies the schema cannot express). The engine reads these fields at
run time: `id`, `version`, `category`, `severity`, `kind`, `enabled_by_default`, `detection.layer`,
`detection.subject`, `detection.emission`, `applies_to_versions`, `parameters` (name, type, default) and
`requirements`. A version in `applies_to_versions`, or anywhere else a version is a value, is exactly the
family label `'1.3'` or `'1.4'` (a string; `'1.3'` covers DEXPI 1.3 and 1.3.1); prose may say "DEXPI 1.3.x".
The other fields (`title`, `description`, `rationale`, `sources`, `fix_hint`,
`known_deviations`, `official_examples`, `fixtures`, `notes`) are copied into findings or into the generated
documentation. A rule's implementation registers under its ID; at start-up the engine checks that the set of
implementations equals the set of catalogue IDs (a mismatch is a packaging error, exit code 3).

### 2. Rule interface

```python
class Rule(Protocol):
    rule_id: str  # catalogue ID

    def check(self, ctx: RuleContext) -> Iterable[Violation]: ...


@dataclass(frozen=True)
class Violation:
    message: str  # instance-specific, names spec value and observed value where relevant
    location: Location  # file, optional line, column, xpath, element_id, iri
    evidence: Mapping[str, str | int | bool | Sequence[str | int | bool]]
```

- A rule never sets severity, kind, sources or rationale; the engine takes them from the catalogue and the
  effective configuration, so a finding cannot disagree with the catalogue.
- `ctx.params` holds the rule's parameters with defaults and overrides applied and type-checked; a rule never
  reads the configuration file.
- `emission: per-violation` rules yield zero or more violations. `emission: per-file-metric` rules (utilisation
  ratios) yield one violation per file whose `evidence` carries the value; whether the number is also shown when
  the rule does not fire is the statistics block of FR-KG-009 (open item, section 9).
- `emission: per-file` rules (added 2026-10-12, brief 071; META-FAIR-013) yield at most one violation per file,
  whose message lists every problem found. Without a location detail, its finding identifier is computed from the
  rule and the file only, so it does not change when one of the listed problems is fixed (decision record 0009,
  amendment of 2026-10-12).
- Rules are pure with respect to the context: they do not mutate it and do not depend on execution order.

### 3. Layers and their order

| Layer | Context offers | Who may use it |
|---|---|---|
| `xsd` | the XSD validation result per file (errors with line and XPath), the selected XSD name | category A only |
| `raw-xml` | the lxml tree that ADR-0008 keeps for the file, reached through read-only helpers (XPath, an ID index with element keys, child order of segments, attribute maps of selected elements); the index is built once from the tree | category A only |
| `model` | the canonical model, including `UnresolvedReference` records and the declared version | any category |
| `kg` | the `KnowledgeGraph` (projections, statistics, provenance accessor), the KG schema, the class tables of the declared version, run metadata, and the RDF view that the Turtle exporter serialises | any category |

Order per file: `xsd`, then `raw-xml`, then `model`, then `kg`; within a layer rules run in ascending rule ID. A
rule that needs a later layer than another rule never depends on its result; findings are independent. If a
layer cannot be produced for a file (the XSD is missing, the reader failed, the builder failed), the rules of
that layer are skipped, one reserved finding says which layer was skipped and why, and the later layers still
run where their inputs exist. Rules of `subject` `kg-schema` and `run-metadata` are run-scoped: they run once
per analysis, after the per-file stages. FR-RUL-007 is enforced twice: by `tests/test_rule_catalogue.py`
(layer `xsd` or `raw-xml` only in category A) and, in Phase 4, by an import test (modules of non-A rules do not
import readers or XML libraries). The context objects are the enforcement mechanism: a non-A rule is never
given a `raw-xml` or `xsd` capability.

### 4. Configuration, rule packs and per-project overrides

The configuration file is TOML, read with the stdlib `tomllib` (decided by the user on 2026-10-08; Python 3.11
needs no new dependency, and TOML has no implicit-typing pitfalls; the catalogue and the schema stay YAML
because they are shipped data, not user input). CLI options override the file, the file overrides the
defaults (FR-CFG-001).

```toml
[rules]
pack = "default"                       # also: conformance, kg-quality, minimal, full
disable_categories = ["C"]
disable_kinds = ["heuristic"]

[rules.overrides."NAME-ID-019"]        # disabled by default; the user switches it on
enabled = true
severity = "important"

[rules.parameters."KG-STRUCT-018"]
max_degree = 40

[rules.parameters."NAME-ID-019"]
pattern = '^[A-Z]{2,4}-[0-9]{4}$'      # the tag convention (FR-CFG-004)
```

- **NAME-ID-019** (tag-number pattern, `heuristic`) is disabled by default, because the project has no tag
  convention of its own; the user enables it with the two blocks above and their own regular expression
  (`rules/README.md` shows the steps).
- **Selection precedence** (most specific wins): `rules.overrides.<id>.enabled`, then `disable_categories` and
  `disable_kinds`, then the pack, then `enabled_by_default`. A rule that is switched on explicitly runs even
  if its category is disabled.
- **Severity**: only `severity` can be overridden, per rule. `kind` cannot, because it states the evidence
  behind the rule; raising a heuristic above `minor` is allowed (a user decision) and is recorded in the
  finding's `evidence` as `severityOverridden: true`.
- **Parameters**: names, types and defaults come from the catalogue. Unknown rule IDs, unknown parameter names,
  wrong types and invalid regular expressions are configuration errors with exit code 2 and a message that names
  the setting (FR-CFG-004, FR-CFG-005).
- **Rule packs** are named selectors over category and kind; they are defined in `src/dexpi_kg/config/model.py` (`PACKS`).
  `default`: every rule at its catalogue default; `conformance`: category A (category E has no `standard` rule since review 025 M5);
  `kg-quality`: categories C and D; `minimal`: every `standard` rule; `full`: every rule, including those
  disabled by default. `dexpi-kg analyse --rules <pack>` selects one (FR-CLI-001); an unknown pack is exit 2.
- The effective configuration (after merging, including resolved parameters of every enabled rule) goes into
  the findings JSON with its SHA-256 (FR-CFG-006).

### 5. Isolation of rule errors; reserved findings

Each rule runs inside the engine's wrapper: an exception derived from `Exception` (never `BaseException`) is
caught and becomes one finding with the reserved ID `internal-error` (category `internal`, severity `critical`)
naming the rule ID, the exception type and the layer in `evidence`; the message carries no traceback (the
traceback goes to the debug log only). The remaining rules still run and their findings are unchanged
(FR-RUL-006). A rule that yields a malformed violation (no message, a location without a file, evidence with a
set) is treated the same way. A rule is not interrupted by a time limit in v1; the per-rule wall time is
measured by `make bench` (section 8).

Reserved IDs, which are engine findings and not catalogue rules: `parse` (not well-formed, empty, binary or
unreadable file, skipped element), `unsupported-version` (SchemaVersion or root that no reader accepts),
`xsd-unavailable` (the matching XSD is not configured), `internal-error`, and `layer-skipped`. They share the
finding object of ADR-0009, with these rules (review 025 M3): the ADR-0009 field names are canonical; a
reserved finding omits `kind`, and the findings schema allows that absence only for the categories `parse` and
`internal`; a run-scoped finding (no single source file) uses the pseudo-path `run:` in `location.file`.

**Exit code** (decides the open item of `docs/architecture.md` §4): any `internal-error` finding makes the exit
code 3 after all outputs have been written, because it points to an analyser bug; findings from catalogue rules
give 0 or 1 under `--fail-on` (FR-CLI-002). `parse`, `unsupported-version` and `xsd-unavailable` findings do
not by themselves give code 3.

### 6. Severity and kind policy in the engine and the catalogue

The default severity of a rule is decided in the order of requirements section 1: (1) FR-RUL-003, a `heuristic`
rule is `minor` or disabled by default, whatever the OOPS! level of the pitfall it adapts (the level is kept in
`oops_pitfalls` and `severity_rationale` as information); (2) FR-RUL-012, a `standard` or `best-practice` rule
derived from an OOPS! pitfall takes the pitfall's level; (3) every other rule carries a stated choice in
`severity_rationale`; (4) the project configuration overrides all of it. FR-RUL-010 (b) is applied by choosing
`minor` for rules whose only deviations were KD-1, KD-2 and KD-5 (DEXPI-CONF-005 and -006). Those three
rows were withdrawn by the user decision of 2026-10-11 (see the note at the top of this record and requirements
section 6.5.1), so the sentence now describes the history of the severity choice of DEXPI-CONF-005. A rule's severity is a
single value; where one check would need two severities (a missing attribute versus a wrong value), the
catalogue holds two rules (DEXPI-CONF-004 and -005). `standard` rules are never disabled by default because
official examples trigger them (FR-RUL-010 (a)); the examples only set severities.

The catalogue test enforces: heuristics disabled or `minor`; `standard` rules cite a normative source and no
`UNVERIFIED` source; OOPS!-derived non-heuristic rules equal the pitfall level; every layer and category
combination obeys FR-RUL-007.

### 7. Deterministic finding order

Rules and violations are processed in a defined order and the engine, not the rule, sorts: findings by file,
severity rank (`critical` before `important` before `minor`), rule ID, line, XPath, then `findingId`
(ADR-0009). Run-scoped findings (subjects `kg-schema` and `run-metadata`) carry the pseudo-path `run:` in
`location.file` and sort after all file-scoped findings, as ADR-0009 specifies. Rules iterate nodes and edges in IRI order and never iterate a `set`; where a rule picks a
representative (the first node of a component), it picks by IRI (`docs/architecture.md` §5). Evidence keys are
sorted when written. A rule whose result depends on the wall clock (META-FAIR-006) reads the reference time from
the configuration or the run timestamp and does nothing when timestamps are disabled, so `--no-timestamp` runs
stay byte-identical.

### 8. Performance

- **One pass per layer, shared indexes.** The engine builds each index once per file and layer and hands it to
  the rules through the context: model entities by ID, references and unresolved records; KG nodes by label,
  degree maps (all edges and non-composition edges), cached projections as NetworkX views without copies, class
  closure from the schema parents and the class table, the weakly connected components, and the XML source
  index built once from the tree that the reader keeps (ADR-0008). A rule asks for an index; it does not build its own.
- **Complexity.** Each rule is linear or `O(E log E)` in the layer's size. The one exception is named:
  NAME-ID-017 doubles the build (one extra build; parameter `rebuild`).
- **Budget.** `make bench` (NFR-PERF-001) prints the wall time per rule on the synthetic 50 000-element graph;
  the thresholds are set after the first measurement and recorded in `docs/architecture.md` §6, as that
  section already provides. Disabled rules cost nothing: an index is built only if an enabled rule asks for it.

### 9. Mapping to the findings JSON (ADR-0009)

| Catalogue / engine | Finding field |
|---|---|
| `id` | `ruleId` |
| `version` | `ruleVersion`; report-level `tool.catalogueVersion` = `catalogue_version` |
| `title` | `title` |
| `Violation.message` | `message` |
| `category` | `category` (`A`, `C`, `D`, `E`; reserved findings `parse`, `internal`) |
| effective severity | `severity` |
| `kind` | `kind` (omitted by reserved findings, see section 5) |
| `Violation.location` | `location` (`file`, `line`, `column`, `xpath`, `elementId`, `iri`) |
| `rationale`, `fix_hint` | `rationale`, `fixHint` |
| `sources[].key` | `sources` (keys; the HTML report resolves each key and the locator from the catalogue and `docs/sources.md`, FR-REP-008) |
| `Violation.evidence` | `evidence`; a known deviation adds `knownDeviation` (for example `KD-2`) |
| configuration | `configHash`, effective configuration |

For KG-level violations the engine fills `location` from the node's or edge's provenance (file, line, XPath,
element ID) and sets `iri`, so findings link to the KG (FR-REP-007). A `heuristic` finding has an empty
`sources` array only if the catalogue lists none (FR-REP-008).

Decided by the project author (review 025 M3): (a) reserved findings omit `kind` (no `engine` value is added);
(b) run-scoped findings use the pseudo-path `run:` in `location.file`. Closed by brief 026:
(c) the KG statistics of FR-KG-009 (`stats()`, ADR-0004) include
the class and relationship utilisation of KG-STRUCT-007 and -008, so that the number is reported even
when the rules do not fire (FR-RUL-C3); (d) the Turtle writer's `rdf_view()` triple iterator (ADR-0009) exposes the RDF view to the
engine for the `rdf-view` rules (KG-STRUCT-019, NAME-ID-015, NAME-ID-021, NAME-ID-022, NAME-ID-023,
META-FAIR-009, -012, -013).

**Rules that overlap the XSD result.** DEXPI-CONF-011 (duplicate `@ID`) reports a defect that the XSD validator
also reports, as an ID-uniqueness error under DEXPI-CONF-001. The engine matches the two by file and ID value
(the value is parsed from the validator error, filtered by the validator's error type). When both rules are
enabled, DEXPI-CONF-011 owns the defect: its finding stays and carries the validator's line in the `evidence`
key `xsdLine`; the matching DEXPI-CONF-001 finding is suppressed and counted in the `suppressed` summary of
ADR-0009. If DEXPI-CONF-011 is disabled or fails, the DEXPI-CONF-001 finding stays. DEXPI-CONF-002 and the
XSD can likewise report one defect under two rule IDs (its text says so); there the two findings are kept.

### 10. Generation of `docs/rules/` (Phase 4)

A script (`scripts/gen_rule_docs.py`, analogous to the schema documentation generator of FR-KG-007) writes
`docs/rules/index.md` and one page per category from the catalogue: ID, title, kind and severity, default
state, description, rationale, sources with locators (resolved against `docs/sources.md`), detection,
parameters with defaults and their sources, known deviations, fixtures, fix hint, requirements. The output is
sorted and contains no timestamp. CI regenerates it and fails on a non-empty diff (FR-RUL-005); `dexpi-kg rules
list` reads the same catalogue (FR-CLI-004). Because the catalogue sits at the repository root, the wheel must
include it as package data (the same issue as the spec tables; a Phase 3 packaging item).

### 11. Testing (what is done now, what follows in Phase 4)

Now (`tests/test_rule_catalogue.py`): schema validity and field-removal detection, ID scheme and gaps,
`standard` and `best-practice` sources, normative locator and no `UNVERIFIED` source for `standard`, source keys
against `docs/sources.md`, heuristics disabled or `minor`, OOPS! levels, layer policy, FR-RUL coverage,
fixture declarations, known-deviation references, the default tag pattern against the documented examples.

Phase 4: the fixtures named in the catalogue (positive: fires with the expected count and locations, from a
sidecar `<fixture>.expected.json`; negative: does not fire); implementation-set equals catalogue-set; error
isolation (a deliberately failing test rule gives one `internal-error` and leaves the other findings
unchanged); severity and enable overrides (FR-RUL-008); the self-check on every fixture KG (FR-RUL-009: 0
`critical` or `important` findings from categories C, D, E, deliberately defective fixtures excluded); the
official-examples baseline (FR-RUL-010, FR-RUL-011: every `standard` finding matches a known-deviation row,
no `critical` finding from a `best-practice` or `heuristic` rule, per-rule counts stored and reviewed);
documentation drift (FR-RUL-005); determinism (shuffled rule order and file order give byte-identical JSON).
Fixture formats follow the subject: `xml` for `source-file` and `model`, `kg.json` for KG builder faults,
`yaml` for mutated schemas, `ttl` for RDF-view rules, `json` for run metadata.

## Consequences

- Adding a rule is a catalogue entry, one registered function and two fixtures (as `docs/architecture.md` §3
  says); documentation follows by generation.
- The catalogue is large (87 active rules). Most `heuristic` rules are cheap graph queries; the rules that depend on
  the class tables (DEXPI-CONF-016 to -020) tie the engine to the brief 018 tables, which are unreviewed; a
  table error changes findings, so the table review is a prerequisite of Phase 4 for those rules.
- Several rules rest on definitions the catalogue had to fix because the sources leave them open (small
  component, supernode degree excluding composition). They are `heuristic` and parameterised; the definitions
  are in the rule text. No rule relied on a definition of a dropped category B rule (the declared terminator
  and the process-linked instrument were defined inside the category B rules only).
- Dropping category B means the analyser reports no finding about P&ID topology (unconnected nozzles, dead
  ends, flow-direction consistency, disconnected sub-networks, untagged equipment, unlinked instrumentation).
  Those facts stay in the KG and can be queried and drawn.
- A rule's kind follows what it checks. Review 025 re-kinded META-FAIR-005 (omission of a `NullableString` is
  conformant) and DEXPI-CONF-007 (the family pairing is the project's policy) as `heuristic`, and split
  NAME-ID-015 into the pitfalls it cited (P39 in NAME-ID-015, P40 in NAME-ID-022) and a project rule
  (NAME-ID-023).
- The decision that `internal-error` gives exit code 3 means a CI run fails on an analyser bug even when the
  data have no findings, which is the intent.
- TOML for the user configuration is decided (user, 2026-10-08).
- Open items (not decided here): the statistics item (c) in section 9 and the RDF-view helper (d); the
  default thresholds of KG-STRUCT-017 and -018
  (project choices, calibrate after the first benchmark).

## Amendment 1 (2026-10-09, brief 047): decisions on the open questions of handoff 046, and the integration

Decided by the project author and implemented in brief 047. They refine sections 3, 4, 5, 9 and 11; where they
differ from the text above, this amendment applies.

1. **Skipped layers (section 3).** A file whose layers cannot be produced gets exactly one `layer-skipped`
   finding, not one per layer. Its evidence has `layers` (the skipped layer names in running order), `reason`
   (one clause per layer) and `skippedRules` (the identifiers of the rules that did not run). Severity stays
   `minor`. A run with no knowledge graph at all gets one such finding at `run:` for the run-scoped rules.
2. **`internal-error` granularity (section 5).** "One finding" means one per failing rule per execution: a rule
   that fails on three files gives three `internal-error` findings, each naming its file in `location.file`.
   Run-scoped rules fail at most once, at `run:`. An unexpected exception of the engine itself, outside any rule,
   gives one `internal-error` at `run:` with the evidence `stage: rules`. A packaging error
   (`RuleEngineError`) is not a finding: it ends the run with exit code 3, and a configuration error
   (`ConfigurationError`) with exit code 2.
3. **Omitted violations (section 9, DEXPI-CONF-001).** When the reader stopped at the limit `maxXsdViolations`,
   the last DEXPI-CONF-001 finding is the marker: its message says how many violations were left out (when
   known) and that the limit `maxXsdViolations` was reached, and its evidence has `violationsOmitted: true`,
   and `omittedCount` and `maxXsdViolations` when known.
4. **`severityOverridden` (section 4).** Every severity override that changes the effective severity is
   marked with the evidence key `severityOverridden: true`, for every kind of rule, not only for a heuristic
   raised above `minor`. An override to the catalogue's own value is no override and is not marked.
5. **Suppression (section 9).** DEXPI-CONF-011 cannot see the XML schema result (it is a `raw-xml` rule), so it
   does not emit `xsdLine`. It reports the identifier in the evidence key `id` and the source lines of all
   occurrences in `lines`. The engine suppresses a DEXPI-CONF-001 finding of the same file whose line is one of
   those `lines` and, when `id` is given, whose message contains that identifier value. It counts the
   suppressed finding in `summary.suppressed`, lists it under `suppressed` in the report with a `reason`, and
   adds the evidence key `xsdLine` (the validator's line) to the DEXPI-CONF-011 finding. If DEXPI-CONF-011 is
   disabled or fails, nothing is suppressed. The mapping lives in `dexpi_kg.rules.suppression`.
6. **Known deviations (section 9).** A rule sets the evidence key `knownDeviation` (for example `KD-2`) when
   the value it observed is the one a row of the catalogue's `known_deviations` for that rule describes; the
   catalogue lists identifiers only, so the rule, which knows the observed value, decides. The engine refuses a
   `knownDeviation` that the rule's catalogue entry does not list: the rule gets an `internal-error`.
7. **Context (sections 3 and 9 (d)).** The knowledge graph view (`ctx.kg`) offers the knowledge graph schema
   (`schema`), run metadata (`run`: analyser version, schema version, DEXPI versions, data licence, build
   timestamp, configuration hash) and the RDF view (`rdf_triples` for the file's graph, `rdf_triples_of(graph)`
   for a run-scoped rule). The RDF view is built on first use, once per graph, with the exporter's
   `rdf_view()`; a run in which no enabled rule asks for it never builds it.
8. **Fixture formats (section 11).** `.yaml` is an overlay on the packaged knowledge graph schema (`remove`,
   `add`, `replace` by entry name) or a complete schema; `.ttl` gives the triples of the RDF view; `.json`
   gives the run metadata. `tests/fixtures/rules/README.md` describes each with an example.
9. **Command line.** `dexpi-kg analyse` runs the rule stage; `build-kg` does not. `dexpi-kg rules list` has a
   column `implemented`. `make bench` times the rule stage as its own stage and per rule.

## Amendment 2 (2026-10-10, brief 055): one RDF view per graph, and run-scoped repeats

1. **One RDF view per graph and run (amendment 1, item 7).** The RDF view is built through a cache that belongs to
   the run (`dexpi_kg.export.turtle.RdfViews`, created by `analyse`, handed to `run_rule_engine`, kept on
   `AnalysisResult`). The rules read the triples from it and the Turtle exporter serialises the same subject
   groups, so a graph's view is built at most once when the rules ask for it, and the output bytes of `kg.ttl`
   do not change. A graph the rules never saw (the combined graph) is built by the exporter as before.
2. **Run-scoped repeats.** Every file's RDF view repeats the vocabulary of the schema, so a defect there (rules
   NAME-ID-015, -021, -022, -023 and the like) was found once per file. After the per-file stage the engine drops
   a finding of a rule whose subject is `rdf-view` when an earlier finding of the same rule equals it in
   message, severity, evidence and location, the file apart. The defect is reported once per run, at the first
   file (in path order) that shows it. Findings at `run:` and findings of other subjects are not touched.
3. **Run metadata.** `RunMetadata` has `tool_license` (the licence of the analyser, `Apache-2.0`, which every
   export carries; requirement FR-EXP-005) next to `data_license` (only the configured one).

## Amendment 3 (2026-10-11, brief 063): findings are attached to knowledge graph nodes by the engine

Requirement FR-REP-007 asks that each finding that concerns a model element links to the node IRI, but most rules
give only an element identifier or an XPath. Section 9 is extended as follows; the rules do not change.

1. **Where.** In `_execute`, after the location is completed from the provenance, the engine fills `location.iri`
   for a finding of a per-file rule that has none (`attach_to_node` in `rules/mapping.py`). A rule that gives an
   IRI keeps it. Run-scoped findings, which have no single graph, are not attached.
2. **How.** The node is the one whose provenance `sourceElementId` equals `location.elementId` (see item 3 for
   when that match is accepted); failing that, the one whose `sourceXpath` equals `location.xpath`; failing that,
   the one of the nearest ancestor XPath that is the XPath of a node. The ancestor step is chosen because a finding
   about a generic attribute, or about an element the schema does not know, belongs to the element that contains
   it, and the graph stores a generic attribute as a property of the owning node. Only nodes are looked up (not
   edges; author decision of 2026-10-11, review 064 Q4).
3. **Uniqueness and agreement (corrected by brief 065, review 064 m3).** A match must be unique. When several
   nodes share an element identifier (a duplicated identifier), nothing is attached; the XPath is not used as a
   fallback. When one node has the identifier, it is accepted only if the location has no XPath or the node's
   `sourceXpath` is the location's XPath or an ancestor of it; an identifier that disagrees with the XPath attaches
   nothing. An identifier that names no node falls back to the XPath. When several nodes share an XPath
   (`/PlantModel[1]` is the XPath of both the `SourceDocument` node and the `DexpiModel` node), nothing is attached
   by the XPath, and the walk up the XPath stops at the first XPath that is a node; a finding about the file as a
   whole is therefore never attached to a distant ancestor.
   **`PlantInformation` rule (user decision of 2026-10-11, review 064 Q2).** A finding that is not attached
   otherwise and whose XPath lies in the `PlantInformation` subtree (`/PlantModel[1]/PlantInformation[n]` and
   everything below it) is attached to the file's `DexpiModel` node, if the file has exactly one
   (`SourceIndex.model_nodes`). The header is a part of the model that the graph holds as properties of that node.
4. **Index.** `KnowledgeGraph.source_index()` builds both lookups once per graph (nodes in IRI order).
5. **Identifiers do not change.** The `findingId` hashes the element identifier, the XPath or the line before the
   IRI (decision record 0009, amendment of 2026-10-08), and attachment needs an element identifier or an XPath, so
   no identifier changes. Findings that have only a message or a line stay as they were.
6. **Effect of brief 065 (full rule pack, all four fixture folders: public, synthetic, broken, rules; 937
   findings).** Findings with a node: 401 before, 565 after. Gains: DEXPI-CONF-001 12 to 54, DEXPI-CONF-002 0 to 2,
   -003 0 to 4, -004 0 to 1, -005 0 to 38, -006 0 to 76, -007 0 to 1, -008 0 to 2, -009 0 to 1 (the
   `PlantInformation` rule). Losses: DEXPI-CONF-011 2 to 0 and DEXPI-CONF-032 6 to 5, findings on the duplicated
   identifier `Vessel-1` of the fixture that duplicates it (rule 3 above). The ordered list of finding identifiers
   is identical before and after.

## Amendment 4 (2026-10-13, brief 076): references to elements the reader does not map

A later change, justified by the DEXPI 1.3 specification (section 3.5: the reference
attributes are implemented by XML identifiers; sections 8.54.26 and 8.54.28: `FromID` and `ToID` are the XML
identifier of the source and target item) and.

1. **Reader.** The reader keeps an index of every XML identifier of the file with the first element that carries
   it, whether it maps the element or not. A reference whose value is the identifier of an unmapped element is an
   unresolved reference with the new reason `targetNotModelled`, and the record names the element (`targetElement`),
   its kind (`targetKind`: `dexpiClass`, `connectionPoint`, `graphics`, `outOfScope` or `proteus`) and, when the
   class tables identify it, its DEXPI class (`targetDexpiClass`). `notFound` is kept for a value that matches no
   identifier of the file (an empty value always) and, for `FromID` and `ToID`, no tag-form reference. The XML
   identifier wins over the tag form. A `FromNode` or `ToNode` whose item is such an element gets the same reason.
   The knowledge graph schema (0.3.0) has the reason, the enumeration and the three optional properties.
2. **Rules.** DEXPI-CONF-021 (1.1.0) and DEXPI-CONF-022 (1.2.0) keep their message for `notFound` and give a
   message that names the target element for `targetNotModelled`. They apply the rule "as if the element were
   mapped": a reference to an element of a DEXPI class that the reader does not map is a gap of the analyser and
   gives no finding, unless it is a connection end of a class that DEXPI-CONF-028 would reject for
   `HAS_SOURCE_ITEM` or `HAS_TARGET_ITEM`. A reference to an element that is not a DEXPI object (drawing element,
   connection point `Node`, plain Proteus element, shape catalogue template) is reported with the same severity.
3. **Why not DEXPI-CONF-028.** That rule reads the endpoints of knowledge graph edges; an unmapped element has no
   node and the reference no edge, so the rule would need a second detection path on another layer. The
   consequence for the file is the same as for a dangling identifier (the relationship is lost), and keeping the
   case in DEXPI-CONF-021 and -022 keeps the finding identifiers of these findings (rule, file, location)
   unchanged.
4. **DEXPI-CONF-027.** That raw XML rule already resolves `FromID` and `ToID` against every element of the file.
   After this amendment the two rules agree that the element exists; DEXPI-CONF-027 is not changed.

## Amendment 5 (2026-10-13, brief 077): the drawn connection of a signal line is not judged by class

A later change, on the user's decision of 2026-10-13, justified by the DEXPI 1.3
specification: sections 8.54.26 and 8.54.28 define `Connection@FromID` and `@ToID` for a piping network segment
only, and sections 9.26.6 and 9.26.7 give a signal line its specified ends, the logical start and end (`Source`,
`Target`), typed `SignalConveyingFunctionSource` and `SignalConveyingFunctionTarget`, whose subclasses are listed
in sections 9.27 and 9.28 (DEXPI 1.4 sections 9.27.6, 9.27.7, 9.28 and 9.29).

1. **Drawn connection of a signal line.** The Proteus `<Connection>` of an `<InformationFlow>` is not defined by
   DEXPI. DEXPI-CONF-028 (2.2.0) skips `HAS_SOURCE_ITEM` and `HAS_TARGET_ITEM` edges whose source is a
   `SignalConveyingFunction`: nothing is allowed or forbidden at either end. DEXPI-CONF-022 (1.3.0) reports such a
   connection only when its identifier names nothing (`notFound`, including an empty value) or is an ambiguous tag
   form (`ambiguousTag`); an identifier of an existing element that the reader does not map (`targetNotModelled`:
   a drawing symbol, a `ProcessInstrument`, a connection point, an unmapped class) is not a finding.
2. **Piping network segments** are unchanged: their connection ends are checked against `range_includes`
   (DEXPI-CONF-028) and `targetNotModelled` is reported as in amendment 4 (DEXPI-CONF-022).
3. **Logical start and end.** DEXPI-CONF-028 checks the targets of `HAS_LOGICAL_START` and `HAS_LOGICAL_END`
   against the class tables (the type of `SignalConveyingFunction.Source` or `.Target` with its subclasses, both
   DEXPI versions accepted), not against `range_includes`, whose label `SignalOffPageConnector` covers both the
   flow-in and the flow-out kind. On files read by the analyser this changes nothing, because the reader types
   such an association only when the class tables allow its target (any other becomes `ASSOCIATED_WITH`).
4. **Superseded first version.** A first version of brief 077 checked the drawn connection against the logical-end
   classes plus the classes tied to them by location or fulfilling system. The user rejected it: the
   specification gives no basis for judging the class at a connection it does not define.
5. **DEXPI-CONF-021** (associations) is unchanged.

## Sources

- `ferranti2024`: sections 3.4 and 4.2, Table 7 (expressibility of constraint types in SHACL-Core and SPARQL).
- `shacl`, `sparql11-query`: considered as engines (option 3); not adopted.
- `oops-catalogue`: pitfall levels used as default severities (FR-RUL-012); the verbatim P38 to P40
  definitions are in `docs/sources.md`.
- `hogan2021`, `zaveri2016`, `seo2022`: metric and constraint patterns behind the category C rules.
- Brief §8.1, §9; requirements FR-RUL-001 to FR-RUL-012, FR-RUL-A1 to FR-RUL-E2, FR-CFG-001 to FR-CFG-006,
  FR-CLI-002, FR-REP-001 to FR-REP-008, NFR-DET-001, NFR-PERF-001.
- ADR-0003, ADR-0004, ADR-0005, ADR-0007, ADR-0008, ADR-0009; `docs/architecture.md` §3 to §6; handoffs 018
  and 020 (open items for the rule-catalogue author).
