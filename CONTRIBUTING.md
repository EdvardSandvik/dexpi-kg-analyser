# Contributing

1. `uv sync`, then `.venv/bin/pre-commit install`.
2. Work on a branch: `feat/…`, `fix/…`, `docs/…`, `chore/…`. Use [Conventional Commits](https://www.conventionalcommits.org/).
3. Before opening a merge, make sure `make check` passes.
4. The author never approves their own work. Another person reviews every change.
5. Every new rule needs a catalogue entry with sources, plus a positive and a negative fixture.
6. Every new dependency needs an ADR and an entry in `docs/licenses.md`.
