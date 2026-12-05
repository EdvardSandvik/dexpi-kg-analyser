# 0004. KG data model: typed canonical model, in-memory NetworkX multigraph, exporters to RDF and property graphs

- Status: accepted (Phase 2 gate approved by the user, 2026-10-08; reviews 025, 031)
- Date: 2026-10-07
- Deciders: the project author. User default at kick-off: an
  in-memory canonical graph with Turtle, GraphML and Neo4j exporters (requirements §3 item 3).

## Context

Brief §7.1 asks for a choice between RDF/OWL with SHACL, a labelled property graph, or an in-memory
canonical graph with exporters to both, and names the last as a reasonable default. The design must
satisfy:

- **One schema source** for classes, relationship types, properties and domain/range (FR-KG-001), from
  which the docs are generated (FR-KG-007).
- **Per-edge provenance and edge properties** (FR-KG-004, FR-KG-011, FR-MOD-007): every edge carries
  provenance, an `origin`, and some carry an order or a flag.
- **Parallel edges.** Two elements can be linked by several relationship types (for example a segment
  that both starts at a nozzle and is connected to it), so the graph is a multigraph.
- **Graph algorithms** for the rules: connected components and size distribution (FR-KG-009,
  FR-RUL-C2), degree (CQ-12), cycles in acyclic hierarchies (FR-RUL-C2), reachability along flow
  direction (FR-MOD-005, CQ-05).
- **Performance**: 50 000 elements built, analysed and exported in at most 120 s and 4 GB
  (NFR-PERF-001, provisional; OQ-2 default adopted).
- **No persistent database** (requirements §4); Neo4j is an export target only.
- **Licences**: Apache-2.0 project; no copyleft runtime dependency (NFR-LIC-002).
- **Notebook lessons** (notebook-review sections 2, 5): the prototype's edge taxonomy was a set of
  `*_containment` names, dropped association types and item order, drew arrows on undirected edges and
  mixed geometry-inferred edges with spec-defined ones under the same kind of name.

## Options considered

**A. Where the truth lives**

1. *RDF/OWL as the internal model* (an `rdflib` graph). Pro: standard semantics, SPARQL, SHACL. Con:
   per-edge provenance needs reification or named graphs inside the working model (literature §15 T2),
   so every rule query pays that cost; graph algorithms need a conversion anyway; property-graph exports
   need the reverse conversion. Hogan et al. (2021) §3.3.3 note that a property graph puts edge context
   directly on the edge.
2. *A labelled property graph as the internal model*, with no typed layer in between. Pro: edge
   properties are native. Con: readers would write untyped dictionaries straight into the graph, which
   moves format details into the KG and gives `mypy --strict` nothing to check.
3. *Two layers: a typed canonical model, then an in-memory property multigraph built from it by
   the schema, with RDF and property-graph exporters* (the user's default).

**B. Canonical-model types**: stdlib `dataclasses` (frozen, slotted); Pydantic models; `attrs`.
Pydantic validates on construction, which conflicts with "keep invalid data and report it"
(FR-ING-004, NFR-ROB-001), and adds a dependency; `attrs` adds a dependency for little gain over
dataclasses on Python 3.11.

**C. Graph library for the in-memory KG**

| Criterion | NetworkX `MultiDiGraph` | rustworkx `PyDiGraph(multigraph=True)` | Own adjacency dicts |
|---|---|---|---|
| Licence | BSD-3-Clause (package metadata, v3.6.1) | Apache-2.0 (package metadata, v0.18.1) | n/a |
| Node keys | any hashable, so the IRI string is the key | integer indices; an IRI-to-index map must be kept | IRI |
| Algorithms needed | all built in (weakly connected components, degree, simple cycles, descendants) | most built in, faster | must be written and tested |
| GraphML | read and write built in | own writer needed (ADR-0009 hand-writes it anyway) | own writer |
| Python floor | 3.6.x supports Python 3.11; 3.7 needs 3.12 (ADR-0009, PyPI metadata) | supports 3.11 | n/a |
| Measured build of a synthetic KG of 50 000 items (155 001 nodes, 242 500 edges, provenance objects on all) | 4.5 s build, 0.47 s components and degree, 432 MB peak RSS | 4.1 s build, 0.07 s components and degree, 335 MB peak RSS | not measured |

The measurement was a scratch benchmark by the author on 2026-10-07 (Intel i7-6700HQ, 16 GB, Python
3.11, outside the repository): IRI hashing dominates the build time in both libraries; NetworkX at
100 000 items took 9.7 s and 837 MB, so it scales linearly. Both are far inside NFR-PERF-001; the
benchmark that the requirement asks for (`make bench`, NFR-PERF-003) will replace these numbers.

## Decision

**Option A3 with B = frozen stdlib dataclasses and C = NetworkX behind a thin wrapper.**

1. **Canonical model** (`model/`): frozen, slotted dataclasses, one per KG class family, holding typed
   fields, an `ElementKey` (ADR-0005), an `ElementProvenance` (ADR-0007), the lossless generic
   attributes (FR-ING-009) and references as `Ref(target_key)` or `Unresolved(attribute, value,
   reason)` (FR-ING-007). No XML type appears in it (FR-MOD-001). The model can be dumped to canonical
   JSON for golden tests (FR-MOD-004).

2. **KG = a `KnowledgeGraph` wrapper around `networkx.MultiDiGraph`** (`kg/`):
   - node key = node IRI; node attributes: `label` (exactly one class name from the schema), the
     class's properties, and a reference to the shared provenance record;
   - edge key = edge IRI; edge attributes: `type` (one relationship type), `origin`, the type's
     properties, provenance;
   - an undirected relationship type (`directed: false` in the schema, e.g. `CONNECTED_TO`) is stored
     once, in a canonical orientation that carries no meaning; never as two opposite edges;
   - the builder is the only writer. It checks every node label, edge type, property name, datatype,
     enumeration value and domain/range against `schema/kg_schema.yaml` and refuses (internal-error
     finding) to add anything undefined (FR-KG-001). The schema's `range_includes` lists are checked by
     the category C domain/range rule, not by the builder, so that a DEXPI-legal but unexpected target
     is reported, not dropped;
   - rules, exporters and the visualisation use only the wrapper's read API: `nodes(label)`,
     `edges(type)`, `out_edges`/`in_edges(iri, type)`, `properties(iri)`, `provenance(iri)`,
     `projection(name)` (a NetworkX view of a named schema projection), and `stats()`. ADR-0009's
     exporters and ADR-0010's visualisation take a sorted `GraphView` from it. NetworkX stays an implementation detail, so a switch
     to rustworkx (if `make bench` fails NFR-PERF-001) touches only `kg/`;
   - `stats()` (FR-KG-009) returns, per file and for the run: node and edge counts per label and
     type, the connected components of projection `processTopology` and their sizes, degree figures,
     and the class and relationship utilisation of the schema (review 025 Q18) as integer pairs
     `{used, defined}`: how many non-abstract schema classes and how many relationship types have at
     least one instance. The metric rules KG-STRUCT-007 and -008 report from the same figures, so the
     numbers are in the output even when those rules do not fire (FR-RUL-C3).

3. **What becomes a node, what an edge, what a property** (the schema file is normative; this is the
   policy behind it):
   - A DEXPI object that has identity in the source (a Proteus element that implements a DEXPI class,
     or a DEXPI XML `Object`) is a node. Pipes (`<CenterLine>`) and piping nodes (`<Node>`, except
     the owner node at index 0) are nodes too, because DEXPI defines them as classes (spec13 8.41,
     8.57) and 2.x gives them ids (digest 4 item 4); the prototype dropped both (notebook-review rows 6
     and 10).
   - **KG classes follow the serialisation structure, not the full DEXPI class tree.** There are 315
     classes in 1.3 (brief 018 tables); a KG class per DEXPI class would make the schema the size of the
     spec and depend on the optional `ComponentClass` (XSD L1364; FR-ING-013). The KG has one class per
     structural role (27 classes, 3 abstract), and keeps the concrete DEXPI class in `dexpiClass` and its
     RDL URI in `dexpiClassUri`. Where the tag is ambiguous and DEXPI distinguishes the role
     structurally, the reader uses the class table (e.g. a nested `<Equipment>` with class `Chamber`
     becomes a `Chamber`).
   - Abstract schema classes are DEXPI's own abstract classes (`ConceptualObject` from 1.4,
     `PipingNodeOwner`, `PipingNetworkSegmentItem`), used so that each relationship has one domain and
     one range class (OOPS! P19). Where DEXPI's type is a union that the schema does not model as a
     class (e.g. `SensingLocation`), the relationship has the nearest common class as range and lists
     the precise classes in `range_includes`.
   - A DEXPI reference or composition attribute is an edge type named after it (`HAS_NOZZLE` for
     `NozzleOwner.Nozzles`, `HAS_SOURCE_ITEM` for `PipingNetworkSegment.SourceItem`, ...). An
     `<Association>` pair that implements a known DEXPI reference attribute becomes **one** edge in the
     direction of the DEXPI attribute (owner to value), whichever side or sides of the pair the file
     contains, with `declaredBy` = `forward`, `inverse` or `both` (this answers CQ-25 and removes the
     prototype's opposite-direction duplicates, notebook-review row 7). Which `<Association>` implements
     which attribute, and which side of a pair is forward, is looked up in the association-type map of
     ADR-0003, keyed by (owner class, attribute name) and disambiguated by the target's class, because
     neither `Type` alone nor (owner class, `Type`) is unique (for example "is located in" implements
     20 attributes). Any other association is an `ASSOCIATED_WITH` edge per `<Association>`
     element, keeping its verbatim `associationType`.
   - Proteus serialisation devices that are not DEXPI classes (`<Connection>`, `<ConnectionPoints>`,
     `<GenericAttributes>`) are not nodes: a `<Connection>` becomes the segment's source and target
     edges, `ConnectionPoints@FlowIn/@FlowOut` become `HAS_NODE.flowRole`, generic attributes become
     the `genericAttributes` JSON property plus the typed properties the schema promotes (e.g.
     `tagName`, `flowDirection`).
   - Segment item order is kept twice, as data and as topology: `HAS_ITEM.order`/`HAS_PIPE.order`
     (CQ-19), and `CONNECTED_TO` between chain neighbours (DirectPipingConnection and Pipe, spec13 8.19,
     8.54.3), which replaces the prototype's star (notebook-review row 9).
   - Flow direction is a separate, directed type `FLOWS_TO`, emitted only where FR-MOD-005 evidence
     exists; `CONNECTED_TO` stays undirected. A connection without direction evidence is therefore
     visible as a `CONNECTED_TO` pair without `FLOWS_TO` ("direction unknown").
   - Broken references become `UnresolvedReference` nodes linked from the referencing element, so they
     are counted, reported and visible (FR-ING-007, CQ-15, CQ-26).

4. **Declared versus inferred edges stay separate at two levels** (notebook-review section 5 item 10).
   Each relationship type has a schema-level `basis` (`spec`, `interpretation`, `analyser`), and each
   edge an instance-level `origin` (`declared` or `inferred`, FR-KG-011). All 30 types of schema 0.1.0
   are declared; `FLOWS_TO` is the one `interpretation` type (the reading of segment start and end as
   flow direction, digest 2.7). Its edges have `origin: declared` and its type has `basis:
   interpretation` (accepted in review 025 Q10): the edges are a deterministic reading of what the file
   declares, not an inference, and the interpretation is recorded once, on the type. An inferred relationship (for example geometry-based connectivity,
   out of scope in v1, requirements §4) may only be added as a **new type** whose name starts with
   `INFERRED_`, whose `basis` is `heuristic`, whose edges have `origin: inferred` with
   `derivationMethod` and `confidence`, and which is off by default. A spec-defined type never carries
   inferred edges, so filtering by type or by `origin` gives the same answer.

5. **Relation to RDF/OWL and SHACL.** RDF is an export view, not the working model.
   - The schema file generates (Phase 3) an OWL vocabulary in the `dkg:` namespace (ADR-0005):
     `owl:Ontology` with `owl:versionInfo` (the KG schema version) and `dcterms:license` (OOPS! P38,
     P41; the ontology header's terms are fixed in ADR-0009 §5); each class an `owl:Class` with
     `rdfs:label`, a definition (`skos:definition`) and `rdfs:subClassOf`; each relationship type an
     `owl:ObjectProperty` with one `rdfs:domain` and one `rdfs:range` (P11, P19), undirected types
     also `owl:SymmetricProperty`; data properties as `owl:DatatypeProperty`, with `rdfs:domain` only
     when the property applies to one class. No `owl:inverseOf` is declared, because the KG never stores
     inverse edges (P05, P13 do not arise). DEXPI RDL URIs are values of `dkg:dexpiClassUri`; the
     export does not redefine or type with external terms (P40).
   - Per-edge provenance in RDF uses the reifier pattern of ADR-0007.
   - SHACL shapes can be generated from the same file (domain/range as `sh:class`, single-valued
     properties as `sh:maxCount 1`, enumerations as `sh:in`; SHACL §4) for users who validate the
     Turtle export in a triple store. This generator is a Could; the analyser itself checks the same
     constraints natively on the in-memory graph (rule categories C and D), in line with Hogan et al.
     §7.3.2 (validity as constraint violations rather than logical inconsistency).

6. **Exporter boundary.** Exporters receive `(GraphView, Schema, RunMetadata)` and nothing else: no
   canonical model, no XML, no configuration beyond their own options. They are pure functions of their
   input, iterate in IRI order and write only into the output directory (FR-EXP-001 to -007, NFR-DET-001).
   The formats, writers and file names are ADR-0009's. The Turtle writer's `rdf_view()` triple iterator
   (ADR-0009 §5) is also what the rule engine's RDF-view rules read (review 025 Q19).

7. **Dependency.** `networkx` becomes a runtime dependency (BSD-3-Clause), constrained so that a
   release supporting Python 3.11 resolves (`networkx>=3.4,<3.7` as of 2026-10-07; ADR-0009 notes that
   3.7 needs Python 3.12). The licence goes into `docs/licenses.md` with the dependency (NFR-LIC-002).

## Consequences

- Positive: rules get a fast, typed, simple property-graph API; RDF users get a standards-based export
  with a real ontology; Neo4j users get native edge properties. The schema file drives all three.
- Positive: the class count stays small and stable across DEXPI versions; new DEXPI subclasses need no
  schema change because they live in `dexpiClass`.
- Negative: queries by DEXPI subclass (for example "all valves", CQ-19) need the brief 018 class table
  to expand a superclass into `dexpiClass` values; the rule engine needs a helper for that. In RDF the
  same query needs the table or the RDL.
- Negative: the KG holds two connectivity types (`CONNECTED_TO`, `FLOWS_TO`) and an item order. This is
  deliberate redundancy (Hogan et al. §7.4.2 counts unnecessary redundancy against representational
  conciseness); each answers a different question and the schema says which.
- Negative: generic attribute values other than the promoted ones are reachable only through the JSON
  property in the property-graph exports; SPARQL users cannot filter on them without JSON functions.
  Promoting more attributes is a schema change (minor version).
- Risk: if `make bench` exceeds NFR-PERF-001, swap NetworkX for rustworkx inside `kg/` (measured 7x
  faster on components, 22 % less memory in the scratch benchmark).

## Sources

- Brief §7.1; requirements draft 4: FR-KG-001, -004, -009, -010, -011; FR-MOD-001, -004, -005, -006,
  -007; FR-ING-004, -007, -009, -013; FR-EXP-001 to -007; FR-RUL-C1, -C2; NFR-PERF-001, NFR-DET-001,
  NFR-LIC-002; §3, §4.
- `hogan2021` §3.3.2 (reification forms; "a reified edge does not assert the edge it reifies"), §3.3.3
  (named graphs, property graphs and RDF* as higher-arity options), §7.3.2, §7.4.2 (arXiv v6, read
  2026-10-07).
- `oops-catalogue` P05, P11, P13, P19, P38, P40, P41; `owl2-overview`; `shacl` §4; `rdf11-concepts`.
- RDF Schema 1.1 (new source, see handoff 020 "Sources to add"): §3.1 `rdfs:range`, §3.2 `rdfs:domain`
  ("one or more classes": several domains mean all of them, hence one domain per property).
- docs/research/notebook-review.md sections 2 (rows 6, 7, 9, 10), 5, 6.2; docs/research/dexpi-spec-digest.md
  2.4, 2.6 to 2.10, 4; brief 018 tables (`src/dexpi_kg/spec/`).
- NetworkX 3.6.1 and rustworkx 0.18.1 package metadata (`License-Expression`), read from the wheels
  installed in the author's scratch environment on 2026-10-07 (new sources, see handoff 020).
- Review 025 (M8 keying, Q10, Q18, Q19) and brief 026.
- ADR-0003, ADR-0005, ADR-0006, ADR-0007, ADR-0009, ADR-0010, ADR-0011.

## Amendment 2026-10-08: input faults and the builder as built (brief 038)

This section records decisions made when the knowledge graph builder was implemented
(`src/dexpi_kg/kg/`, brief 038). The decision above is not rewritten; where it differs, this
amendment applies.

1. **A fault in the input file is an input fault, never an analyser fault** (author decision
   of 2026-10-08, journal).
   - **Kept as written.** The builder keeps every value as it appears in the file. An enumeration
     value outside the schema enumeration (for example `Node@Type="foo"`, stored as `nodeType`
     `foo`) is not refused. The builder checks labels, types, property names and datatypes, not
     enumeration membership.
   - **Who reports it.** The rules report such values (DEXPI-CONF-001, DEXPI-CONF-018 and
     KG-STRUCT-014).
   - **No internal error.** No input file can cause an `internal-error` finding or exit code 3.
     Section 2 above ("refuses ... to add anything undefined") applies to analyser faults only.
2. **What still gives `internal-error`.** These are analyser faults, and the offending element is
   left out:
   - an undefined label, relationship type or property;
   - a value of the wrong datatype;
   - a node of an abstract class;
   - a composition or reference that names a key missing from the canonical model;
   - an IRI collision (decision record 0005, section 5).

   The tests require zero such findings on all public, synthetic and broken fixtures.
3. **Typed associations outside the main domain and range.** If a typed association's endpoints do
   not fit the relationship's main `domain` and `range`, the builder writes it as `ASSOCIATED_WITH`
   with its verbatim `associationType`. Section 2 calls this a domain or range violation. It can only
   come from the input, through the association lookup of decision record 0003's amendment. Writing
   it as `ASSOCIATED_WITH` keeps it visible without an internal error. The `range_includes` lists are
   still checked by the category C rule, not by the builder.
4. **Derivation details fixed in the builder:**
   - **`HAS_NODE.flowRole`** is `in` or `out` from the owner's `flow_in` and `flow_out` references.
     When both name the same node, the property is omitted; the conflict stays visible in the
     canonical model for the rules.
   - **`CONNECTED_TO`** is not written between a chain element and itself.
   - **`FLOWS_TO` for a dual-flow segment** (`DualFlow` true or `FlowDirection`
     `DualFlowPipingNetworkSegment`) gets two edges per connected pair, with `directionEvidence`
     `dualFlow`, whether or not the segment declares an end.
   - **`HAS_UNRESOLVED_REFERENCE`** starts at the entity that holds the reference: the holder of the
     association, the segment or signal line of a connection, or the owner of the `ConnectionPoints`
     for `FlowIn` and `FlowOut`.
   - **`displayName` of the `SourceDocument` node** is its `sourceFile`.
   - **Provenance of the `SourceDocument` node** is that of the file's root element.
5. **Projections.** `KnowledgeGraph.projection(name)` holds the projection's relationship types and
   only the nodes incident to at least one of them. A node with none of those edges is not part of
   the projection, so it is not a component of `processTopology` in `stats()`. Such nodes are found
   by competency questions CQ-01, CQ-10 and CQ-11.
6. **Graph statistics.** `stats()` returns:
   - node counts per label and edge counts per type;
   - the sizes of the `processTopology` components, largest first;
   - the maximum degree, the number of isolated nodes and the degree histogram, all over every
     relationship type with parallel edges counted;
   - the class and relationship utilisation `{used, defined}`. The defined count is the number of
     concrete classes, and the number of relationship types.
7. **Type information for NetworkX.** NetworkX ships no type stubs, and none are installed. The three
   modules that import it (`graph.py`, `builder.py`, `queries.py`) ignore the missing stubs for
   that one import only; the rest of the package
   stays under `mypy --strict`.


## Amendment 2026-10-09: measured benchmark (brief 045)

`make bench` (`scripts/bench.py`, NFR-PERF-001 to NFR-PERF-003) ran for the first time on the
reference machine: Intel Core i7-6700HQ at 2.60 GHz, 16 GB memory, macOS (Darwin 21.6.0), Python
3.11.4, with the Proteus schema available (the file is validated against it). The generator
(`scripts/gen_bench_plant.py`, seed 1) writes DEXPI 1.3 plants of 22 plant items per unit. Each stage
ran in a fresh process; peak memory is the peak resident memory up to the end of the stage.

| Plant items | Nodes | Edges | Read | Build | Export | Total | Peak memory |
|---|---|---|---|---|---|---|---|
| 50 000 | 72 722 | 134 065 | 7.1 s | 34.0 s | 63.7 s | 105.3 s | 1.98 GB |
| 100 000 | 145 452 | 268 166 | 13.9 s | 68.9 s | 127.8 s | 211.1 s | 3.33 GB |

- NFR-PERF-001 (at most 120 s and 4 GB for 50 000 items): met, with 15 s of margin. No rule runs yet,
  so the margin has to cover the rule engine of Phase 4. NetworkX stays; rustworkx is not needed now.
- NFR-PERF-002 (ratio at most 2.5): the ratio 100 000 / 50 000 is 2.01.
- The scratch benchmark of 2026-10-07 gave 4.5 s for the build of a 50 000 item graph. The build
  in the pipeline takes 34 s; it also checks every node and edge against the schema and mints the
  identifiers and provenance (not profiled, so the split is UNVERIFIED). The graph library is
  therefore not obviously the main cost of the pipeline, and the Turtle export
  alone takes about 35 s of the 64 s export (GraphML about 12 s, Neo4j about 10 s, building the sorted
  view about 3 s). Any later speed-up should start there, not with the graph library.
- Peak memory after the read stage is 0.49 GB, below the 1 GB trigger of decision record 0008
  (section 2), so the mapper keeps the tree design.

## Amendment 2026-10-10: build and export speed-up (brief 051)

After brief 047 the total at 50 000 plant items was 143.4 s (limit 120 s). Profiling the build with
the standard library `cProfile` showed that most of the build time was not the graph library: the
`Schema` lookups (`class_properties`, `relationship_properties`, `get_class`, `is_a`) scan tuples and
compare property definitions, about 32 million equality comparisons per run, once per node and edge.
The Turtle export spent its time in `escape_literal`, `compact` (prefix matching, repeated for the
same IRI) and the wrapping and unwrapping of subject and predicate terms; GraphML and Neo4j each
scanned all properties twice (column kinds, then writing) and the scan was repeated per format.

Changes, none of which changes an output byte (checked by comparing the complete output of the
unchanged and the changed code on six public examples, the synthetic complete plant and a 4 000 item
benchmark plant: identical hashes; golden files of the build and the three graph formats unchanged):
- `kg/schema_index.py`: memoised schema lookups, used by the builder and the conformance check;
- the node IRI of an element key is computed once per build, and the 130 bit identifier encodes only
  the 17 bytes of the digest it needs;
- Turtle: fast path in `escape_literal`, cached `compact`, and `serialise` reads the sorted subject
  groups directly instead of the term triples of `rdf_view` (which stays, for the rule engine);
- GraphML and Neo4j share one scan (`prepare_graph` in `export/common.py`), and GraphML escapes text
  with one `str.translate` pass.

Measured on the reference machine (build and export only, rules off, fresh process, 2026-10-10):

| Plant items | Build before | Build after | Export before | Export after |
|---|---|---|---|---|
| 50 000 | 33.4 s | 8.7 s | 62.2 s | 36.4 s |
| 100 000 | not measured | 18.1 s | not measured | 79.5 s |

The target of the brief (build and export together under 60 s at 50 000 items) is met with 45 s.
NetworkX stays; the profile does not point to the graph library, so rustworkx is not needed.

## Amendment 2026-10-10: cache lifetimes and a faster RDF view (brief 059)

Review 057 (the Phase 4 gate) measured 100.5 s at 50 000 plant items against the limit of 120 s, and
4.41 GB peak memory at 100 000 items. Two changes in the export layer, neither of which changes an
output byte (the complete output of the unchanged and the changed code is identical on 9 inputs, see
handoff 059):

- **Cache lifetimes.** The prepared graph that GraphML and Neo4j share (`prepare_graph`) is kept only
  inside `prepared_scope()`, a context variable that `write_outputs` opens for one call; outside a
  scope nothing is kept. `write_outputs` also calls `RdfViews.release()` when it is done, so that an
  `AnalysisResult` that a library user keeps no longer holds the subject groups of every graph. A
  second `write_outputs` on the same result builds the groups again. Tests:
  `test_write_outputs_releases_the_prepared_graphs_and_the_rdf_views` (a `weakref` to each prepared
  graph is dead after the call).
- **RDF view build.** The build of the subject groups allocates millions of tuples and strings and
  no reference cycles, so the cyclic garbage collector only rescanned the growing result. It is
  paused for the build and restored afterwards (also after an error). At 50 000 items the build of
  the subject groups alone fell from 9.6 s to 6.2 s in isolation (rules off, same process, same
  load). `value_term` also returns a plain string literal directly. Pausing the collector around the
  rule engine was tried and gave only 4 % at 25 000 items, so it was not kept.

Measured with `make bench` on the reference machine (2026-10-10, another process was running on the
same machine, so the figures vary by several seconds):

| Plant items | Read | Build | Rules | of which RDF view | Export | Total | Peak memory |
|---|---|---|---|---|---|---|---|
| 50 000 | 9.1 s | 12.3 s | 43.9 s | 10.0 s | 31.5 s | 97.7 s | 2.40 GB |
| 100 000 | 15.4 s | 20.2 s | 83.9 s | 19.9 s | 64.0 s | 184.4 s | 4.18 GB |

The ratio 100 000 / 50 000 is 1.89. The review's figures were 100.5 s, a rules stage of 54.3 s, a
shared RDF view of 14.5 s and 2.60 GB at 50 000 items, and 4.41 GB at 100 000 items. The largest
single cost left is the rule KG-STRUCT-019 (16.9 s of the 43.9 s at 50 000 items); it belongs to the
rule implementations and is reported to the rules engineer, not changed here. The peak memory at
100 000 items is still above 4 GB; NFR-PERF-001 applies the memory limit at 50 000 items only.
