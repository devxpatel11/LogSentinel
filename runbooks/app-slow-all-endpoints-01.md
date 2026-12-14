---
id: app-slow-all-endpoints-01
component: application
kind: fault
title: All endpoints slow at once while dependencies are healthy
source_url: https://fastapi.tiangolo.com/async/
---

Symptoms: Request latency rises on every endpoint, including health and cache-only ones; slow-request warnings appear across the service; the database's own query times look normal.

Probable causes (most likely first): 1) the application process lacks CPU (CPU starvation by another process, too low a CPU limit); 2) blocking code inside async handlers stalls the event loop; 3) garbage collection or swapping.

Checks: Compare request time with time spent in database and cache calls; check event-loop lag or scheduler delay; check CPU usage of the container and of other processes in it.

Safe remediation: Stop the process competing for CPU only after confirming what it is, or raise the limit; move blocking work out of async handlers (to a thread pool or a worker).
