---
id: app-event-loop-blocked-01
component: application
kind: fault
title: Event loop lag in an async Python service
source_url: https://fastapi.tiangolo.com/async/
---

Symptoms: Periodic tasks report that they ran hundreds of milliseconds late (event loop lag); latency spikes on all requests handled by the same process.

Probable causes (most likely first): 1) blocking I/O or CPU-heavy work runs inside an async function and blocks the loop; 2) the process does not get CPU time (starved or throttled container).

Checks: Measure loop lag over time and correlate it with specific requests; check whether lag appears in all processes (CPU starvation) or follows one endpoint (blocking code).

Safe remediation: Run blocking work in a thread pool or a separate worker; keep async handlers non-blocking; ensure the container has CPU headroom.
