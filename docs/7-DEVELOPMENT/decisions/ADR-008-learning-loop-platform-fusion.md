# ADR-008: Integrate learning loops into the existing notebook platform

- **Status**: Accepted
- **Date**: 2026-08
- **Related**: [ADR-001](ADR-001-surrealdb.md), [ADR-004](ADR-004-background-workers.md), [PDR-003](PDR-003-multi-user-learning-workspaces.md)

## Context

The local OpenBook rewrite proved a structured learning loop (map, topics, exams, mistakes, reinforcement, reflection), while Open Notebook already owns mature source ingestion, search, provider abstraction, async jobs, and the React workspace. Running both implementations created duplicate ports, data stores, model clients, and navigation shells.

## Decision

**Open Notebook remains the single platform; learning is an optional, notebook-scoped workflow implemented in the existing SurrealDB, FastAPI, worker, provider, and Next.js layers.** Notebook and Source remain the canonical knowledge containers. Long AI generation runs through the existing model provisioner and command system. The standalone rewrite remains only in Git history after parity and data verification.

## Alternatives considered

- Keep two applications linked by APIs — preserves code quickly but permanently duplicates auth, data, settings, operations, and user concepts.
- Continue the standalone rewrite — simpler locally, but discards mature ingestion, search, providers, transformations, podcasts, i18n, and upstream history.
- Embed the rewrite UI unchanged — fast visually, but creates a second state and API contract inside the React application.

## Consequences

- Learning records and APIs are scoped to Notebook and user ownership rather than a second KnowledgeBase model.
- React state, TanStack Query keys, i18n, and async job status become the only frontend contract.
- Porting requires deliberate adapters and tests, but final operation has one application, one port, and one source of truth.
