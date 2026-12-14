---
id: pool-sizing-01
component: sqlalchemy
kind: fault
title: How the client connection pool limits concurrency
source_url: https://docs.sqlalchemy.org/en/20/core/pooling.html
---

Symptoms: Under load, latency rises in steps and some requests wait for a database connection even though CPU is low. Errors mention the pool timeout rather than the database.

Probable causes (most likely first): 1) pool_size plus max_overflow is smaller than the number of concurrent requests that need a connection (QueuePool defaults are 5 and 10, waiting up to 30 seconds); 2) each request holds its connection for too long.

Checks: Read the engine settings (pool_size, max_overflow, pool_timeout); measure concurrent requests and connection hold time; check that every session is closed at the end of a request.

Safe remediation: Size the pool from measured concurrency and keep transactions short. Remember that every process has its own pool, so the database sees the sum of all pools.
