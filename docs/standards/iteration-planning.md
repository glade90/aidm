---
title: "Sprint and Iteration Planning Rules"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-17T11:10:05.588Z"
updated: "2026-11-17T11:10:05.588Z"
---

Sprint and Iteration Planning Rules

Version: 0.4 — recurring housekeeping phase added 28 December 2026; earlier v0.2/v0.3 requirements retained

**Owner:** ALEK · **Approval:** Project Owner

**OneNote location:** Data Science → Golden Braid → Project Management → Sprint & Iteration Planning Rules

**Scope:** Programme-wide; applies to AIDM and future Golden Braid projects

Related framework: Engineering Standards (current governing version).

1. Purpose

Establish a lightweight, repeatable method to convert broad objectives into selected work, elaborate that work, schedule near-term execution, and deliberately end a Sprint. The system is designed for AI-assisted specialist Braiders working across projects and epics, with minimal unnecessary ceremony.

A Sprint is an **outcome-oriented planning horizon**. An Iteration is a **work-selection and execution horizon** , not a mini-sprint with its own mission.

2. Definitions

  - **Sprint:** A collection of work pursued under a broad, deliberately flexible mission; the initial planning assumption is approximately **20 combined work-hours**. It can span multiple projects/epics and finish only portions of parent stories.
  - **Sprint mission:** A directional statement of desired progress, initially aspirational; reassessed after elaboration and estimates. No promise that every aspirational component will be completed.
  - **Iteration:** The next approximately **5–10 combined work-hours** of executable work. Each may contain unrelated PLAN, DESIGN, BUILD, developer TEST and BON UAT tasks. **No separate iteration goals** and no fixed phase-specific allocation.
  - **Iteration Zero (I0):** Mandatory opening planning iteration. ALEK starts the Sprint Planning PLAN Task, establishes the mission, selects candidate stories for discussion, works with BON to elaborate and estimate, and prepares the first executable iteration. Ready work may start in I0.
  - Iteration transition: ALEK reviews accepted results, new tasks, estimates, capacity and carryovers; records the internal patch checkpoint and updates next-iteration allocations and dependencies.
  - Final iteration (END): release-only exact-source regression, smoke, owner GO, formal tag/publication and Sprint Closure PLAN. No new Design, feature Build or independent Functional UAT; unfinished work is explicitly carried forward.
  - **Story decomposition:** Work can be elaborated to any useful depth (1:N, recursively). **No fixed tracked Level field** is required. Developers may discuss finer-grained subtasks without board entries.
  - **Owner / responsibilities:** ALEK owns programme planning, prioritisation decisions and closure. BON owns design elaboration, developer-story generation, developer coordination and UAT. COSTA and DAVOS build and technically test; ESTER handles approved rapid fixes/prototypes.



3. Work queues and planning metadata

Six board queues: **Project Backlog → Sprint Backlog → Iteration Backlog → In Progress → UAT Testing → Complete**. These are mutually exclusive current locations, not separate copies of an item. A parent can remain open while child work moves through the board.

Every newly created Story/Task starts in **Project Backlog**. Sprint ID, Iteration number and parent reference, when used, are independent of queue and survive later queue changes. Stage remains Plan, Design or Development.

Priority policy

**Leave the Project Backlog unprioritised by default.** Exception: a genuinely urgent item requiring action before the next normal Sprint planning review; record why it is urgent. There is currently no such exception.

Priority is **relative to the Sprint mission** , not an intrinsic lifelong property of a Story. After stating the mission, ALEK selects candidates for the Sprint Backlog and assigns provisional priorities **only within the Sprint context** :

  - **P0:** Necessary for the Sprint's minimum useful outcome or unblocks it.
  - **P1:** Important contribution to the mission if capacity permits.
  - **P2:** Desirable/stretch work or exploratory additions.



Discuss and refine priorities after story breakdown and estimates. New work returning to the Project Backlog should revert to **Unprioritised** , unless a specific urgent exception is approved. Do not label the entire Programme backlog P0/P1/P2.

4. Sprint Planning — mandatory process in Iteration Zero

  1. **State the broad mission.** Describe the direction of the Sprint and examples of useful evidence, leaving room to make it more or less ambitious after estimates. Cross-epic and partial-epic outcomes are normal.
  2. **Review capacity and constraints.** Use ~20 combined work-hours as the starting envelope, including planning, collaboration, build, tests, UAT and closure; revise deliberately if actual capacity differs. Identify dependencies or access blockers.
  3. **Identify relevant candidates.** Inspect the unprioritised Project Backlog for work that can advance the mission. Move selected candidates to the Sprint Backlog **without implying all parent stories will finish**.
  4. **Assign provisional Sprint priorities.** Set P0/P1/P2 based on the mission, not on the order in which stories were created. Focus detailed discussion on the most valuable candidates and blockers.
  5. **Elaborate selectively.** ALEK and BON discuss the selected Stories. BON may create nested Design Tasks and Developer Stories as required; BON defines developer acceptance criteria and UAT scenarios. Existing items should be reused rather than duplicated. Do not elaborate the whole Project Backlog.
  6. **Estimate actionable work.** Obtain effort estimates for DESIGN and BUILD/TEST stories; include review, UAT and integration overhead. ESTER shortcuts are explicitly flagged. Do not add a parent's rough allowance to the sum of its children: **avoid double-counting**.
  7. **Reserve capacity for known large parents.** If a parent is certain to spawn work during the Sprint but its breakdown is not yet complete, keep a clearly marked **provisional capacity allowance**. Replace the allowance with child estimates as BON elaborates; never count both. An allowance is not a commitment to close the parent.
  8. **Reassess ambition and scope.** Decide whether the mission is overly or insufficiently ambitious. Identify a  _minimum useful outcome_ and  _stretch outcomes_ , and move excess candidates back to the unprioritised Project Backlog.
  9. Create an adjustable dependency/readiness-based iteration map with a budgeted internal version checkpoint for every ordinary iteration and a formal release and Sprint Closure task at END.
  10. **Plan the next Iteration.** Select only the immediately actionable work for the next ~5–10 hours; confirm owners and required handoffs for that batch. Announce the breakdown to the Braiders. Start work when ready.



Sprint Plan record — required contents

  - Sprint ID/title; broad mission and why it matters.
  - Capacity assumption, risks and important dependencies.
  - Selected parent stories / PLAN tasks and cross-epic scope.
  - Sprint-relative P0/P1/P2 rationale (after mission definition).
  - Elaborated work and estimated effort; clearly identified provisional allowances for parents not fully broken down.
  - Minimum useful outcome and stretch outcomes, plus what is explicitly outside scope.
  - Baseline iterations and tentative contents, including I0, each internal patch version/checkpoint and formal END release/closure.
  - First executable Iteration Backlog and handoff expectations.
  - Open questions / decisions and where the plan is documented.



A Sprint Plan is a **living OneNote record** , not an immutable contract.

5. Iteration planning and execution

An Iteration has only assigned work to accomplish. Work items in one batch may have different parents, projects, stages and maturity. Examples in the same iteration: BON elaborates a geometry Design Story; COSTA builds a repository change; DAVOS tests a tool interface; BON performs UAT on a separate Developer Story; ALEK updates a PLAN Task.

For each new Iteration:

  1. Review completed and in-flight work, blocked items and realistic remaining Sprint capacity.
  2. Accept the current breakdown, including new Developer Stories spawned by BON from existing Design Stories.
  3. Decide whether each newly spawned child belongs in the **current Sprint** or returns to **Project Backlog**. Use the mission, priority, dependencies, quality risk and remaining capacity, not parent membership alone.
  4. Re-estimate impacted work; replace provisional parent allowances as details become available; do not double-count.
  5. Re-rank work **within the Sprint** , shift unstarted work between Sprint Backlog and the next Iteration Backlog, and leave genuine in-progress/UAT work in its active queue.
  6. Decide whether to maintain, reduce or explicitly extend the tentative iteration count. Record deviations from the baseline.
  7. Assign the next ~5–10-hour batch and communicate relevant handoffs.



Handling changes

  - **New child story:** Default to Project Backlog first. ALEK explicitly admits it to the Sprint if it is mission-relevant and affordable; otherwise it stays in Project Backlog, unprioritised.
  - **New blocker or urgent defect:** Discuss at the next transition, or immediately if it prevents safe work. Reallocate capacity deliberately; ESTER may be invoked for an agreed hotfix.
  - **UAT rejection:** Return the same Developer Story to its developer for fix/TEST and re-enter BON UAT. Do not automatically create duplicate defect stories.
  - **Scope growth:** Prefer completing a smaller, integrated, accepted slice over opening many incomplete parents.
  - **Unfinished item at Sprint end:** Preserve its actual queue/status, report it as a carry-over and reselect in a future Sprint. Do not close it merely because the Sprint ended.



6. When to stop the Sprint

ALEK plans the iteration forecast and budgeted patch checkpoints. At END reconcile accepted scope, carry over incomplete work and verify the approved formal release before Sprint closure. Closure need not await clearance of every backlog item.

The closure review asks:

  - What accepted, verifiable software/process capability now exists?
  - How much effort was used versus the initial envelope?
  - Did we achieve a useful subset of the broad mission? What was deferred or changed?
  - Which Developer Stories passed BON UAT? Which parent Design Stories, if any, can ALEK close?
  - Which items are unfinished, blocked, returned to Project Backlog or suggested for the next Sprint?
  - What new risk, dependency, technical decision or engineering standard was learned?
  - Should we close, explicitly authorise one additional iteration, or conclude early?



**Sprint Closure and Design Story closure are different decisions.** ALEK updates the master plan and records outcomes; BON validates developer deliverables. An additional iteration requires an explicit planning decision rather than endless roll-over.

7. Documentation and communication

Use OneNote as the programme's governance record:

Data Science → Golden Braid → Project Management: Engineering Standards; Sprint & Iteration Planning Rules; individual Sprint Plans; Sprint Closure reports. Project-specific details belong under their project page (e.g. AIDM). Braider role prompts belong under Prompts.

Airtable (Golden Braid base → Stories table) is the authoritative work-item register, including JiraID, ownership, Stage, Priority, Sprint and Iteration allocations, estimates and parent-child relationships. GitHub is authoritative for versioned code, executable prompts, tests and code-coupled technical documentation. OneNote remains the governing documentation repository. Share summaries, links, assumptions and acceptance evidence explicitly; separate Braider conversations do not automatically share live state.

8. Adoption

This v0.1 process is proposed for Programme-wide adoption. Revise it after Sprint 1 on the basis of friction, actual capacity and delivery evidence. Avoid creating process rules purely to satisfy the process.

## 9. Iteration-Transition Diagram Rule — v0.2 Addendum, 20 November 2026

**Project Owner-approved requirement:** ALEK shall include a newly created or substantively refreshed **critical dependency-path diagram** in **each Sprint Plan and each standalone Iteration Plan**. Refresh it at every Sprint Plan revision and at every iteration transition, including entry to the final release/closure iteration. This is mandatory even when the work is primarily planning, testing or UAT. The normative format and acceptance criteria are in **Sprint Reporting Standard (GB-STD-SPRINT-001) v1.4 §5****, which adds this as the fourth required planning component.**

Operational sequence during Iteration Zero: ALEK creates a Sprint PLAN Story, retrieves commitments/dependencies, drafts a rendered dependency network with editable source in OneNote, allocates internal patch checkpoints at every ordinary iteration and the formal Sprint release at END, and validates capacity against the owner-approved budget (20h default unless explicitly revised).

At each transition ALEK executes the budgeted iteration checkpoint/transition PLAN Story, verifies accepted scope and exact-source patch receipt, refreshes the dependency diagram, publishes and links the next iteration plan, reconciles remaining budget and workload and records owner-confirmed actuals. A single planned checkpoint may cover release and transition evidence; do not create duplicate PLAN tasks merely for administrative ceremony.

At each ordinary iteration transition, refresh the dependency graph, complete relevant BON Functional UAT and developer tests, record accepted work and carryovers, and verify the internal versioned patch checkpoint under Engineering Standards §8. END is release-only: final exact-source regression, owner release GO, annotated tag/GitHub Release and Sprint Closure PLAN; no new BON UAT. Retain historical diagrams; distinguish dependency paths from demonstrated CPM duration. Parallel work proceeds wherever real dependencies permit.

**Existing Sprint 2 example:** PLAN-015 (2.1→2.2) includes a standalone Iteration 2.2 OneNote plan with embedded diagram; PLAN-016 (2.2→2.3), PLAN-017 (2.3→2.END), PLAN-014 (2.END closure) provide subsequent checkpoints. Planning time is budgeted under the Sprint capacity and actual time must be confirmed by the Project Owner before completion.

**Document-control note:** 2026-11-20 | ALEK | v0.2 addendum — operationalized the Project Owner's mandatory critical-path diagram request; original lightweight Iteration definitions and working queues remain unchanged. The diagram requirement is active through Sprint Reporting Standard v1.4 even if older parts of this planning-rules document were originally marked a proposed v0.1 process.

## 10. Iteration documentation close-out gate — v0.3 addendum, 20 December 2026

Accepted work is closed in the iteration in which it was completed; only genuinely unfinished work carries forward. Before ALEK closes an iteration, the team updates every affected GitHub requirement, standard, persistent prompt, implementation guide and SQL source, then runs `python scripts/update_doc_indices.py` followed by `python scripts/update_doc_indices.py --check`. The source changes and generated indices are committed together and the commit/PR is cited in the closure evidence. See `docs/process/iteration-closeout.md`.

This gate does not move sprint/iteration plans into GitHub and does not add a new planning ceremony. It makes documentation and index currency part of the existing transition/close-out task.


## 11. Recurring engineering housekeeping phase — v0.4 addendum, 28 December 2026

Every ordinary iteration includes a distinct planned and budgeted housekeeping Story before the internal version checkpoint. Maintain the current owner-approved cycle of performance review and upgrades, documentation review and code health/refactor (4.7 performance, 4.8 documentation, 4.9 refactor, 4.10 performance, 4.11 documentation, 4.12 refactor). Continue across Sprint boundaries unless the owner explicitly changes the cadence. ALEK links the applicable standard and Story to the checkpoint and records acceptance or explicit owner-approved carry-forward, including the next scheduled slot. Apply [iteration close-out](../process/iteration-closeout.md), [GB-STD-DOC-REVIEW-001](documentation-review.md) and [GB-STD-PERF-001](performance-review.md). This is a work allocation and completion gate, not a new queue or separate ceremony. Preserve I0 and END roles; ordinary Story documentation updates remain mandatory.
