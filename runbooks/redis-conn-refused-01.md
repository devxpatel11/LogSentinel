---
id: redis-conn-refused-01
component: redis
kind: fault
title: Cache server unreachable (Redis connection refused)
source_url: https://man7.org/linux/man-pages/man3/errno.3.html
---

Symptoms: Cache operations fail with 'Error 111 connecting to redis:6379. Connection refused' (ECONNREFUSED) or time out; endpoints that depend on the cache fail or slow down while database-only endpoints work.

Probable causes (most likely first): 1) the Redis process or container is stopped or restarting; 2) wrong host or port in configuration; 3) Redis is out of memory and was killed.

Checks: Check the Redis container status and its log; run a ping from inside the application network; compare configured host and port with the service.

Safe remediation: Start Redis again; make cache access fail soft (serve from the database) so a cache outage does not become an application outage.
