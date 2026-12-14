---
id: hdfs-datanode-dead-01
component: hdfs
kind: distractor
title: HDFS DataNode lost or marked dead
source_url: https://hadoop.apache.org/docs/stable/hadoop-project-dist/hadoop-hdfs/HdfsDesign.html
---

Symptoms: NameNode logs stop showing heartbeats from a DataNode; reads and writes to blocks on that node fail or are redirected; the node is reported dead after a long timeout (over ten minutes by default).

Probable causes (most likely first): 1) the DataNode process stopped or the machine failed; 2) a network partition between DataNode and NameNode.

Checks: Check the DataNode process and its log; check network reachability to the NameNode; check the node's disk health.

Safe remediation: Restart or repair the node; HDFS re-replicates its blocks from other copies, so do not delete blocks by hand.
