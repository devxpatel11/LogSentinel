---
id: app-worker-died-01
component: uvicorn
kind: fault
title: Web server worker process died and was restarted
source_url: https://uvicorn.dev/deployment/
---

Symptoms: The server's supervisor logs that a child process died, followed by 'Started server process' and 'Application startup complete' lines in the middle of normal traffic; some requests fail or are cut off at that moment.

Probable causes (most likely first): 1) the worker was killed by the out-of-memory killer (no error of its own is logged); 2) a crash in native code; 3) an operator or orchestrator killed it. With several workers, uvicorn's process manager restarts children that die unexpectedly.

Checks: Look for memory warnings before the death and for kernel OOM messages; check the container memory limit; check whether deaths repeat on a pattern (one heavy endpoint).

Safe remediation: Find what used the memory and limit it, or raise the memory limit. Automatic worker restarts keep the service up but do not remove the cause.
