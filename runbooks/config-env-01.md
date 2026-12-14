---
id: config-env-01
component: configuration
kind: fault
title: Wrong configuration value in the environment
source_url: https://12factor.net/config
---

Symptoms: Right after a restart or deploy, one kind of operation fails on every request with an error that names a setting value: an unknown host, a wrong port, a missing file, an invalid URL. Before the restart the service was healthy.

Probable causes (most likely first): 1) a configuration value (environment variable, config file) was changed or mistyped; 2) a value for another environment was used; 3) a required setting is missing and a default was taken.

Checks: Compare the value named in the error with the expected configuration; diff the current environment with the last working one; check when the change was made.

Safe remediation: Restore the last known good value and restart. Validate configuration at startup so a bad value stops the service with a clear message.
