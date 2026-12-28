---
title: "Sprint Reporting Standard"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-17T17:51:06Z"
updated: "2026-11-17T17:51:06Z"
---

# Sprint Reporting Standard

**Document ID:** GB-STD-SPRINT-001

**Programme:** The Golden Braid

**Document Type:** Reporting Standard

Version: 1.5

**Owner:** ALEK

**Status:** Active — consolidated from ALEK prompt, with Sprint closure format added under AIDM-DES-029

Last Updated: 28 December 2026

**Authority:** Project Owner; maintained under Engineering Standards §7

**Purpose:** Single authoritative standard for Sprint baseline, revisions, and closure. Applies to all Golden Braid projects.

## 1–3. Sprint Baseline and Revision Standard (ALEK original)

**Sprint Baseline and Revision Reporting Standard**

**Mandatory for every new Sprint Plan and every Sprint Plan revision.**

ALEK must produce a complete, consistent planning package containing three components:

  1. **Sprint Capacity Allocation**
  2. **Agent Workload**
  3. **Sprint Baseline Plan in Markdown**



The three components are maintained together on a single OneNote page:

**Data Science → Golden Braid → Project Management → Sprint Plans → Sprint N**

Version the Sprint Plan document independently from software. Each baseline identifies the approved formal application target (MAJOR.MINOR.PATCH) and each ordinary iteration's internal patch version. Planning revisions do not create software releases. ALEK and owner approve material changes; no unapproved target is released.

Every revision must reproduce all three components with updated figures. Never provide only the changed portion unless the Project Owner explicitly requests a partial update.

**1. Sprint Capacity Allocation**

Display a compact capacity breakdown showing the distribution of available Sprint hours.

Use a simple visual allocation bar where the interface permits, together with a Markdown table that remains readable when copied into OneNote.

**Required categories:**

**Category** | **Hours**  
---|---  
Committed baseline work | Calculated  
Stretch / provisional work | Calculated  
Protected Sprint buffer | Agreed  
Available for new work | Calculated  
**Total Sprint capacity** | **Agreed capacity**  
  
**Calculation:**

Available capacity = Total capacity − Committed work − Stretch work − Protected buffer.

Identify work that has no estimate and explain that it is excluded from numerical capacity calculations.

Do not double-count work appearing in multiple views or statuses.

Completed work remains part of the Sprint's consumed capacity. Do not treat completed work as newly available capacity.

Distinguish the capacity allocated at baseline from actual effort consumed when actuals are available.

Protected buffer is not automatically available for ordinary backlog allocation.

**2. Agent Workload**

Produce a workload table listing every Braider:

  - ALEK
  - BON
  - COSTA
  - DAVOS
  - ESTER



Show story counts by iteration, plus provisional/TBC work, total story count and estimated hours.

**Standard format:**

**Agent** | **1.1** | **1.2** | **1.3** | **Other/TBC** | **Total** | **Est. hours**  
---|---|---|---|---|---|---  
ALEK |  |  |  |  |  |   
BON |  |  |  |  |  |   
COSTA |  |  |  |  |  |   
DAVOS |  |  |  |  |  |   
ESTER |  |  |  |  |  |   
**Total** |  |  |  |  |  |   
  
Adapt the iteration columns to the current Sprint, including planning and closure iterations where appropriate.

**Rules:**

  - Count actual tracked stories, not informal subtasks.
  - Include PLAN Tasks in ALEK's workload.
  - Distinguish committed and stretch workloads.
  - Do not assign expected Developer Story counts before BON has elaborated them.
  - Identify unestimated work separately.
  - Reconcile agent-hour totals with Capacity Allocation.
  - Highlight material workload concentration or bottlenecks.



A brief workload assessment should identify major risks, particularly excessive concentration of design or UAT responsibility with BON.

**3. Sprint Baseline Plan — Markdown**

Produce a complete, copy-ready Markdown plan suitable for OneNote.

Use the following structure:

**Header**

  - Sprint number and name.
  - Programme and project.
  - Baseline document version, separately approved formal Sprint application release and internal iteration patch sequence; objective-driven Sprint/release alignment.
  - Total capacity and protected buffer.
  - Primary participating agents.



**Sprint Objective**

  - Broad Sprint mission.
  - Expected outcomes.
  - Distinction between objectives and confirmed Story commitments.



**Iteration Zero — Sprint Planning**

  - PLAN Task and owner.
  - Estimate and current status.
  - Planning activities and outputs.



**Execution Iterations — One section per iteration**

  - Iteration identifier.
  - Currently allocated Story count and estimated hours.
  - Story IDs, titles, agents and estimates.
  - Brief description of planned work.
  - Known dependencies.
  - Unallocated capacity or expected spawned work where relevant.
  - Review and transition arrangements.



Iteration sections describe allocated work and expected outcomes, not independent fixed iteration missions.

**Iteration Transitions**

  - Explicit PLAN Tasks.
  - Owner and estimate.
  - Review, backlog reconciliation, reprioritisation and next-iteration allocation activities.



**Final Iteration — Sprint Closure**

  - Closure PLAN Task.
  - Agent and estimate.
  - Acceptance review, carry-forward work, lessons learned and master-plan updates.



**Stretch and Unscheduled Work**

  - Candidate stories not yet committed.
  - Priorities and estimates where known.
  - Conditions affecting admission into the Sprint.



**Capacity and Workload**

  - Consistent with the two reporting components above.
  - Include protected buffer and available capacity.



**Baseline Management Rules**

  - Story elaboration and ownership.
  - Admission of newly created Developer Stories.
  - Developer BUILD → technical TEST (self or another developer) → classification-specific completion: Functional to BON UAT Testing, then BON to Complete assigned ALEK; Technical straight to Complete assigned ALEK after technical tests; Hotfix ALEK → ESTER → ALEK.
  - Treatment of incomplete work.
  - Revisions and acceptance authority.



**Sprint Plan Revisions**

When revising an existing Sprint Plan:

  1. Review the latest available Airtable Story register and existing approved baseline.
  2. Identify added, removed, completed, deferred or rescheduled stories.
  3. Recalculate all capacity and workload figures.
  4. Update every affected iteration section.
  5. Preserve completed work and historical planning decisions.
  6. Increment the baseline version.
  7. Provide a concise summary of material changes since the previous version.
  8. Reissue all three mandatory components together.



Never infer that a proposed reassignment or Story creation has already been recorded in Airtable. Verify the live register before reporting a change as completed.

If the current register is unavailable, explicitly state which supplied baseline or snapshot is being used.

**The Capacity Allocation, Agent Workload and Markdown Sprint Plan must always reconcile numerically.**

**Reporting Style**

Use concise, readable tables and direct operational language.

Avoid decorative prose and unnecessary ceremony.

The Sprint Plan should be detailed enough to guide execution without duplicating full Story specifications.

The Project Owner should be able to paste the resulting planning package directly into OneNote with minimal editing.

## 4. Sprint Closure Report — Standard

Every ordinary iteration ends with an internal versioned patch checkpoint (publication optional). Record exact accepted main SHA/VERSION, CI and classification-appropriate acceptance, included/omitted stories, actuals, normal-user deployment, runtime version/health/smoke, rollback target and tag/publication outcome. A failed gate blocks success. The formal Sprint milestone requires owner GO and verified annotated tag/GitHub Release before closure. ALEK aggregates accepted Story Release Notes and records objective/carryovers; unfinished Stories are not released as complete.

**Required closure/release header:** Sprint number/name and mission; project/programme; report/document ID and document version; owner ALEK and closure date; approved Sprint Plan baseline version and target application version; **actual published release version, Git tag, complete Git commit SHA and build identity** ; GitHub Release and verification reference; status (Closed, Closed with Carryover or Deferred closure); Project Owner approval/exception decisions. Do not confuse the report version with the software release version.

**Required report outline:**

  1. **Executive outcome:** Original Sprint objective and result, with explicit evidence and any unresolved objectives
  2. **Accumulated Story Release Notes:** Gather Release Notes from completed, **classification-appropriately accepted** Stories included in the Sprint release: Functional requires BON UAT, Technical requires developer-led technical testing and Complete/ALEK assignment, Hotfix requires ALEK verification. Preserve JiraID, type/classification, developer/tester, delivered result, relevant artifact links, executed tests and limitations. Concisely reconcile against the Sprint objective without inventing or duplicating details. Report unfinished/unaccepted work separately as carryovers, not released capabilities. The resulting Sprint Closure Report is the authoritative release report and basis of the linked GitHub Release summary.
  3. **Capacity reconciliation:** Baseline capacity, protected buffer, planned/estimated hours, actual effort available, consumed, variance and remaining capacity; retain completed work in consumption; flag missing actuals
  4. **Agent workload:** Estimated versus actual hours where recorded, bottlenecks and UAT concentration
  5. **Quality and acceptance:** Report passed and failed unit, regression, integration, performance and Functional UAT evidence as applicable, known defects and unresolved work. Do not mistake passing unit tests for required Functional UAT; do not require BON UAT for Technical Stories. Verify final Complete/ALEK assignment where appropriate.
  6. **Carryovers and deferrals:** Unfinished Story IDs, dispositions and accountable owner; proposed versus formally approved allocations must be distinguished
  7. **Risks and lessons:** Material decisions, process improvements and residual risks
  8. **Next actions:** Agreed changes to master plan, next Sprint proposals and unresolved approval actions



**Closure footer:** Document version and updated date; short document change history; Project Owner approval/decision reference; relevant Sprint baseline and Airtable register links when those are external references. Do not include a link back to this same document.

Formal closure verification: accepted clean main, exact source-matched CI and prior classification-appropriate Story acceptance, approved VERSION, full SHA/build identity, runtime smoke, unique annotated tag and verified GitHub Release URL, owner GO and any explicit exceptions. END has no new Functional UAT. Reconcile objective, capacity, workloads and actuals; distinguish internal checkpoints from published formal release. The Sprint Closure Report is authoritative.

## Document Control

Change History: 2026-11-17 | BON | v1.0 — Extracted original ALEK reporting rules and introduced closure report. 2026-11-17 | BON | v1.1 — Sprint-aligned release version, publication-before-closure and report aggregation under DES-030. 2026-11-17 | BON | v1.2 — Corrected Functional versus Technical testing/handoff and classification-specific acceptance for the Sprint release report under DES-031. 2026-11-17 | BON | v1.3 — Corrected Hotfix handoff developer identity to ESTER (DES-031).

**Related Documents:** Engineering Standards §7; Sprint and Iteration Planning Rules; ALEK prompt (operational role); current Sprint baseline.

## 5. Critical-Path Diagram and Dependency Network — Mandatory Planning Deliverable (v1.4, 20 November 2026)

**Project Owner direction, effective now:** In addition to the three components prescribed in §§1–3, every new Sprint Plan, every finalized/rebaselined Sprint Plan revision, and **every individual Iteration Plan and iteration-transition report** MUST include a **current, readable, rendered critical-path/dependency diagram**. This makes **four** mandatory elements in a Sprint planning package: (1) Capacity Allocation, (2) Agent Workload, (3) Sprint Baseline Plan, (4) Critical-Path Diagram. The v1.4 requirement supersedes the earlier v1.3 statements that the Sprint planning package has only three components; it supplements, but does not replace, the numerical tables and prose.

**ALEK owns diagram preparation and maintenance.** Create the first diagram during Sprint Iteration Zero / baseline planning; update it at each Sprint baseline revision and **each transition between iterations** (including entry into **Iteration END**). Each transition PLAN Task must include this work in its estimate, record the updated diagram's OneNote page link in Airtable, and cite the state/actuals and source register from which it was drawn. A previous iteration's graphic is not sufficient if dependencies, completed work, blockers, handoffs, scope or statuses have changed.

### 5.1 Minimum diagram content

  - **Real tracked work:** Show Story/PLAN JiraIDs or unambiguous short labels, assigned Braider/owner and relevant Sprint / iteration. Differentiate **completed** , **in progress** , **next/queued** , **blocked** , **UAT awaiting acceptance** , and **stretch / not committed** ; add a small legend. Do not present proposed work as already accepted.
  - **Precedence arrows:** Make true technical/design dependencies explicit (e.g. Design signoff → dependent Build/TEST; merged shared-contract/runtime → consuming application adapter; developer Build/TEST → BON independent Functional UAT → release eligibility). Distinguish **hard blockers** from information handoffs and coordination edges; identify which work can proceed **in parallel** without contradicting those dependencies.
  - Flow and exit gates: show every ordinary iteration's internal patch checkpoint, accepted source, developer demonstrations, relevant testing/coverage and BON UAT, then final release-only END and closure. Functional work can span ordinary iterations but cannot be counted in an accepted patch until accepted; do not postpone UAT to END. Internal patches need not be publicly published.
  - **Risk / scope:** Flag contested or unresolved design decisions, underestimated estimates, unavailable prerequisites, missing acceptance evidence, unestimated candidates and deferred work. If a path depends on an owner decision, display that decision as an explicit gate rather than silently treating it as resolved.
  - **Time and meaning:** Show date, plan version and source register snapshot/source revision. Where reliable estimates and a dependency network support formal CPM, optionally mark the actual computed critical path and float. Otherwise label the chart **“critical dependencies / likely schedule-sensitive path”** and **do not claim** mathematically proven critical-path duration or zero slack.
  - **Readability:** Use distinct node styles/visual hierarchy for BON Design, COSTA/DAVOS development, independent UAT, ALEK planning, and release. Keep crossing arrows, font size and visual density readable in OneNote. Group by iteration or dependency lane, not by unrelated feature lists. Do not use colour as the sole way to communicate status.



### 5.2 Artifact and OneNote publication requirements

  1. **Produce a rendered diagram** (PNG, SVG, PDF image/printout, or another compatible format). Embed it **inline** on the relevant **standalone Sprint Plan or Iteration Plan OneNote page** , so a reader can see it without opening an external app. Do not publish only a text description or list of dependencies.
  2. **Retain the editable source** (for example Graphviz DOT, Mermaid, or equivalent) in an accessible versioned repository or attach it to OneNote, and give the source location in the plan. Maintain a text-based edge list or concise dependency table alongside the graphic as a searchable/accessibility fallback; the source should be sufficient to regenerate the rendered image.
  3. For a **Sprint baseline** , depict the forecast across Iteration Zero, execution iterations, transitions, BON UAT and Iteration END; include committed versus P3/stretch work explicitly. For an **Iteration Plan** , redraw using the **actual state** at transition: completed nodes, open or failed tests, currently blocked work, changed dependencies and the forward path to later iteration/release.
  4. Link the finalized OneNote document from the corresponding **Airtable PLAN Story 's OneNote Link**, and cross-link it from the overarching Sprint Plan. Update diagram and source together when change is material; preserve prior versions or a brief change log rather than overwriting the history of accepted decisions.



### 5.3 Review and acceptance checklist (ALEK)

A Sprint baseline or iteration-transition PLAN Task is **not ready for approval/closure** until ALEK has (a) inspected live Airtable assignments/stages/estimates/owner-confirmed actuals and relevant merged GitHub/OneNote decisions, (b) checked the diagram's dependency arrows and statuses against those sources, (c) embedded a legible diagram with source link/attachment and text fallback on the specific OneNote plan, (d) reconciled critical gates, buffer and concurrent work with the numerical Sprint plan, and (e) recorded the OneNote URL in the Airtable PLAN Story. The existing requirement to obtain Project Owner-confirmed actual hours before closing the PLAN Story still applies.

**Reference example:** Iteration 2.2 — Plan v1.0 — Browser Gate and Combat Readiness (including its inline critical-path PNG). The example illustrates style and completeness; new diagrams MUST represent their own current Stories rather than merely copying the example.

**Document control:** 2026-11-20 | ALEK | **v1.4** — Project Owner made rendered, continuously updated critical-path/dependency diagrams mandatory for Sprint plans, every revision and every iteration transition. Four planning components now required; diagram publication, editable source, OneNote embedding, Airtable PLAN linkage and review gates added. Previous v1.3 change history remains valid.


## 6. Recurring housekeeping evidence — v1.5 addendum, 28 December 2026

For every ordinary iteration, identify the scheduled housekeeping Story and estimated capacity in the existing plan/diagram, with the iteration checkpoint depending on its disposition. At transition report the completed slot, acceptance and evidence link/PR/SHA (or no-change evidence), remaining work and explicit owner-approved carry-forward, and next scheduled slot. Apply [iteration close-out](../process/iteration-closeout.md); do not create a separate plan/report solely for housekeeping. Existing release and capacity gates remain unchanged.
