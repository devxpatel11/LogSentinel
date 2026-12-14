---
id: rabbitmq-alarm-01
component: rabbitmq
kind: distractor
title: RabbitMQ memory or disk alarm blocks publishers
source_url: https://www.rabbitmq.com/docs/alarms
---

Symptoms: Publishers hang without errors while consumers keep working; the broker reports a memory or disk alarm; queue lengths stop growing because nothing new is accepted.

Probable causes (most likely first): 1) the broker crossed its memory high watermark or free-disk limit, so it blocks connections that publish; 2) consumers are too slow and queues grow until the limit is reached.

Checks: Check the broker's alarm status, queue lengths and consumer rates.

Safe remediation: Add consumers or free resources so the alarm clears; do not just raise the watermark.
