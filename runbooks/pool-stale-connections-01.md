---
id: pool-stale-connections-01
component: sqlalchemy
kind: fault
title: Stale pooled connections after a database restart
source_url: https://docs.sqlalchemy.org/en/20/core/pooling.html
---

Symptoms: After the database restarts, the first request on each pooled connection fails with 'server closed the connection unexpectedly' or an OperationalError, then later requests succeed.

Probable causes (most likely first): 1) the pool still holds connections that the restarted server no longer knows; 2) a network device closed idle connections.

Checks: Check whether the database restarted at the time of the errors; check whether errors stop on their own after each pooled connection was used once.

Safe remediation: Enable pool_pre_ping so the pool tests a connection before handing it out and replaces dead ones; it does not protect against a drop in the middle of a transaction, so retry idempotent requests only.
