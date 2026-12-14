---
id: app-memory-growth-01
component: application
kind: fault
title: Application memory near its container limit
source_url: https://docs.docker.com/engine/containers/resource_constraints/
---

Symptoms: The service logs high memory usage warnings (resident memory close to the container limit) shortly before workers die or restart.

Probable causes (most likely first): 1) a request type that builds very large responses in memory; 2) a memory leak growing over time; 3) a lowered container memory limit.

Checks: Compare memory usage with the container limit and with its normal level; check whether the limit changed recently; find which endpoint allocates the most.

Safe remediation: Stream large responses instead of building them in memory, fix leaks, and set the memory limit from measured peak usage.
