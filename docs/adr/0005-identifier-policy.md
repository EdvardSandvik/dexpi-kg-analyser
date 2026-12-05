# 0005. Identifier policy: one namespace, opaque deterministic instance IRIs, unversioned term IRIs

- Status: accepted (Phase 2 gate approved by the user, 2026-10-08; reviews 025, 031)
- Date: 2026-10-07
- Deciders: the project author; user (namespace registration, open)

## Context

Brief §7.2 asks for stable, opaque identifiers; DEXPI IDs and tag numbers as properties, not as the
sole identity; one base namespace; no version numbers or file extensions in IRIs; and deterministic
IDs, so that re-running on the same file gives the same graph. The requirements make this testable:

- FR-KG-002: two builds of a fixture, in different directories and with different `PYTHONHASHSEED`,
  give identical sorted IRI lists.
- FR-KG-003: one namespace prefix; no path segment that is a version (`^v\d+(\.\d+)*$`) or ends in a
  file extension; DEXPI ID and tag stored as properties; "a fixture with a tag change keeps the node
  IRI where the DEXPI ID is unchanged" (marked `[TBR]` until this ADR).
- FR-KG-008: identical DEXPI IDs in different files never share an IRI.
- FR-RUL-D3, CQ-24: identifier stability is itself checked.
- Journal, review 013 N10: reconcile "no versions in any IRI" with OBO FP-004 (versioned release IRIs).

Facts about DEXPI identifiers (digest 2.3, 4): `@ID` is `xsd:ID`, unique per file only; required on
plant items and `Node`, optional on `CenterLine`, absent on `ConnectionPoints`, `Connection`,
`Association` and `GenericAttribute`; written in tool-specific styles (readable composites such as
`Nozzle-3` in the official examples); the digest recommends treating the XML ID as provenance, not
identity. Tags (`TagName`) are optional and free strings (digest 2.11). 2.x objects have ids unique
per file (digest 4 item 1).

Literature: FAIR F1 asks for globally unique and persistent identifiers (`wilkinson2016`); Cool URIs
§4.5 asks for stable URIs without implementation-specific extensions (`cooluris`); OOPS! P36 flags file
extensions and P39 ambiguous namespaces (`oops-catalogue`); OBO FP-019 wants changed meaning to get a
new IRI, and FP-004 wants a version IRI for each released ontology artifact (`obo-principles`,
`obo-fp004`); Hogan et al. §3.2.1 recommend persistent-URL services for the persistence of HTTP IRIs
and show Wikidata's opaque `Q` identifiers with separate namespaces for entities and properties
(`hogan2021`). The literature notes (§14) record that opaque and hash-derived IDs are project choices,
not literature requirements.

## Options considered

**Base namespace**

1. `https://w3id.org/dexpi-kg/`: w3id.org is a permanent-identifier redirection service run by the
   W3C Permanent Identifier Community Group; a namespace is registered by a pull request to its
   GitHub repository (w3id.org, read 2026-10-07). Persistent HTTP IRIs (Hogan §3.2.1; Cool URIs §3,
   "be on the Web"). Registration is a publication outside the repository and needs the user's approval
   (brief §5.4).
2. A project domain the user owns. None is known.
3. `urn:dexpi-kg:...`. Needs no registration but cannot be dereferenced; Cool URIs §3 prefers HTTP URIs.
4. `http://example.org/...`. Reserved for documentation; not acceptable for a released tool.

**Instance identity (what is hashed)**

1. *Content hash of the file plus element path.* Any byte change, even whitespace, changes every IRI,
   so a tag edit would change all IRIs: FR-KG-003's tag-change criterion fails, and IRIs cannot be
   compared across revisions of a drawing.
2. *Absolute file path plus element key.* Breaks FR-KG-002 (different directories) and leaks local
   paths into outputs (NFR-DET-001).
3. *A document key independent of the content and of the absolute location, plus an element key that
   prefers the DEXPI ID.*
4. *The DEXPI ID alone.* Collides across files (FR-KG-008) and is the "sole identity" the brief forbids.
5. *Random UUIDs.* Not deterministic (FR-KG-002).

**Encoding of the opaque part**: UUIDv5 (SHA-1 based, 36 characters with hyphens); hex of SHA-256
(64 characters, or truncated); lower-case base32 of a truncated SHA-256 (RFC 4648 alphabet, 26
characters for 130 bits).

## Decision

**1. One base namespace, three sub-spaces, nothing else.**

| Use | IRI pattern | Example | Opaque? |
|---|---|---|---|
| Base namespace | `https://w3id.org/dexpi-kg/` | | |
| Schema terms (classes, relationship and data properties) | `{base}def/{TermName}` | `https://w3id.org/dexpi-kg/def/PipingNetworkSegment`, `.../def/hasNozzle` | no: term names follow ADR-0006 |
| Ontology IRI | `{base}def/` | | |
| Instances (nodes, edges, source documents, the dataset and build records) | `{base}id/{kind}{hash}` | `https://w3id.org/dexpi-kg/id/n4f7q2...` (27 characters after `id/`) | yes |

`kind` is one letter: `n` for any resource that is not a relationship, `e` for a relationship (the
edge IRI, which is also its RDF reifier, ADR-0007). It is structural, not domain meaning, and ensures
the local part starts with a letter. `hash` is the first 130 bits of a SHA-256 digest in the base32
alphabet of RFC 4648 §6 (26 characters), written in lower case (`a-z2-7`; the RFC treats base32 as
case-insensitive) and without padding (the RFC requires padding "unless the specification referring
to this document explicitly states otherwise"; this ADR states otherwise). No IRI the analyser mints has a
query, fragment, file extension or version segment, and none contains a DEXPI ID or tag.

The base IRI `https://w3id.org/dexpi-kg/` is **provisional until v1.0.0** (user decision of
2026-10-08, review 025 Q8): it is used as is in every pre-1.0 release, and whether to register
`dexpi-kg` at w3id.org (or to use another domain) is decided at Phase 7, before v1.0.0. Pre-1.0 users
must expect every IRI to change once if the namespace changes. Because of that, the namespace is a
single constant in `schema/kg_schema.yaml` (`base_namespace`), from which all IRIs derive.

Why term IRIs are not opaque: brief §7.3 requires RDF classes in UpperCamelCase and properties in
lowerCamelCase, which presupposes readable term local names; FR-KG-003's acceptance test checks
versions, extensions and the shared prefix, which readable term names pass. "Opaque" therefore applies
to instance IRIs, where it is needed to keep source identifiers out of identity. This interpretation
of FR-KG-003's "opaque path segments" is flagged for the reviewer and the requirements analyst.

**2. What "the same document" means.** A *document key* identifies a source document across runs:

- default: the input file's path **relative to the input root**, with `/` separators, Unicode NFC,
  case preserved, no leading `./`; the input root is the directory given on the command line, or, when
  a single file is given, that file's directory (so the key is the file name);
- override: `--document-key` on the CLI (single-file runs) or a path-to-key mapping in the API or the
  configuration, for users who rename or move a drawing between revisions;
- two inputs with the same key in one run are a usage error (exit code 2, FR-CLI-002), never a silent
  merge.

The same document key gives the same IRIs for all elements whose element key is unchanged, regardless
of directory, machine, Python hash seed, run date or file content elsewhere. The file's SHA-256 is
recorded as `SourceDocument.sourceSha256` (ADR-0007), so two revisions with one key are told apart by
provenance, not by identity. Consequence to document for users: the same file analysed once as
`plant/a.xml` (directory run on `.`) and once as `a.xml` (single-file run) gets different keys unless
`--document-key` is used.

**3. Element keys** (computed by the reader from the source, ADR-0003; never from Python object
identity, FR-MOD-003):

| Element | Element key |
|---|---|
| Element with an ID, first occurrence in document order | `id:` + ID (verbatim) |
| k-th further occurrence of a duplicated ID (k = 2, 3, ...) | `id:` + ID + `~` + k (`~` cannot occur in an `xsd:ID`, so no clash) |
| Element without an ID | key of the nearest ancestor that has a key, then `/` + tag + `[` + n + `]`, n = 1-based position among same-tag siblings; the root element is `/PlantModel[1]` (or `/Model[1]`) |
| 2.x object | `id:` + `Object@id` (same rule, so a 1.x and a 2.x file with one document key and preserved ids give equal IRIs) |
| Source document | the constant `document` |
| Unresolved reference | key of the referencing element + `@` + attribute name (+ `#` + k for the k-th item of a list) |
| Dataset, build and tool-agent records (RDF export, ADR-0007, ADR-0009 §5) | `dataset`, `build` and `agent`, hashed over the sorted document keys of the run |

Anchoring ID-less elements on the nearest identified ancestor keeps their keys stable when unrelated
parts of the file change. Reordering same-tag siblings without IDs changes their keys; this is
documented, not prevented.

**4. Node and edge IRIs.**

- Node: `hash = SHA-256( "dexpi-kg-id-1" US "node" US documentKey US elementKey )`, where US is
  U+001F and the input is UTF-8.
- Edge: `hash = SHA-256( "dexpi-kg-id-1" US "edge" US documentKey US type US sourceKey US targetKey
  [US discriminator] )`. For an undirected type the two keys are sorted first, so both orientations
  give one IRI. The discriminator is used only where two edges of one type can link the same pair: for
  `ASSOCIATED_WITH` it is the element key of the `<Association>` element. Association pairs merged into
  one edge (ADR-0004) have no discriminator, so the merged edge's IRI does not depend on which side
  was present. Any other two derivations of one (type, endpoints) are one edge by design (for example
  `CONNECTED_TO` between the same two items from two segments); which derivation's provenance the edge
  keeps is fixed in ADR-0007 §1 (the first in document order).
- `"dexpi-kg-id-1"` names the derivation scheme. It never appears in an IRI; a future change of the
  derivation that changes IRIs must change this string, bump the schema's major version and be
  recorded in a new ADR.

**5. Collisions.** 130 bits give a collision probability of about n^2 / 2^131 for n IRIs, about
4 x 10^-28 for a million. The builder still checks: a second, different key mapping to an existing IRI
is an internal-error finding naming both keys, and the second element is not merged into the first.
Distinct document keys make cross-file collisions as unlikely as within-file ones (FR-KG-008).

**6. DEXPI IDs and tags are properties.** The XML ID (or 2.x id) is `sourceElementId` on every node
and edge derived from an identified element (ADR-0007); tags and identifying numbers are typed
properties (`tagName`, `subTagName`, `lineNumber`, ...; each class names its `identifier_property` in
the schema). Neither is ever hashed alone or used as an IRI. A tag edit changes a property, not an IRI;
an ID edit changes the IRI (the element key is the ID), which is the intended behaviour, because the
source declares a different identity.

**7. Versions in IRIs (resolution of T-IRI, review 013 N10).**

- No instance IRI and no term IRI ever contains a version. The schema version, analyser version and
  DEXPI version are literals: `owl:versionInfo` on the ontology (KG schema version), `dkg:analyserVersion`
  on the tool agent and `dkg:dexpiVersion` on each source document (ADR-0007; the full metadata
  vocabulary is ADR-0009 §5, FR-EXP-005).
- v1 publishes no ontology release artifact, so it emits **no `owl:versionIRI`**. FP-004 applies to
  "each official release" of an ontology artifact (literature §6); if the project later publishes the
  vocabulary as a released artifact, its version IRI takes the form `{base}releases/{YYYY-MM-DD}/`
  (FP-004's preferred date form), a new ADR records it, and the FR-KG-003 checker gets exactly one
  exemption: IRIs under `{base}releases/`. Term IRIs stay unversioned (FP-019: a substantial change
  of meaning gets a new term, not a versioned one).

**8. The FR-KG-003 test, made well defined.**

- *The set checked* is every **minted** IRI: all node and edge IRIs of the in-memory KG, plus every IRI
  in the Turtle export that starts with the base namespace (subjects, predicates, objects). External
  IRIs (W3C vocabularies, DEXPI RDL URIs as values of `dkg:dexpiClassUri`, licence IRIs) are not
  minted and are excluded.
- *Single namespace*: every node and edge IRI starts with `{base}id/`, every schema term IRI with
  `{base}def/`, and no subject in the Turtle export lies outside `{base}` except the W3C-defined
  ontology header terms the exporter is allowed to describe (none in v1).
- *Segments*: the part after `{base}` is split at `/`; no whole segment matches
  `^v\d+(\.\d+)*$` (case-insensitive), none ends in `\.(xml|ttl|rdf|json|graphml|csv)` (case-
  insensitive), and every `id/` local part matches `^[ne][a-z2-7]{26}$`.
- *Property, not identity*: for every node derived from an identified element, `sourceElementId`
  equals the source ID and the IRI does not contain it.
- *Tag change*: fixture pair A and A' (same file name, A' differs only in one `TagName` value) gives
  equal node IRI sets; *ID change*: a pair differing in one `@ID` gives exactly one different node IRI
  plus the IRIs of the edges incident to it.

## Consequences

- Positive: IRIs are reproducible across machines and runs (FR-KG-002) and stable across revisions of
  a drawing for unchanged elements, which enables diffing two revisions by IRI (CQ-24).
- Positive: no source string (ID, tag, file name) appears in an IRI, so no escaping problems, no
  leaking of local paths, and no file extensions (OOPS! P36) even when IDs or file names contain them.
- Negative: IRIs are not human-readable; `displayName` (`rdfs:label`) and `sourceElementId` must be
  shown wherever an IRI is shown (viz, HTML report).
- Negative: the IRIs depend on the chosen input root unless `--document-key` is given; this must be
  documented in the user guide.
- Negative: if a tool re-generates all IDs on every export (allowed by `xsd:ID`), every IRI changes
  between revisions; that is a property of the source, recorded in provenance, not hidden.
- Open, by decision: the namespace stays provisional until v1.0.0; registration at w3id.org (a
  publication outside the repository) is decided at Phase 7.

## Sources

- Brief §7.2; requirements draft 4: FR-KG-002, -003, -008; FR-MOD-003; FR-RUL-D3; FR-CLI-002;
  NFR-DET-001; CQ-24; Journal (review 013 N10).
- docs/research/dexpi-spec-digest.md 2.3, 2.11, 4; the literature notes (unpublished) §2, §6 (T-IRI),
  §14, §15.
- `wilkinson2016` (F1); `cooluris` §3, §4.5; `oops-catalogue` P36, P39; `obo-fp004`; `obo-principles`
  (FP-019, summary only); `hogan2021` §3.2.1 (persistent identifiers, PURL services, Wikidata
  namespaces), read 2026-10-07.
- New sources (handoff 020, "Sources to add"): w3id.org home page (operator and registration
  procedure); RFC 4648 (base32 alphabet).
- Review 025 (Q8, m5, m14) and brief 026; user decision 6 of 2026-10-08 (journal).
- ADR-0003, ADR-0004, ADR-0006, ADR-0007, ADR-0009.
