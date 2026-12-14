---
id: pg-too-many-clients-01
component: postgresql
kind: fault
title: Server connection limit reached (max_connections)
source_url: https://www.postgresql.org/docs/current/runtime-config-connection.html
---

Symptoms: New connections fail with 'FATAL: sorry, too many clients already' or 'remaining connection slots are reserved'. Existing sessions keep working. The problem often appears when more application replicas or workers are started.

Probable causes (most likely first): 1) the total of all client pools (pool size plus overflow, times processes) exceeds max_connections, which defaults to about 100; 2) connections leak and are never closed; 3) many idle sessions held by a tool.

Checks: Count sessions per application and state in pg_stat_activity; add up the configured pool sizes of every client; look for many 'idle' or 'idle in transaction' sessions from one client.

Safe remediation: Reduce pool sizes or add a connection pooler in front of the database; fix leaks. Raising max_connections needs a restart and more memory, so treat it as a last resort.
