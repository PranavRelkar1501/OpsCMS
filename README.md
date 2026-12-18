# PVR CMS

A headless content management system: one place for the runbooks, design
records and incident reports of several projects
([AegisScale](https://github.com/PranavRelkar1501/AegisScale), DocuMind,
OpsAgent), served over a REST API with roles, an editorial workflow, full
history and full-text search.

```
             ┌──────────────── PVR CMS ────────────────┐
 browser /   │ FastAPI  ─▶  workflow rules  ─▶  SQLAlchemy │──▶ PostgreSQL 17
 DocuMind /  │ (JWT auth,   (who may read,      (async,    │    full-text search,
 OpsAgent ──▶│  validation)  edit, publish)    versioned) │    revisions
             └─────────────────────────────────────────┘
```

## Features

- **Spaces**: one per project, so one CMS serves several projects without mixing content.
- **Editorial workflow**: `draft → in_review → published → archived`; authors can't publish their own work, editors can.
- **Roles**: viewer, author, editor, admin. Anonymous users see published content only; a draft they can't see returns 404, not 403.
- **No lost updates**: optimistic locking with a version number, enforced by the database too.
- **Full history**: every save is a revision.
- **Search**: Postgres full-text search (stemmed, ranked by title first) and tag filters.
- **Keyset pagination**: every page costs the same, however deep.

Why each of these was built this way, and what the alternatives were: [docs/adr](docs/adr/README.md).

## Run it

Needs Docker with the Compose plugin.

```bash
cp .env.example .env                    # then change the secrets
docker compose up -d --build --wait     # db → migrate (one-shot) → api
docker compose exec -e CMS_ADMIN_PASSWORD='a-long-password' api \
    python -m cms.cli create-admin you@example.com
```

Open http://127.0.0.1:8001/docs, click **Authorize**, log in with that email
and password, and try the endpoints. Stop with `docker compose down`
(add `-v` to delete the data too).

## API

| Method | Path | Who |
|---|---|---|
| POST | `/api/v1/auth/token` | anyone (login) |
| GET | `/api/v1/users/me` | logged in |
| POST, GET | `/api/v1/users` | admin |
| POST | `/api/v1/spaces` | admin |
| GET | `/api/v1/spaces` | anyone |
| POST | `/api/v1/spaces/{space}/content` | author+ |
| GET | `/api/v1/spaces/{space}/content?q=&tag=&status=&cursor=&limit=` | anyone (sees what they may) |
| GET | `/api/v1/spaces/{space}/content/{slug}` | anyone (if visible) |
| PATCH | `/api/v1/spaces/{space}/content/{slug}` | own draft, or editor+; send `version` |
| POST | `/api/v1/spaces/{space}/content/{slug}/transitions` | per workflow |
| GET | `/api/v1/spaces/{space}/content/{slug}/revisions` | logged in, if visible |
| GET | `/healthz`, `/readyz` | liveness, readiness (DB check) |

## Develop

```bash
python3.12 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements-dev.txt
# .env with POSTGRES_PASSWORD=cms-dev-only matches the tests' default URL;
# otherwise export CMS_TEST_DATABASE_URL=postgresql+asyncpg://cms:<pw>@127.0.0.1:55432/cms_test
docker compose up -d --wait db
docker compose exec db createdb -U cms cms_test
.venv/bin/pytest                         # runs migrations down/up, then 34 tests
.venv/bin/ruff check . && .venv/bin/mypy # strict typing
```

Schema changes: edit `models.py`, then `alembic revision --autogenerate -m "..."`,
review the generated file, and commit it. CI runs `alembic check` to make sure
models and migrations never drift apart.

## Engineering

- Typed config with secrets as `SecretStr`; the app refuses to start without them.
- Hash-pinned dependencies (`scripts/lock.sh`), Dependabot.
- Multi-stage image, non-root user, read-only filesystem, all Linux capabilities dropped, memory limits, ports bound to 127.0.0.1.
- Migrations run as a separate one-shot job, not on API startup, so several API replicas can't race each other.
- CI: lint + format + strict mypy, tests against a real Postgres, migration drift check, image build with a non-root check.

## Limitations (honest list)

No refresh tokens or login rate limiting yet, no file uploads, no API keys
for services, no caching layer. These are the next steps.
