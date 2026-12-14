---
id: logrotate-01
component: logging
kind: distractor
title: Log files not rotated
source_url: https://man7.org/linux/man-pages/man8/logrotate.8.html
---

Symptoms: A log file grows to many gigabytes; old logs are never compressed or removed; a process keeps writing to a deleted file after rotation, so disk space is not released.

Probable causes (most likely first): 1) the rotation job is not scheduled or its configuration does not match the file; 2) the program is not told to reopen its file after rotation.

Checks: Check the logrotate configuration for that path and its last run status; check whether the process still holds a deleted file open.

Safe remediation: Configure rotation (rotate, compress, size limits) and a reopen signal or copytruncate.
