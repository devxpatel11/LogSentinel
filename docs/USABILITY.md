# Usability (Week 14, O3)

**Status.** The protocol below is ready. The three sessions with real people are the **owner's
task** and have **not been run yet**: no participant data is invented here. Until then, section 3
records a heuristic review done by Claude against the same three tasks, and the two cheapest
problems it found are already fixed (section 4). Those fixes are labelled as coming from the
heuristic review, not from participants.

## 1. Protocol (fixed before any session)

**Participants.** Three people who did not build LogSentinel; ideally one who has handled a
production incident, one developer, one non-developer. Each session ≤ 20 minutes, on the laptop,
stack running, 10+ analysed incidents loaded (`scripts/load_demo_incidents.py`).

**Script read to each participant (word for word).**
"This tool looks at server logs and suggests what went wrong. I am testing the tool, not you.
Please think aloud. I will not help during the tasks; if you are stuck for two minutes, say so and
we move on."

**Tasks** (wording chosen not to name any screen element):

| # | Task | Success criterion (decided before the sessions) | Failure |
|---|---|---|---|
| T1 | "Find the most recent problem the system detected." | opens the newest incident within 60 s | wrong incident, or > 60 s |
| T2 | "What does the system think caused it, and how sure is it?" | names the cause of H1 **and** says whether it is supported or only partly supported (or that nothing was verified) | states a partial or rejected cause as fact, or quotes the confidence number as a probability |
| T3 | "Tell the system whether its first suggestion was right." | a feedback answer is saved (the "Saved" message appears) within 90 s | not saved, or saved on the wrong hypothesis |

**Observation.** Silent; the observer notes time per task (stopwatch), hesitations (> 5 s without
action), wrong clicks, and exact quotes. If asked for help: "What would you try?" — nothing more;
after 2 minutes stuck the task is recorded as failed.

**After the tasks** ask: (1) "What did *partial* mean to you?" (2) "What did the confidence number
mean to you?" (3) "Was anything shown as certain that you were not sure about?"

**Recording.** One table row per participant and task (time, success, hesitations, quote); then the
top five problems by (number of participants affected × severity) and the two cheapest fixes.

## 2. Sessions (owner, pending)

| Participant | Background | T1 time / ok | T2 time / ok | T3 time / ok | "partial" meant… |
|---|---|---|---|---|---|
| P1 | | | | | |
| P2 | | | | | |
| P3 | | | | | |

## 3. Heuristic review (Claude, 2026-12-14; not a substitute for the sessions)

Walking through T1–T3 on the seeded test incidents and checking the pages against the masterbook's
presentation rules (an unverified hypothesis must never look like fact):

| # | Problem | Task | Severity | Cost to fix |
|---|---|---|---|---|
| 1 | The list's "Cause verified?" column said **yes** also when JUDGE found the cause only *partially* supported, so a partial cause looked verified from the list | T2 | Major (misleading) | tiny (template) |
| 2 | The note field came **after** the feedback buttons; a click submits at once, so a note typed afterwards is lost | T3 | Minor | tiny (template) |
| 3 | "PARTIAL" is shown without saying what it means | T2 | Minor | tiny (one sentence) |
| 4 | Times are UTC only; a participant in another time zone may pick the wrong "most recent" | T1 | Minor | small (show local time too) |
| 5 | Confidence is a bare decimal (0.70); readers may take it as a probability despite the note | T2 | Minor | medium (needs wording tested with people) |

## 4. Fixes made (from the heuristic review)

1. **Problem 1:** the list now shows `supported`, `partial only` (amber badge) or `no` instead of
   yes/no (`app/web/templates/list.html`).
2. **Problem 2 (+3):** the note field comes before the buttons with the placeholder "optional note
   (type it first)", and the detail page explains *supported* and *partial* in one sentence above
   the hypotheses (`app/web/templates/detail.html`).

Both are covered by `tests/test_incidents_api.py::test_ui_labels_partial_rejected_and_fallback`.
Problems 4 and 5 wait for the sessions: if participants misread the confidence number, it becomes
the first Week 15 fix.

## 5. Interface scope decision

The masterbook suggests Jinja2 + HTMX. The interface uses Jinja2 with **no JavaScript at all**
(plain HTML forms, a Content-Security-Policy with `script-src 'none'`): the three tasks need no
partial page updates, and a page that runs no script cannot be turned into a cross-site-scripting
attack by a log line or a model answer. The cost is a full page reload after each feedback click.

**Post-release frontend (2026-12-22).** The interface grew a public home page that explains the
pipeline in plain words, an overview, analysis progress on the detail page, runbook search and a
form to paste log lines, in the project palette (navy #081F4D, blue #2563EB, white, ink #0F172A,
line #CBD5E1). The no-JavaScript rule was kept: animations are CSS only (switched off under
`prefers-reduced-motion`), live progress is a meta refresh every 10 s while work is pending, and
the bar widths are CSS classes because the Content-Security-Policy also forbids inline styles.
Tests: `tests/test_web_pages.py` (every page checked for scripts, inline styles and handlers).
The three usability sessions above were not run on either version; they remain an owner item.

## 6. CRITIC review of the interface (O1, local model, verbatim in `docs/agents/reviews/week14_o1_critic_ui.md`)

qwen3:8b, temperature 0, on the three templates and the routes. Verdict APPROVE WITH CHANGES, 5 findings.

| Finding | Decision |
|---|---|
| Major: a "partial" hypothesis could look like a fact | **Already addressed.** The badge reads "PARTIAL — only partly supported", the sentence above the hypotheses says to treat partial as "a lead, not a finding", and the list says `partial only`. The finding quotes the code that does this. No further change |
| Major: rejected hypotheses could look valid | **Already addressed.** They sit in a closed `details` block titled "rejected by JUDGE (not causes)", with a red `rejected` badge and the cause struck through |
| Major: the fallback banner does not say the summary is unverified | **Rejected, factually wrong.** The banner says "no cause was verified … an automatic summary built without a model" (`role="alert"`) |
| Minor: the feedback form does not say what it rates | **Accepted, fixed.** Each form now asks "Is H1 right?" (or "Is this analysis right overall?" for the whole incident); asserted in `test_ui_labels_partial_rejected_and_fallback` |
| Minor: the list's verdict column could show several verdicts | **Rejected.** The template reduces the verdicts to exactly one of `supported`, `partial only`, `no` (tested) |

The Week 12 gate also changed one label: the report heading now says who wrote the report ("built
by code from the verified causes above; no language model wrote it" by default, or "written by the
SCRIBE model and fact-checked by code" when SCRIBE is switched on); tested in the same test.
