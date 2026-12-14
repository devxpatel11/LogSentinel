---
id: linux-oom-killer-01
component: linux
kind: fault
title: Linux out-of-memory killer ended a process
source_url: https://man7.org/linux/man-pages/man5/proc_pid_oom_score.5.html
---

Symptoms: The kernel log shows 'Out of memory: Killed process <pid> (<name>)'; the process ends with SIGKILL, so it writes no error of its own. Its parent or supervisor may log that a child died.

Probable causes (most likely first): 1) the memory of the system or of its control group ran out; the kernel picks the process with the highest oom_score, usually the largest; 2) memory overcommit with no swap.

Checks: Read the kernel log for the kill message and which control group it names; check memory usage history; check oom_score of the main processes.

Safe remediation: Reduce memory use or increase the limit; set realistic limits per container so one service cannot starve others. Restarting alone does not fix a recurring kill.
