# Contributing

1. `uv sync`, then `.venv/bin/pre-commit install`.
2. Work on a branch: `feat/…`, `fix/…`, `docs/…`, `chore/…`. Use [Conventional Commits](https://www.conventionalcommits.org/).
3. Before opening a merge, make sure `make check` passes.
4. The author never approves their own work. Another person reviews every change.
5. Every new rule needs a catalogue entry with sources, plus a positive and a negative fixture.
6. Every new dependency needs an ADR and an entry in `docs/licenses.md`.

## Keys and secret files

The repository is public. Never commit a key, a password, a token or a local settings file.

- `.gitignore` leaves out the usual secret files, and the pre-commit hook (step 1) stops a commit
  that contains a key or such a file. The rules are in `.gitleaks.toml`.
- The `Secret scan` workflow scans every pushed branch and pull request.
- If a key does reach GitHub, revoke it first. Deleting the file or the commit is not enough.
