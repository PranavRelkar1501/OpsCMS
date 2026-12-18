# 0001. One Postgres server for the platform, one database per service

Status: accepted, 2026-12-18

## Context

Three projects need storage: this CMS (users, content), DocuMind (document
chunks and embeddings) and OpsAgent (investigation records). The goal was "one
CMS for all projects instead of separate databases everywhere". Running three
database servers on a 3.6 GB laptop is also wasteful.

## Decision

- The CMS is the single home for **content** across projects. Each project
  gets a **space** (`aegisscale`, `documind`, `opsagent`): runbooks, ADRs and
  incident reports live here, and other services read and write them through
  the CMS's HTTP API.
- When the projects run together, they share **one Postgres server** but each
  service has **its own database and its own database user**. No service reads
  another's tables.

## Options considered

| Option | Why not (or why) |
|---|---|
| One shared database, every service reading every table | Rejected. Tables become a hidden contract: renaming a CMS column breaks DocuMind at runtime, with no API version to warn anyone. Classic "shared database" anti-pattern. |
| A server per service | Cleanest isolation, but 3× the memory and ops work for a portfolio on one laptop. Easy to move to later because the databases are already separate. |
| **One server, a database per service (chosen)** | Services stay decoupled (they talk over APIs), while ops stays as simple as one server. |
| Schemas instead of databases | Also fine; databases give stronger separation (separate users, separate backups) for the same effort. |

AegisScale keeps InfluxDB for its metrics: time-series at one point per second
is what InfluxDB is built for, and moving it would gain nothing.

## Consequences

- A heavy query in one service can slow the others (shared CPU, memory, disk).
  In production you'd move busy services to their own servers; the code doesn't
  change, only the connection string.
- Cross-service data goes through APIs, so it's slower than a SQL JOIN, but
  each service can change its own schema freely.
