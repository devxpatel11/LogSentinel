---
id: java-gc-01
component: jvm
kind: distractor
title: Long garbage-collection pauses in a Java service
source_url: https://docs.oracle.com/en/java/javase/21/gctuning/
---

Symptoms: Request latency spikes for whole seconds at irregular intervals; GC logs show long pauses; in extreme cases 'GC overhead limit exceeded' or OutOfMemoryError.

Probable causes (most likely first): 1) the heap is too small for the live data; 2) an unsuitable collector for the latency goal; 3) a leak that fills the old generation.

Checks: Enable and read GC logs; compare heap usage after collections over time; check the collector in use.

Safe remediation: Size the heap from measurements and choose a collector that matches the latency goal; fix leaks before tuning.
