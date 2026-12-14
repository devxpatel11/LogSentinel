---
id: net-latency-db-01
component: network
kind: fault
title: Network latency between application and database
source_url: https://man7.org/linux/man-pages/man8/tc-netem.8.html
---

Symptoms: Database queries that normally take a few milliseconds all take hundreds of milliseconds; the database server's CPU is low and its own statement times are normal; cache calls and CPU-only endpoints stay fast.

Probable causes (most likely first): 1) added latency or packet loss on the network path between application and database (congested link, faulty proxy, traffic shaping such as netem delay); 2) the database moved to another zone or host; 3) DNS or connection setup delays.

Checks: Compare query time seen by the application with execution time on the server; measure round-trip time from the application host to the database; check proxies on the path.

Safe remediation: Fix or bypass the slow network path; keep the application and database close; reduce round trips per request.
