---
id: pg-conn-refused-01
component: postgresql
kind: fault
title: Database server not accepting connections (connection refused)
source_url: https://www.postgresql.org/docs/current/server-start.html
---

Symptoms: Every request that touches the database fails at once with errors such as 'connection to server at "db" (...), port 5432 failed: Connection refused' and 'Is the server running on that host and accepting TCP/IP connections?'. The host name still resolves; only the TCP connection is rejected. Cache-only endpoints keep working.

Probable causes (most likely first): 1) the PostgreSQL server process is stopped or crashed while its host or container is still up; 2) the server listens on another port or address; 3) a firewall rejects the port.

Checks: Confirm the server process is running (pg_isready, process list, container status); confirm the port the client uses matches the server's port; read the server's own log for a shutdown or crash message.

Safe remediation: Start the database server again and watch its log until it accepts connections. Do not delete the data directory to 'fix' a server that will not start; find the reason in its log first.
