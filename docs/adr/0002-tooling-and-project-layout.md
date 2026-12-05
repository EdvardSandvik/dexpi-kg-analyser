# 0002. Tooling and project layout

- Status: accepted
- Date: 2026-10-07
- Deciders: the project author

## Context

The brief (§9) sets out Python 3.11+, a `src/` layout, a lockfile, ruff, `mypy --strict`, pytest with
coverage, pre-commit and CI.

## Options considered

- Package manager: **uv** or Poetry.
- Build backend: hatchling, setuptools or poetry-core.

## Decision

- `uv` with a committed `uv.lock`, and dev tools in a PEP 735 `[dependency-groups]` table. uv is fast,
  supports `uv sync --locked` in CI, and has an official GitHub Action.
- `hatchling` as the build backend. The package is `dexpi_kg`, under `src/`, with the console script
  `dexpi-kg`.
- ruff for linting and formatting (line length 100), `mypy --strict` on `src/dexpi_kg`, and pytest with
  `--cov-fail-under=90`.
- CI on GitHub Actions runs lint, format check, type check and tests. Nothing is pushed to a remote
  without the user's approval (brief §5.4).
- Runtime dependencies are deliberately empty in Phase 0. Each one is added through the ADR that
  justifies it (e.g. the parser ADR in Phase 2), and its license is recorded in `docs/licenses.md`.

## Consequences

Contributors need `uv`. Running `uv sync` sets up everything.

## Sources

- uv documentation: https://docs.astral.sh/uv/
- PEP 735 (dependency groups): https://peps.python.org/pep-0735/

## Addendum (2026-10-07): `uv run` and the local path

The local checkout path contains a `:` (`…/2026:27/…`). `uv run` rejects this with
`error: path segment contains separator ':'`, while `uv sync` and `uv lock` work. Locally, tools are
therefore called through `.venv/bin/` by the `Makefile` (`make check`) and by pre-commit. CI keeps
`uv run`, since the runner's path has no colon. If the repository is moved to a path without `:`,
`uv run` works as normal.
