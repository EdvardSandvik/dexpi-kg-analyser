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
