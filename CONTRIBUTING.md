# Contributing

1. `uv sync`, then `.venv/bin/pre-commit install`.
2. Work on a branch: `feat/…`, `fix/…`, `docs/…`, `chore/…`. Use [Conventional Commits](https://www.conventionalcommits.org/).
3. Before opening a merge, make sure `make check` passes.
4. The author never approves their own work. Another person reviews every change.
5. A rule that only one company or project wants belongs in a rule file (`docs/own-rules.md`), not in the catalogue. Every new catalogue rule needs a catalogue entry with sources, plus a positive and a negative fixture.
6. Every new dependency needs an ADR and an entry in `docs/licenses.md`.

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
