---
id: pg-host-resolve-01
component: postgresql
kind: fault
title: Database host name cannot be resolved
source_url: https://www.postgresql.org/docs/current/libpq-connect.html
---

Symptoms: Database calls fail with 'could not translate host name "X" to address: Name or service not known' (or 'Temporary failure in name resolution'). Errors begin right after a start or restart of the application, and every database request fails the same way.

Probable causes (most likely first): 1) the configured database host name is wrong (typo, old name, wrong environment); 2) the database service is not attached to the same network, so the internal DNS has no entry for it; 3) DNS itself is failing.

Checks: Compare the host in the error with the expected host in the deployment configuration; resolve the name from inside the application container; check that the database service exists on the same network.

Safe remediation: Correct the host setting and restart the application. Prefer fixing configuration over editing hosts files inside containers, which hides the real error.
