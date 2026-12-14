---
id: pg-auth-01
component: postgresql
kind: fault
title: Database authentication or role errors
source_url: https://www.postgresql.org/docs/current/client-authentication-problems.html
---

Symptoms: Connections are refused by the server with messages like 'FATAL: password authentication failed for user', 'FATAL: user ... does not exist', 'FATAL: database ... does not exist' or 'no pg_hba.conf entry for host'. The server is reachable; it rejects who is connecting.

Probable causes (most likely first): 1) wrong password or user name in the application configuration (often after a secret rotation or deploy); 2) the database or role was not created; 3) pg_hba.conf does not allow the client address or method.

Checks: Compare the configured user and database with what exists on the server; check whether a secret changed recently; read the server log line that matches the failed attempt.

Safe remediation: Fix the credentials in configuration or create the missing role with the least privileges needed. Never switch the server to 'trust' authentication to make the error go away.
