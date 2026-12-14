---
id: pg-wal-disk-panic-01
component: postgresql
kind: fault
title: Database crash and recovery after write-ahead log space runs out
source_url: https://www.postgresql.org/docs/current/diskusage.html
---

Symptoms: The server log or client errors show 'PANIC: could not write to file "pg_wal/...": No space left on device', clients see 'terminating connection because of crash of another server process' and then 'the database system is in recovery mode' or 'is starting up' for a while.

Probable causes (most likely first): 1) the disk holding the write-ahead log (WAL) filled up, which can make the server panic and shut down; 2) the same volume holds data and WAL, so any large write can fill both.

Checks: Look for PANIC lines and 'No space left on device' together; check free space on the WAL volume; check whether the server restarted (startup and recovery messages).

Safe remediation: Free space on that volume (outside the data directory), then let the server finish crash recovery. Do not remove WAL files by hand; the server needs them to recover.
