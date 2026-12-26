# Security policy

## Supported versions

Security fixes go into the latest release and the `main` branch only.

| Version          | Supported |
| ---------------- | --------- |
| 1.1.x (latest)   | yes       |
| older than 1.1.0 | no        |

## Reporting a vulnerability

Report it privately through GitHub's private vulnerability reporting: on the repository page, open
**Security**, then **Report a vulnerability**
(https://github.com/EdvardSandvik/dexpi-kg-analyser/security/advisories/new).

Do not open a public issue, pull request or discussion, and do not describe the problem in a public
comment. If you notice a possible vulnerability while reviewing a pull request, write only "possible
security issue, maintainer please check privately" and send the details through the private report.

Include the version or commit, the steps or a minimal input file that shows the problem, and what an
attacker gains. Use synthetic files only: do not send private or industrial P&IDs.

## Scope

The analyser is a local tool that reads DEXPI files which may come from someone else. In scope:

- **XML parsing of untrusted DEXPI files**: entity expansion, document type declarations, network or
  file access during parsing or schema validation, file size and depth limits, and crashes or hangs
  on malformed input (`src/dexpi_kg/readers/`, ADR 0008).
- **The local UI server** (`dexpi-kg serve`): the `Host` check, the session token, the same-origin
  rule, path traversal, the upload size limit and the Content-Security-Policy
  (`src/dexpi_kg/ui/`, ADR 0012).
- **Outputs that render file content into HTML** (`report.html`, `graph.html`, `drawing.html`,
  `view.html`): script injection through names, attributes or text taken from a file.
- **Writing outputs**: a file written outside the output folder, also through symbolic links.

Out of scope: running the tool on a machine an attacker already controls, and the third-party
libraries themselves (report those upstream; a vulnerable version range used here is in scope).

## What to expect

This is a one-maintainer research project, so handling is best effort:

- an acknowledgement within 7 days;
- an assessment, and a fix or a decision, within 30 days for a confirmed issue;
- a GitHub security advisory and a CHANGELOG entry under "Security" once a fix is released, with
  credit to the reporter if they want it.
