---
id: docker-dns-compose-01
component: docker
kind: fault
title: Service name not found inside a Compose network
source_url: https://docs.docker.com/compose/how-tos/networking/
---

Symptoms: A container cannot reach another service by its name: 'Name or service not known' or 'could not translate host name' for a Compose service name, while the same name worked before.

Probable causes (most likely first): 1) the target service container is stopped or removed, so the internal DNS no longer returns its name; 2) the services are on different networks; 3) the client uses a name that is not the service name.

Checks: Check that the target container is running and attached to the same network; compare the name in the error with the service name in the Compose file.

Safe remediation: Start the missing service or fix the network or name. Hard-coding container IP addresses breaks on the next restart.
