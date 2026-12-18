# 0005. Postgres full-text search and keyset pagination

Status: accepted, 2026-12-18

## Search

`contents.search` is a generated `tsvector` column (title weighted above body)
with a GIN index, queried with `websearch_to_tsquery`, so users can type
`"consumer lag" -kafka`. Postgres keeps it up to date on every write.
Tags are a `text[]` with a GIN index, queried with `@>` (contains).

| Option | Trade-off |
|---|---|
| `ILIKE '%word%'` | Can't use a normal index (scans every row); no stemming ("scaling" won't match "scale"). |
| **Postgres full-text (chosen)** | Indexed, stems words, no extra system to run. Good to millions of rows. |
| Elasticsearch / OpenSearch | Better ranking, typo tolerance, facets, but another cluster to run and keep in sync. Worth it at large scale. |
| Vector search | Finds meaning, not words. That's DocuMind's job; it combines both ("hybrid search"). |

## Pagination

Lists are newest first and use **keyset (cursor) pagination**: the response
carries `next_cursor` (the last row's `created_at` and `id`), and the next query
asks for rows `WHERE (created_at, id) < (cursor)`. The index
`(space_id, created_at, id)` serves it directly.

| Option | Trade-off |
|---|---|
| `LIMIT/OFFSET` | Simple, and allows "jump to page 50", but the database still reads and discards every skipped row (page 1,000 is slow), and rows inserted meanwhile make items repeat or vanish between pages. |
| **Keyset (chosen)** | Every page costs the same; stable while data changes. Can't jump to an arbitrary page, which a feed or API client doesn't need. |

`id` is in the key as a tie-breaker, because two rows can share a timestamp.
