---
id: pg-long-transaction-01
component: postgresql
kind: fault
title: Sessions left idle in transaction
source_url: https://www.postgresql.org/docs/current/monitoring-stats.html
---

Symptoms: pg_stat_activity shows sessions in state 'idle in transaction' for minutes; other queries wait on locks those sessions hold; table bloat grows. The application may log pool timeouts because connections are held but unused.

Probable causes (most likely first): 1) application code opens a transaction and then waits for something slow (an HTTP call, user input) before committing; 2) an exception path that never rolls back; 3) an interactive session left open.

Checks: List sessions with state 'idle in transaction' and their xact_start; match the client address to an application; check whether locks they hold block others (pg_locks).

Safe remediation: Fix the code path so transactions are short and always closed; set idle_in_transaction_session_timeout as a safety net. Terminating a session rolls back its work, so confirm it is safe first.
