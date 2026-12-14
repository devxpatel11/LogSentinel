---
id: docker-oom-killed-01
component: docker
kind: fault
title: Container killed for exceeding its memory limit
source_url: https://docs.docker.com/engine/containers/resource_constraints/
---

Symptoms: A process in the container disappears without its own error or shutdown message; the container or worker restarts and startup lines appear in the middle of normal traffic; exit code 137 is reported. Memory usage was close to the container limit before.

Probable causes (most likely first): 1) the container's memory limit (--memory) is lower than the application's peak usage; 2) a memory-heavy request or a leak; 3) several processes in one container sharing one limit.

Checks: Check the container's memory limit and recent memory usage; look for restarts and missing shutdown lines; check the host kernel log for out-of-memory kills of this container.

Safe remediation: Raise the limit to measured peak plus a margin, or reduce the memory a single request can use. Disabling the OOM killer is unsafe: the container then hangs instead.
