---
id: pg-server-closed-01
component: postgresql
kind: fault
title: Server closed the connection unexpectedly
source_url: https://www.postgresql.org/docs/current/libpq-connect.html
---

Symptoms: Clients log 'server closed the connection unexpectedly. This probably means the server terminated abnormally before or while processing the request' or 'SSL SYSCALL error: EOF detected'. Usually a burst of these, then either recovery or refused connections.

Probable causes (most likely first): 1) the database backend or whole server crashed or was restarted (out of memory, panic, operator restart); 2) a proxy or firewall between client and server dropped idle connections; 3) an administrator terminated sessions.

Checks: Check the server log for crash, restart or termination messages at the same time; check whether the error is followed by refused connections (server down) or by normal service (pooled stale connections).

Safe remediation: If the server restarted, find out why before anything else. For stale pooled connections, enable a pre-ping or recycle setting in the client pool.
