---
id: app-restart-mid-traffic-01
component: application
kind: fault
title: Application startup lines appear during normal traffic
source_url: https://docs.docker.com/engine/containers/start-containers-automatically/
---

Symptoms: Startup messages (server process started, application startup complete, configuration loaded) appear while traffic is running, without a planned deployment. Requests during the gap fail or time out.

Probable causes (most likely first): 1) the process crashed or was killed (memory, panic) and a restart policy started it again; 2) a configuration change restarted the service; 3) an unplanned deploy.

Checks: Read the lines just before the startup: a clean shutdown message means a planned restart; none means a kill or crash. Check memory usage and recent deploys or configuration changes.

Safe remediation: Treat an unexplained restart as an incident: find the trigger. Do not silence startup logs; they are evidence.
