# 0001. Record architecture decisions

- Status: accepted
- Date: 2026-10-07
- Deciders: the project author

## Context

The brief (§5.3, §10) requires that a newcomer can pick up the project from the repository alone.
Decisions must therefore be written down along with their reasons.

## Options considered

1. Decisions recorded only in the journal.
2. Lightweight Architecture Decision Records (Nygard format), one file per decision.

## Decision

Option 2. ADRs live in `docs/adr/NNNN-title.md` and use `0000-template.md`. The journal links to ADRs
but does not replace them.

## Consequences

Every significant choice (parser, KG data model, identifier policy, naming, DEXPI version support,
rule engine, visualisation library, output formats) gets its own ADR. Superseded ADRs stay in the
repository and are marked as superseded.

## Sources

- M. Nygard, "Documenting Architecture Decisions", 2011.
  https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions
