# PDR-003: Multi-user learning workspaces replace single-password access

- **Status**: Accepted
- **Date**: 2026-08
- **Related**: [PDR-001](PDR-001-single-user-first.md), [ADR-008](ADR-008-learning-loop-platform-fusion.md)

## Context

The fused product is used as a managed learning workspace: administrators create accounts, learners own notebooks and learning records, and assessments must not leak answers or another learner's data. The previous deployment-wide bearer password cannot express ownership, revocation, first-login password changes, or administrator roles.

## Decision

**The product adopts local multi-user accounts with administrator-managed enrollment, server-side revocable sessions, mandatory ownership scoping, and no public registration.** Existing single-password deployments receive an explicit migration path to an initial administrator. Credentials and provider configuration remain server-side and secret-safe.

## Alternatives considered

- Retain one shared password — incompatible with learner privacy, per-user progress, revocation, and grading security.
- Add ownership fields without real identities — creates unverifiable tenant boundaries.
- Delegate immediately to an external identity provider — adds a cloud/deployment dependency before local accounts are proven.

## Consequences

- Every user-owned query, relationship, job, file, and cache key must carry or derive an owner scope.
- Authentication and authorization become security-critical and require migration, negative tests, and audit-friendly logs.
- Local self-hosting remains supported, but setup now includes creating the first administrator.
