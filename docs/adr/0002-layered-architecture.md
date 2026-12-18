# 0002. Layered architecture, not ports and adapters

Status: accepted, 2026-12-18

## Context

AegisScale uses ports and adapters (hexagonal architecture) because its core,
the forecasting and scaling policy, is real logic that must be tested without
Kafka or InfluxDB. A CMS is mostly data in and data out, and its database is
central to what it does.

## Decision

Three thin layers:

| Layer | Files | Knows about |
|---|---|---|
| HTTP | `api/*.py` | requests, status codes, schemas |
| Rules | `workflow.py` | who may read, edit, publish: pure functions, no I/O |
| Data | `models.py`, `db.py` | SQLAlchemy and Postgres |

The one piece of real business logic, the editorial workflow, is pulled out
into pure functions and unit-tested on its own (`tests/test_workflow.py`).

## Options considered

- **Full hexagonal (repository interfaces for every table):** rejected here.
  Abstracting the database away would hide the Postgres features this service
  depends on (full-text search, arrays, row versions) behind interfaces with
  only one implementation: ceremony with no benefit.
- **Everything in the route handlers:** rejected, because permission rules
  would be scattered across endpoints and could only be tested through HTTP.

## Consequences

Choosing a different architecture from AegisScale is deliberate: the shape
follows the problem. Interview line: "Hexagonal where the domain is rich and
infrastructure is swappable; layered where the database is the product."
