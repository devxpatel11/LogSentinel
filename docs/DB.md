# Database design (B2)

PostgreSQL (pgvector image) via SQLAlchemy 2.0 models in `app/db/models.py`, versioned with
Alembic migrations in `migrations/versions/`. Every timestamp is `TIMESTAMPTZ` (UTC).

## Entity-relationship diagram

```mermaid
erDiagram
    api_keys ||--o{ sources : "owns"
    sources  ||--o{ log_events : "sends"
    api_keys {
        int id PK
        varchar(100) name
        varchar(64) key_hash UK "SHA-256 hex; raw key never stored"
        timestamptz created_at
        timestamptz revoked_at "NULL = active"
    }
    sources {
        int id PK
        varchar(200) name
        int api_key_id FK
    }
    log_events {
        bigint id PK
        int source_id FK
        timestamptz ts "event time from the client"
        varchar(8192) raw_line
        varchar(160) idempotency_key "batch key + ':' + position"
        timestamptz received_at "server time"
    }
    templates {
        int id PK
        text text
        timestamptz first_seen
    }
    llm_calls {
        bigint id PK
        varchar(20) role
        varchar(100) model
        int prompt_tokens
        int completion_tokens
        int latency_ms
        bool ok
        timestamptz created_at
    }
```

## Keys, constraints and indexes (one sentence each)

| Object | Why |
|------|------|
| `api_keys.key_hash` UNIQUE | Every request looks up its key by hash; uniqueness also makes the lookup an index scan. |
| `api_keys.revoked_at` nullable | A revoked key keeps its row (audit trail) but is rejected; NULL means active. |
| `sources` UNIQUE `(api_key_id, name)` | One key's source name maps to exactly one row, so "find or create" is race-free. |
| `sources.api_key_id` FK `ON DELETE RESTRICT` | A key with sources cannot be deleted by accident; revoke it instead. |
| `log_events` UNIQUE `(source_id, idempotency_key)` | A resent batch cannot store an event twice; its leading column also serves FK lookups by source. |
| `log_events.ts` index `ix_log_events_ts` | Sessions and incident windows read events by time range (Week 4). |
| `log_events.id` BIGINT | Up to 10 million rows planned on a laptop; BIGINT removes any overflow worry. |
| `raw_line` VARCHAR(8192) | Bounded: the API rejects lines over 8 KB (UTF-8 bytes), which is always ≤ 8192 characters. |
| `TIMESTAMPTZ` everywhere | Logs come from machines in different zones; naive timestamps silently shift. |

## Migrations

```
alembic upgrade head        # apply all
alembic downgrade -1        # undo the last one
alembic downgrade base      # empty schema (drops tables: data loss, dev only)
alembic upgrade head --sql  # print the SQL without running it
```

The downgrade of the first migration drops all tables; on a real deployment you would back up
first (`pg_dump`). Migrations are tested up → down → up in `tests/test_db.py`.
