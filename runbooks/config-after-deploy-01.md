---
id: config-after-deploy-01
component: configuration
kind: fault
title: Errors begin right after a deploy or restart
source_url: https://12factor.net/config
---

Symptoms: Startup lines are followed directly by a new error that was never seen before, repeated on every request of one type, while requests of other types keep working.

Probable causes (most likely first): 1) a configuration change shipped with the deploy; 2) a code change; 3) a dependency version change.

Checks: Line up the first error with the restart time; list what changed in that deploy; check whether rolling back the configuration alone removes the error.

Safe remediation: Roll back the last change, then fix forward with a test that would have caught it.
