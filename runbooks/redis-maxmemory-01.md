---
id: redis-maxmemory-01
component: redis
kind: fault
title: Redis memory limit reached
source_url: https://redis.io/docs/latest/develop/reference/eviction/
---

Symptoms: Writes to Redis fail with an out-of-memory error while reads still work, or keys disappear sooner than expected. Memory usage sits at the configured maxmemory.

Probable causes (most likely first): 1) maxmemory reached with the noeviction policy, so commands that add data return an error; 2) with an eviction policy, keys are evicted, so cache hit rate falls; 3) keys written without expiry.

Checks: Check used memory against maxmemory and the maxmemory-policy setting; count keys without a TTL; look at which key patterns grew.

Safe remediation: Set expiries on cache keys and choose an eviction policy suited to a cache. Do not flush the whole instance in production without knowing what else stores data there.
