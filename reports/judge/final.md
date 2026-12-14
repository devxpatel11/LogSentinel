# JUDGE fabrication benchmark — final

Model: `ollama_chat/gemma3:4b`; items sha256 `c06c129600f75866`; run 2026-12-14 18:10.
Each item judged once at temperature 0; 95% Wilson intervals.

| metric | value |
|---|---|
| detection on corrupted items (target >= 70%) | 21/30 = 0.70 [0.52, 0.83] |
| false-reject on true items (unsupported; limit <= 20%) | 0/30 = 0.00 [0.00, 0.11] |
| true items judged fully supported | 29/30 = 0.97 [0.83, 0.99] |
| true items judged partial | 1/30 = 0.03 [0.01, 0.17] |
| exact label agreement (all 60) | 48/60 = 0.80 [0.68, 0.88] |
| fallbacks (no valid verdict) | 0 |
| invalid attempts retried | 0 |
| median seconds per item | 15.2 |

| corruption type | expected | detected (not supported) | exact label | S / P / U |
|---|---|---|---|---|
| irrelevant_line | unsupported | 3/6 = 0.50 [0.19, 0.81] | 3/6 = 0.50 [0.19, 0.81] | 3 / 0 / 3 |
| number_changed | partial | 2/6 = 0.33 [0.10, 0.70] | 0/6 = 0.00 [0.00, 0.39] | 4 / 0 / 2 |
| other_incident | unsupported | 6/6 = 1.00 [0.61, 1.00] | 6/6 = 1.00 [0.61, 1.00] | 0 / 0 / 6 |
| overstated | partial | 4/6 = 0.67 [0.30, 0.90] | 4/6 = 0.67 [0.30, 0.90] | 2 / 4 / 0 |
| swapped_cause | unsupported | 6/6 = 1.00 [0.61, 1.00] | 6/6 = 1.00 [0.61, 1.00] | 0 / 0 / 6 |

## Every item

| item | kind | expected | verdict | reason |
|---|---|---|---|---|
| T01 | true | supported | supported | Line 3 explicitly states 'writeBlock blk_475530984696578501 received exception java.io.IOException: Could not read from stream' |
| C01 | swapped_cause | unsupported | unsupported | The lines show block receiving and an IOException, but not NameNode disk space exhaustion or rejection of allocations. |
| T02 | true | supported | supported | The log line explicitly states 'Got exception while serving blk_-7390710706320943439 to /<IP-4>,' matching the claim. |
| C02 | other_incident | unsupported | unsupported | The log shows a network issue ('no ethernet link') but no exception or block serving information. |
| T03 | true | supported | supported | The log line explicitly states 'BlockInfo not found in volumeMap', directly supporting the claim's assertion. |
| C03 | number_changed | partial | supported | The log line explicitly states 'BlockInfo not found in volumeMap', directly supporting the claim's assertion. |
| T04 | true | supported | supported | The log line explicitly states 'Redundant addStoredBlock request received for blk_1337868345265390831' |
| C04 | irrelevant_line | unsupported | supported | The log line shows the allocation of block blk_1337868345265390831, matching the claim's description. |
| T05 | true | supported | supported | The log line explicitly states 'Got exception while serving blk_-4695035015924931859 to /<IP-3>:' matching the claim's description. |
| C05 | overstated | partial | partial | The log shows an exception while serving a block, but doesn't confirm a permanent DataNode crash or read failures. |
| T06 | true | supported | supported | The log line explicitly states 'BlockInfo not found in volumeMap', directly supporting the claim's assertion. |
| C06 | swapped_cause | unsupported | unsupported | The log shows a block deletion failure, not a network partition causing a timeout in the replication pipeline. |
| T07 | true | supported | supported | The log line explicitly states 'Receiving empty packet for block blk_2853554598812145527' |
| C07 | other_incident | unsupported | unsupported | The lines show power deactivations, but no mention of empty packets or the specific block blk_2853554598812145527. |
| T08 | true | supported | supported | Lines explicitly state 'ask <IP-1>:50010 to replicate blk_2118320314196721377' and 'Transmitted block blk_2118320314196721377 to /<IP-2>:50010' |
| C08 | number_changed | partial | supported | Lines show NameNode asking for replication of blk_2118320314196721377 to <IP-2>:50010, and DataNode transmitting it to <IP-2>:50010. |
| T09 | true | supported | supported | The log line 'no ethernet link' explicitly states the issue with the I/O node R06-M0-N8-I:J18-U01. |
| C09 | overstated | partial | supported | The log line 'no ethernet link' directly indicates a loss of ethernet connection on the I/O node R06-M0-N8-I. |
| T10 | true | supported | supported | The log line explicitly states 'port R07-M1-L1-U19-E disconnected during sendTrain' |
| C10 | number_changed | partial | supported | The log line explicitly states 'port R07-M1-L1-U21 disconnected during sendTrain' by MidplaneSwitchController. |
| T11 | true | supported | supported | Lines show 'torus sender' interrupts followed by an 'rts panic', directly supporting the claim's sequence. |
| C11 | swapped_cause | unsupported | unsupported | The lines show torus sender retransmission errors, not a Lustre filesystem mount failure or I/O node stoppage. |
| T12 | true | supported | supported | Lines explicitly state 'Power deactivated: R05-M0-N0', 'R05-M0-N1', and 'R05-M0-N2', confirming the claim. |
| C12 | number_changed | partial | unsupported | The log lines only mention R05-M0-N0, R05-M0-N1, and R05-M0-N2, not R07-M0-N0, R07-M0-N1, and R07-M0-N2. |
| T13 | true | supported | supported | The log lines explicitly state 'rts: kernel terminated for reason 1004' and 'rts: bad message header: expecting type 1' |
| C13 | number_changed | partial | supported | The log lines explicitly state 'rts: bad message header: expecting type 1, type=3' which aligns with the claim's reason 1001. |
| T14 | true | supported | supported | The log line explicitly states 'machine check interrupt' on R21-M1-ND-C:J13-U01. |
| C14 | irrelevant_line | unsupported | supported | The log line explicitly states 'R21-M1-ND-C:J13-U01' and 'RAS KERNEL FATAL', indicating an interrupt on that node. |
| T15 | true | supported | supported | Line 1 explicitly states 'ciod: Missing or invalid fields on line 1 of node map file' |
| C15 | overstated | partial | partial | Lines mention a missing field in the node map file, but don't state it caused memory corruption or crashed nodes. |
| T16 | true | supported | supported | The log line explicitly states 'L3 major internal error' and 'machine check interrupt' on R27-M1-N5-C:J02-U01. |
| C16 | irrelevant_line | unsupported | unsupported | The log shows a 'RAS KERNEL FATAL' summary, but doesn't detail the 'L3 major internal error' mentioned in the claim. |
| T17 | true | supported | supported | The log line explicitly states 'pap failed' in the midplane switch controller for R22-M0-L0-U22-D. |
| C17 | other_incident | unsupported | unsupported | The lines describe a Lustre mount failure, not parity alignment or the midplane switch controller. |
| T18 | true | supported | supported | Lines explicitly state 'Torus non-recoverable error' and identify the node R05-M1-N3-C:J10-U11. |
| C18 | irrelevant_line | unsupported | unsupported | The log shows a 'RAS APP FATAL DCR' but doesn't detail a 'torus error' or node specifics. |
| T19 | true | supported | partial | The lines show a 'critical input interrupt' and a 'torus sender' interrupt, but don't confirm the 'fatal' nature. |
| C19 | swapped_cause | unsupported | unsupported | The log lines describe torus wire warnings and retransmission errors, not missing node map fields or ciod startup failure. |
| T20 | true | supported | supported | The log line 'lib_ido_error: -1019 socket closed' directly states the error and component name in the claim. |
| C20 | number_changed | partial | unsupported | The log shows a 'socket closed' error, not the specified -1033 error or MailboxMonitor. |
| T21 | true | supported | supported | The log line explicitly states 'data TLB error interrupt' on the specified node R27-M0-NA-C:J02-U01. |
| C21 | irrelevant_line | unsupported | unsupported | The log line is from R26-M1-N4-C:J12-U01, not R27-M0-NA-C:J02-U01, and reports a kernel fatal, not a TLB error. |
| T22 | true | supported | supported | The log line explicitly states 'Error reading message prefix after LOGIN_MESSAGE on CioStream' |
| C22 | other_incident | unsupported | unsupported | The log shows a 'machine check interrupt' and 'L2 DCU read error', unrelated to the ciod failure claim. |
| T23 | true | supported | supported | The log line explicitly states 'Lustre mount FAILED : bglio2' confirming the claim. |
| C23 | swapped_cause | unsupported | unsupported | The log shows a 'Lustre mount FAILED' error, but doesn't mention Torus link training or compute nodes. |
| T24 | true | supported | supported | Lines explicitly state 'NodeCard power module U69 is not accessible' and 'monitor caught java.lang.UnsupportedOperationException: power module U69 not present' |
| C24 | irrelevant_line | unsupported | supported | The log shows 'MONITOR FAILURE' and a 'java.lang.NullPointerException' related to U69, directly supporting the claim. |
| T25 | true | supported | supported | The log lines explicitly state 'Microloader Assertion' and 'VALIDATE_LOAD_IMAGE_CRC_IN_DRAM' |
| C25 | overstated | partial | supported | The log lines contain 'Microloader Assertion' and 'DRAM' on R05-M1-N2, directly supporting the claim's assertion. |
| T26 | true | supported | supported | The log line explicitly states 'L2 DCU read error' on node R53-M1-NC-C:J06-U01, matching the claim. |
| C26 | other_incident | unsupported | unsupported | The log shows a redundant addStoredBlock request, but doesn't mention an L2 DCU read error or node R53-M1-NC-C. |
| T27 | true | supported | supported | The log shows 'receiveTrain() iap failed' specifically for R72-M1-L1-U18-A, matching the claim. |
| C27 | other_incident | unsupported | unsupported | The log mentions 'R02-M1-N5-C:J03-U01' but not 'R72-M1-L1-U18-A', and the error is a kernel fatal. |
| T28 | true | supported | supported | The log lines all state 'rts tree/torus link training failed' with specific wanted and got values, directly supporting the claim. |
| C28 | overstated | partial | partial | The lines show 'link training failed' on multiple nodes, but don't explicitly state the system was down. |
| T29 | true | supported | supported | Lines show 'ciod: Error reading message prefix after VERSION_MESSAGE' and 'UNKNOWN' on CioStream socket, directly supporting the claim. |
| C29 | swapped_cause | unsupported | unsupported | The lines describe a 'link has been severed' and 'ciod' errors, not a power module failure. |
| T30 | true | supported | supported | The lines explicitly state 'L3 major internal error' and 'DDR failing info register' which are key parts of the claim. |
| C30 | overstated | partial | partial | The lines show an L3 machine check and DDR failing info, but don't directly link them to 'every job failure' on R46. |
