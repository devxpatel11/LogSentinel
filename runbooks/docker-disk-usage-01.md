---
id: docker-disk-usage-01
component: docker
kind: fault
title: Docker host disk filled by images, containers or volumes
source_url: https://docs.docker.com/reference/cli/docker/system/df/
---

Symptoms: Containers fail to start or write with 'no space left on device'; image pulls fail; the host disk used by Docker keeps growing.

Probable causes (most likely first): 1) unused images and stopped containers accumulate; 2) a volume grows without limit; 3) container log files grow without rotation.

Checks: Run docker system df (and -v) to see space used by images, containers and local volumes; find the largest volume.

Safe remediation: Remove unused images and stopped containers after checking they are not needed; volumes may hold data, so remove a volume only when you know its contents are disposable.
