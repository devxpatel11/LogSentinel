---
id: pg-disk-full-01
component: postgresql
kind: fault
title: Database data disk full (No space left on device)
source_url: https://www.postgresql.org/docs/current/diskusage.html
---

Symptoms: Writes fail with errors like 'could not extend file "base/...": No space left on device' and the hint 'Check free disk space'; inserts and updates fail while simple reads may still work. The application logs database errors on write endpoints.

Probable causes (most likely first): 1) the volume holding the data directory is full (data growth, bloat, temporary files, or an unrelated large file on the same volume); 2) a filesystem quota; 3) a small test or temporary volume.

Checks: Check free space on the volume that holds the data directory (df -h inside the container or on the host); find the largest files and directories; check whether something other than PostgreSQL filled the volume.

Safe remediation: Free space by removing files that are not part of the data directory, or grow the volume. Never delete files inside the data directory by hand: that corrupts the database. A full data disk alone does not corrupt data.
