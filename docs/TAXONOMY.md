# Incident taxonomy (K0)

One closed list of categories, used by SCOUT, DETECTIVE, the labelled benchmark and the reports.
Code: `app/schemas.py` (`Category`). A closed list makes the LLM output testable: an answer is
either one of these eight strings or a validation error, and accuracy can be measured per class.

## Categories

| Category | Meaning (the dominant problem is ...) | Example log pattern |
|---|---|---|
| `resource_exhaustion` | a finite resource **of this system** ran out: CPU, memory, threads, file handles, connection pool, quota | `java.lang.OutOfMemoryError: Java heap space`; `Out of memory: Killed process 4242 (java)`; `pool exhausted: 0 of 20 connections available` |
| `network` | the **path** between components is slow, lossy or broken: timeouts, resets, DNS, packet loss | `writeBlock blk_<*> received exception java.net.SocketTimeoutException`; `Connection reset by peer`; `ciod: failed to read message prefix on control stream` |
| `storage` | a disk, filesystem or storage device failed or is full; I/O or data-integrity errors | `No space left on device`; `Lustre mount FAILED`; `IOException: Input/output error`; HDFS `Corrupt` / checksum errors |
| `application_error` | the software itself failed: exceptions in its own code, crashes, assertion failures, bad state | `NullPointerException at com.example.Handler`; `rts: kernel terminated for reason 1004`; `generating core`; BGL `data storage interrupt` (a CPU memory-access exception, *not* a disk error despite the word "storage") |
| `configuration` | a wrong setting, missing file or bad deployment parameter stops correct start-up or behaviour | `Invalid value for 'max_connections'`; `chdir(/p/gb2/...) failed: No such file or directory`; `unknown option --port` |
| `dependency_failure` | a service this system **calls** is down or answers with errors (it was reached, or refused) | `upstream returned 503 Service Unavailable`; `connection refused (db:5432)`; `payment-api: 502 Bad Gateway` |
| `security_suspected` | the evidence suggests an attack or misuse: brute force, scanning, privilege errors, tampering | `Failed password for root from 203.0.113.9`; `authentication failure` x 200 in 1 min; `permission denied` on system files |
| `unknown` | none of the above clearly dominates, the evidence is mixed, or there is too little | normal-looking lines only; a mix of unrelated warnings |

The taxonomy has **no hardware class**. BGL hardware alerts (machine checks, memory-bit and
power events: KERNMC, KERNBIT, KERNPOW, ...) are labelled `unknown`: the honest answer for "the
machine itself broke" in a taxonomy built for software incidents. CPU exceptions that kill the
running program (TLB / data-storage interrupts, kernel termination) are `application_error`. A
hardware fault that takes down storage is `storage` (see the labelling guide).

## Tie-break rules (apply in order)

1. **Our resource vs their service.** If the thing that ran out belongs to this system (heap,
   CPU, our connection pool) → `resource_exhaustion`. If a service we call is down or erroring →
   `dependency_failure`.
2. **Refused vs slow.** "Connection refused" / 5xx from a named peer → `dependency_failure` (the
   peer is down). Timeouts, resets, latency, DNS failures → `network` (the path is the problem).
3. **Disk first.** Any full or failing disk → `storage`, even if the application then crashes
   with an exception.
4. **Config before code.** If the error names a setting, path or option that is wrong →
   `configuration`, even though it surfaces as an exception.
5. **Security overrides** when repeated authentication/authorisation failures from one source
   dominate.
6. Two categories with similar weight and no rule above deciding → `unknown`, with
   `needs_analysis = true` (SCOUT prompt: "if the evidence is mixed or unclear, choose unknown").

## Planned faults (Weeks 13-14) → exactly one category

| Planned fault | Category | Rule |
|---|---|---|
| Database container stopped | `dependency_failure` | 2: connection refused from a named peer |
| CPU stress | `resource_exhaustion` | 1: our CPU |
| Memory limit (container OOM) | `resource_exhaustion` | 1: our memory |
| Network delay (tc netem) | `network` | 2: timeouts / latency |
| Disk full | `storage` | 3 |
| Bad configuration | `configuration` | 4 |
| Dependency returns 5xx | `dependency_failure` | 2: 5xx from a peer |
| Connection-pool exhaustion | `resource_exhaustion` | 1: the pool is ours (the database itself is healthy) |

No category is unused by the plan except `application_error`, `security_suspected` and
`unknown`. `application_error` is covered by BGL kernel/application tags (K3), `unknown` by BGL
hardware tags and mixed bundles, and `configuration` also by BGL node-map file failures (the
four BGL tags that sound like resource exhaustion are all "Error creating node map from file",
see LABELLING_GUIDE.md review 2). **`resource_exhaustion` and `dependency_failure` have no
source in the two datasets** and appear only with the planned faults. **`security_suspected` has no source in BGL or
HDFS** (neither dataset contains attacks): it is exercised only by the injection tests (a log
line *claiming* security_suspected must not produce it) and needs synthetic or injected-fault
bundles later (Week 13). Until then benchmark macro-F1 is computed over the classes present.

## CRITIC review (K0) — triage

Review: `docs/agents/reviews/week10_k0_critic_taxonomy.md` (gemma3:4b, verbatim; a first run on
qwen3:8b stopped with "token repeat limit reached"). Verdict given: REJECT. Triage:

| ID | Finding (short) | Decision | Reason |
|---|---|---|---|
| 1 (Blocker) | drop the closed list, allow free-text categories | **Rejected** | The closed enum is the point of K0: it makes every answer checkable, lets macro-F1 be measured per class, and turns an invented label into a validation error. Free text would make SCOUT untestable. |
| 2 (Major) | `unknown` has no criteria | **Rejected (already covered), risk noted** | Criteria exist: tie-break rule 6, the hardware paragraph and LABELLING_GUIDE.md. The concern is real in the data, though: `unknown` is SCOUT's weakest class on held-out (F1 0.40, docs/SCOUT.md). |
| 3 (Minor) | contiguous line ids 1..n are too strict | **Rejected** | Bundles are built by our deterministic code (K1), never by a model; strict ids make "cite line 7" unambiguous and catch builder bugs. |
| 4 (Minor) | citation check depends on the caller passing `context` | **Accepted as a Week 11 item** | True: without `context={"line_ids": ...}` a citation is not checked. SCOUT always passes it (test K04). DETECTIVE and JUDGE must do the same, each with a test that a foreign line id is rejected. |
| 5 (Minor) | `security_suspected` has no real data | **Accepted (already disclosed)** | Stated above and in LABELLING_GUIDE.md weakness 5; a code rule now also refuses `security_suspected` without an authentication/permission failure in the evidence (docs/SECURITY.md). |

DONE-WHEN check (done by hand, since the review did not do it): each of the 8 planned faults in
the table above maps to exactly one category, by a numbered tie-break rule.
