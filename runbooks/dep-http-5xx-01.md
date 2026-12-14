---
id: dep-http-5xx-01
component: dependency
kind: fault
title: Downstream service returns HTTP 5xx
source_url: https://httpwg.org/specs/rfc9110.html#status.503
---

Symptoms: Calls to an internal or external HTTP dependency return 502, 503 or 504; the application logs 'upstream returned 503' for the affected endpoint while other endpoints work. 503 means the server is temporarily unable to handle the request (overload or maintenance); 502 means a gateway got an invalid response from the server behind it.

Probable causes (most likely first): 1) the dependency is overloaded, in maintenance or failing; 2) its own dependency failed; 3) a gateway in between cannot reach it.

Checks: Check the dependency's status and logs; check whether every call fails or only some; check Retry-After headers.

Safe remediation: Degrade gracefully (cached or partial answers) and retry with exponential backoff and a limit. Escalate to the team that owns the dependency.
