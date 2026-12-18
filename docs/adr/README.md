# Architecture Decision Records

Each record is one decision: the context, what was chosen, the options that
lost and why, and what it costs. Read them before an interview: every
"why did you…?" question is answered here.

| # | Decision |
|---|---|
| [0001](0001-one-postgres-server-database-per-service.md) | One Postgres server for the platform, one database per service |
| [0002](0002-layered-architecture.md) | Layered architecture, not ports and adapters |
| [0003](0003-jwt-auth-and-roles.md) | Short-lived JWTs, user reloaded on every request, four roles |
| [0004](0004-optimistic-locking-and-revisions.md) | Optimistic locking and append-only revisions |
| [0005](0005-search-and-pagination.md) | Postgres full-text search and keyset pagination |
