# Vendored DEXPI schema files

## dexpi-2.0.1/DEXPI_XML_Schema.xsd

- Origin: https://gitlab.com/dexpi/Specification, path `src/documentation/_static/DEXPI_XML_Schema.xsd`,
  tag `V2.0.1` (commit `eef0f0c6e8edfe84582e7a45d109c396bdc544f8`, 2026-09-30).
- Downloaded 2026-10-07. SHA-256 `0bd6568b7c52fd59ac4ef6d8547ab2b2aa890c009a3a1bfbc5d7cc18c53b36e6`.
- Role: the normative XSD of the "DEXPI XML" serialisation used by DEXPI 2.0 and 2.0.1
  (spec section 2.1 "DEXPI XML"). Root element `Model`.
- License: the file has no license header and the repository has no `LICENSE` file. The DEXPI
  Specification 2.0.1 PDF states: "This specification is provided by the DEXPI Initiative under the
  terms of the Creative Commons Attribution 4.0 International License (CC BY 4.0)." The schema is the
  published, downloadable schema of that specification (linked from spec section 2.1). Treated as CC BY 4.0
  by that statement. **Residual doubt:** no file-level statement. Accepted by the user at the Phase 1 gate (2026-10-07) with this caveat.

## Not vendored: Proteus XSD

The Proteus XSD (`ProteusPIDSchema 4.1.1 release candidate 1.xsd`, repo
https://github.com/ProteusXML/proteusxml) is **not** vendored: the repository has no license file
(GitHub reports no license; `LICENSE*` returns 404) and the XSD has no license header. It was
read and used for validation in a scratch area only. See `docs/research/dexpi-spec-digest.md`
section 1.4 for how to obtain it.

## Derived: the data files of the DEXPI XML 2.x reader

`scripts/derive_dexpi_xml_tables.py` derives two package data files from DEXPI 2.0.1 files (decision record 0003, amendment of 2026-12-19). Both are committed. The script checks the SHA-256 of every input and `--check` compares the committed files with a new derivation.

- `src/dexpi_kg/readers/dexpi_xml/data/DEXPI_XML_Schema_2_0_1.xsd`: `dexpi-2.0.1/DEXPI_XML_Schema.xsd` above, with its internal entities expanded and the document type declaration removed. Otherwise it is unchanged. The analyser's safe parser neither expands entities nor accepts a schema with a document type declaration.
- `src/dexpi_kg/readers/dexpi_xml/data/classes_2_0_1.json`: the classes (abstractness, supertypes, `rdl_uri`, properties) and the enumerations of the model files `Core.xml` and `Plant.xml` of the DEXPI Specification 2.0.1. These are published at `https://dexpi.org/specification/2.0.1/html/_static/`, with SHA-256 `7136f8440c08c8bf7759c4e9eb614b046cc3196f2f45695122629a2020e61e4a` (Core) and `0a5175535c1263464fee653c7b99f38eb810c15824f84155748eac165f50edbf` (Plant). Descriptions and examples are left out. The model files themselves are not vendored. Place them in `.cache/dexpi-2.0.1/` (git-ignored) to run the script.
- Licence: CC BY 4.0, © DEXPI e.V., as stated in the DEXPI Specification 2.0.1. The derived files keep it, and the JSON file names its source in `meta`.
