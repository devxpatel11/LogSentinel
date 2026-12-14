---
id: pg-lock-wait-01
component: postgresql
kind: fault
title: Queries blocked waiting for a table lock
source_url: https://www.postgresql.org/docs/current/explicit-locking.html
---

Symptoms: Requests on one table hang until they time out, while queries on other tables are fast. The database host has low CPU. In pg_stat_activity many sessions show wait_event_type 'Lock'. Application logs show slow or timed-out queries, then connection-pool timeouts.

Probable causes (most likely first): 1) a long transaction holds a strong lock, for example ACCESS EXCLUSIVE from ALTER TABLE, TRUNCATE, VACUUM FULL or an explicit LOCK TABLE; ACCESS EXCLUSIVE blocks even plain SELECT; 2) a migration running during traffic; 3) an abandoned transaction.

Checks: Query pg_locks for rows with granted = false and find the session that holds the conflicting lock; check its query and transaction start time in pg_stat_activity.

Safe remediation: Let the blocking operation finish or cancel that one session after confirming what it is. Run schema changes outside peak traffic and set lock_timeout for migrations.
