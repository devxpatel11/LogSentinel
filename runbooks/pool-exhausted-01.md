---
id: pool-exhausted-01
component: sqlalchemy
kind: fault
title: Application connection pool exhausted (QueuePool limit reached)
source_url: https://docs.sqlalchemy.org/en/20/errors.html
---

Symptoms: The application logs 'QueuePool limit of size N overflow M reached, connection timed out, timeout T'. Requests wait for T seconds and then fail, although the database itself is up and has spare connection slots.

Probable causes (most likely first): 1) every pooled connection is busy because queries are slow or blocked (for example waiting on a lock), so none returns to the pool; 2) the application does not return connections (leak); 3) long transactions hold connections; 4) the pool is too small for the request concurrency.

Checks: Check database sessions from this application in pg_stat_activity: busy and waiting means slow or blocked queries, idle in transaction means held connections; compare request rate with pool size; look for lock waits.

Safe remediation: Remove the cause of slow or blocked queries first. Enlarging the pool without that only moves the queue into the database.
