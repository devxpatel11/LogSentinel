---
id: pg-statement-timeout-01
component: postgresql
kind: fault
title: Statements cancelled by statement or lock timeout
source_url: https://www.postgresql.org/docs/current/runtime-config-client.html
---

Symptoms: Queries fail with 'canceling statement due to statement timeout' or 'canceling statement due to lock timeout'. Failures cluster on heavier queries or on a table being changed.

Probable causes (most likely first): 1) the query became slower (missing index, more data, plan change); 2) lock waits pushed the statement past lock_timeout; 3) the server or network is slow, so normal queries cross statement_timeout.

Checks: Find which statements are cancelled and since when; run EXPLAIN on the slow query; check lock waits in pg_stat_activity; compare database CPU and I/O with normal.

Safe remediation: Fix the slow query or the blocking operation. Raising timeouts only hides the slowness and lets more requests pile up.
