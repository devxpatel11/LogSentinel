---
id: docker-cpu-limit-01
component: docker
kind: fault
title: CPU starvation in a container
source_url: https://docs.docker.com/engine/containers/resource_constraints/
---

Symptoms: Everything in one container becomes slow at the same time: every endpoint, including ones that do not touch the database or cache, logs high latency; periodic tasks and heartbeats run late (event-loop or scheduler lag). Database and cache servers report normal latency.

Probable causes (most likely first): 1) another process in the same container or host uses all available CPU (a runaway job, a busy loop, a stress test); 2) the container's CPU limit (--cpus) is too low for the load; 3) host-wide CPU contention.

Checks: Check CPU usage per process inside the container and the container's CPU limit; compare application latency with database query time: high request time with normal query time points to CPU, not to the database.

Safe remediation: Stop or limit the process that uses the CPU, or raise the CPU limit. Adding replicas on an already saturated host does not help.
