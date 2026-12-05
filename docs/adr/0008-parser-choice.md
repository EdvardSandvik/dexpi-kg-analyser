# 0008. Parser choice: own lxml reader with XSD diagnostics

- Status: accepted (Phase 2 gate approved by the user, 2026-10-08; reviews 025, 031)
- Date: 2026-10-07
- Deciders: the project author; user (answers to OQ-4, OQ-5 and OQ-7)

## Context

The analyser must read DEXPI 1.3.x and 1.4 now (Proteus XML, `SchemaVersion` 4.1, 4.1.1 and 4.2) and DEXPI 2.x
later, as a reader that coexists with the 1.x readers through the canonical model (requirements §10, answer to
OQ-4; FR-ING-006). The reader must:

- never crash on malformed input and report a finding instead (FR-ING-005, NFR-ROB-001);
- validate against the XSD that matches `SchemaVersion` (FR-ING-003) and still build a partial model (FR-ING-004);
- do its own reference resolution, because the XSD does not (FR-ING-007: `Connection@FromID`/`@ToID` are
  `xsd:string`, `FromNode`/`ToNode` are `positiveInteger`; Digest 2.3, 2.6, 3);
- record file, line, XPath and element ID for every element (FR-ING-008) and keep generic attributes losslessly
  (FR-ING-009);
- parse safely, with no entity or DTD resolution and no network access (FR-ING-010, NFR-SEC-001);
- handle files with tens of thousands of elements (NFR-PERF-001) deterministically (NFR-DET-001).

Constraints from the user's gate answers (requirements §10): no AGPL dependency (OQ-7), the Proteus XSD is not
vendored because it has no licence (OQ-5; Digest 1.4), the Python floor stays 3.11 (NFR-PORT-001).

Dependencies on other ADRs: ADR-0003 owns the reader architecture (registry, reader interface, profiles,
package layout; review 025 M4 made this ADR follow it), ADR-0004 the canonical model that readers produce,
ADR-0005 the element keys for elements without a DEXPI ID, ADR-0007 the provenance fields and the XPath syntax,
ADR-0009 §2 the reserved finding IDs. This ADR decides the parser, the parsing stages and safe parsing.

## Options considered

### A. pyDEXPI as a dependency (rejected)

Facts (from an unpublished pyDEXPI evaluation note; [pydexpi-gh], [pydexpi-pypi]):

- Licence AGPL-3.0; the README says any software based on pyDEXPI must be published under the same licence. The
  project is Apache-2.0 (NFR-LIC-001), and brief §5.4 requires asking the user before adopting a restrictive
  licence; the user answered no (OQ-7, defaults adopted at the Phase 1 gate).
- Supports DEXPI 1.3 only; open issue #6 asks for 2.0; no 1.4 (so it would not meet OQ-4 either).
- `requires-python >=3.12`, which would raise the project's floor from 3.11.
- No XSD validation found in the parser source (keyword search of three files, UNVERIFIED beyond that).
- Pydantic typing may reject input instead of reporting it (UNVERIFIED without running it).
- Heavy footprint for a parser: pandas and openpyxl.

Verdict: rejected on licence alone; the other points would each need work-arounds. pyDEXPI is not used even as an
oracle in this ADR; a dev-time cross-check outside the distributed package needs the user's agreement
(OQ-7 default) and is not planned.

### B. Own parser on `lxml`, XSD validation through `lxml.etree.XMLSchema` (chosen)

- `lxml` 6.1.3, BSD-3-Clause (PyPI metadata, 2026-10-07); wheels bundle libxml2 and libxslt (the bundled libxml2
  version in my test was 2.14.6).
- Safe parsing is a parser option: `XMLParser(resolve_entities=False, no_network=True, load_dtd=False,
  dtd_validation=False, huge_tree=False)`. The lxml FAQ states that entity expansion is disabled with
  `resolve_entities=False` and that libxml2 (since 2.7) imposes hard limits on documents ([lxml-faq]). I
  tested a three-level entity bomb with `resolve_entities=False`: the entity references stay unexpanded
  (no expansion of the payload). Note: the lxml 6.x changelog mentions a `resolve_entities="internal"` mode,
  so the option is set explicitly and not left to the default.
- XSD: `lxml.etree.XMLSchema` validates the already-parsed tree and its `error_log` entries carry `line`, `path`
  (an XPath-like path of the node) and a message. I compiled the vendored DEXPI 2.0.1 XSD and validated
  `reference_pid.xml` (valid, 0.03 s), and a bad document yielded `line=1 path=/Model` with the
  "attribute 'name' is required" message (test in a scratch venv, 2026-10-07). I have not compiled any Proteus
  XSD (the files are not in the repo; Digest 1.4): this is the first spike of Phase 3.
- Line numbers: with lxml 6.1.3 and libxml2 2.14.6, `sourceline` was correct beyond 65 535 lines (100 002 in my
  test, with and without `huge_tree`). This matters for files with tens of thousands of elements. The older
  16-bit limit is therefore not a concern for the pinned stack, but the lower bound of the dependency range
  must not go below a version that was tested (UNVERIFIED for older lxml).
- libxml2 implements XSD 1.0 only. The Proteus and DEXPI schemas are XSD 1.0 documents as far as I have read
  them (the 2.0.1 XSD compiled), UNVERIFIED for the Proteus XSDs until the spike.

### C. `xmlschema` for XSD validation (rejected as the validator)

- `xmlschema` 4.3.2, MIT; brings `elementpath` 5.1.4, MIT (PyPI metadata, 2026-10-07). Both are pure Python.
- Pro: errors carry a Python-level path and reason, lazy validation of large documents, no libxml2 quirks.
- Con: two more runtime dependencies for a capability `lxml` already has; slower on large files (not measured
  here; pure Python versus C, UNVERIFIED as a number); a second error-message vocabulary.
- Verdict: not adopted in v1. Revisit if the Proteus XSDs hit a libxml2 limitation in the Phase 3 spike
  (record it as a superseding ADR).

### D. Standard-library `xml.etree.ElementTree` with `defusedxml` (rejected)

- `defusedxml` 0.7.1, PSF licence (PyPI metadata); its README lists billion laughs, quadratic blowup and external
  entity attacks as the vectors it counters for the stdlib parsers ([defusedxml-pypi]).
- Pro: no compiled dependency; safe by construction.
- Con: `ElementTree` gives no line numbers on elements (so no FR-ING-008 provenance without a custom parser
  subclass), no XPath of a node (`getpath`), no XSD validation. We would need a second library for XSD anyway.
  `defusedxml.lxml` is the wrapper for lxml, not an alternative to it.
- Verdict: rejected; the missing line numbers and XSD support are decisive.

## Decision

Option B, proposed. Details:

### 1. Pipeline per file (stages are separate and ordered)

0. **Guards.** File size against the configured limit (NFR-ROB-002, provisional default 500 MB), file type
   (readable, regular file). A violation gives a `parse` finding and the file is skipped.
1. **Sniff.** `lxml.etree.iterparse(events=("start",))` over the first elements only: root tag and, for `PlantModel`,
   the `PlantInformation` attributes `SchemaVersion` and `ApplicationVersion`; for `Model` the `Import@source`
   hint (FR-ING-002, Digest 1.5). It stops after `PlantInformation` or after the root's first children. The
   sniff selects the reader and the XSD. Sniff failures are parse findings (the same classification as stage 2).
2. **Safe parse** of the whole file into an lxml tree (`etree.parse` with the safe `XMLParser` above,
   `recover=False`). Not-well-formed input (empty, truncated, invalid UTF-8, binary; FR-ING-005) raises
   `XMLSyntaxError` or `OSError`; both are caught at this boundary and converted into a `parse` finding
   with line and column from `error_log` and the reserved ID `parse` (ADR-0009 §2).
   No tree, no model; other files continue. A DOCTYPE with an internal subset or external id is not resolved
   and yields a `parse` finding of severity `minor` (the file is still processed): "DTD present and ignored".
3. **XSD validation** (diagnostic only). The tree from stage 2 is validated against the XSD selected by
   `SchemaVersion` (FR-ING-003). Violations are recorded as raw `XsdViolation(line, path, message, domain_code)`
   records on the reader result; the category-A rule FR-RUL-A1 (a) turns them into findings, so that all rule
   IDs, severities and sources stay in the catalogue. The number of violations kept per file is capped
   (configurable, provisional 1 000) with one summary record when exceeded. If the XSD is not available the
   reader emits one `xsd-unavailable` finding (reserved ID, ADR-0009 §2) naming the `SchemaVersion`, the stage is
   skipped, and the engine skips the `xsd` rule layer for the file (OQ-5, FR-ING-003).
4. **Mapping and reference resolution** (own code; not gated by stage 3). The mapper walks the tree
   iteratively (no recursion over document depth, so `RecursionError` cannot be triggered by nesting), builds
   canonical entities (ADR-0004) with provenance (file, `sourceline`, `tree.getpath(el)`, element ID; ADR-0007
   fixes the field names), then resolves references in a second pass over the completed ID table, because
   references can point forward: `FromID`/`ToID` first as XML ID, then as tag form; `FromNode`/`ToNode` into
   the target's `Node@ID`; `Association@ItemID` (FR-ING-007). Unresolved references become explicit
   "unresolved reference" objects, never exceptions.

   **Associations that reference by name** (review 025 m10). The Proteus `ItemReferenceGroup` (4.1.1 RC1 XSD
   L542 to 549, as quoted in review 025) makes `ItemID` optional and also allows `TagName`, `Name`, `ItemURI` and
   `PersistentIDIdentifier` with its context attribute; spec13 3.5 does not restrict associations to `ItemID`.
   The attribute names are as quoted in review 025 m10 and are re-checked against the XSD in the Phase 3 reader
   brief (UNVERIFIED here, since the Proteus XSDs are not in the repository). v1 decides:
   - `ItemID` present: resolved as an XML ID, as above; any other reference attribute on the same element is
     ignored for resolution (it stays visible through the element's provenance).
   - No `ItemID`, but one of the other forms: **not resolved** in v1. Tag names and names are not unique per file
     (digest 2.11), so a name match could link the wrong element silently. The mapper records an
     `UnresolvedReference` with `referenceAttribute` set to the attribute that was present (`TagName`, `Name`,
     `ItemURI` or `PersistentIDIdentifier`, in that order of preference if several are), `referenceValue` its
     verbatim value, and `unresolvedReason` = `unsupportedForm`.
   - No reference attribute at all: an `UnresolvedReference` with `referenceAttribute` `ItemID`, an empty
     `referenceValue` and `unresolvedReason` = `noReference`.
   The schema enumerations `referenceAttribute` and `unresolvedReason` carry these values. Each record is
   reported by the catalogue's unresolved-reference rule, so a by-name association is never silently dropped.
   Resolving by name is a later, opt-in extension (a new ADR), once the official examples show whether any tool
   writes such associations.

Why XSD validation is a separate, non-gating stage: the XSD cannot do the reference checks (FR-ING-007), and
FR-ING-004 requires a partial model from XSD-invalid files. The stages therefore overlap in what they report
(for instance a missing required attribute) only where the XSD and the mapper both notice, and the rule layer
de-duplicates by element and attribute (rule-catalogue concern, noted for kg-architect).
An XSD violation does not by itself make the mapper skip an element; the mapper skips an element only when it
cannot build an entity from it (missing tag-derived class, unusable ID), and then emits a skip finding.

No `recover=True` parse in v1: libxml2's recovery silently drops content, which would produce a model that looks
trustworthy but is not. If wanted later, it is an explicit opt-in (`--recover`, Could) whose findings are marked
`partial-recovery`.

### 2. Streaming

The mapper needs the full ID table (forward references), `getpath` and `sourceline` on live elements, so the
document is held as a tree. `iterparse` is used only for the sniff. This is a decision with a measurable trigger:
NFR-PERF-001 (50 000 elements, at most 120 s and 4 GB for the whole pipeline) is checked in the Phase 3 benchmark;
if the parse stage alone exceeds 1 GB peak memory for the 50 000-element synthetic file, a superseding ADR
moves the mapper to a two-pass `iterparse` design (pass 1: ID table; pass 2: build with element clearing).
I have not measured memory for a tree of this size (UNVERIFIED); the largest public example is 445 726 bytes
(C01V04-VER.EX01.xml). The depth guard (NFR-ROB-002) relies on libxml2's default depth limit (which is why
`huge_tree=False`), converted to a `parse` finding; the configured maximum depth is also checked during the
iterative walk.

### 3. Safe parsing summary (FR-ING-010, NFR-SEC-001)

- `XMLParser(resolve_entities=False, no_network=True, load_dtd=False, dtd_validation=False, huge_tree=False,
  remove_blank_text=False, remove_comments=False)` constructed in one function (`readers/xmlsafe.py`) that every
  reader must use; a unit test fails if any other `XMLParser(` or `etree.parse(` call appears under
  `src/dexpi_kg/` (lint-by-test).
- XSDs are loaded from local files only; the XSD parser also uses `no_network=True`. If the Proteus XSD has
  an `xsd:include` or `xsd:import` with a remote location this is reported by the spike (UNVERIFIED).
- Test fixtures: an XXE fixture (external entity pointing to a local file and a URL), a billion-laughs fixture,
  both hand-written (NFR-TEST-004); the test runs with sockets blocked and asserts no file read of the target
  and a `parse` finding.

### 4. XSD acquisition (OQ-5)

- The Proteus XSDs are not vendored (no licence, Digest 1.4, `docs/licenses.md`).
- `scripts/fetch_proteus_xsd.py` (stdlib `urllib` only) downloads the needed XSDs from the pinned ProteusXML
  commit (HEAD `d00e5b55f6720aa7b47501c61fd62675c4538a8d`, Digest 1.4 / [proteus-gh]) into a git-ignored cache
  directory (`.cache/dexpi-kg/xsd/`, default; overridable). It stores SHA-256 sums in a committed lock file
  `scripts/proteus_xsd.lock` (hashes are recorded at first fetch and verified on every later fetch) and prints the
  licence caveat. It is the only code that touches the network, it is run explicitly, never by `analyse`
  (NFR-SEC-001), and it is tested with a mocked opener.
- The analyser finds an XSD by `SchemaVersion` through, in order: config `xsd.paths.<SchemaVersion>`, the config
  `xsd.dir` / environment variable `DEXPI_KG_XSD_DIR`, the default cache directory. Files are matched by
  their `SchemaVersion` fixed attribute (read once with `iterparse`) rather than by file name, because the upstream
  file names contain spaces and "release candidate 1" ("ProteusPIDSchema 4.1.1 release candidate 1.xsd").
- The vendored DEXPI 2.0.1 XSD (`vendor/dexpi/dexpi-2.0.1/`) is the default for the future 2.x reader.
- Compiled `XMLSchema` objects are cached per process and per schema file; a multi-process run compiles once per worker.

### 5. Reader contract and code sharing across versions

The reader architecture is ADR-0003's and is not restated here (review 025 M4): the ordered `READERS` tuple
of `ReaderSpec` with `select()`, the interface `read(path, signature, context) -> ReadResult`, one
`ProteusProfile` per DEXPI version (with a per-`SchemaVersion` table inside it), and the package layout
`readers/{sniff, registry, base, xmlsafe, xsd}.py`, `readers/proteus/{core, profile, v1_3, v1_4}.py`,
`readers/dexpi_xml/stub.py` and, when the 2.x reader is written, `readers/common/`. This ADR fills in:

- `xmlsafe.py`: the safe parser factory, the sniff parser and the error classification of stages 1 and 2.
- `xsd.py`: the XSD locator of §4 and the validator of stage 3.
- `proteus/core.py`: the table-driven mapper of stage 4 (generic attributes, nozzles, piping networks,
  connections, instrumentation, reference resolution) for the whole Proteus family. The 1.3 to 1.4
  differences are those established by brief 018 (handoff 018, `docs/research/dexpi-class-tables.md`, checked
  in review 025 §2); `v1_4.py` encodes them as profile data and, only where data cannot, as hook overrides.
- `ReadResult` fields that come from the stages here: the reader findings (reserved IDs `parse`,
  `unsupported-version`, `xsd-unavailable`), the `XsdViolation` list of stage 3, and the raw-XML view for the
  `raw-xml` rule layer (ADR-0011 §3). Because the tree is held anyway (§2), the raw-XML view is the parsed tree
  plus the ID index built in stage 4; it is released once the file's category A rules have run.

### 6. Error handling at the file boundary

`readers.read_file()` wraps stages 0 to 4 in `try/except`:

- expected failures (`etree.LxmlError`, `OSError`, `UnicodeError`, `MemoryError`) map to specific `parse`
  findings;
- any other `Exception` becomes an `internal-error` finding (reserved ID, ADR-0009 §2) carrying the exception
  type and the file, without a traceback in the report (the traceback goes to the debug log); the file is skipped and
  the run continues (NFR-ROB-001);
- `KeyboardInterrupt` and `SystemExit` are never caught.
A Hypothesis mutation test (byte flips and truncations of the public fixtures) asserts the "no traceback"
property (NFR-ROB-001).

## Consequences

- One runtime dependency with a compiled component (`lxml`, BSD-3-Clause) enters the project. Wheels exist
  for Linux, macOS and Windows (not checked per platform here, UNVERIFIED); `mypy --strict` needs
  type stubs: `types-lxml` 2026.2.16 (Apache-2.0, PyPI metadata) is the proposed dev dependency (`lxml-stubs` 0.5.1,
  Apache classifier, is the older alternative).
- We write and maintain the Proteus mapping ourselves (spec chapters 3 to 9 of [spec13]); this is the main cost,
  paid once, with the profile design containing the 1.4 and 2.x cost.
- XSD validation works only after the user runs the fetch script or supplies the files; otherwise an
  `xsd-unavailable` finding appears for each file (FR-ING-003). CI downloads the XSDs with the script in a
  separate step, and tests that need them are skipped with a reason when absent (FR-ING-012).
- Memory is proportional to document size; the trigger above bounds the risk.
- The Phase 1 carry-over R4 (notebook-review rows 5 and 7: `Connection` as a segment-endpoint relation and
  `Association` via `ItemID`; [notebook-review]) is closed by brief 018. Stage 4 follows that answer:
  `<Connection>` gives the segment's source and target edges, and an association pair becomes one edge in the
  direction of the DEXPI attribute (ADR-0004 §3), using the association-type map of ADR-0003. The ADR stays
  proposed until the re-check of review 025.
- Revisit triggers: the Proteus XSD does not compile in libxml2 (then option C); the benchmark trigger in §2; a
  licence statement for the Proteus XSD (then vendor it and drop the fetch script, an update to OQ-5).

## Sources

- [pydexpi-gh], [pydexpi-pypi]: pyDEXPI repository and PyPI page (licence, versions, Python floor); summarised in
  an unpublished pyDEXPI evaluation note.
- [lxml-faq]: lxml FAQ, "Is lxml vulnerable to XML bombs?" and "How do I use lxml safely as a web service endpoint?",
  https://lxml.de/FAQ.html, accessed 2026-10-07. (Read through a summarising fetch tool; quotes should be
  re-checked when added to `docs/sources.md`.)
- [lxml-pypi]: PyPI `lxml` 6.1.3 metadata (BSD-3-Clause), https://pypi.org/project/lxml/, accessed 2026-10-07.
- [xmlschema-pypi], [elementpath-pypi]: PyPI metadata (MIT), accessed 2026-10-07.
- [defusedxml-pypi]: PyPI `defusedxml` 0.7.1 description (attack vectors; PSF licence), https://pypi.org/project/defusedxml/,
  accessed 2026-10-07.
- [proteus-gh], [spec13], [spec14], [notebook-review]: as in `docs/sources.md` and `docs/research/`.
- Review 025 (M4, m10, m14) and brief 026; handoff 018.
- Requirements: FR-ING-001 to FR-ING-013, FR-MOD-003, NFR-ROB-001, NFR-ROB-002, NFR-SEC-001, NFR-PERF-001,
  NFR-PORT-001, NFR-LIC-001, NFR-LIC-002, NFR-TEST-004; §8 (parse and internal findings); §10 OQ-4, OQ-5, OQ-7.
- Own measurements (scratch venv, lxml 6.1.3, libxml2 2.14.6, 2026-10-07): entity bomb with `resolve_entities=False`,
  `sourceline` beyond 65 535, XSD validation of the vendored DEXPI 2.0.1 XSD with `error_log` fields.

## Amendment 2026-10-08: Proteus schema compilation, the readers as built (brief 037)

This section records what the Phase 3 spike (brief 033, `docs/research/proteus-xsd-spike.md`) and the
reader implementation (brief 037) found. The decision above is not rewritten; where it differs, this
amendment applies.

1. **Compilation of the Proteus schemas.** The libxml2 validator behind `lxml.etree.XMLSchema`
   compiles the Proteus 4.1 schema unchanged. It does not compile the 4.1.1 release candidate 1
   schema or the 4.2 schema as published: the content model of `InformationFlow` is not
   deterministic, because `Symbol` is listed both in the base type `PlantItem` and in the extension
   (error "The content model is not determinist", lines 2078 and 2088). The option C trigger in
   "Revisit triggers" therefore did not fire: no second validator was adopted.
2. **The in-memory patch.** `readers/xsd.py` first compiles a schema as it is. When compilation
   fails, it removes the one `<xsd:element ref="Symbol"/>` inside the declaration of `InformationFlow`
   from the parsed tree, in memory, and compiles again. The set of accepted documents does not change,
   because `Symbol` stays allowed through `PlantItem`. The cached file on disk stays byte-identical to
   upstream, so the hash in `scripts/proteus_xsd.lock.json` still verifies it. The compiled schema is
   cached per process and per file (path, modification time and size) and records whether it was
   patched.
3. **Fallback to a finding.** If a schema is not in the cache, cannot be read, or still fails to
   compile after the patch, the reader emits one `xsd-unavailable` finding for the file (evidence:
   the declared `SchemaVersion` and a reason: `notFound`, `unreadable`, `compileFailed` or
   `validationFailed`), sets the schema result to `unavailable`, and goes on with stage 4. The
   reader status is not lowered by this finding.
4. **One schema per file.** A file is validated only against the schema of its declared
   `SchemaVersion`: 4.1 against the 4.1 schema, 4.1.1 against the 4.1.1 release candidate 1 schema,
   and both 4.2 and 4.2.0 against the 4.2 schema. A file that declares 4.2.0 therefore gets the
   fixed-value error of the 4.2 schema (known deviation KD-5), which the category A rules report. The
   reader does not try a second, "nearest" schema. Schema files are found by the `SchemaVersion` that
   they fix, as section 4 says; the search order is `xsd_paths`, `xsd_dir`, the environment variable
   `DEXPI_KG_XSD_DIR`, then the default cache `.cache/proteus-xsd/` (the directory that `make xsd`
   fills; section 4 named `.cache/dexpi-kg/xsd/`).
5. **Violation paths.** libxml2 omits the position `[1]` of an element that has no same-name
   sibling. The reader adds it, so that every `XsdViolation.path` has the canonical form of decision
   record 0007 (`/PlantModel[1]/PlantInformation[1]`).
6. **Error handling at the file boundary.** The reader result cannot carry the reserved identifier
   `internal-error`: `ReadResult` accepts only `parse`, `unsupported-version` and `xsd-unavailable`
   from a reader. An unexpected exception inside a reader therefore becomes a `parse` finding with the
   evidence `reason` = `internalError` and the exception type (no traceback in the report), the status
   is `failed`, and the run continues. `analyse()` turns that into an `internal-error`
   finding (stage `read`, exit code 3; brief 042, review 041 M1). A test asserts that no mutated fixture produces such a finding.
7. **Document type declarations.** A well-formed file with a document type declaration is still
   mapped. Entities stay unexpanded and nothing is opened. The reader adds one `parse` finding of
   severity `minor` (reason `documentTypeIgnored`) and the status is `partial`. The schema validator
   cannot run on a tree that holds unexpanded entity references; the reader catches that, emits an
   `xsd-unavailable` finding with the reason `validationFailed` and continues.
8. **Reader status.** `ok`: a model was built and no `parse` finding exists. `partial`: a model was
   built and at least one `parse` finding exists. `failed`: no model. `unsupported-version`: no reader
   accepts the file.
9. **Mapping coverage.** Every element of a file is counted in exactly one of four buckets: mapped,
   graphics, out of scope or unmapped. The graphics list comes from the Proteus schemas and is in
   `readers/proteus/graphics.py`. `ReadResult.mapping_coverage` holds the unmapped names only; the
   full report is `MappingCoverage` on the raw XML view (`ReadResult.raw_xml`).

## Amendment 2026-10-12: schema selection and validation for a patch level (brief 069)

- **Selection (stage 2 and 3).** The registry accepts a Proteus file when its `SchemaVersion` is a known
  value or a further patch level of one (the shared family function, decision record 0003, amendment of
  2026-10-12); `ProteusProfile.xsd_key_for` returns the fixed `SchemaVersion` of the schema to validate
  against (`4.2.1` and `4.2.0` use the 4.2 schema, `4.1.2` the 4.1 schema).
- **Validation.** The error of libxml2 for the fixed value of `PlantInformation@SchemaVersion` (domain code
  `SCHEMAV_CVC_AU`, message "... attribute 'SchemaVersion': The value '...' does not match the fixed value
  constraint ...") is dropped when the file's value is in the same family as the value the schema fixes.
  The drop happens before the violation limit is applied. Every other error, also another error on the same
  attribute, is kept.
- **Version note.** `ReadResult.version_note` is set for a patch level that is not itself a known value;
  it is a note on the file's entry in the report, not a finding.

## Amendment 2026-10-19: element lines from the file's text (brief 090)

- **Convention.** The line of an element (provenance, findings, schema validation errors) is the first line
  of its start tag, the line of its `<`. libxml2 reports the line of the `>` that closes the start tag; for a
  start tag over several lines that is its last line. The first line is where an editor's "go to line" should
  land, it is where the XML source view's highlighted range begins (decision record 0009, amendment "XML
  source page"), and it does not depend on how a writer wrapped the attributes.
- **Why not `sourceline`.** libxml2 keeps a node's line in 16 bits. From line 65 535 on it takes an element's
  line from its first child, else its next sibling, else its previous sibling, so the line is right, one too
  high (the usual case, which the correction of brief 078 handled), stuck at 65 535, or further off, depending on
  the element's neighbours (measured with lxml 6.1 and libxml2 2.14, briefs 089 and 090). The note in
  "Options considered" (B) that `sourceline` was correct beyond 65 535 lines held only for the measured file.
- **How.** After parsing (stage 2) the reader decodes the file's bytes once more and scans the text with the
  tokenizer of the XML source view, now in `dexpi_kg.readers.elementlines` (comments, CDATA sections,
  processing instructions, the document type declaration and `>` in attribute values); the *k*-th start tag is
  the *k*-th element of the tree. The lines are computed once per file and used by the mapper, the schema
  validation (by the XPath of each error) and the raw XML view of the category A rules. The safe parser
  settings are unchanged.
- **Check and fallback.** The numbers of elements must agree, every start tag must be closed, and below line
  65 535 the line of each start tag's `>` must equal `sourceline`. If the check fails, or the file cannot be
  read again or decoded, the lines are `xmlsafe.element_line` as before and the file's report entry carries a
  note (in `versionNote`, the entry's one note field).
- **Effect.** Only locations change, and only in files with a start tag over several lines or more than
  65 535 lines; no public example or fixture has either, so the public baseline and the golden files are
  unchanged. Cost: see handoff 090, task 4.
