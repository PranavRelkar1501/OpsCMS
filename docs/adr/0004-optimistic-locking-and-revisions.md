# 0004. Optimistic locking and append-only revisions

Status: accepted, 2026-12-18

## Context

Two editors open the same runbook, both edit, both save. Without protection
the second save silently wipes the first: the "lost update" problem.

## Decision

Every content row has a `version`. Two layers protect it:

1. **The client sends the version it read** (`PATCH {"version": 3, ...}`).
   If the row has moved on, the API answers `409 Conflict` and the client
   reloads. This catches the human case: someone edited while you were typing.
2. **The database enforces it.** SQLAlchemy's `version_id_col` turns every
   UPDATE into `UPDATE ... WHERE id = ? AND version = ?`. If another request
   committed between our read and our write, zero rows match and the save
   fails instead of overwriting. This catches the race that layer 1 can't see
   (`test_concurrent_write_is_detected_by_the_database`; it fails if the
   mapping is removed).

Every save also appends a row to `content_revisions`, so the full history is
kept and any version can be inspected or restored.

## Options considered

| Option | Trade-off |
|---|---|
| Last write wins | Simple, loses data. |
| Pessimistic locking (`SELECT ... FOR UPDATE`, or "checked out" flags) | Blocks other writers; a lock held while someone is at lunch blocks everyone. Right for short, high-contention work like money transfers, wrong for documents. |
| **Optimistic (chosen)** | No locks held; conflicts are rare in a CMS, and when one happens the user is told instead of losing work. |
| Real-time co-editing (CRDT/OT, like Google Docs) | The best experience, far more complex. |

The same idea appears in HTTP as `ETag` + `If-Match`; a later version could
expose the version that way.
