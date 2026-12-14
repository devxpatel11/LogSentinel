---
id: disk-enospc-01
component: linux
kind: fault
title: Disk or volume full (ENOSPC)
source_url: https://man7.org/linux/man-pages/man3/errno.3.html
---

Symptoms: Writes fail with 'No space left on device' (ENOSPC) in application or database logs; log files stop growing; temporary file creation fails.

Probable causes (most likely first): 1) a volume filled with data, logs or temporary files; 2) a large file written by a job or by mistake; 3) inodes exhausted by many small files.

Checks: Run df -h and df -i on the affected mount; find the largest directories; check which process writes to that volume.

Safe remediation: Remove or move files that are safe to delete (old logs, temporary files) or grow the volume. Never delete database or queue data files to free space.
