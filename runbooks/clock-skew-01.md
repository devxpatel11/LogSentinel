---
id: clock-skew-01
component: time
kind: distractor
title: Clock skew between hosts
source_url: https://chrony-project.org/doc/4.6/chronyc.html
---

Symptoms: Log timestamps from different hosts are out of order; tokens are rejected as 'not yet valid' or 'expired'; TLS fails with date errors; scheduled jobs run at the wrong moment.

Probable causes (most likely first): 1) the time synchronisation service is stopped or cannot reach its servers; 2) a virtual machine resumed with an old clock.

Checks: Run chronyc tracking to see the system clock's offset and synchronisation state; compare host times against a trusted reference.

Safe remediation: Restore time synchronisation; avoid large manual time jumps on running systems.
