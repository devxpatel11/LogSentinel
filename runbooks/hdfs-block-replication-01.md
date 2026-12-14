---
id: hdfs-block-replication-01
component: hdfs
kind: distractor
title: HDFS block write pipeline and re-replication errors
source_url: https://hadoop.apache.org/docs/stable/hadoop-project-dist/hadoop-hdfs/HdfsDesign.html
---

Symptoms: Logs show exceptions while receiving or writing a block (for example in PacketResponder or DataXceiver), blocks reported under-replicated, and the NameNode asking nodes to replicate or delete block copies.

Probable causes (most likely first): 1) a DataNode in the write pipeline failed or was slow, so the pipeline was rebuilt; 2) a disk error on one node; 3) network interruptions during block transfer. The NameNode tracks blocks that need replication and starts it when needed.

Checks: Find the DataNode named in the exceptions; check its disks and network; check the count of under-replicated blocks over time.

Safe remediation: Fix the failing node, or take it out of service only after confirming its blocks have other copies, and let re-replication finish; occasional pipeline recovery is normal.
