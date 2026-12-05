# 0007. Provenance on every node and edge: shared records in memory, flat properties in property-graph exports, IRI-identified reifiers in RDF

- Status: accepted (Phase 2 gate approved by the user, 2026-10-08; reviews 025, 031)
- Date: 2026-10-07
- Deciders: the project author

## Context

Brief §7.5: every node and edge records its source file, source element ID/XPath, DEXPI version,
analyser version and build timestamp. Brief §9: outputs are byte-identical for the same input and
configuration, except timestamps, which can be disabled. Requirements:

- FR-KG-004: all five items on every node and edge, in memory and after re-loading each export
  (Turtle, GraphML, Neo4j); per-edge provenance is required and the mechanism is this ADR's; the
  Turtle exporter targets RDF 1.1; the rule that flags avoidable reification (LIT-C22) must exempt the
  chosen mechanism.
- FR-ING-008: line number and XPath per parsed element. FR-MOD-007: inferred relationships carry a
  method and a confidence. FR-CLI-003 and NFR-DET-001: `--no-timestamp` gives byte-identical output.
  FR-EXP-005: licence and version metadata on every export. FR-RUL-E2 and CQ-14: provenance
  completeness is checked.

The tension (literature §15 T2, T3): a property graph carries edge properties natively, but plain RDF
has no place for statements about a triple. Zaveri et al. (2016) RC2 count reification among the
"prolix" features (`zaveri2016`); Hogan et al. §7.4.2 count "using reification **unnecessarily**"
against representational conciseness, and §3.3.2 to §3.3.3 list the options: RDF reification, n-ary
relations, singleton properties, named graphs, property graphs and RDF* (`hogan2021`, read
2026-10-07). RDF 1.2 Concepts, which adds triple terms and reifiers, was still a Candidate
Recommendation Snapshot dated 7 April 2026 when checked on 2026-10-07, and RDF 1.2 Turtle a Working
Draft of 14 September 2026 (W3C TR pages). PROV-O provides `prov:wasDerivedFrom`,
`prov:wasGeneratedBy`, `prov:wasAssociatedWith`, `prov:generatedAtTime` and the classes Entity,
Activity, Agent, but nothing for an XPath or a DEXPI version (literature §13.1, `prov-o`).

## Options considered

**In memory and in property-graph exports**

1. *Copy all fields onto every node and edge in memory.* Simple, but repeats four document-level
   strings on some 400 000 elements per 50 000-item drawing.
2. *Element-level fields on the element, document- and run-level fields in shared records, resolved by
   an accessor.* Same information, one copy of the shared fields.
3. *Flatten in GraphML and Neo4j* (all fields as properties on every node and edge) versus *normalise
   there too* (a document node and joins). GraphML and Neo4j CSV have no cheap join for edges, and
   FR-KG-004 wants the five items readable after re-loading each export.

**In RDF (Turtle, RDF 1.1)**

| Option | Per-edge XPath and origin? | In Turtle 1.1? | Cost | Literature |
|---|---|---|---|---|
| a. RDF reification (`rdf:Statement`, `rdf:subject`/`predicate`/`object`) on a node identified by the edge IRI, plus the asserted triple | yes | yes | 4 triples per edge, plus the provenance triples | RDF Schema 1.1 §5.3 vocabulary; Hogan §3.3.2 option 1; discouraged when unnecessary (Zaveri RC2, Hogan §7.4.2) |
| b. n-ary relation node per edge (W3C Note "Defining N-ary Relations", pattern 1), with or without the direct triple | yes | yes | as a, plus one qualified property per relationship type, or a two-hop graph shape instead of the direct triple | Hogan §3.3.2 option 2 |
| c. Singleton properties (one property IRI per edge) | yes | yes | one predicate per edge: the vocabulary becomes as large as the data and breaks the schema and naming checks | Hogan §3.3.2 option 3 |
| d. Named graph per edge (or per document) | per edge only with millions of graphs; per document gives no XPath per edge | no: needs TriG or N-Quads, while FR-EXP-001 asks for Turtle | | Hogan §3.3.3 (most flexible for grouping many edges under one context) |
| e. RDF 1.2 triple terms with a reifier (`s p o ~ e {| ... |}`) | yes | no: RDF 1.2 is not a Recommendation; FR-KG-004 fixes RDF 1.1 | 1 triple for the reifier link | RDF 1.2 Concepts (CR), Turtle 1.2 (WD) |
| f. Provenance on nodes only; edges inherit from their endpoints | no | yes | none | fails FR-KG-004 |

## Decision

**1. The fields.** Every node and every edge has:

| Field (schema property) | Content | Level | When absent |
|---|---|---|---|
| `sourceFile` | the input path relative to the input root, `/` separators (never an absolute path; NFR-DET-001) | document | never |
| `sourceElementId` | the verbatim `@ID` (or 2.x id) of the source element | element | when the source element has no ID |
| `sourceXpath` | canonical absolute XPath of the source element, or of the attribute (`.../Connection[1]/@FromID`) for edges derived from an attribute | element | never |
| `sourceLine` | start line of the source element | element | when the parser cannot give one |
| `dexpiVersion` | DEXPI version-family label from the reader profile: exactly `1.3` or `1.4` (schema enumeration `dexpiVersion`; ADR-0003). A future 2.x reader adds its label to the enumeration | document | never (`unknown` is not possible for a built element) |
| `analyserVersion` | the package version, from the installed distribution metadata | run | never |
| `buildTimestamp` | the run timestamp of section 2, `YYYY-MM-DDThh:mm:ssZ` | run | when timestamps are disabled |

`sourceXpath` and `sourceElementId` together are the brief's "source element ID/XPath" item; the
XPath is always present because some elements have no ID (digest 2.3). Supplementary fields:
`sourceElementType` (element name or 2.x object type) on elements; `sourceDocumentLink` (the IRI of
the element's `SourceDocument` node, a join key in property-graph exports and the PROV-O link in RDF)
on every node and edge; `sourceSha256` and `fileFormat` on the `SourceDocument` node;
`derivationMethod` and `confidence` on inferred edges (FR-MOD-007; `confidence` format in ADR-0009
§1 rule 2).

*Canonical XPath*: absolute location path from the document root, one step per element, each step
`name[n]` with n the 1-based position among same-name siblings, also when n = 1
(`/PlantModel[1]/Equipment[3]/Nozzle[1]`); an attribute adds a final `@Name` step. Proteus files have
no XML namespace (digest 2.1); for a namespaced format (2.x) each step uses the element's local name
and the namespace is recorded once on the `SourceDocument`. The predicate on every step makes the
string independent of the parser's own path format (ADR-0008 may compute it from `getpath()` and
normalise).

*Which source element an edge points to*: each relationship type states its `provenance_element` in
the schema (for example the `<Nozzle>` element for `HAS_NOZZLE`, the `FromID` attribute for
`HAS_SOURCE_ITEM`, the forward `<Association>` if present, else the inverse one, for merged
association edges, the segment element for `CONNECTED_TO` and `FLOWS_TO`).

*When several derivations give one edge* (review 025 m14): an edge IRI has no discriminator except for
`ASSOCIATED_WITH` (ADR-0005 §4), so two derivations of the same type between the same endpoints are one
edge. Example: two segments whose chains both contain the same pair give one `CONNECTED_TO` edge. The
edge keeps the provenance and the properties of the derivation whose provenance element comes **first
in document order** (the order of the mapper's walk, ADR-0008 stage 4); the later derivations add
nothing to the KG. This is deterministic and needs no tie-break, because no two elements share a
position in document order. The canonical model still holds every derivation, so a rule that needs
them all (for example a `FLOWS_TO` pair with conflicting `directionEvidence`) works on the model layer.

**2. Timestamps and determinism: the one rule** (review 025 M1). This section is the single statement
of the timestamp design; ADR-0009 §1 rule 5 and `docs/architecture.md` §5 refer to it.

- **One value, one name.** A run has exactly one timestamp, called `buildTimestamp` everywhere it is
  written. It is fixed once, before the first file is read, and shared by every element and output
  of the run. Format: UTC, second precision, `YYYY-MM-DDThh:mm:ssZ` (schema datatype `dateTime`).
- **Source of the value.** If the environment variable `SOURCE_DATE_EPOCH` is set, the value is that
  number of seconds since 1970-01-01T00:00:00Z; otherwise it is the system clock, truncated to whole
  seconds. The Reproducible Builds specification (rev. 1.1, read 2026-10-08) says build processes
  "MUST use this variable for embedded timestamps in place of the 'current' date and time", that the
  value "MUST be an ASCII representation of an integer with no fractional component", and that "If the
  value is malformed, the build process SHOULD exit with a non-zero error code". A malformed or
  negative value is therefore a configuration error (exit code 2, FR-CLI-002), not a silent fallback
  to the clock. `SOURCE_DATE_EPOCH` lets golden tests cover the timestamp-on path with a fixed value.
- **Where it is written** (the complete list; no output writes any other clock value):

  | Output | Where |
  |---|---|
  | In memory | `BuildInfo.build_timestamp`; `KnowledgeGraph.provenance(iri)` returns it as `buildTimestamp` |
  | GraphML (`kg.graphml`) | data key `buildTimestamp` on every node and edge, and once as graph-level data |
  | Neo4j (`neo4j/`) | column `buildTimestamp` in every node and relationship CSV file, and key `buildTimestamp` in `manifest.json` |
  | Turtle (`kg.ttl`) | once, as `prov:startedAtTime` of the build activity (section 5); the schema property `buildTimestamp` maps to this triple, not to a literal on every subject |
  | Findings JSON (`findings.json`) | top-level `buildTimestamp` (ADR-0009 §2) |
  | HTML report (`report.html`) | the header line, rendered from the same report object |
  | Visualisation (`graph.html`) | the metadata block of the embedded data (ADR-0010 §3) |
  | SARIF (`findings.sarif`) | not written in v1 |

- **`--no-timestamp`** (FR-CLI-003; TOML configuration `[output] timestamp = false`) removes the value
  from every place in the table: the key, column, triple or line is **absent**, not empty or null.
  GraphML then declares no `buildTimestamp` key and the Neo4j headers have no `buildTimestamp` column.
  `SOURCE_DATE_EPOCH` is then ignored. With timestamps disabled no output depends on the clock, so two
  runs on the same input and configuration are byte-identical (NFR-DET-001); with
  `SOURCE_DATE_EPOCH` set they are byte-identical too.
- The provenance completeness rule (FR-RUL-E2) and CQ-14 read the effective configuration and do not
  report a missing timestamp when timestamps are disabled. A rule that needs a reference time reads
  `buildTimestamp` and does nothing when it is absent (ADR-0011 §7).

No other field depends on the clock, the machine or the absolute path.

**3. In memory: shared records, one accessor.** A node or edge stores an `ElementProvenance(document,
element_id, xpath, line, element_type)` whose `document` is one shared `DocumentProvenance(source_file,
document_key, sha256, dexpi_version, file_format)` per input file; the run-level `BuildInfo(
analyser_version, build_timestamp, schema_version, config_hash)` is held once by the
`KnowledgeGraph`. `KnowledgeGraph.provenance(iri)` returns all seven fields for any node or edge. This
is option 2: the brief's "records" is satisfied by a typed reference per element, not by copies, and the
FR-KG-004 test is written against the accessor (mechanism-neutral, as the requirement says). Measured
cost in the scratch benchmark of ADR-0004: one small frozen object per element.

**4. GraphML and Neo4j: flat properties.** Every node and every edge carries all present fields as
properties named as in the table (option 3, flatten). Export-level metadata (licence, analyser version,
schema version, DEXPI source versions, timestamp if enabled) is also written once as GraphML graph data
and in the Neo4j manifest (FR-EXP-005; key names in ADR-0009). Flattening repeats strings, but it makes
each element self-describing for consumers that load only nodes or only relationships, and the
FR-KG-004 accessor after re-load is a property read.

**5. RDF: the edge IRI is a reifier (option a), asserted triple kept.**

```turtle
# node
id:n...  a dkg:Nozzle ;
    rdfs:label "N1"@en ;
    dkg:sourceDocumentLink id:n<doc> ;          # rdfs:subPropertyOf prov:wasDerivedFrom
    prov:wasGeneratedBy id:n<build> ;
    dkg:sourceElementId "Nozzle-3" ;
    dkg:sourceXpath "/PlantModel[1]/Equipment[2]/Nozzle[1]" ;
    dkg:sourceLine 41 .

# edge: the asserted triple ...
id:n<eq> dkg:hasNozzle id:n<nozzle> .
# ... and its reifier, identified by the edge IRI
id:e...  a rdf:Statement ;
    rdf:subject id:n<eq> ; rdf:predicate dkg:hasNozzle ; rdf:object id:n<nozzle> ;
    dkg:origin "declared" ;
    dkg:sourceDocumentLink id:n<doc> ;
    prov:wasGeneratedBy id:n<build> ;
    dkg:sourceXpath "/PlantModel[1]/Equipment[2]/Nozzle[1]" .

# once per export
id:n<doc>   a dkg:SourceDocument, prov:Entity ;
    dkg:sourceFile "a.xml" ; dkg:documentKey "a.xml" ; dkg:dexpiVersion "1.3" ; dkg:sourceSha256 "..." .
id:n<build> a prov:Activity ;
    prov:used id:n<doc> ;
    prov:wasAssociatedWith id:n<agent> ;
    prov:startedAtTime "2026-10-07T12:00:00Z"^^xsd:dateTime .   # omitted with --no-timestamp
id:n<agent> a prov:SoftwareAgent ;
    dcterms:title "dexpi-kg-analyser" ;
    dcterms:license <https://spdx.org/licenses/Apache-2.0> ;
    dkg:analyserVersion "0.3.0" .
```

The dataset resource and the ontology header that complete this block are specified once, in ADR-0009
§5 ("RDF metadata vocabulary").

- Element-level fields are literals on the node or reifier; document-level fields sit on the
  `SourceDocument` resource and run-level fields on the build activity and its agent, each linked from
  every node and reifier by one triple. Every element therefore reaches all five items in at most two
  hops, which is what the FR-KG-004 accessor does after re-loading the Turtle file. Repeating the four
  shared literals on every subject instead would add about four triples per element for no information
  (Hogan §7.4.2, conciseness).
- Why reification here is not "unnecessary" (Hogan §7.4.2, Zaveri RC2): RDF 1.1 Turtle has no other
  way to attach a per-edge XPath, origin and order to a triple (options b and c are reification under
  another name or worse; d is not Turtle; e is not RDF 1.1). The reifier has the minted edge IRI, not
  a blank node (no Zaveri IN4 issue, and the identity is stable), and the reified triple is also
  asserted, because "a reified edge does not assert the edge it reifies" (Hogan §3.3.2). SPARQL queries
  and the CQ tests use the direct triples and touch reifiers only for provenance.
- **Exemption for LIT-C22** (the avoidable-reification rule, KG-STRUCT-019 in the catalogue, ADR-0011): a reifier is sanctioned, and the
  rule must not fire, when its subject IRI is a minted edge IRI (`{base}id/e...`, ADR-0005), it has
  exactly one `rdf:subject`, `rdf:predicate` and `rdf:object`, and the triple it describes is asserted
  in the same graph. Any other `rdf:Statement`, and any reifier whose triple is not asserted, is
  reported.
- **Migration to RDF 1.2**: when RDF 1.2 becomes a Recommendation and the Turtle exporter is updated,
  the three `rdf:subject`/`rdf:predicate`/`rdf:object` triples are replaced by `id:e... rdf:reifies
  <<( s p o )>>`, written in Turtle 1.2 as `s p o ~ id:e... {| ... |}` (Turtle 1.2 WD). The edge IRI
  and all provenance triples stay the same, because the edge IRI already plays the role of an RDF 1.2
  reifier.
- An undirected relationship type is asserted once in stored orientation, with
  `owl:SymmetricProperty` declared on the property (ADR-0004), and has one reifier.

**6. PROV-O alignment** (literature §13.1): `dkg:sourceDocumentLink rdfs:subPropertyOf
prov:wasDerivedFrom`; `SourceDocument` is a `prov:Entity`; the build is a `prov:Activity` that
`prov:used` the documents and `prov:wasAssociatedWith` a `prov:SoftwareAgent` carrying
`dkg:analyserVersion`, its name (`dcterms:title`) and the tool licence (`dcterms:license`); the
dataset resource (`dcat:Dataset`, `prov:Entity`, FR-EXP-005) `prov:wasGeneratedBy` the build. The
timestamp is `prov:startedAtTime` on the activity, because the value is fixed at the start of the run.
The full metadata vocabulary (which term carries which version and licence) is ADR-0009 §5. `sourceXpath`, `sourceElementId`,
`sourceLine` and `dexpiVersion` are project properties; PROV-O has no terms for them.

## Consequences

- Positive: FR-KG-004 holds with one accessor contract across memory, GraphML, Neo4j and Turtle, and
  the FR-KG-004 test can be written once per format.
- Positive: RDF users get standard PROV-O and RDF reification vocabulary, a stable per-edge IRI and a
  one-step migration to RDF 1.2 reifiers.
- Positive: deterministic output with timestamps disabled; `SOURCE_DATE_EPOCH` gives deterministic
  output with a fixed timestamp, which golden tests can use to cover the timestamp code path.
- Negative: when several derivations collapse into one edge, the KG keeps only the first one's
  provenance (section 1); the others are reachable only through the canonical model.
- Negative: the Turtle file has about five extra triples per edge (four for the reifier and its type,
  plus provenance); for a 50 000-item drawing with about 250 000 edges that is over a million triples
  more. Acceptable for an export; a later option could write provenance-free Turtle on request.
- Negative: GraphML and Neo4j files repeat the document- and run-level strings on every element.
- Negative: the category C reification rule needs the exemption above; the rules author must
  implement it exactly as stated.
- Open: the exporter (ADR-0009) is hand-written; it must emit `rdf:Statement` reifiers and the PROV-O
  header as shown, and the Turtle golden files fix the layout.

## Sources

- Brief §7.5, §9; requirements draft 4: FR-KG-004, FR-ING-008, FR-MOD-007, FR-CLI-003, FR-EXP-001,
  FR-EXP-005, FR-RUL-E2, NFR-DET-001, CQ-03, CQ-14, CQ-21, CQ-27; the literature notes (unpublished) §1.1, §1.2,
  §5, §8, §13.1, §15 (T2, T3), §16 (LIT-C22, LIT-E01 to LIT-E03).
- `hogan2021` §3.3.2, §3.3.3, §7.4.2 (arXiv v6, read 2026-10-07); `zaveri2016` (RC2, IN4); `prov-o`;
  `rdf11-concepts`; `rdf12-concepts` (status re-checked 2026-10-07: Candidate Recommendation Snapshot,
  7 April 2026); `dcat3`.
- New sources (handoff 020, "Sources to add"): RDF Schema 1.1 §5.3 (reification vocabulary); RDF 1.2
  Turtle (Working Draft, 14 September 2026; reifier and annotation syntax); W3C Note "Defining N-ary
  Relations on the Semantic Web" (2006); Reproducible Builds, `SOURCE_DATE_EPOCH` specification
  rev. 1.1 (re-read 2026-10-08 for section 2: the MUST on embedded timestamps, the integer format and
  the SHOULD on malformed values; https://reproducible-builds.org/specs/source-date-epoch/).
- Review 025 (M1, M2, m5, m14) and brief 026: the timestamp rule, the version label, the metadata
  vocabulary and the collapsed-derivation rule.
- docs/research/dexpi-spec-digest.md 2.1, 2.3; ADR-0003, ADR-0004, ADR-0005, ADR-0008, ADR-0009.
