# Contributing

1. `uv sync`, then `.venv/bin/pre-commit install`.
2. Work on a branch: `feat/…`, `fix/…`, `docs/…`, `chore/…`. Use [Conventional Commits](https://www.conventionalcommits.org/).
3. Before opening a merge, make sure `make check` passes.
4. The author never approves their own work. Another person reviews every change.
5. Every new rule needs a catalogue entry with sources, plus a positive and a negative fixture.
6. Every new dependency needs an ADR and an entry in `docs/licenses.md`.

## Checks

`make check` runs lint, type checks and the tests (it fails when the schema cache is
missing, so that tests that need it cannot skip silently; `make check ALLOW_MISSING_XSD=1` allows it on
purpose).

## Repository map

| Path | What |
|---|---|
| `src/dexpi_kg/` | Library and command-line tool (`docs/architecture.md` lists the components) |
| `rules/catalogue.yaml` | Single source of truth for the analysis rules; `docs/rules/` is generated from it |
| `rules/causes.yaml` | Which evidence fields of each rule form the pattern of a cause of findings (decision record 0013) |
| `tests/` | Tests, fixtures and golden files; `tests/fixtures/public/` holds the public DEXPI examples |
| `vendor/dexpi/` | Vendored public DEXPI 2.0.1 files with their origin (`SOURCE.md`) |
| `scripts/` | Generators, the benchmark, the schema fetcher |
| `docs/` | Requirements, architecture, architecture decision records, research, sources, licences |

## Keys and secret files

The repository is public. Never commit a key, a password, a token or a local settings file.

- `.gitignore` leaves out the usual secret files, and the pre-commit hook (step 1) stops a commit
  that contains a key or such a file. The rules are in `.gitleaks.toml`.
- The `Secret scan` workflow scans every pushed branch and pull request.
- If a key does reach GitHub, revoke it first. Deleting the file or the commit is not enough.

## Automated reviews

Every pull request to `main` gets these checks; `check` (the CI workflow) must pass before a merge.

- **CI** (`.github/workflows/ci.yml`): lint, format, `mypy --strict`, the tests with coverage and
  pre-commit, as `make check` does locally.
- **CodeQL** (`.github/workflows/codeql.yml`): static analysis of the Python code and of the workflow
  files, on every pull request, on `main` and weekly. Alerts appear in the pull request's checks and
  under **Security > Code scanning**.
- **Dependabot** (`.github/dependabot.yml`): weekly pull requests that update the GitHub Actions and
  the Python dependencies in `uv.lock`, with minor and patch updates grouped, plus security updates
  as they come.

Whoever reviews a pull request follows [REVIEW.md](REVIEW.md).

Never report a vulnerability in an issue or a pull request; see [SECURITY.md](SECURITY.md).
