---
id: redis-latency-01
component: redis
kind: fault
title: Slow Redis commands
source_url: https://redis.io/docs/latest/operate/oss_and_stack/management/optimization/latency/
---

Symptoms: Cache calls that normally take under a millisecond take tens or hundreds of milliseconds; request latency rises on cache-heavy endpoints.

Probable causes (most likely first): 1) a slow command such as KEYS on a large keyspace blocks the single main thread; 2) the host is overloaded or swapping; 3) persistence fork or disk latency; 4) network latency between client and Redis.

Checks: Read SLOWLOG; use the latency monitor and redis-cli --latency from the client host; compare with redis-cli --intrinsic-latency on the server host.

Safe remediation: Replace blocking commands (use SCAN instead of KEYS); give Redis enough memory and CPU; keep it close to its clients on the network.
