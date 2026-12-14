---
id: dep-retry-storm-01
component: dependency
kind: fault
title: Retries amplify an outage (retry storm)
source_url: https://sre.google/sre-book/addressing-cascading-failures/
---

Symptoms: Load on a struggling service rises during its outage; clients log many retries per request; recovery takes longer than the original fault.

Probable causes (most likely first): 1) clients retry immediately and without limits; 2) several layers each retry, multiplying attempts.

Checks: Count attempts per original request; check whether retries use backoff and jitter; check load on the dependency compared with normal.

Safe remediation: Use randomised exponential backoff, a retry budget per service, and retry at one layer only.
