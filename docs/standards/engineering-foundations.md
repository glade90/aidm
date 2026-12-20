---
title: "Engineering Foundations"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-17T10:23:57.428Z"
updated: "2026-11-17T10:23:57.428Z"
---

**Engineering Foundations**

  


**Version:** 0.1 (proposed baseline)

**Date:** 17 November 2026

**Accountable owner:** ALEK (Programme Manager); approval by Project Owner

**Canonical location:** `docs/standards/engineering-foundations.md` in `glade90/aidm`. The OneNote URL in the migration metadata is retained only as provenance.

**Scope:** All Golden Braid software projects and applicable engineering workstreams, beginning with AIDM. Project-specific standards may extend, but not silently contradict, this framework.

  


**1. Purpose and principles**

Establish a lightweight, repeatable means of planning, designing, building, testing, accepting and maintaining software. The purpose is to enable fast, reliable progress across human-coordinated AI development conversations, **not** to maximise process or paperwork.

  1. **Working and verified outputs over apparent activity.** A ticket, document or conversation is not evidence that software works.
  2. **Incremental delivery.** Elaborate work just far enough ahead of development; never require every Design Story to finish before coding.
  3. **Clear authority.** ALEK owns programme planning and closure; BON owns design breakdown, developer coordination and independent UAT; COSTA/DAVOS own development and technical testing; ESTER is an optional RAD/hotfix developer.
  4. **Traceability without bureaucracy.** Requirements → Design Story → linked Developer Story → commit/PR → TEST → BON UAT → accepted deliverable. Developers' internal subtasks are not board records.
  5. **Reproducibility.** Code, dependencies, relevant prompts/configurations, tests and decisions must be reconstructable.
  6. **No silent assumptions or changes.** Record consequential decisions, failures, exceptions and deviations.
  7. **Reusable governance.** This framework applies beyond AIDM; each project can document justified additions.

  


**2. Documentation system and authority**

**AIDM engineering governance now lives in GitHub.** Start at `docs/READ_FIRST.md` and use `docs/INDEX.md`.

  - `docs/standards/` contains governing standards.
  - `docs/requirements/` contains AIDM requirements and accepted design baselines.
  - `docs/prompts/` contains maintained engineering-role prompts; executable runtime prompts remain under `aidm/resources/`.
  - `docs/process/` contains lifecycle procedures. Sprint and iteration plans remain in OneNote unless separately migrated.



**GitHub is the source of truth for code and code-coupled artifacts:** source files, tests, executable configuration, package metadata, database migrations, prompt files consumed by software, API contracts and development instructions. Keep a repository README and relevant technical documentation close to the implementation.

Use links and version references rather than maintaining conflicting copies. Changes to AIDM standards, requirements, persistent prompts and code-coupled decisions belong in GitHub; Airtable retains live Story and acceptance state. Separate Braider conversations do **not** automatically share state: send explicit handoff text and source links.

  


**3. Work-item model**

**Stage** identifies the kind of work: **Plan** , **Design** , or **Development**. **Level** identifies maturity/granularity: **Unelaborated** or **Task**. These are independent fields.

  - **PLAN Task:** ALEK-owned management deliverable: requirements, charter, epic plan, sprint planning, sprint closure, priorities, governance or programme update. Its completion is an accepted planning output.
  - **Design Story:** Assigned by ALEK to BON; usually starts **Unelaborated**. BON may split it into tracked **Design Tasks** , and creates linked **Developer Stories** when parts are implementation-ready. BON is responsible for end-to-end design delivery and UAT coordination.
  - **Design Task:** BON-owned, implementable design work or investigation under a parent Design Story. A delivery-bearing Design Task is complete only when its agreed breakdown and corresponding development work are accepted. A purely analytical Design Task may close on an accepted design artifact if explicitly scoped that way.
  - **Developer Story:** BON-generated and assigned to COSTA/DAVOS (or ESTER when appropriate), normally **Task** level. The **same story** progresses through **BUILD → TEST → BON UAT**. A failing UAT goes back to the same story for correction and retest.
  - **Developer subtask:** Optional internal developer breakdown; **not tracked as a separate List item**. It may appear in discussion, commit history or the closure report.
  - **Epic:** A programme-level grouping, not a requirement for one sprint to deliver the entire epic. Sprints can cross epics.



Each tracked child story identifies a parent ID. ALEK closes a parent Design Story only after BON confirms that all required child Developer Stories have passed UAT and that parent acceptance criteria are satisfied.

  


**4. Work queues (Airtable)**

Every item enters **Project Backlog**. The six mutually exclusive queue positions are:

  1. **Project Backlog** — inventory of proposed and future work.
  2. **Sprint Backlog** — selected for the current sprint's approximate 20-hour work envelope.
  3. **Iteration Backlog** — next 5–10 hours of assigned work.
  4. **In Progress** — active work; developer BUILD and TEST occur here.
  5. **UAT Testing** — developer has completed BUILD/TEST and returned the same story to BON.
  6. **Complete** — accepted and closed by the appropriate owner.



The **Sprint** and **Iteration** fields retain assignment history even after the Queue changes. **Queue is not Stage** , and moving a parent into a sprint does not mean its entire epic must complete. Where a story is blocked, record the blocker and revise queue/iteration assignments deliberately rather than silently treating it as done.

  


**5. Sprint and iteration management**

**Sprint:** ALEK sets one broad, intentionally flexible outcome. It may span multiple epics and partial features. Approximately **20 combined work-hours** is a planning envelope, not a deadline or fixed person-by-person budget. Select tasks with readiness, dependencies and value in mind; capacity is revised from experience.

**Iteration:** A small **5–10-hour batch of work items** , with no independent goal, theme or pre-set proportions. Design, development, technical testing, BON UAT and PLAN work may coexist, even when unrelated. Success means completing or making transparently documented progress on the assigned tasks; do not invent an iteration-specific product deliverable.

**Iteration Zero is mandatory:** ALEK creates a **Plan Sprint** PLAN Task, selects candidate scope and priorities, and works with BON to elaborate enough tasks. BON prepares designs, Developer Stories and UAT test cases, assigning actionable work to COSTA and DAVOS. ESTER joins only if needed. Publish work breakdown and explicit handoffs to all Braiders. Planning and initial bounded execution can overlap if work is ready.

**Execution iterations:** Select the next realistic 5–10-hour batch. Work can move independently through design, BUILD, TEST and UAT. Review blockers, priorities and remaining capacity before pulling the next batch.

**Final iteration:** Contains a **Sprint Closure** PLAN Task. BON supplies accepted work and outstanding UAT results; ALEK records achievements, unaccepted work, carry-overs, decisions and learning, and updates the master plan. **Closing a sprint does not close unfinished Design Stories.**

  


**6. Handoffs and quality gates**

**Ready for developer BUILD:** A Developer Story has a named owner, one primary parent, clear scope, relevant contracts/dependencies, acceptance criteria, and BON-authored UAT tests or explicitly identified test cases. Prototype spikes may have evidence-oriented rather than production acceptance criteria.

**Developer BUILD:** Implement the agreed increment on an identifiable branch/baseline; preserve modularity, type safety where useful, and error handling. Ask BON for clarifications rather than inventing requirements.

**Developer TEST:** Execute relevant unit, integration and contract tests; run lint/format checks; record commands, results, known limitations, commit/PR and setup instructions. A developer's tests do not substitute for UAT.

**BON UAT:** Independently execute acceptance tests against original requirements, record expected versus observed results, accept or return the _same_ Developer Story for correction/retest. BON also tests combined behaviour before declaring a parent Design Story ready for ALEK closure.

**Parent closure:** BON sends a completion report listing child IDs, accepted evidence, linked code, tests, documentation, open limitations and follow-on work. ALEK verifies and closes the Design Story and updates the programme plan.

  


**7. Engineering disciplines and minimum baseline**

**Source control and commits**

Use GitHub with a documented default branch, short-lived topic branches tied to story IDs, meaningful commits, reviewed pull requests where practicable, and no direct uncontrolled changes to the protected integration baseline. Select conventions in the initial repository Design Story; do not standardise every repo prematurely.

**Continuous integration**

Each active codebase should acquire a simple repeatable CI check early (e.g. GitHub Actions): install dependencies, format/lint checks and unit tests. A failing check should prevent a normal merge until explained or formally excepted. The CI pipeline itself must be tested by an intentional failure.

**Unit, integration, regression and agent evaluation**

Use a consistent Python test runner such as pytest for Python components. Tests must be deterministic where possible and cover meaningful behaviour, boundaries and error paths. Use mocked external dependencies for fast unit tests; add contract/integration tests at service seams. Agentic behaviours also need recorded fixtures, tool-call checks, model/prompt version capture and regression comparisons. Do not impose an arbitrary coverage percentage as a proxy for quality.

**Architecture and coding standards**

Agree on package layout, naming, formatting, typing, interface contracts, dependency rules and a small number of shared utilities. Prefer explicit inputs/outputs, testable components and narrow access to authoritative data. Record material alternatives in lightweight Architecture Decision Records (ADRs).

**Documentation**

Keep repository requirements, standards, prompts, handoffs, decisions and testing policies current. Sprint plans and historical closure reports may remain in OneNote. Keep README, setup commands, APIs, configuration examples and code-coupled technical notes in GitHub. A changed interface requires its documentation and tests to change together.

**Versioning and change control**

Use tagged releases and a human-readable changelog when a release-worthy baseline exists. Semantic versioning is a sensible default for published APIs/packages, not a mandate for every early prototype. Version prompts, model selection, rule profiles, tool schemas and database schema migrations whenever behavioural reproduction requires it. Tie test evidence to exact code and configuration versions.

**Configuration, secrets and security**

Never commit tokens, passwords, private company data or hidden game content into a public repository. Use environment-based configuration, a safe example config and restricted tool permissions. Keep approved corporate work strictly in authorised environments. Segregate player-visible information from DM-only state in AIDM.

**Observability and recovery**

Produce structured error logs, correlation IDs and useful traces for agent/tool interactions; record model identifiers, token/cost metrics when applicable. Make state-changing operations validated, retry-safe and auditable. Add database migrations, backups, health checks and recovery as persistence and deployment become real.

  


**8. ESTER — expedited RAD/hotfix path**

ESTER can handle a small prototype, urgent fix or unblocker without full Design Story elaboration when ALEK/BON explicitly approve the exception. Record the requested change, risk, owner, code reference, minimum reproducible test and BON acceptance. Apply follow-up documentation and formalisation where the prototype becomes permanent. **RAD means reduced ceremony, not untested untraceable changes.**

  


**9. Evidence, reporting and review**

A practical delivery report identifies: story ID and parent, responsible Braider, changed files or artifact links, implementation notes, tests run/results, BON UAT outcome, unresolved issues and recommendation for closure. A sprint closure note identifies completed accepted work, incomplete/carry-forward work, actual effort if available, risks, decisions and next candidates.

ALEK reviews this Engineering Foundations document periodically and proposes amendments for Project Owner approval. Changes should be versioned and communicated to all Braiders. Project-specific technical standards belong in their repositories. At every iteration close-out, ALEK follows `docs/process/iteration-closeout.md` and verifies the generated indices before closure.

To pick up a draggable item, press the space bar. While dragging, use the arrow keys to move the item. Press space again to drop the item in its new position, or press escape to cancel. 

Toggle sidebar

Ctrl+Shift+S

To pick up a draggable item, press the space bar. While dragging, use the arrow keys to move the item. Press space again to drop the item in its new position, or press escape to cancel.
