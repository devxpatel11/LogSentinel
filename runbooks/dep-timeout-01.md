---
id: dep-timeout-01
component: dependency
kind: fault
title: Calls to a dependency time out
source_url: https://www.python-httpx.org/advanced/timeouts/
---

Symptoms: HTTP client errors such as ConnectTimeout, ReadTimeout or PoolTimeout; requests take exactly the timeout length before failing.

Probable causes (most likely first): 1) network latency or packet loss on the path to the dependency; 2) the dependency is slow; 3) the client's own connection pool is exhausted. The four client timeout types are connect, read, write and pool; httpx raises after 5 seconds of inactivity by default.

Checks: Which timeout type fires tells where time is lost: connect points to the network or a down peer, read to a slow peer, pool to the client's own pool.

Safe remediation: Set explicit timeouts per call, retry idempotent calls with backoff, and investigate the slow side rather than raising timeouts.
