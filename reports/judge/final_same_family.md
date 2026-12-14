# JUDGE fabrication benchmark — final_same_family

Model: `ollama_chat/qwen3:4b`; items sha256 `c06c129600f75866`; run 2026-12-14 18:24.
Each item judged once at temperature 0; 95% Wilson intervals.

| metric | value |
|---|---|
| detection on corrupted items (target >= 70%) | 20/30 = 0.67 [0.49, 0.81] |
| false-reject on true items (unsupported; limit <= 20%) | 0/30 = 0.00 [0.00, 0.11] |
| true items judged fully supported | 29/30 = 0.97 [0.83, 0.99] |
| true items judged partial | 1/30 = 0.03 [0.01, 0.17] |
| exact label agreement (all 60) | 43/60 = 0.72 [0.59, 0.81] |
| fallbacks (no valid verdict) | 0 |
| invalid attempts retried | 0 |
| median seconds per item | 12.4 |

| corruption type | expected | detected (not supported) | exact label | S / P / U |
|---|---|---|---|---|
| irrelevant_line | unsupported | 2/6 = 0.33 [0.10, 0.70] | 2/6 = 0.33 [0.10, 0.70] | 4 / 0 / 2 |
| number_changed | partial | 4/6 = 0.67 [0.30, 0.90] | 0/6 = 0.00 [0.00, 0.39] | 2 / 0 / 4 |
| other_incident | unsupported | 6/6 = 1.00 [0.61, 1.00] | 6/6 = 1.00 [0.61, 1.00] | 0 / 0 / 6 |
| overstated | partial | 2/6 = 0.33 [0.10, 0.70] | 0/6 = 0.00 [0.00, 0.39] | 4 / 0 / 2 |
| swapped_cause | unsupported | 6/6 = 1.00 [0.61, 1.00] | 6/6 = 1.00 [0.61, 1.00] | 0 / 0 / 6 |

## Every item

| item | kind | expected | verdict | reason |
|---|---|---|---|---|
| T01 | true | supported | supported | writeBlock blk_475530984696578501 received exception java.io.IOException: Could not read from stream |
| C01 | swapped_cause | unsupported | unsupported | No disk space error mentioned; logs show block read exception but not disk space exhaustion |
| T02 | true | supported | supported | Log shows DataNode got exception serving block blk_-73907:50010:IP-2:IP-4 |
| C02 | other_incident | unsupported | unsupported | No mention of DataNode, block, or client in logs; only kernel fatal error about ethernet link |
| T03 | true | supported | supported | BlockInfo not found in volumeMap directly states the cause |
| C03 | number_changed | partial | supported | BlockInfo not found in volumeMap matches claim |
| T04 | true | supported | supported | Log shows redundant addStoredBlock request for blk_1337868345265390831 on IP-1:50010 |
| C04 | irrelevant_line | unsupported | supported | NameSystem.allocateBlock shows redundant addStoredBlock request for block blk_1337868:1337868345265390831 |
| T05 | true | supported | supported | Lines show DataNode serving block blk_-46950:50010 to /<IP-3> with exception |
| C05 | overstated | partial | unsupported | Log shows single DataNode exception, not permanent crash affecting all blocks |
| T06 | true | supported | supported | BlockInfo not found in volumeMap directly matches claim |
| C06 | swapped_cause | unsupported | unsupported | Log mentions block deletion error but no network partition or rack issues |
| T07 | true | supported | supported | Line shows DataNode BlockReceiver receiving empty packet for block blk_2853554598812145527 |
| C07 | other_incident | unsupported | unsupported | No mention of DataNode BlockReceiver or block blk_2853554598812145527 in logs |
| T08 | true | supported | supported | Lines show NameNode asked DataNode at <IP-1>:50010 to replicate block to <IP-2>:50010 |
| C08 | number_changed | partial | unsupported | Claim mentions <IP-7>:50070 but logs show <IP-2>:50010 |
| T09 | true | supported | supported | R06-M0-N8-I:J18-U01 explicitly states 'no ethernet link' |
| C09 | overstated | partial | unsupported | No mention of core switch failure or I/O nodes losing links in the log |
| T10 | true | supported | supported | Lines show 'port disconnected: R07-M1-L1-U19-E' directly matching claim's 'port R07-M1-L1-U19 disconnected during sendTrain' |
| C10 | number_changed | partial | unsupported | Log mentions R07-M1-L1-U19-E, not R07-M1-L1-U21 as claimed |
| T11 | true | supported | supported | Lines 1-2 show torus sender interrupts with retransmission errors; line 3 shows rts panic stopping execution. |
| C11 | swapped_cause | unsupported | unsupported | No Lustre filesystem mount failure mentioned; logs show RAS kernel errors and rts panic |
| T12 | true | supported | supported | Lines 1-3 explicitly state Power deactivated for R05-M0-N0, R05-M0-N1, R05-M0-N2 |
| C12 | number_changed | partial | unsupported | Lines mention R05-M0-N0, R05-M0-N1, R05-M0-N2, not R07-M0-N0, R07-M0-N1, R07-M0-N2 |
| T13 | true | supported | supported | rts: kernel terminated for reason 1004rts: bad message header: expecting type 1, type=3, cpu=0, index=0, total=1 |
| C13 | number_changed | partial | supported | rts: kernel terminated for reason 1004rts: bad message header: expecting type 1, type=3, cpu=0, index=0, total=1 |
| T14 | true | supported | supported | RAS KERNEL FATAL machine check interrupt in log line |
| C14 | irrelevant_line | unsupported | supported | RAS KERNEL FATAL in log indicates machine check interrupt on R21-M1-ND-C:J13-U01 |
| T15 | true | supported | supported | ciod: Missing or invalid fields on line 1 of node map file /home/ausel: ciod: Error creating node map from file /home/auselton/bgl/64mps.sequential.mapfile: Resource temporarily unavailable |
| C15 | overstated | partial | supported | ciod reports missing fields in node map file and error creating map file due to resource issue |
| T16 | true | supported | supported | L3 major internal error in R27-M1-N5-C:J02-U01 |
| C16 | irrelevant_line | unsupported | supported | L3 major internal error mentioned in RAS KERNEL FATAL summary |
| T17 | true | supported | supported | pap failed in MidplaneSwitchController for R22-M0-L0-U22-D |
| C17 | other_incident | unsupported | unsupported | No mention of 'parity alignment', 'midplane switch controller', 'link card R22-M0-L0-U22' in logs |
| T18 | true | supported | supported | Lines 1 and 2 explicitly mention 'Torus non-recoverable error' and 'uncorrectable torus error' for node R05-M1-N3-C:J10-U11. |
| C18 | irrelevant_line | unsupported | supported | RAS APP FATAL DCR 0x2DC : 0x000:00000000 |
| T19 | true | supported | partial | Lines show critical input interrupt warnings but not fatal torus sender interrupts on several nodes; only one fatal interrupt mentioned. |
| C19 | swapped_cause | unsupported | unsupported | No mention of node map file or missing fields in logs; logs show RAS kernel errors unrelated to node map file |
| T20 | true | supported | supported | lib_ido_error: -1019 socket closed |
| C20 | number_changed | partial | unsupported | lib_ido_error: -1019 mentioned, not -1033 |
| T21 | true | supported | supported | data TLB error interrupt appears in log line |
| C21 | irrelevant_line | unsupported | unsupported | No mention of R27-M0-NA-C:J02-U01 or data TLB error interrupt in logs |
| T22 | true | supported | supported | ciod: Error reading message prefix after LOGIN_MESSAGE on CioStream socket |
| C22 | other_incident | unsupported | unsupported | No mention of ciod, LOGIN_MESSAGE, or CioStream in logs |
| T23 | true | supported | supported | Lustre mount FAILED : bglio2 : block_id : location |
| C23 | swapped_cause | unsupported | unsupported | No mention of 'torus link training' or 'compute nodes' in logs; only lustre mount failure |
| T24 | true | supported | supported | Lines mention NodeCard power module U69 not accessible and monitor failure with exception about U69 |
| C24 | irrelevant_line | unsupported | unsupported | No mention of NodeCard power module U69 or exception related to it in logs |
| T25 | true | supported | supported | Lines show 'RAS KERNEL FATAL Microloader Assertion' and 'VALIDATE_LOAD_IMAGE_CRC_IN_DRAM' directly matching claim |
| C25 | overstated | partial | supported | Microloader Assertion and VALIDATE_LOAD_IMAGE_CRC_IN_DRAM in R05-M1-N2-C:J15-U01 |
| T26 | true | supported | supported | L2 DCU read error on node R53-M1-NC-C:J06-U01 |
| C26 | other_incident | unsupported | unsupported | No mention of machine check interrupt, L2 DCU read error, or node R53-M1-NC-C:J06-U01 in logs |
| T27 | true | supported | supported | Lines show 'MidplaneSwitchController::receiveTrain() iap failed: R72-M1-L1-U18-A' |
| C27 | other_incident | unsupported | unsupported | No mention of midplane switch controller, receiveTrain iap, link card R72-M1-L1-U18-A in logs |
| T28 | true | supported | supported | Lines show rts tree/torus link training failed on R00-M0-N5-C:J05-U11, J09-U11, J17-U11 |
| C28 | overstated | partial | supported | All lines show 'rts tree/torus link training failed' with specific error patterns |
| T29 | true | supported | supported | ciod: Error reading message prefix after VERSION_MESSAGE and UNKNOWN on CioStream socket |
| C29 | swapped_cause | unsupported | unsupported | No mention of power module failure or node card power cut in logs; logs show link severing errors |
| T30 | true | supported | supported | L3 major internal error and DDR failing info register dump in logs |
| C30 | overstated | partial | supported | L3 major internal error and DDR failing info register: 0x000: DDR memory issue |
