---
id: docker-restart-policy-01
component: docker
kind: fault
title: Container restarting repeatedly
source_url: https://docs.docker.com/engine/containers/start-containers-automatically/
---

Symptoms: Startup messages repeat every few seconds or minutes; the service is briefly available between restarts; the restart count increases.

Probable causes (most likely first): 1) the main process exits with an error right after start (bad configuration, missing dependency) and the restart policy (on-failure, always, unless-stopped) starts it again; 2) it is killed for memory; 3) a failing health check in an orchestrator.

Checks: Read the last lines before each restart; check exit codes and the restart count; check memory limits and recent configuration changes.

Safe remediation: Fix the cause in configuration or resources. A restart policy only hides crashes; use it for resilience, not as the fix.
