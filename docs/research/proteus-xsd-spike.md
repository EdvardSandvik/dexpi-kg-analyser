# Proteus XML schema spike: can lxml compile and use the schemas?

Date: 2026-10-08. Question from architecture decision record 0008: can `lxml.etree.XMLSchema` (libxml2) compile the Proteus XML schemas, and what does validation of the public examples show?

## Environment and sources

- Python 3.11.4, lxml 6.1.3, libxml2 2.14.6 (both the runtime and the compile-time version, `etree.LIBXML_VERSION` and `etree.LIBXML_COMPILED_VERSION`), macOS, one run each; timings are indicative, not a benchmark.
- Schemas fetched with `make xsd` (`scripts/fetch_proteus_xsd.py`) from `ProteusXML/proteusxml`, commit `d00e5b55f6720aa7b47501c61fd62675c4538a8d` (sources.md rows `proteus-41-xsd`, `proteus-411rc1-xsd`, `proteus-42-xsd`). SHA-256 values are in `scripts/proteus_xsd.lock.json`.
- Examples: the 35 files in `tests/fixtures/public/dexpi-1.3/` (DEXPI 1.3.1 training test cases). Reference: `tests/fixtures/public/dexpi-2.0.1/reference_pid.xml` with `vendor/dexpi/dexpi-2.0.1/DEXPI_XML_Schema.xsd`.
- The spike was run with a throw-away script, not committed. Core calls: `etree.XMLSchema(etree.parse(path))` and `schema.validate(etree.parse(example))`, reading `schema.error_log`.

## Results

### Compilation

| Schema | Lines | `xsd:include` or `xsd:import` | Compiles unchanged | Time |
|---|---|---|---|---|
| Proteus 4.1 | 2161 | none (one self-contained file) | yes | 0.020 s |
| Proteus 4.1.1 release candidate 1 | 2214 | none | **no** | 0.023 s to fail |
| Proteus 4.2 | 2232 | none | **no** | 0.023 s to fail |
| DEXPI 2.0.1 | not counted | not recorded | yes (also in ADR-0008) | n/a |

Both failures give the same message: `local complex type: The content model is not determinist., line 2078` (4.1.1, element `InformationFlow`, element starts at line 2077) and `line 2088` (4.2, `InformationFlow` starts at line 2087).

Cause: in 4.1.1 the base type `PlantItem` gained `<xsd:element ref="Symbol"/>` in its unbounded choice (line 1342 of the 4.1.1 file), and `InformationFlow` extends `PlantItem` with a second unbounded choice that also lists `Symbol`. XSD 1.0 requires a deterministic content model (the "unique particle attribution" rule), so the same element name in the base choice and in the extension is an error for libxml2. The 4.1 schema does not have `Symbol` in `PlantItem`, so it compiles. Other XSD 1.0 processors that enforce the same rule are expected to reject the file too (UNVERIFIED, not tried).

### Workaround that compiles

Removing the one `<xsd:element ref="Symbol"/>` line from the `InformationFlow` choice, in memory after parsing the cached file, makes both schemas compile (4.1.1 patched: 0.021 s; 4.2 patched: 0.024 s). The removal does not change the set of accepted documents: `Symbol` stays allowed through `PlantItem`, and the extension's `Symbol` was a duplicate. The cached file on disk stays byte-identical to upstream (the lock file still verifies it); the patch is applied to the parsed tree at load time.

### The 35 public examples

| Schema | Compile | Total errors | Files with errors | Time for 35 files |
|---|---|---|---|---|
| 4.1.1 release candidate 1, patched | ok | 0 | 0 | 0.048 s |
| 4.2, patched | ok | 35 | 35 | 0.049 s |
| 4.1 | ok | 38 | 35 | 0.052 s |
| 4.1.1 unpatched, 4.2 unpatched | fails to compile | not run | not run | n/a |

- Against 4.1.1 (patched): all 35 files validate with 0 errors. This confirms the statement in sources.md that the examples are 4.1.1 documents.
- Against 4.2: exactly one error per file, always `PlantInformation@SchemaVersion` value `4.1.1` against the fixed value `4.2` (line 3 of each file). Nothing else differs, so the 4.1.1 examples are otherwise valid 4.2 documents.
- Against 4.1: 35 errors are the same `SchemaVersion` fixed-value error (value `4.1.1`, fixed `4.1`). Three more appear: `C01V04-VER.EX01.xml` has `Element 'PolyLine': This element is not expected. Expected is ( Presentation )` at line 5317 (4.1.1 made `Presentation` optional in `DrawingBorder`); `I04V01-VER.EX01.xml` has `GenericAttribute@Type` and `@TypeURI` not allowed (line 8; both attributes were added in 4.1.1). Most common error kinds: `SCHEMAV_CVC_AU` (fixed value, 35 times), `SCHEMAV_CVC_COMPLEX_TYPE_3_2_1` (attribute not allowed, 2), `SCHEMAV_ELEMENT_CONTENT` (1).
- Per-file counts: 4.1 gives 1 error per file, except `C01V04-VER.EX01.xml` (2) and `I04V01-VER.EX01.xml` (3). 4.2 and 4.1.1 give the counts above.

### DEXPI 2.0.1 reference

`reference_pid.xml` validates against `DEXPI_XML_Schema.xsd` with 0 errors, 0.057 s including the parse (same result as in ADR-0008).

### Error log fields

Errors carry `line`, `message`, `type_name` and `path`, as recorded in ADR-0008. For fixed-value errors the line is the line of the element start tag (line 3 here).

## What follows for the reader

1. The 4.1.1 release candidate and 4.2 schemas cannot be used unmodified with lxml. The reader needs a loader that applies the one-line in-memory patch above (and fails to a finding, not a crash, if the patched compile still fails). Fetched file hashes stay verified; the patch is code, not a stored schema.
2. The schema version must be selected from `PlantInformation@SchemaVersion` before validating, and the file's own value must match the fixed value. A 4.1.1 document validated against 4.2 yields one spurious fixed-value error. Reporting a `SchemaVersion` mismatch as a distinct finding and then choosing the nearest schema is a reader design decision (see the handoff).
3. Performance is no concern for the examples (about 1.4 ms per file); the large-file figure in NFR-PERF-001 was not tested here.
4. XSD 1.0 only: no assertions or other XSD 1.1 features appear in the three Proteus files (the compile succeeded after the patch; UNVERIFIED beyond that).

## Reproduce

```
make sync
make xsd                      # downloads, scans and verifies into .cache/proteus-xsd/
.venv/bin/python - <<'PY'
from lxml import etree
doc = etree.parse(".cache/proteus-xsd/4.1.1/ProteusPIDSchema 4.1.1 release candidate 1.xsd")
try:
    etree.XMLSchema(doc)
except etree.XMLSchemaParseError as error:
    print(error)              # content model is not deterministic, line 2078
ns = {"x": "http://www.w3.org/2001/XMLSchema"}
for node in doc.xpath("//x:element[@name='InformationFlow']//x:element[@ref='Symbol']", namespaces=ns):
    node.getparent().remove(node)
etree.XMLSchema(doc)          # compiles
PY
```
