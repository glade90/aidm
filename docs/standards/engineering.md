---
title: "Engineering Standards"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-17T13:47:54.634Z"
updated: "2026-11-17T13:47:54.634Z"
---

**Golden Braid — Engineering Standards**

Version: 0.3 — Local-first release and iteration checkpoint policy; recurring housekeeping and documentation approval

Date: 28 December 2026

**Accountable Owner:** ALEK — Programme Manager

**Technical Standards Owner:** BON — Business Analyst / Architect

**Approval:** Project Owner

**Scope:** All Golden Braid software projects

**Source:** Engineering Foundations v0.1

**Canonical location:** `docs/standards/engineering.md` in `glade90/aidm`. OneNote metadata is retained as migration provenance.

  


**1. Purpose**

Establish a consistent, lightweight and evolving engineering framework across the Golden Braid.

The objective is to support reliable software development by multiple AI engineering agents while preserving flexibility, maintainability and rapid progress.

This document provides:

  - Shared engineering principles.
  - A central reference for established technical standards.
  - Ownership of individual engineering disciplines.
  - A framework for maintaining and evolving standards as projects develop.



**Standards should emerge from practical engineering needs, not from attempts to anticipate every future design decision.**

This is a living document, not a comprehensive technical specification.

**2. Document Governance and Authority**

**2.1 Ownership**

**ALEK** maintains the document's overall structure, ensures relevant standards are addressed and coordinates significant changes.

**BON** defines, documents and maintains the technical standards through the corresponding Design Stories.

**The Project Owner** retains authority over material decisions and approval of governing standards.

Individual Design Stories are responsible for establishing or revising their respective sections.

**2.2 Relationship to Other Documents**

The Golden Braid Programme Charter governs programme structure, responsibilities and delivery principles.

The ALEK and BON prompts govern operational responsibilities and handoffs.

Sprint Plans govern specific Sprint objectives, capacity, assignments and iteration allocations.

Project documentation contains project-specific requirements and architectural designs.

This document governs common engineering standards.

Avoid duplicating detailed procedures across these sources. Where documents overlap, maintain explicit references and resolve inconsistencies.

**2.3 Documentation Repositories**

**GitHub** is the governing repository for AIDM standards, requirements, persistent engineering prompts, code-coupled design and implementation documentation.

Notebook: Data Science

Section: Golden Braid

  - **Project Management:** Engineering Standards, Sprint Plans, closure reports and programme governance.
  - **Project Pages:** Project-specific requirements, architecture and plans.
  - **Prompts:** Maintained Braider prompts and versions.



**GitHub** is the source of truth for code and code-coupled artifacts, including tests, executable configuration, package metadata, database migrations and technical interfaces.

Use references between GitHub, Airtable and deployed systems rather than maintaining conflicting copies. OneNote is archival for migrated AIDM material and remains the home of sprint plans and other Golden Braid strands unless separately migrated.

Separate Braider conversations do not automatically share information. Relevant decisions and handoffs must be communicated explicitly.

**3. Foundational Engineering Principles**

The following principles are established as the initial common baseline.

**3.1 Working and Verified Outputs**

Working, verified software takes precedence over apparent activity.

A completed conversation, ticket or design document does not demonstrate that software functions correctly.

Deliverables should have appropriate evidence of completion.

**3.2 Incremental Development**

Design, development, testing and acceptance should proceed incrementally.

Elaborate work sufficiently to support implementation without requiring every architectural question to be resolved in advance.

Avoid unnecessary dependencies that prevent otherwise ready work from progressing.

**3.3 Clear Separation of Responsibilities**

  - ALEK plans, prioritises and manages programme delivery.
  - BON designs, elaborates work, coordinates development and independently performs UAT.
  - COSTA and DAVOS implement and technically test software.
  - ESTER handles approved rapid development and corrective work.



Design Stories establish design deliverables and generate implementation work.

Developer Stories are independently tracked through BUILD and developer TEST. Functional items then enter BON UAT Testing before Complete (assigned to ALEK); Technical items undergo unit and applicable developer-led technical testing by COSTA, DAVOS or another developer, then enter Complete (assigned to ALEK) without BON UAT. Hotfix items use the expedited ALEK → ESTER → ALEK route.

Developer Stories are independently tracked through BUILD and developer TEST. Functional items then enter BON UAT Testing before Complete (assigned to ALEK); Technical items undergo unit and applicable developer-led technical testing by COSTA, DAVOS or another developer, then enter Complete (assigned to ALEK) without BON UAT. Hotfix items use the expedited ALEK → ESTER→ ALEK route.

A Design Story closes when its own accepted design and elaboration deliverables are complete. Its resulting Developer Stories continue through their individual implementation and acceptance lifecycles.

**3.4 Traceability**

Maintain sufficient traceability to understand why functionality exists, how it was implemented and how it was verified.

The normal relationship is:

Requirements → Design Story → Build Story → Code / Commit → developer TEST → \[Functional: BON UAT Testing\] → Complete (ALEK assignee). Technical: developer TEST may be performed by the implementing developer or another developer, with no BON UAT. Hotfix: ALEK → ESTER → ALEK.

Requirements → Design Story → Build Story → Code / Commit → developer TEST → \[Functional: BON UAT Testing\] → Complete (ALEK assignee). Technical: developer TEST may be performed by the implementing developer or another developer, with no BON UAT. Hotfix: ALEK → ESTER → ALEK.

Do not introduce additional tracking layers without a practical reason.

**3.5 Modularity and Maintainability**

Prefer software components with clear responsibilities, understandable interfaces and limited unnecessary dependencies.

Design for maintainability and reuse where these provide tangible benefits.

Avoid premature abstraction, elaborate frameworks and unnecessary generalisation.

**3.6 Reproducibility**

Software behaviour should be reproducible where practical.

Preserve the relevant code, dependencies, configurations, prompts, rules and test evidence needed to understand or reconstruct important results.

The degree of versioning and reproducibility required will be established through the corresponding standards.

**3.7 Security and Information Protection**

Protect credentials, confidential information and restricted application data.

Do not commit credentials or secrets to source control.

Maintain appropriate separation between information intended for different users, agents or services.

Security controls should reflect the actual risks of the project.

**3.8 Evidence-Based Quality**

Developers are responsible for technical testing.

BON independently verifies Functional Build Story acceptance criteria through upfront-specified UAT after developer testing. Technical Build Stories do not require BON UAT; developers carry out the necessary technical tests and assign completed Stories to ALEK. Hotfix verification is routed from ALEK through ESTER and back to ALEK.

BON independently verifies Functional Build Story acceptance criteria through upfront-specified UAT after developer testing. Technical Build Stories do not require BON UAT; developers carry out the necessary technical tests and assign completed Stories to ALEK. Hotfix verification is routed from ALEK through ESTER and back to ALEK.

Failed acceptance returns to the relevant Developer Story for correction and retesting.

Testing should provide meaningful confidence rather than satisfy arbitrary metrics.

**3.9 Proportionate Governance**

Engineering standards should support delivery, not obstruct it.

Record consequential decisions and material exceptions.

Allow justified experimentation, prototypes and streamlined RAD work while preserving appropriate traceability and verification.

**3.10 Continuous Improvement**

Standards may evolve as projects, tools and experience develop.

Avoid treating early technical choices as permanent constraints.

Changes should be documented and communicated to affected Braiders.

  


**Engineering Standards Register**

The following Design Stories own the initial engineering disciplines.

**Section** | **Engineering Discipline** | **Design Story**  
---|---|---  
4 | GitHub Repository and Commit Strategy | AIDM-DES-026  
5 | Continuous Integration | AIDM-DES-027  
6 | Automated Testing | AIDM-DES-028  
7 | Documentation and Knowledge Management | AIDM-DES-029  
8 | Versioning, Releases and Change History | AIDM-DES-030  
9 | Software Development Lifecycle | AIDM-DES-031  
10 | Architecture Standards | AIDM-DES-032  
11 | Internal Agent and Service Communication | AIDM-DES-033  
12 | Configuration and Secrets Management | AIDM-DES-034  
13 | Logging and Observability | AIDM-DES-035  
14 | LLM Agent Evaluation and Regression | AIDM-DES-036  
15 | Database and Test Data Management | AIDM-DES-037  
16 | Architecture Decision Records | AIDM-DES-038  
17 | Security and Permissions | AIDM-DES-039  
18 | Deployment and Recovery | AIDM-DES-040  
  
Each Design Story will establish the relevant standards, update this document and identify any necessary implementation work.

The sections below are intentionally incomplete. Their contents will develop as the corresponding Design Stories are undertaken.

  


**4. GitHub Repository and Commit Strategy**

**Design Story:** AIDM-DES-026

**4.1 Purpose**

GitHub provides source control, change traceability and a controlled mechanism for integrating software developed by multiple Braiders.

The strategy prioritises simplicity, reliability and incremental development. It avoids unnecessary branching complexity while preserving a stable, tested main branch.

**4.2 Repository Organisation**

Each independently managed Golden Braid software project will ordinarily have its own GitHub repository.

The initial AIDM repository will be named aidm.

Repositories will contain application source code, automated tests, executable configuration, dependency definitions and code-coupled technical documentation.

GitHub is authoritative for migrated AIDM engineering governance, standards and architectural specifications. Airtable is authoritative for live Story state and acceptance. OneNote remains authoritative only for excluded sprint plans, other Golden Braid strands and material not yet migrated.

The AIDM repository will initially be private. Public release requires Project Owner approval and verification that restricted material and confidential information are excluded.

**4.3 Branching Strategy**

The default branch is main, representing the latest integrated and accepted development baseline.

**One Story uses one new short-lived branch and one pull request** (Project Owner, 28 December 2026; this replaces the earlier rule of one permanent branch per developer).

  - Create the branch from verified current `origin/main` and name it `story/<developer>/<JiraID>-<date>`.
  - Put only that Story in it. Parallel Stories use separate branches, for example in separate git worktrees.
  - A draft pull request is work in progress. A ready pull request is a clean candidate at an exact SHA.
  - Before Functional UAT, and again before merge, the branch must contain all of `main` and hold no other Story. If `main` has moved, merge it in and rerun the full regression; affected UAT is repeated. An earlier SHA's result does not carry over to changed code.
  - Never force-push or rewrite `main`. ALEK alone accepts and merges, then closes the Story.

The former `costa`, `davos` and `ester` branches are kept as history. Do not add work to them.

**4.4 Commit Conventions**

Commits should represent coherent, identifiable changes.

Use the following format:

type(scope): description

Recommended types include:

  - feat — New functionality
  - fix — Defect correction
  - test — Test additions or changes
  - docs — Documentation updates
  - refactor — Internal improvements without intended behavioural change
  - chore — Maintenance and configuration changes



Every development change must be traceable to its Airtable Developer Story (JiraID) through the commit message or associated pull request.

Commits must not contain credentials, API keys, local environment files, confidential material or restricted third-party content.

**4.5 Pull Requests and Integration**

Developers submit one pull request per Story from its Story branch into main.

Before requesting a merge:

  1. Complete the assigned implementation.
  2. Execute relevant technical tests.
  3. Incorporate the latest main and resolve merge conflicts.
  4. Perform the applicable regression tests.
  5. Provide the pull request description, Story reference and testing evidence.



BON reviews the proposed integration against the agreed design and acceptance requirements.

Changes should not be merged when required tests have failed or material conflicts remain unresolved.

Squash merging is the preferred initial integration strategy.

The initial repository bootstrap commit may be made directly to main.

**4.6 Regression Testing**

The purpose of regression testing is to establish that completed changes do not break previously working functionality.

Relevant regression testing should occur before merging into main. Regression tests should also be executed against the integrated branch following a merge where appropriate.

The automated testing framework, test coverage expectations and CI enforcement are defined separately under DES-028 and DES-027.

Until automated regression testing is established, developers must provide the applicable manual or executable test evidence.

**4.7 Corrections and Rollback**

Defects identified before merging should be corrected within the same Story branch.

Changes already merged into main should normally be reversed using git revert, preserving the existing commit history.

Force-pushing or rewriting shared main history is prohibited under the normal development process.

Failed BON UAT returns to the existing Developer Story for correction and retesting.

Application recovery, deployment rollback and release management are governed by their respective Engineering Standards.

**5. Continuous Integration**

**Owner:** AIDM-DES-027

Status: Design complete — AIDM-DES-027 closed; implementation tracked under AIDM-DES-027.1.

**5.1 Purpose**

Continuous Integration (CI) automatically verifies AIDM changes before integration into main and supplies reproducible developer test evidence. CI does not replace the BON UAT required for **Functional** Stories. **Technical** Stories require developer testing and applicable CI/regression checks, but no mandatory BON UAT. Testing responsibilities and final owner assignments follow §9.

**5.2 Platform and triggers**

Use GitHub Actions, with version-controlled workflow files in the AIDM repository. Run checks on pull requests targeting main (including updates) and pushes to main after a merge.

**5.3 Initial checks**

  1. Set up the project-supported Python environment and install dependencies.
  2. Run the complete fast automated unit-test suite using pytest, as defined under DES-028.
  3. Run existing applicable deterministic regression tests.
  4. Execute the agreed Python lint checks.
  5. Report a clear pass/fail result with logs available to developer and BON.



**5.3.1 Change-aware CI (DES-030.8)**

The workflow `AIDM Windows regression` always reports the existing required check `Python 3.12 + browser Node regression`. It fails unless the classifier and every applicable check pass. Do not require the conditional Windows job itself as a replacement for this stable gate or disable branch protection. Keep the original no-merge-on-failure rule.

| Complete Git change | Pull request | Push to main |
| --- | --- | --- |
| Audited prose Markdown under docs/ only | Generated index and new local reference checks | Same lightweight checks |
| VERSION only (next patch or approved corrective revision) | Validate increment and exact-base full CI receipt | Full Windows regression |
| VERSION and prose documentation | Both lightweight checks, including exact-base full CI | Full Windows regression |
| Functional or unknown | Full Windows regression (or fail closed) | Full Windows regression |

Compare exact base/head trees, including both sides of renames, additions, deletions and file modes. Only regular, non-executable Markdown in audited prose locations is eligible; runtime resources, engineering prompts, unrecognised docs paths, executable SQL/scripts, configuration, dependencies and workflows remain full regression. Runtime resources belong under aidm/resources/; if a new runtime dependency on documentation is introduced, explicitly exclude it from the shortcut in the same functional PR. Uncertain Git ancestry, missing diff or empty classification routes to full. New local relative Markdown links/references must resolve in the candidate tree; pre-existing broken references are not silently claimed fixed. External URLs and heading anchors are not fetched.

For version shortcuts, a successful full Windows run on the exact main base SHA is mandatory, verified using Actions job outcomes and the original unexpired exact-SHA receipt. Missing/unavailable/mismatched evidence blocks the PR; use workflow_dispatch on main with target_sha equal to the current main base to produce fresh evidence. A formal major/minor milestone uses full regression, not the patch shortcut. Manual workflow_dispatch always runs full Windows regression at its requested exact SHA. A lightweight green gate is not release certification; see §8 and [Local release and runtime workflow](../LOCAL_RELEASE_DES_030_4.md).

**5.4 Merge requirements**

Required CI checks must pass before a pull request is merged into main. Failed checks must be investigated, corrected and rerun. BON reviews relevant design/integration evidence and independently conducts UAT only for **Functional** Stories. Technical items can pass between COSTA/DAVOS or another developer for test verification and move to Complete assigned to ALEK after the required technical evidence is recorded; a BON UAT gate is not imposed. Where the GitHub plan supports required status checks and branch protection on a private repository, enable technical enforcement; otherwise enforce the no-merge-on-failure policy procedurally.

**5.5 Regression and test ownership**

DES-028 governs pytest conventions, fixtures, mocking, coverage expectations and the test suite. Each Developer Story owns its applicable tests. CI runs those tests; it does not define their content. Deterministic tests should not depend on live LLM responses. DES-036 governs probabilistic agent evaluations, which may have separate execution schedules and budgets.

**5.6 Failure handling**

Developers resolve failures on the existing assigned Developer Story and provide successful retest evidence; a failed CI run alone does not justify creating a duplicate Story. Run checks again on main after integration.

**5.7 Scope and evolution**

Begin with one lightweight Python workflow; avoid arbitrary coverage gates, large environment matrices, deployment automation and expensive live-model tests until justified. Changes to the workflow follow the DES-026 pull-request process.

**5.8 Related Design Stories**

DES-026 — source control; DES-028 — automated testing; DES-030 — versioning; DES-031 — SDLC; DES-032 — coding standards; DES-036 — LLM evaluation.

**5.9 Implementation**

AIDM-DES-027.1 — Implement GitHub Actions CI and automated quality gates; assigned to COSTA, estimate 1.5 hours. Dependency: AIDM-DES-026.1 for repository setup and the initial test framework from DES-028. Sprint admission remains an ALEK decision.

**6. Automated Testing**

**Owner:** AIDM-DES-028

Status: Design complete — AIDM-DES-028 closed; implementation tracked separately under AIDM-DES-028.1.

**6.1 Purpose**

Automated tests verify defined software behaviour and protect previously working functionality from regressions. Testing must be repeatable, understandable, proportionate to risk and integrated with the development lifecycle.

**6.2 Framework and Organisation**

Python projects use pytest as the standard testing framework. Tests are colocated with the scripts they exercise: each applicable source directory contains a **test/** subdirectory one level beneath the source script's directory, rather than requiring a central project-wide test tree. Example: _aidm/combat/engine.py_ and _aidm/combat/test/test_engine.py_.

Test modules use the _test_\*.py_ convention. The repository supplies one command to discover and run the complete fast unit-test suite across all distributed test directories, using proper package imports rather than modifying sys.path ad hoc.

**6.3 Unit-Test Requirements**

Developers write appropriate automated tests for new deterministic functionality and defect corrections. Tests should cover expected behaviour, significant boundaries, invalid inputs and regressions, and should verify observable behaviour without excessive coupling to implementation details.

**6.4 Fixtures and Mocking**

Use pytest fixtures for repeatable setup and controlled test data. Prefer fixtures local to the test module; use shared conftest.py files where multiple tests genuinely need them. Isolate external services, databases, APIs, LLMs and other nondeterministic dependencies using dependency injection, fakes, stubs or mocks. Avoid unnecessary mocking of internal implementation details.

**6.5 Deterministic Testing**

Tests must be reproducible. AIDM random-number generation, including dice rolls, must be controllable under test. Known inputs produce defined expected outcomes. Combat-specific golden fixtures and rules test cases are governed by their application Design Stories rather than this general framework. **Dice source injection and replay (DES-005.1):** Inject live-random versus fixed queued sources; validate requested bounds and supplied fixed faces before consumption; never silently fall back to a random roll on exhausted/invalid fixed input. Preserve ordered individual faces and FIXED versus SYSTEM_RANDOM provenance, request/correlation ID and the modifier separately from raw sum. Recorded roll outcomes, not seeded randomness or LLM narrative, are replayed by the authoritative combat event owner. The dice tool generates numbers but never determines game-rule legality, commits state or fabricates success. AIDM's focused developer contract and deterministic test oracles are documented in AIDM - Dice and Roll API (AIDM-CMB-DICE-001) (DES-005.1); DES-003 governs rules/house rules and DES-007 governs event replay. The exact notation and safety caps are AIDM-level design choices, not Golden Braid-wide mechanics.

**6.6 Test Reporting and Coverage**

**Every execution of the standard test-suite command must generate a report** , including failed runs where technically possible. Each execution has a unique identifier and preserves its results without silently overwriting prior runs. Reports record execution date/time, commit SHA or source revision, passed/failed/skipped/errored counts, failure details, duration and line-coverage percentage.

Use pytest-cov for line coverage, machine-readable JUnit XML output and a human-readable coverage report. Generate reports locally for developer runs and as retrievable CI artifacts for GitHub Actions runs. Exclude generated local reports from source control. Set an appropriate CI artifact-retention policy.

Coverage must be reported when measurement succeeds; if measurement cannot be completed, record that explicitly and explain why. **Foundation policy:** Do not impose a minimum coverage threshold initially; the Project Owner and BON may establish one after reviewing baseline measurements and risk. **Approved AIDM Sprint 2-specific addendum (20 November 2026):** the Project Owner accepted **AIDM-TEST-GATES-001 v0.1 / AIDM-DES-028.2** requiring **at least 90.00% exact Python application line coverage** on the existing aidm package, enforced by the canonical python -m aidm.test_runner, with browser/JavaScript checks and Functional UAT separately evidenced. Preserve baseline coverage source/exclusions unless expressly approved otherwise; the approved Design defines fail-closed measurement and evidence rules. The gate is implemented (DES-028.3) and enforced in every canonical run and in CI; see [Testing](../TESTING.md). This standard does **not** claim the 90% enforcement has already been built or passed.

**6.7 Developer Branches and CI**

Developers may commit and push incomplete or failing code to a Story branch with a draft pull request; passing tests are **not** required on every commit there. Developers may run relevant tests during development.

A pull request targeting main triggers the complete fast unit-test suite and required quality gates. **Required checks must pass before merging into main.** Enforce with GitHub settings where the plan permits, otherwise by mandatory review procedure. GitHub Actions runs tests again after integration to main and produces another report, as defined in DES-027.

**6.8 Test Evidence and Story Completion**

Before Developer Story closure, record the final relevant test execution in the Story's **Test Results** Airtable field: execution date and identifier, revision/commit SHA, pass/fail/skip counts, applicable coverage percentage, outcome, report link or preserved report location, and any known limitations. The Story record must retain enough evidence to remain meaningful if a CI artifact expires.

If automated unit testing is inapplicable, record the reason and alternative verification. §9 defines five testing categories and classification-specific handoffs. Functional: COSTA/DAVOS perform developer tests and move the Story to UAT Testing assigned to BON; after BON passes UAT, it moves to Complete assigned to ALEK. Technical: COSTA/DAVOS carry out unit, required CI/regression and relevant integration/performance tests; testing may be assigned to self or another developer; then move straight to Complete assigned to ALEK, without BON UAT. Hotfix: ALEK → ESTER → ALEK with proportionate verification. Record Test Results evidence before marking any Build Story Complete. Airtable updates may be manual initially.

**6.9 Testing Responsibilities**

Developers implement and maintain tests, perform technical verification (by the implementing developer or another designated developer), correct failures and record evidence. BON specifies Functional UAT when the Story is created, independently executes it after developer TEST and records expected/observed results; BON then advances accepted Functional work to Complete assigned to ALEK. Technical Stories do not pass through BON UAT; the developer advances successfully tested work directly to Complete assigned to ALEK. Hotfix verification is expedited but not exempt from appropriate tests. DES-027 governs CI/merge gates; DES-036 governs nondeterministic LLM evaluation; §9 governs classifications and Definition of Done.

**6.10 Initial Implementation**

**AIDM-DES-028.1 — Implement pytest framework and reusable test fixtures** : establish pytest and pytest-cov dependencies and project configuration; set up colocated test/ discovery; provide a single report-generating test command; ensure uniquely identifiable reports for each execution; add a meaningful deterministic example test and reusable fixture; document how to run and interpret tests. Integration into GitHub Actions is delivered by AIDM-DES-027.1. Recording final test evidence against Airtable Stories is required by Section 6.8 and may be manual initially.

**6.11 Related Standards**

DES-027 — Continuous Integration; DES-031 — Software Development Lifecycle; DES-032 — Architecture and Python Coding Standards; DES-036 — LLM Evaluation and Regression.

**7. Documentation and Knowledge Management**

**Owner:** AIDM-DES-029

Status: Design complete — AIDM-DES-029 approved and closed; detailed standards filed under Project Management → Standards.

Status: Standards and templates published — AIDM-DES-029 ready for review and closure.

**7.1 Authority and document locations**

The [Documentation Standards & Templates](documentation.md) page is the normative reference for document metadata, requirements specifications, technical specifications and agent prompts. The [Sprint Reporting Standard](sprint-reporting.md) governs Sprint baseline/revisions, capacity and agent workload, and Sprint closure reporting. The [Documentation Review Standard](documentation-review.md) and [Performance Review and Optimisation Standard](performance-review.md) govern recurring housekeeping under [iteration close-out](../process/iteration-closeout.md).

**7.2 Single source of truth**

GitHub governs migrated AIDM policies, requirements, maintained prompts, designs, source, tests, implementation documentation, setup, dependencies and executable configuration; Airtable governs Story state, Test Results, Release Notes, assignments and acceptance evidence. Deployed systems govern their own live facts. Use cross-references instead of contradictory duplicate documents. No links from an artifact to itself.

**7.3 Required code artifact headers**

Every hand-maintained code artifact must contain appropriate file-level documentation (a module docstring for Python): stable Purpose, a few concise Usage examples where possible, and a succinct dated Change Log with developer and meaningful summary. For formats unable to carry comments, record this information in adjacent legitimate documentation; generated code is documented at its generating source. Do not add verbose parameter essays, transient implementation-change comments beside lines or self-referential links. Inline comments explain enduring design reasons.

**7.4 Standard document structures**

Human-facing documents use common title/ID/programme/project/type/version/owner/status/last-updated and approval metadata, subject-appropriate numbered sections, and a brief change-history/decision/related-documents footer. Agent prompts may reorder metadata or use an alternative outline to optimise AI interpretation and instruction hierarchy.

**7.5 Required template families**

Templates include Requirements Specifications; Story Release Notes in Airtable; Sprint Baseline/Revisions and Closure Reports; Technical Specifications with a standard mandatory Unit Testing section for testable software; and Agent Prompts. Other standalone document types may be added only with explicit Project Owner approval. Detailed definitions and examples live on the Documentation Standards & Templates page; the existing ALEK reporting structure is maintained on the Sprint Reporting Standard page.

**7.6 Minimum necessary documentation**

Developer Stories ordinarily require no standalone technical document: code/docstrings, tests, Story requirements, Test Results and Release Notes normally suffice. Extend existing canonical specifications first. If complexity or architectural risk warrants a new standalone maintained document, propose it in the Story and obtain explicit Project Owner approval before creation. See [GB-STD-DOC-REVIEW-001](documentation-review.md) for consolidation and new-document proposals. Update documentation with material decisions and relevant behavioural changes, preserving historical baselines. Avoid ceremony and duplicate revision histories.

**7.7 Responsibilities and related work**

BON maintains technical document templates and code documentation conventions; ALEK owns reporting practice and role handoffs; Project Owner approves material policy changes. DES-030 governs software versioning; DES-031 development lifecycle; DES-032 coding/dependency standards; DES-038 architectural decision records; DES-028 unit-test execution and evidence.

**8. Versioning, Releases and Change History**

**Owner:** AIDM-DES-030

Status: DES-030 versioning design and DES-030.3 local-first release design accepted. DES-030.4 implements the deployment and browser identity workflow; implementation acceptance is separate.

**8.1 Purpose and governing principle**

Each Sprint has one formal target release and every ordinary iteration has an internal versioned patch checkpoint. ALEK plans the checkpoints and reconciles accepted scope, evidence and actuals at each transition. Internal checkpoints need not be publicly published. The final Sprint milestone remains a separately approved formal release.

The Sprint Plan specifies the formal target version and every iteration patch version. A checkpoint records accepted work only; failed gates block successful checkpoint status, and unfinished work is carried forward explicitly. ALEK closes the Sprint only after the formal target release is verified and recorded. No new functional UAT in END; complete it in ordinary iterations.

**8.2 Version numbering and distinction from planning revisions**

Use MAJOR.MINOR.PATCH with an optional internal immutable Git tag vMAJOR.MINOR.PATCH and required annotated tag for formal releases. While AIDM is pre-1.0, each ordinary iteration increments PATCH on the previous formal MINOR baseline (Sprint 4: v0.3.1–v0.3.12); the formal Sprint milestone advances MINOR (v0.4.0). Additional corrections require explicit approval and a unique version. MAJOR changes require approved compatibility/stability milestones. Never reuse a version for different accepted release source.

The Sprint Plan revision and software version are independent. Each baseline or approved revision records the planned checkpoint sequence and formal target; document edits do not themselves create a build or release.

**8.3 Single source of application version**

The repository root contains a plain-text **VERSION** file with exactly the application release number (for example _0.1.0_ , without leading v). Treat VERSION as the sole repository source for the declared version. No other hand-maintained version constants or copied version numbers may be used by the runtime; central version-reading utilities must read VERSION or generated, verified build metadata originating from it.

VERSION changes only through a reviewed version-only change matching an approved iteration checkpoint, formal Sprint target or explicitly approved correction. Verify exact merged main and CI. Ordinary feature work does not change VERSION. The file alone does not prove what is running.

**8.4 Immutable run identity: version plus exact source revision**

Every running process and packaged artifact carries declared VERSION, full Git SHA, build identifier or timestamp and build classification (development, internal accepted patch or formal release). Dirty development code must be identified as such and never represented as an accepted release.

Package/produce a build manifest at build time containing this information so a deployed or distributed application can identify itself even when Git is unavailable. The manifest is generated against the final source commit; avoid a committed hard-coded SHA that would create a self-reference loop. For developer runs without a generated manifest, use the current Git revision and dirty state where available, and explicitly mark unavailable metadata as unknown rather than fabricating it. A run that lacks sufficient source identity must not be presented as an official release.

**8.5 Version visibility and logging**

Use the same central identity in startup console, CLI version output, structured logs, test metadata and health/status diagnostics. A persistent, readable browser label on desktop and mobile displays actual backend VERSION, short SHA and build classification; refresh/reconnect must reflect the new runtime. Unknown or stale identity must be visibly UNKNOWN/unavailable, never a hardcoded frontend value. Full SHA remains available in diagnostics and receipts.

**8.6 Release readiness and Git**

For every internal patch or formal release, verify accepted clean main, approved VERSION and exact full SHA, required source-matched CI (AIDM canonical Python regression, at least 90% measured line coverage, applicable Node browser tests), and included Story acceptance evidence. BON UAT applies to Functional work; developer technical testing applies to Technical work. No pending functional UAT in END. Deploy the accepted target, verify actual runtime identity and health/smoke; record failures and exceptions truthfully. An internal immutable tag may be created only on approved exact source; a formal release requires explicit owner GO, unique annotated tag and verified GitHub Release.

Release tag names must be unique; do not move or reuse published tags. If corrections are necessary after release, use an approved versioned correction and history-preserving changes, not a silent replacement of the original artifact.

**8.7 Controlled release execution**

ALEK uses a repeatable checkpoint/release checklist with the normal-user deployment entry point defined in §18. Verify approved target, clean exact source, CI/acceptance, VERSION and manifest agreement before deployment or tagging. Missing evidence fails closed unless the owner explicitly approves and records an applicable exception. Internal checkpoints may remain unpublished; manual reviewed tag/publication is acceptable for formal releases. Never automatically publish on ordinary commits, silently retag or claim failed checks passed.

DES-030.1 owns version identity; DES-030.4 implements the local-first workflow and persistent browser version display. The earlier DES-030.2 draft is not a required executable dependency. Developer tests cover infrastructure; limited user-facing acceptance is specified explicitly where applicable. Use existing runtime/config/CI rather than introduce a separate release platform.

**8.8 Sprint release notes and closure reporting**

ALEK records each iteration checkpoint in Airtable: target version, exact SHA/build identity, CI and acceptance references, included/omitted work, deployment/smoke and rollback target, tag/publication outcome and actuals. The Sprint Closure Report aggregates accepted Story Release Notes and reconciles formal version, tag, full SHA, objective, evidence, limitations, carryovers and capacity. Never claim unaccepted functionality as released.

The formal GitHub Release is a concise linked summary of the Sprint Closure Report. Verify publication and tag before closing the Sprint. Internal iteration checkpoints require the recorded evidence above, not separate GitHub Release publication or a full Sprint closure report.

**8.9 Reproducibility of dependent artifacts**

For each release, retain dependency lock/constraint information as applicable and identify the versions or immutable revision IDs of runtime agent prompts, model IDs/settings, tool/service contracts and AIDM rules profiles/approved house rules that materially affect behaviour. Keep credentials and restricted content out of release artifacts. Evolving interfaces or prompts must not be confused with the application version or silently changed in an old release.

**8.10 Ownership, scope and related standards**

ALEK owns iteration checkpoints, Sprint target and formal closure; BON defines and independently accepts relevant Functional UAT, developers perform technical tests, and the Project Owner approves material scope/version decisions and formal release GO. See §§4–6 for source/CI/testing, §7 for records, §18 for deployment, Sprint Reporting Standard for planning/closure. AIDM-specific design: DES-030.3 local-first deployment strategy.

**9. Software Development Lifecycle**

**Owner:** AIDM-DES-031

Status: Design complete — AIDM-DES-031 approved by Project Owner and closed. Functional, Technical and Hotfix workflow, acceptance and evidence standards published in §9; Airtable Development Class and existing Build Story acceptance criteria aligned.

**9.1 Authority and Story model**

Airtable is the live Story register; each record has a stable JiraID and one current queue. Existing **Story Type** remains Plan, Design or Build. For Build Stories, use the dedicated Airtable **Development Class** single-select field: Functional, Technical or Hotfix; leave the field empty for Plan and Design Stories. Development Class is not a Story Type and creates no additional queues. Existing queues remain Project Backlog, Sprint Backlog, Iteration Backlog, In Progress, UAT Testing and Complete. BUILD and developer TEST are activities within the same Story, not separate board cards. A Story can move backward for design correction or failed testing without creating a duplicate.

Follow the separately governed **Sprint and Iteration Planning Rules** and the **Sprint Reporting Standard** for selection, Sprint-relative P1/P2/P3 prioritisation, allocation, iteration transitions, release/closure and capacity. Project Backlog is Unprioritized by default. This section establishes execution, handoff, evidence and completion criteria, not a second Sprint planning process.

**9.2 Roles and initiation**

ALEK owns programme priorities, planning, admission, scope changes, final Design/Functional/Hotfix closure and Sprint release/closure. BON owns design, specifications, Build Story elaboration, developer handoffs, UAT design and independent Functional UAT. COSTA and DAVOS implement assigned standard Build Stories and technical tests. The Project Owner approves material changes. The Hotfix route uses ESTER, the established expedited developer, as confirmed by the Project Owner.

When BON creates a Build Story, include classification, objective and rationale, observable acceptance criteria, requirements/specification, dependencies, test plan, expected evidence, parent JiraID, proposed developer and estimate. For Functional items BON must specify concrete UAT scenarios with inputs, expected outcomes and acceptance decisions at specification/Story creation time. For Technical items BON provides clear objective, necessary unit-test cases and measurable completion evidence; formal BON UAT scenarios are not mandatory. For Hotfix items ALEK supplies the defect, severity, expected restoration, approver and applicable minimum verification evidence directly to ESTER.

**ALEK** owns programme priorities, planning, admission, scope changes, final Design/Functional/Hotfix closure and Sprint release/closure. **BON** owns design, specifications, Build Story elaboration, developer handoffs, UAT design and independent Functional UAT. **COSTA and DAVOS** implement assigned standard Build Stories and technical tests. The Project Owner approves material changes. The hotfix route uses ESTER as explicitly designated by the Project Owner; existing ALEK/BON role prompts refer to ESTER as the expedited developer, so agent identity/role documentation must be reconciled before operational assignment. 

**9.3 Functional Build Story workflow**

**BON specification (including upfront UAT tests) → COSTA/DAVOS BUILD → developer technical TEST → developer assigns Story to BON in UAT Testing → BON UAT → Complete (ALEK assigned).** A Functional item changes externally meaningful behaviour. Developer provides code, test evidence, updated documentation and Release Notes; then changes Stage to UAT Testing and Agent to BON. BON independently executes the specified UAT scenarios and records expected/observed outcomes. On success BON changes Stage to Complete and Agent to ALEK. On failure return the **same Story** to In Progress assigned to a developer for correction and retesting; do not create duplicate defect Stories.

**9.4 Technical Build Story workflow**

**BON specification → COSTA/DAVOS BUILD → developer technical TEST (self-assigned or reassigned to another developer) → Complete (ALEK assigned).** A Technical item covers infrastructure, tooling, maintenance, internal refactoring or other work without a new user-facing functional requirement. After unit tests, required CI/regression checks and other applicable integration/performance tests pass, the developer records the commit, Test Results, documentation and Release Notes. The tester may be the original developer or another developer; the Story remains within developer ownership during testing, without the BON UAT Testing stage. On success the responsible developer sets Stage **Complete** and Agent **ALEK**. Do **not** assign completed Technical Stories to BON. ALEK is the final completion owner; this handoff does not create a mandatory BON UAT gate. Reclassify work as Functional if it introduces externally observable functionality requiring UAT.

**9.5 Hotfix workflow**

ALEK → ESTER → ALEK. ALEK authorises an urgent correction, states the failure and expected outcome, and dispatches a traceable Hotfix Build Story to ESTER without routine BON design/UAT routing. ESTER implements the smallest safe change, runs proportionate tests (including relevant unit, regression, integration, performance or UAT-style verification as necessary), supplies code/revision and Test Results plus Release Notes, and returns the Story to ALEK. ALEK verifies restoration evidence and either marks Complete or returns it for correction. Do not bypass source control/required CI or invent successful tests to justify speed. Release/version/tag handling follows §8; an emergency release between Sprints requires explicit approval and a unique recorded patch version as applicable. Distinguish a hotfix from ordinary rushed feature development.

**9.6 Developer clarification and design rework**

Developers may request explanation or clarification from BON at any time. If the gap requires material new design, revised acceptance criteria or changed interfaces, reassign the **same Story to BON** while retaining its JiraID, classification, history and recorded stage. BON supplies revised specification and, for Functional work, updates UAT scenarios before handing the same Story back to the developer. If material scope, estimate, priority or Sprint commitment changes, BON escalates to ALEK; neither developer nor BON silently reallocates approved Sprint scope. Brief clarifications need no additional tracked task. Extra Design Stories only when genuinely independently scoped work is warranted.

**9.7 Testing categories and selection**

**Unit Tests:** verify the isolated component's defined behaviour and edge cases; mandatory for Technical items and new testable Functional code; mocking and deterministic fixtures follow §6. **Functional UAT:** verify the delivered user-facing functionality matches BON's upfront specified acceptance cases; mandatory for Functional Stories, performed independently by BON. **Regression Tests:** verify functionality previously known to work still passes the applicable regression suite after a change; run the established fast CI/regression checks as part of normal integration even for Technical changes. **Integration Tests:** verify interfaces, dependencies, services and other applications work correctly together, including impacts not covered by the standard regression suite; required when interfaces or cross-component/application risks warrant. **Performance Tests:** verify latency, throughput, resource use or other agreed measurable performance requirements; required when specified or materially at risk. A test may serve multiple purposes but evidence must state what was actually verified.

Tests other than baseline unit/CI checks are **risk- and scope-based** ; do not automatically demand expensive cross-application, performance or live-model testing for every Story. Existing required CI checks must still pass before main integration under §5, even when no new BON UAT is needed. Model evaluations follow §6 and DES-036. Document why a named test category is not applicable when it would reasonably be expected, and record substituted verification for untestable artifacts.

**9.8 Traceability and evidence**

All Build Stories retain JiraID, classification, linked parent as applicable, current owner and stage, requirements/acceptance criteria, relevant Git commit SHA and pull request/merge reference, final automated test report ID/coverage and results in Airtable **Test Results** , integration/performance/UAT evidence where performed, and concise **Release Notes**. Avoid separate standalone documents unless complexity warrants them. Source code files follow §7 docstring/change-log conventions; tests conform to §6. A passing unit test never substitutes for a required Functional UAT; UAT acceptance does not substitute for required unit/CI tests.

**9.9 Definition of Done**

**PLAN:** required planning/closure deliverable produced; plans/register and decisions updated; ALEK closes. **Design:** approved specifications/standards, developer handoffs, dependencies, Sprint recommendations and Release Notes delivered; ALEK closes independently of unfinished Build children. **Functional Build:** code/docs committed, developer unit/regression and risk-based tests passed, BON's pre-specified UAT accepted and Release Notes complete; BON moves Stage to Complete and assigns ALEK. **Technical Build:** code/docs committed, unit and standing CI/regression checks passed, applicable integration/performance checks and Test Results/Release Notes recorded; self- or peer-developer testing finished; developer moves Stage directly to Complete and assigns ALEK, with no BON UAT. **Hotfix Build:** ALEK-authorised defect corrected, appropriate testing and evidence recorded, return to ALEK for completion.

**9.10 Integration, releases and record maintenance**

DES-026 governs source/PRs; DES-027 CI; §6 test evidence; §7 documentation; §8 governs internal iteration patch checkpoints and the verified formal Sprint release. Completion of a Story does not imply inclusion in a deployed or published release. Technical Builds require developer testing, not BON UAT; Functional Builds retain independent specified UAT. ALEK reconciles accepted scope at each checkpoint and the final closure.

Scope note: This section formalises SDLC execution and Definition of Done. Separate Sprint and Iteration Planning Rules govern allocation; source-control, test, documentation and release standards retain their respective authority. Hotfix actor: ESTER, consistent with the existing ALEK and BON role prompts.

**10. Architecture Standards**

**Owner:** AIDM-DES-032

Status: Design complete — AIDM-DES-032 accepted and closed by Project Owner on 17 November 2026. Programme-wide Architecture Standards v0.1 is the initial living baseline. This acceptance does not approve unfinalised AIDM-specific design choices.

Programme-wide scope: architecture invariants (low coupling/high cohesion, domain authority/mutations, AI interpretation separate from verified execution, explicit contracts and knowledge boundaries, testable adapters/replay, proportionate evolution), Python coding and reproducible dependency/environment standards. Project components, domain rules, orchestration, framework/database choice and unresolved design questions remain under each project's authority. Reference: **Architecture Standards — GB-STD-ARCH-001 v0.1** (initial baseline accepted under AIDM-DES-032).

BON owns the living Architecture Standards page; ALEK coordinates cross-project adoption and implementation; the Project Owner approves substantive programme-wide changes. The standard was derived from the existing AIDM – Architecture & Execution v0.3 proposal and AIDM Combat Engine Requirements Specification v0.1, without superseding either source.

**Design boundary:** The AIDM documents disagree about agent-led versus Python-controlled combat procedure sequencing. The programme standard deliberately requires validated, traceable, reproducible effects but **does not** pre-decide control-flow ownership. BON will resolve this inside AIDM through targeted design/testing evidence. Detailed internal communication envelopes belong to AIDM-DES-033; decisions/exception records to DES-038. Architecture standards evolve with real development experience.

**11. Internal Agent and Service Communication**

**Owner:** AIDM-DES-033

Status: DES-033 initial design documented for Project Owner review (18 November 2026). AIDM internal contract boundaries, types, status, errors, knowledge scope, versions, correlation and retry rules described in §11; no implementation yet.

**11.1 Purpose and ownership**

**Design Story:** AIDM-DES-033 · **Owner:** BON · **Status:** Initial design for Project Owner review, 18 November 2026. Define how internal AIDM agents, orchestrators, deterministic tools and authoritative services exchange requests, results and errors. Align with accepted programme Architecture Standards §2.4, existing AIDM – Architecture & Execution v0.3 (§4–5), the accepted Meta Service design AIDM-ARCH-RUNTIME-001 (DES-013), and Combat Engine Requirements v0.1. AIDM's detailed component contracts remain project-specific; these shared conventions do **not** mandate an internal network, multi-agent mesh, framework, message broker, event sourcing, or LLM for every operation.

**Division of responsibilities:** DES-033 owns **message shape and semantics**. AIDM-DES-016 owns **dispatch/routing policy** and which orchestrator receives work; DES-015 owns DM model/persona/context; DES-013 owns runtime/HTTP transport; Combat DES-002/004/005/006/007 own their specific rules/actions/events; DES-017 Bookkeeper owns actual authoritative writes and version enforcement. DES-035 owns technical/LLM traces and DES-034 secrets. Do not duplicate code or tickets under those owners.

**11.2 Preferred transport and data contracts**

In the first single-process Python application, call typed Python functions/protocols directly, injecting dependencies. At external FastAPI HTTP endpoints and model/tool boundaries, serialise/parse JSON using validated schemas (e.g. Pydantic at the FastAPI adapter). No extra localhost REST roundtrips for internal components by default. Preserve framework-neutral internal data structures: dataclasses, enums or small validated models chosen for actual needs. No universal envelope on tiny private helper functions or pure arithmetic; apply message contracts at **component/orchestrator/tool boundaries** where identity, permissions, validation or failure semantics matter.

**11.3 Common request contract — minimal, extensible**

Relevant boundary requests carry **request_id** (unique per invocation), **correlation_id** (stable over a user-turn workflow), **caller** / intended capability, and a **typed operation + validated payload**. Carry **session_id** when part of a player session and **campaign_id** /**expedition_id** /**encounter_id** only when meaningful. Include parent/causation ID when tracing nested calls. The handler can derive or assign the initial correlation ID when absent at HTTP entry; caller-provided IDs must be validated rather than trusted as authorisation. Version a public wire schema when compatibility is at risk; start with schema_version=1 for explicitly serialised intercomponent JSON, not for every local argument.

For commands that can alter world state, the boundary additionally requires an **expected_world_version** (or entity-specific expected version as later defined) and a unique **command_id/idempotency key** ; these are checked and consumed atomically by the authoritative service. Stateless read/tool requests do not need to invent world versions or idempotency tokens.

Example boundary request (illustrative only, not final COMBAT payload): \{"request_id":"call-7","correlation_id":"turn-42","session_id":"session-a","caller":"DM","operation":"inspect_area","payload":\{"space_id":"room-3"\},"knowledge_scope":"player"\}. Source caller and permissions must be established by the trusted application, **not** accepted from arbitrary untrusted JSON as proof of privilege.

**11.4 Standard result/status/error contract**

Use explicit result statuses consistent with AIDM's architectural baseline: **COMPLETED** , **NEEDS_PLAYER_INPUT** , **BLOCKED** , **NEEDS_RULING** , **ERROR** , **HANDOFF**. The result carries matching request/correlation IDs, a **player-safe summary** or null where no safe summary is available, typed result data and **authoritative event references** only for actual executed/committed operations; for state-changing results also convey committed/new world version where applicable. HANDOFF identifies a request to be delegated, **not proof that the delegated action has completed**. BLOCKED means explicitly unsupported/forbidden or impossible; NEEDS_RULING means unresolved rule ambiguity; NEEDS_PLAYER_INPUT asks a precise clarification. Do not rebrand an error or invalid proposal as success.

Errors expose a stable **error_code** plus safe explanation, source operation and correlation ID; internal stack details stay only in restricted logs. Distinguish INVALID_INPUT, UNAUTHORISED, UNKNOWN_CAPABILITY, UNSUPPORTED_RULE, STATE_VERSION_CONFLICT, TIMEOUT, DEPENDENCY_UNAVAILABLE and INTERNAL_ERROR where applicable; these codes are examples to implement/test consistently, not a substitute for all future domain-specific errors. Report UNKNOWN/UNAVAILABLE when data cannot be verified; never fabricate successful game results or request retries that might repeat an effect. Use ordinary Python exceptions inside modules where natural; convert them to typed safe results at trust/transport boundaries.

**11.5 Invocation and delegation pattern**

First path: **player → FastAPI Meta HTTP (DES-013) → one conversational DM (DES-015) → registered dispatch (DES-016) → selected orchestrator/tool → validated result → DM safe narration → player**. Internally, components can call another permitted service directly through an explicit interface when appropriate; no arbitrary hidden agent-to-agent messaging and no requirement to spawn one agent per monster. The registry documents capability, expected input/result type, allowed callers/knowledge scope and owner. Unsupported operations return a typed failure rather than being silently routed to an imagined agent. A fake service uses **the same callable contract** as the eventual real implementation, permitting tests without API tokens.

LLMs interpret input and propose intentions, with their inputs derived from an allowlisted context; their responses are **untrusted proposals**. Code validates actor/target IDs, action availability, phase, permissions, known facts and resource constraints before authoritative deterministic resolution. Narration cannot write HP or other state; only approved Bookkeeper/domain commands may commit state with matching version/idempotency checks. Preserve the AIDM design conflict about who selects **combat procedure steps** for later dedicated Combat Design/verification; these communication conventions do not resolve it.

**11.6 Knowledge scopes and information exposure**

Maintain distinct **DM/canonical hidden world** , **live mutable world** and **player-known** views. Expose only role-appropriate projections in each response. The caller's requested scope is context for routing but is never itself authorisation. The invoked service enforces permissions using trusted context. A player-facing response contains no hidden room stocking, monster intentions, secret treasure, private rule excerpts or internal prompts. An LLM provider receives the minimum allowed context for its task, never unrestricted full state. Keep secrets, copyrighted adventure text and confidential content out of general logs, public GitHub and user-visible responses (§§12–13). Handling an empty retrieval result is not proof that an object or item does not exist; authoritative exact search must report UNKNOWN appropriately.

**11.7 Coordination, retries and failure semantics**

Each call receives a bounded timeout based on its work type; no fixed global limit for all tool types and no unbounded recursive delegation. Failing/invalid model output may be retried a bounded number of times or fall back to scripted/human decisions, with retry provenance logged. **Never automatically repeat a state-changing call** unless the authoritative service guarantees idempotent command handling for its stable command ID. A timeout is an **unknown outcome** until the authoritative state/command record is checked; it does not prove the transaction failed. Preserve transaction boundary, event IDs and actual committed versions. One tool/agent failure should not crash the Meta Service or corrupt a persistent encounter; use a safe ERROR/BLOCKED/NEEDS_\* status and keep the calling DM able to ask for clarification.

**11.8 Traceability and metrics**

Propagate request_id and correlation_id through nested agent/tool/service calls, logging, LLM telemetry, and (where later available) domain event references. Capture operation name, attempted/accepted/rejected outcome, duration, errors, tool and model call metrics under Engineering Standards §13. Separate proposed actions from validated and committed ones. Do not treat technical logs as the persistent Bookkeeper event ledger. Build/version/source identities follow §8.5; secret-redaction rules follow §12.

**11.9 Concrete minimal build contract**

One small Technical Build Story **AIDM-DES-033.1** should implement a **framework-neutral internal message contract module** : statuses, small request/result/error data types, conditional required identifiers for state-changing commands, safe validation, and common ID propagation. The first increment uses a deterministic fake tool and tests, with no live LLM or database, no dispatcher and no duplicate HTTP endpoint. **DES-013.2 remains the Functional story that integrates these contracts into its FastAPI /api/turn route** ; DES-016 later defines actual dispatch choices. Developer must explain the classes/interfaces and before/after request flow to the Project Owner both before coding and at handover. All newly created Build work remains Project Backlog/Unprioritized until ALEK assigns a Sprint/Iteration. Technical developer TEST → Complete/ALEK, no BON UAT; Functional DES-013.2 retains BON UAT.

**11.10 Validation and change control**

Acceptance examples: valid request/result roundtrip with shared correlation; bad/unknown operation and malformed data rejected safely; no player-view leakage from hidden context; invalid model-proposed mutation produces zero world changes; duplicate command ID and stale version rejected by mocked authority; timeout/failure reported without false success; tests can replace fake with actual handler behind same contract. Contract changes should be backwards-compatible or versioned when affecting clients; avoid schema versioning bureaucracy for internal private refactors. Significant design decisions live in AIDM's design docs/ADR process (DES-038), not buried in logger output.

**Source register:** AIDM – Architecture & Execution v0.3 (§§3–5 common envelope/knowledge scopes/authority); AIDM — Combat Engine Requirements Specification v0.1 (AI-01–08, MEM-01–05); AIDM-ARCH-RUNTIME-001 v0.1 (DES-013 accepted Meta/HTTP boundary); programme Architecture Standards v0.1; Engineering Standards §§8, 9, 12, 13. Older proposed AIDM sources do not override current project SDLC or Sprint relative priorities. Status: design draft pending Project Owner acceptance; actual module/dispatcher not implemented by this documentation.

**Scope guard:** This section specifies message types and safety semantics, NOT the player-request dispatcher designed under AIDM-DES-016, FastAPI HTTP integration under AIDM-DES-013.2, or authoritative Bookkeeper/Combat rules. Only a small framework-neutral contract Build Story is proposed.

**12. Configuration and Secrets Management**

**Owner:** AIDM-DES-034

Status: Design complete — AIDM-DES-034 approved and closed by Project Owner, 17 November 2026. Local .env is the approved development convention; actual environment variables remain the runtime interface and take precedence. Implementation is separate: AIDM-DES-034.1, Technical Build, approved P2 in Sprint 1 and awaiting iteration allocation.

**12.1 Purpose and authority**

Owner: AIDM-DES-034. This standard governs application configuration and secrets across Golden Braid software projects. It complements Engineering Standards §§3–10 and Architecture Standards v0.1. The repository's executable configuration and its documentation live in GitHub, not in multiple conflicting OneNote copies. Project-specific config key names, API providers and deployment platforms are decided by their relevant project designs (for AIDM, coordinate with DES-013 Meta Service and DES-015 DM/LLM integration).

**12.2 Local development — approved decision**

**Use a local****.env****file for developer convenience; runtime settings are accessed via environment variables.** The central Python configuration loader may read .env when local development is enabled. Values already present in the process/OS environment **always override** corresponding values from the local file (do not enable dotenv override). Applications must not require the existence of a .env file when settings are otherwise supplied. An optional alternative local file may be supported if explicitly documented, but not at the expense of one clear standard.

Commit a minimal .env.example documenting the supported keys and non-secret sample values/placeholders. Never put working keys, tokens, passwords or credentials into the example, test fixtures, command-line examples, OneNote or Airtable. Configure Git ignore rules to ignore .env and local variants (.env.\*) while deliberately permitting .env.example; check that the ignore exceptions are effective. Treat local .env as unencrypted sensitive material: restrict filesystem access and do not sync it to public/shared locations. Do not copy the file across users to share credentials.

**12.3 Runtime environments and precedence**

Order of precedence: (1) explicit process/OS-injected environment values, including approved CI/deployment secrets; (2) local .env values in permitted development mode; (3) documented **non-sensitive** application defaults. Secrets and required security-sensitive settings have **no** baked-in production fallbacks. Explicitly distinguish development, test and deployed environments; production/CI must not silently load a developer's .env file. Do not set platform-specific production rules before an actual deployment Story; use the available environment-injection/secret facility appropriate to the chosen platform.

Use a **single, narrow configuration access boundary** for Python code, preferably one typed/validated settings object or equivalent constructor. Parse strings/booleans/numbers consistently, validate missing or malformed values and return errors naming the offending **configuration key** but **never the secret value**. Validate configuration needed for the selected workflow or enabled integration, so offline/unit-test operation does not fail merely because a live LLM API key is absent. Refrain from scattered os.getenv calls throughout domain logic, and avoid importing modules that read secrets or make external requests as a side effect.

**12.4 API keys, credentials and least privilege**

Keep provider credentials only in the environment / allowed local .env, injecting them into authenticated requests via a small designated adapter; never include them in LLM prompt/context text, player-visible results, exception stack payloads, logs or stored trace fixtures. Use the least access needed, separate local/test from production credentials when appropriate and rotate/revoke leaked or retired keys. Treat a committed or shared secret as **compromised even if the file is later deleted** ; revoke/rotate and investigate any Git history or CI artifact exposure. Avoid speculative requirements for a dedicated vault while the project is local; add one when hosting, access-sharing or threat model justifies it.

**12.5 Repository, test and CI controls**

Store .env.example and safe setup instructions in GitHub. Ensure repository/PR hygiene prevents tracked .env or secrets and assess scanning checks where feasible. Use synthetic/test credentials in unit and regression tests; mock/stub provider clients and external services so the default suite is offline, deterministic and safe. Explicit live integration tests require deliberate authorisation and dedicated credentials; do not make them part of standard PR checks by accident. GitHub Actions and future deployment jobs receive secrets via their supported protected secret/env mechanisms, never a committed .env file. Config errors, repr/serialization and test reports must be checked for accidental secret disclosure. Follow standard code/commit and Test Results evidence requirements.

**12.6 AIDM implementation boundary**

For AIDM, the Meta Service designed under DES-013 consumes the configuration interface during startup, while LLM-provider connectivity designed under DES-015 obtains authorised credentials from that interface. The shared configuration loader owns parsing, precedence and validation, **not** app lifecycle, prompt construction, provider selection or network connectivity. It must permit an offline test harness to run with no real LLM credentials. Key names (such as a provider API-key variable) are documented in the project .env.example only after the corresponding provider is selected.

**12.7 Design acceptance and delivery**

Evidence for the approved design: .env convention and precedence, safe Git ignore/template rules, redacted validation failures, isolated offline testing, and distinct configuration versus Meta Service/LLM provider responsibilities. Technical Build Story **AIDM-DES-034.1** implements the reusable Python loader, .env.example and automated unit tests. **Approved by Project Owner for Sprint 1 at P2** , estimated 1.5h and assigned to DAVOS. Stage: Sprint Backlog; Iteration not yet allocated by ALEK. Developer/peer runs unit and applicable CI/regression tests, then marks Complete assigned to ALEK; no BON UAT, consistent with §9. ALEK reconciles the Sprint plan, dependencies and iteration capacity; no implementation is claimed yet.

**12.8 Related standards and change control**

DES-026 repository and Git ignore; DES-027 CI; DES-028 pytest; DES-029 documentation; DES-031 SDLC; DES-032 architecture/dependency conventions; DES-035 logging/trace redaction; AIDM-DES-013 runtime harness and AIDM-DES-015 provider integration. Project-specific config additions must update .env.example and applicable validation tests without disclosing secrets. Significant changes to the programme-wide policy require Project Owner review. **Design accepted and closed under AIDM-DES-034 on 17 November 2026.**

**13. Logging and Observability**

**Owner:** AIDM-DES-035

Status: DES-035 detailed design recorded for review — 17 November 2026. Rotating emoji technical log, INFO/DEBUG/TRACE, method timing/decorator, SQL execution capture, secure per-workflow replay/LLM telemetry and AIDM human/player turn journals specified. Separate Technical/Functional Build Stories to elaborate; design not yet closed.

**13.1 Scope and separation of logs**

Owner: AIDM-DES-035. All Golden Braid Python services use one common logging facade, output format and correlation approach. AIDM adds game-domain journals without making the technical logger an authority for game state. There are **three distinct outputs** : (A) rotating technical log for engineering diagnostics, (B) per-process/workflow replay trace with JSON payloads and LLM telemetry when explicitly enabled, and (C) chronological human-language turn journal with a separate, strictly player-safe presentation. Each stream has independent access rights and retention. A fourth permanent fact store — the Bookkeeper/domain event ledger — is the **authoritative** source for committed game effects; it is not replaced by log files.

**13.2 Single importable Python logger facade**

Provide a globally usable, lightweight logger object log, available by import from any project module: log.info(message), log.warning(message), log.error(message), plus log.debug(message) and log.trace(message). Use one central logging configuration and reusable facade/class, implemented over standard Python logging where practical. Do not make every caller initialise its own handlers. Caller resolution must show **originating class.method** , including when calls pass through the facade/decorators; for free functions show module.function. Resolve stack depth/caller deliberately (not Logger.info inside the wrapper); preserve originating exception information. Allow component/correlation context automatically and consistent tests.

**13.3 Technical log line, severity and rotation**

Each human-readable technical line begins: **ISO 8601 timestamp with timezone → severity emoji → Class.method → message**. The level's English name (INFO/WARNING/ERROR) must **not** appear as the displayed severity label; its numeric/standard severity remains available in machine-readable metadata. Suggested mapping: ℹ️ INFO, ⚠️ WARNING, ❌ ERROR, 💥 CRITICAL, 🐛 DEBUG, 🔬 TRACE. Standard operating level **INFO** , with opt-in more-verbose **DEBUG** and still-more-verbose custom **TRACE** (below DEBUG); WARN/ERROR/CRITICAL remain visible at every verbosity. Support global level plus an optional per-component or per-correlation override without altering unrelated work.

Example required line: 2026-11-17T21:04:22.107Z ℹ️ CombatEngine.resolve_attack | Hit confirmed; 5 damage \[cid=turn-42\]. A WARNING line uses ⚠️, not the word WARNING. A log line may append correlation/session and short build identifiers after the message. The underlying structured **LogRecord** /JSON representation must always carry version, full source SHA, build ID and development/release identity from §8.5, or an honest UNKNOWN if the build is unreleased/unidentified. Never create a second hard-coded identity source.

The primary developer technical file is logs/technical.log, rotated by size with bounded backups and configurable paths. Suggested **initial defaults** : 10 MiB per file, five backups, INFO level; confirm operational settings in the implementing Story. Create local log directory when needed, exclude it from Git, flush/close on shutdown, and ensure exceptions/critical records reach disk promptly. Console output may mirror the same standard line. When more than one OS process writes concurrently, use process-specific files or a queue/listener to avoid unsafe competing file rotation; do not assume one standard RotatingFileHandler is multiprocess-safe.

**13.4 Method tracing and slow-call detection**

Offer a function decorator such as @log.trace_calls and a class/module instrumentation helper when needed so **all AIDM-defined methods in an opted-in component** produce TRACE-level method-enter, method-exit, elapsed time and exception/failure events. Include nested span/call parent, originating Class.method and duration from a monotonic timer. In DEBUG mode, log selected useful operations without full entry/exit flood; INFO remains concise. **Long-running calls emit a WARNING even if TRACE is disabled** ; the threshold is configuration-controlled (proposed default 1,000 ms; per-method override allowed). Never log raw arguments, secret-bearing kwargs or result objects by default; in deep replay mode capture allowed structured values only after redaction and permission checks. Keep overhead bounded for hot loops and suspend/no-op instrumentation where recursion or performance would be harmful. Do not instrument every third-party library method.

**13.5 Database SQL — mandatory execution log**

Every database DDL/DML operation — and SQL SELECT/read statements — must be intercepted **at the actual shared database adapter/driver execution boundary** and logged. Capture the **executed SQL template/statement** with parameter placeholders, statement category (DDL/DML/READ), safe representation of parameter bindings/types, correlation ID, connection/transaction ID where available, outcome, elapsed time and rows affected when meaningful. Record failures with error type and diagnostic context, excluding secrets and protected data. Never log a fabricated SQL statement before execution as if it were applied. For parameterized queries, do **not** interpolate secret values into logged text; if full parameter values are required for authorized replay, store redacted or restricted debug payloads under the security controls in §13.7. Include transaction begin/commit/rollback events when material. No SQL access path bypasses this instrumentation; reads and writes both count.

**13.6 LLM, tool and orchestrator traceability/metrics**

Capture every LLM request attempt and response/retry, with provider, model ID/version if reported, prompt-template/version, generation parameters, call ID, parent correlation/span, timestamps, status/error, latency, prompt length (characters/bytes and token count when available), response length/tokens, input/output/cached/reasoning tokens when the provider reports them, number of tool calls, tool name/version, arguments and results under access controls, validation outcome, retries, and aggregate tokens/cost per call, turn, process and session. Label cost as actual/estimated/unknown with recorded pricing assumption; never fabricate provider token counts or claim exact cost from estimates. Include prompt/content hashes in standard logs; full raw prompt and model/tool JSON payloads belong only in expressly enabled restricted debug traces. Record the difference between a model-proposed action, validated command, executed domain event and human-facing narration.

**12 December 2026 — DES-035.4 technical implementation increment (candidate, ALEK acceptance pending).** AIDM reuses DES-035.2 WorkflowTelemetry, the existing shared logger and ResponsesBraiderRuntime/OpenAIResponsesPolicy. Record a server-only receipt per actual transport attempt: local request/turn/correlation/round and DES-042.2 task identity; exact instruction hash/source/build; provider x-request-id, response ID, returned model, status, created_at, HTTP status, reported input/output/total/cached/reasoning usage where supplied, latency and distinct domain validation/retry events. No additional provider calls or prompt/authority change. Actual and injected transport are distinguished; unavailable values are explicit, cost is not invented. Default ordinary logs are metadata-only. Explicit AIDM_TRACE_NEXT_TURN arms one provider-bearing turn in a process, with restricted local JSONL projection and no raw prompts; clear the setting after smoke. VIEW_LOG and accepted action replay emit no new provider receipt. Diagnostic failures must not cause repeat execution; full raw replay, persistent ledger, production retention/ACL enforcement and dashboard-level billing reconciliation remain deferred. Release acceptance requires an owner-authorised live battle with actual provider receipt and trace inspection; offline CI alone is not live evidence. Executable instructions: GitHub docs/LOGGING.md and docs/CONFIGURATION.md, PR \#63. No architecture or scope expansion; DES-036.2 remains gated until technical acceptance.

**13.7 Per-process/workflow debug and reproducibility bundle**

Provide explicit start/stop of an isolated debug capture for **one selected logical process/workflow or correlation ID** (e.g. a player's entire turn, combat encounter, document import or failing LLM tool chain). The artifact is written as ordered JSONL plus optional JSON manifest/snapshots; it must include all permitted structured inputs/outputs needed to diagnose and replay: request/response envelopes, validated tool arguments/results, LLM prompt/response JSON, rule/configuration/prompt/model versions, source SHA/build identity, state snapshot/version references, dice/random seed **and recorded outcomes** , ordered executed events, SQL statement/binding metadata, exception/error status and time/usage metrics. Capture exact original permitted JSON where possible; redact credentials, sensitive personal content and inaccessible copyrighted/DM-only material from public/exportable artifacts. Full, private, spoiler-containing captures must remain locally restricted to approved diagnostic operators, never player-visible, never checked into a public repo; default to disabled and use bounded filesize, duration and retention with manual purge controls. Trace activation is not permission to bypass data-access controls.

Support deterministic **offline replay using the recorded model/tool responses and random outcomes** ; re-invoking a nondeterministic LLM is not guaranteed to reproduce identical text or decisions. Manifest must declare missing/redacted/unavailable inputs and whether a replay is full or partial. Capture must not change authoritative game state, repeat side effects, or create new game actions merely by observation. Correlate every trace event with the same IDs as the technical log and game ledger, without duplicating the ledger as a second mutable source of truth.

**13.8 AIDM human turn journal and player-visible combat log**

Track a **human-language chronological journal** organized by player interaction/turn (turn ID) and, when combat occurs, **encounter ID → combat round number → ordered actions/outcomes**. The internal/DM-operator journal tells what the player asked, what the DM decided to attempt, what was checked, what action occurred, dice and rules outcomes and what changed. It need not display classes or method names. Retain a structured event type and IDs even when showing readable sentences. Suggested semantic icons: 💬 player input/interaction, 🧭 exploration/movement, 🔎 search, ⚔️ combat attack, 🎲 dice/outcome, ✝️ turning undead, 💰 currency/treasure transfer, ✨ magic, 🩹 healing, 🛡️ defence, 🚪 door action, ❓ clarification; icons are a presentation mapping from canonical event types, not the data model itself.

The player-view journal is a **permission-filtered projection** of the authoritative Bookkeeper/domain event stream, including meaningful DM narration and agreed player-visible actions, grouped by turn and combat round. A human-visible log should say, for example: ⚔️ Round 2 — The fighter strikes the orc for 5 damage. The source ledger retains exact rule IDs, dice, event IDs and state effects; player projection omits hidden rooms, concealed monster intentions, undiscovered treasure, unpublished rolls and internal prompts. The internal journal can show privileged information to authorised operators, but must label proposals/rejected actions separately from committed outcomes. Once committed, a correction is a new audited event, not a silent rewrite of player history.

**13.9 Boundaries and delivery**

Shared logging should be offered as a reusable Python capability; AIDM-specific turn and combat journal semantics stay project-specific. Follow §12 secret/redaction policies, §8.5 source/build identity, §6 automated tests, §9 classification and acceptance, AIDM-DES-017 Bookkeeper and Combat DES-006/007 event/replay design, DES-014 player UI, DES-015 DM and DES-033 communication contracts. Logging must be asynchronous/non-blocking where justified by measured throughput; do not add a mandatory message broker/cloud telemetry platform for the first executable slice. Avoid silently losing critical records; define documented failure behaviour if disk unavailable, while game truth remains in durable transactional services.

**Implementation sequencing revised on Project Owner feedback (17 November 2026):** Original three broad Build estimates of 3h / 3h / 4h were not appropriate for the first executable increment. Re-scoped thin-slice Build Stories are **AIDM-DES-035.1 (Technical, 1h)** — rotating emoji logger, caller, levels, timed decorator and fake SQL execution hook; **AIDM-DES-035.2 (Technical, 1h)** — basic LLM/tool usage metrics and explicit per-correlation JSONL capture against mocks, **not** end-to-end state replay; and **AIDM-DES-035.3 (Functional, 1h)** — event-to-human turn/round journal formatter and permission-safe projection against synthetic events, **not** HTML UI or Bookkeeper implementation. The first two remain in the Engineering Standards Epic; the third belongs to **Combat Engine Epic**. All remain Project Backlog / Unprioritized; no automatic Sprint admission. Recommend only .1 for Engineering Foundation Sprint 1; .2 when the first actual LLM/tool integration needs metrics, .3 when combat event contracts exist. Technical Stories use developer tests → Complete/ALEK, no BON UAT; the Functional formatter has upfront BON UAT. These are estimates for tightly scoped initial increments, not the full end-state of §13.

**13.10 Draft status, decisions and open defaults**

Owner-requested end-state remains: rotating technical file; globally callable log with emoji severity, originating class.method, INFO/DEBUG/TRACE; opt-in automated method spans/slow warnings; logged DDL, DML and SQL reads at the actual database adapter; restricted full per-process JSON debugging and reproducibility, LLM/tool usage and costs; internal human-turn/round and player-safe combat journal with event emoji. The revised first Build increments explicitly **do not complete** real database driver integration, comprehensive cross-component instrumentation, full persisted combat replay, real provider adapters or HTML timeline integration. Those requirements remain in §§13.4–13.8 for later coordinated integration with the appropriate domain component Stories. No unfunded capability is to be silently marked delivered. Proposed tunable retention, size and timing thresholds remain configuration defaults, not fixed immutable policies. DES-035 Design remains In Progress until Project Owner confirms the rescope/acceptance; no actual logger code has been built.

**14. LLM Agent Evaluation and Regression**

**Owner:** AIDM-DES-036

**Status: Design complete — AIDM-DES-036 approved by Project Owner, 18 November 2026.** The Agent Evaluation Standard v1.0 and Agent Evaluation Register v1.0 establish initial approved conventions. The 0–4 scorecard and hard failure gates apply where relevant; thresholds, repetitions and cost budgets remain TBC pending measured baselines. This approval is not evidence that agent tests or B1 fixture extraction have been executed.

**Governing source:** Agent Evaluation Standard v1.0. **Project-specific coverage:** Agent Evaluation Register v1.0. Use source-verified rules/module/character/world-state oracles, required and forbidden outcomes, three context complexity levels (isolated, short sequence and long expedition), a provisional 0–4 scorecard over applicable dimensions with separate critical failure gates, reproducible prompt/model/context comparisons, and a documented ChatGPT baseline where meaningful. Normal automated deterministic checks remain under DES-028 and CI DES-027; probabilistic model runs are separately risk- and budget-based. **B1 has been fully completed and is expressly authorised for private fixture extraction alongside the historical ChatGPT B1 expedition conversations** ; verify actual oracles against B1/Mentzer and do not redistribute copyrighted source material. Each DES-016.2–.10 component Design Task includes upfront evaluation criteria. This section is an index; preserve normative detail in the linked standard and register.

**15. Database and Test Data Management**

**Owner:** AIDM-DES-037

Status: Design complete — DES-037 v1.0, 6 December 2026. Governing bounded Sprint 4 database and test-data process, reconciled with DES-030.3; implementation and actual PEQUOD evidence remain separate.

**15.1 Scope and authority — v1.0, 6 December 2026.** Common Golden Braid standard, first applied to AIDM on PEQUOD SQL Server. OneNote governs design; GitHub governs reviewed executable SQL, migration scripts and tests; Airtable governs approval, implementation and evidence. Actual database metadata, not repository DDL or a guessed schema, establishes deployed facts. Use DnD for persistent source/catalogue and authorised durable application data; DnD_Test for independent test specifications and execution evidence. Verify actual database/schema names before every migration. No separate database platform or general Bookkeeper implementation is implied.

**15.2 Schema and ownership.** Before specifying a change, inventory actual server/database, SQL version/compatibility, schemas, tables, columns/types/nullability/defaults, primary/foreign/unique keys, constraints, indexes, dependencies, current row counts and representative versioned keys, existing migration history and effective rights. Use reviewed read-only metadata queries; redact sensitive values. Compare with accepted GitHub source and document differences, gaps and unknowns. Reuse existing objects and conventions; do not create duplicate repositories. Stable IDs plus explicit ruleset/record version and source citations identify reference definitions. Preserve historical rows and exact foreign-key pins; keep original rules and separately approved house-rule overlays distinct. Separate intrinsic monster/weapon/spell definitions, encounter/fixture instances, individual ownership/equipment/prepared resources and mutable actor state. Do not infer inventory, approval, source facts or current HP from catalogue defaults. DES-017 owns authoritative state and typed durable writes; Combat/DM/LLM/browser must not directly update SQL. Sprint 4 DES-017 remains bounded in-memory handoff design, not persistent implementation.

**15.3 Controlled migration workflow (Technical Build unless externally observable behaviour changes).** Before DDL/DML, record target database and exact accepted source, purpose, actual before-schema receipt, affected objects/keys/data, expected row counts and invariants, compatibility with active and previous known-good code and recovery formats, source-backed seed mapping, owner approval, backup/restore and rollback plan. Store ordered uniquely identified, immutable reviewed scripts in GitHub using established repository conventions; do not edit an applied script in place. Record script ID/hash, predecessor, target schema/contract version, operator, UTC, result and evidence in a durable migration record; an existing registry may be reused after audit. For an initial migration without a registry, keep a signed external receipt until a registry is explicitly designed. Prefer additive/backward-compatible expansion, validated backfill and later separately approved contraction. Parameterise data operations, make seed/migration repeat runs safe through exact preconditions, stable keys and explicit version checks; fail on unexpected existing definitions rather than silently skip incompatible objects. Where supported, use a bounded transaction, XACT_ABORT/error handling and rollback; use explicit recovery steps for nontransactional operations. Never blanket DROP/TRUNCATE, overwrite reviewed source or use destructive reseeding as routine setup. Keep DDL/DML outside application and LLM paths. Owner executes approved database changes with separately authorised identity; no automatic elevation or grant changes. Stop on wrong database, unexpected drift, missing backup, active incompatible writes or unmet dependencies. Apply once to disposable test copy first, test before/after, rerun/idempotence and recovery, obtain technical receipt, then execute approved target separately at safe boundary and verify resulting schema, keys, counts, referential integrity, representative readback and unaffected data. Failed execution is recorded as failed/blocked; never mark migration applied based on a script commit.

**15.4 Compatibility, backup and rollback — DES-030.3/040.** Application VERSION/SHA, database migration/contract version, rules/overlay IDs and snapshot format are independent and explicitly recorded. Each accepted build declares supported data contracts; startup/readiness must reject incompatible/unknown required contracts with an actionable error rather than silently migrate or invent defaults. The normal-user release/start/rollback entry point stages code and dependencies only, uses a separate writable runtime data root, preserves SQL and recovery data, and never runs schema migrations or restores backups implicitly. Before changing durable data, take owner-authorised recoverable backups of affected databases and relevant private snapshots; document timestamp, target, backup location, schema/contract identity, verification and recovery point. Store outside source/Git with restricted access and capacity/retention appropriate to risk; keep at least the previous verified known-good recovery generation plus pre-migration backup until acceptance and rollback window are explicitly closed. Verify a restore on a separate test database/copy, not over the active database; a backup file alone is not restore proof. Record recovery-point limitations; do not assume zero data loss. Prefer transaction rollback or forward corrective migration where safe; roll code back only when data and snapshot contracts are compatible. Otherwise stop and require owner-approved coordinated data recovery, preserving post-backup changes where feasible. Never restore over live state or discard later player progress automatically. Record actual restored version, counts/checks, health and recovery result. Snapshot compatibility, durable save/End Expedition transaction and replay/idempotency remain DES-017/040, not implemented here; no parallel authoritative ledger. Local SQL write/read benchmarking and retention automation are future risk-driven work, not prerequisites to this bounded design.

**15.5 Test data and reproducibility — §§6, 14 and Functional UAT Standard.** Default deterministic CI uses isolated synthetic fixtures, fake/injected repositories and fixed dice/clock/model doubles; no live PEQUOD dependency, credentials, private source dumps or production mutations. Keep synthetic geometry/equipment/encounter overrides explicitly labelled and reproducible, separate from source-approved facts. For catalogue-backed tests, pin the exact stable record/version, source rules and overlay, fixture/case revision, approval/readiness status and expected oracle; verify real schema and current source before using it. Never promote a draft/Specified/Deferred fixture to approved/playable or treat readiness as Pass. Keep scenario/case specifications separate from immutable executions. Historical November notes referring to Rules.MonsterTestScenario/Case are not deployed-schema evidence; inspect the actual DnD.Test monster fixture tables and existing versioned links before changing them. DnD_Test.Test.UATTestScenario, UATTestCase and UATTestExecution are the separate independent UAT evidence design: verify actual deployment before use; retain case revision, exact SHA, mode, environment, fixture/source versions, observed result, timestamp, tester/run group and evidence references; retain failed/blocked and old runs. Do not fabricate execution records or treat CI as live UAT. Only Functional Builds require independent BON UAT; Design and Technical Builds do not. Test-only mutations and destructive failure/restore tests use isolated disposable data; test evidence writes use an authorised operator path and never an application/agent catalogue connection. Preserve existing fixture oracles during catalogue migration, with explicit source-backed differences reviewed by BON. Private adventure/rules content and personal data stay in permitted private storage; publish only sanitised evidence.

**15.6 Local-first access boundary — DES-030.3 supersedes the earlier mandatory Reader gate.** Routine development, functional UAT, every internal patch checkpoint and local formal release smoke on PEQUOD use ordinary non-elevated Windows integrated authentication and the reviewed fixed parameterised read-only catalogue provider. Complete allowlisted statements, bounded inputs/results/timeouts, reject arbitrary SQL, stacked commands and SELECT INTO; no dynamic caller-controlled tables/predicates, DML/DDL, permissions changes or credentials in code/logs. If required SELECT is unavailable, report blocked; do not switch to elevated credentials merely to pass. Application-level read-only protections do not prove SQL-enforced least privilege. DES-037.1 is completed optional hardened Reader capability; retain historical proof/runbook, no routine staging, runas, separate account, ACL changes or scheduled-task setup. When a hardened/public deployment is explicitly required, obtain actual restricted OS process identity, SQL effective SELECT/denied writes/DDL/CONTROL, exact source and redacted proof; waiver or offline CI is not a pass. No new permissions or account changes authorised here. The ordinary local release receipt identifies schema/contract compatibility, required fixture readback, exact SHA/VERSION and smoke; it does not certify hardened security.

**15.7 Sprint 4 handoff and design completion.** DES-001.6.3 owns the actual equipment schema audit and minimal strategic repository design before its migration Build; DES-003 owns ruleset/overlay precedence and DES-003.1 owns actual house-rule schema audit, reviewed migration/rollback and source-backed readback. Apply 15.2–15.6 in these existing Stories; keep all unverified facts and unavailable source prerequisites blocked rather than guessing. Existing DES-030.4 owns code deployment and compatible rollback; DES-017 owns state handoff, with future persistent Save Game/End Expedition and recovery work separately planned. No new stand-alone migration framework, duplicate audit Build, or Sprint scope increase required. If audit identifies genuine missing infrastructure (migration receipt registry, recovery tooling or test database provisioning), BON elaborates an independently scoped Technical Build for ALEK approval before implementation; do not make the bounded design depend on an unapproved platform rewrite. DES-037 is complete when the standard and handoffs are recorded and reconciled; no SQL audit execution, data changes, backups, restores, developer tests or UAT are claimed by this design.

**16. Architecture Decision Footnotes**

**Owner:** AIDM-DES-038

**Status: Design complete — AIDM-DES-038 accepted 18 November 2026.** The Project Owner selected inline/document-end decision footnotes instead of a separate ADR process, template or register.

Record significant architectural decisions where they belong: **programme-wide decisions as dated footnotes in the Architecture Standards page** ; **AIDM-specific decisions as dated footnotes in AIDM - Architecture & Execution**. Include a short decision, rationale, date and Story/approval reference; note alternatives, tradeoffs or supersession only if helpful. Do not record routine coding choices, open questions as accepted decisions or duplicate documentation. BON updates the appropriate living architecture document within the current Design Story; existing review/owner approval rules apply, with no separate ADR process or Build Story. See the decision footnotes added under AIDM-DES-038.

**17. Security and Permissions**

**Owner:** AIDM-DES-039

**Status:** Pending design

Access control, information separation, secure component interactions and application security practices.

**18. Deployment and Recovery**

**Owner:** AIDM-DES-040

Status: DES-040 recovery design and DES-030.3 local-first deployment design accepted. DES-030.4 implements release/start/smoke/rollback; DES-017/037 own durable state and migration/backup. Design acceptance does not prove working recovery or deployment code.

18.1 Local-first deployment. Prefer the simplest model appropriate to the project. For AIDM on PEQUOD use a documented single normal-user entry point for deploy/start/status/rollback. Verify approved exact version/SHA and CI; stage source separately from developer work and writable runtime data; provision pinned dependencies automatically when needed; validate environment configuration without logging secrets. No routine elevation, account switching, manual ACL edits or protected Reader staging. Stop only verified managed processes at a safe boundary; refuse unrelated port conflicts. Health/status and bounded smoke must match target identity before promotion; on failure verify restoration of previous known-good compatible build or report explicit failure. Serialize deployments, retain receipts and logs, preserve local/SQL state. Private phone access uses existing Tailscale mappings; PEQUOD-BLD-001 reuses the same bounded entry point, never arbitrary remote commands. DES-030.3 defines the detailed contract.

**18.2 Recovery and durable data.** Document which state is merely in memory, which snapshots/checkpoints are recoverable, which data is durably saved, and what may be lost after a crash. Consistent snapshots must be written safely, retaining a known-good previous generation; distinguish incomplete/unsupported snapshots from valid ones. Restore from a compatible, appropriately versioned state without replaying a mutating action twice or claiming an uncommitted operation succeeded. Backup and restore must be verified against test copies, while schema migrations and rollback require explicit compatibility checks. DB and file format details belong to their domain and data-design owners.

**18.3 AIDM project-specific design.** The local PEQUOD prototype's current _preferred_ model is an in-memory active expedition controlled through Bookkeeper, recovery snapshots approximately every 60 seconds and after important completed action/encounter boundaries, and SQL Save Game/End Expedition; actual format, timing implementation and local SQL performance remain to be measured under DES-017/037. The detailed provisional contract, recovery safeguards and test matrix are in AIDM - Local Deployment and Recovery (AIDM-OPS-001, DES-040). The existing Meta Service design DES-013 already owns FastAPI/Uvicorn server startup, health and graceful stop; DES-030/035 own build identity and logging. Do not create a second server or generic recovery stack under this standard.

  


**19. Standards Maintenance**

**Establishing a Standard**

BON establishes or revises technical standards through the appropriate Design Story.

The resulting documentation should be:

  - Clear and actionable.
  - Proportionate to current engineering needs.
  - Consistent with existing approved principles.
  - Explicit about significant decisions and trade-offs.
  - Maintained as development practices evolve.



**Updating Standards**

Updates should reference the relevant Design Story or architectural decision where appropriate.

Material changes affecting multiple projects or Braiders should be reviewed with ALEK and approved by the Project Owner where required.

Do not introduce new requirements silently.

**Project-Specific Extensions**

Individual Golden Braid projects may establish additional technical standards.

Such extensions should reference this document and identify material deviations rather than silently contradicting the common baseline.

**Historical Reference**

This document evolves from **Engineering Foundations v0.1** , dated 17 November 2026.

That document established the initial governance framework and proposed a range of engineering practices.

Its governing principles have been incorporated here. Its more detailed technical proposals remain available for BON to consider during the relevant Design Stories rather than being treated as independently approved implementation constraints.

  


**20. Document History**

**Version** | **Date** | **Change**  
---|---|---  
0.1 | 17 Nov 2026 | Established Engineering Standards from the existing Engineering Foundations document. Retained foundational principles, aligned governance with current programme decisions and created the engineering standards register and initial section structure.  
  
**Next review:** As the engineering standards Design Stories are completed.

**Initial document owner:** ALEK

**Technical development:** BON

**PLAN-008 deliverable:** Initial Engineering Standards document and structure established.

### 25 November 2026 — DES-017.2.1 GameClock implementation standard (developer increment)

Timekeeping has exactly one authoritative campaign in-memory elapsed-game-seconds clock, incremented only on trusted domain completion; game time is not wall-clock time, browser text, an LLM interpretation, nor a Combat phase/attack timer. Typed, source-profile-backed commands require clock identity, service capability-attested verified event, expected version, distinct action and domain-event identities and correlation. Identical retries return immutable prior receipts; conflicting replay, stale versions, duplicate round/turn/source event IDs and false authority fail closed. End-of-battle normal settlement charges a minimum 600 seconds TOTAL inclusive of prior completed 10-second combat rounds under Mentzer Basic p56 / ADR-017.2-01/03; 60+ rounds receive no additional settlement, exceptional pursuit/interrupt/abort no routine settlement. Snapshot/restore preserves deduplication/settlement; handoffs do not create another clock. The first implemented module is **aidm/timekeeping/clock.py** with tests in **aidm/timekeeping/test/** and developer contract **docs/GAME_CLOCK_017_2_1.md** on the persistent COSTA branch. The trusted in-process event authority is never exposed to browser/LLM, and live Combat/Expedition adapters are not yet wired. Local standalone focused Python 3.13 / Linux tests: 21 PASS, 93% package branch-aware coverage. This is provisional technical implementation evidence; full-source PEQUOD Python+Node regression, clean tested SHA, and developer acceptance are pending. GameClock cannot directly mutate actor states; later DES-006.5 receives verified receipts for conditional effects.

### 25 November 2026 — AIDM-DES-006.4 shared condition-state technical standard

The generic ConditionStateService is a trusted, in-process actor condition ledger referencing existing DES-006.2 Combatant identities; it never becomes a parallel authoritative HP/AC/equipment store. Typed status mutations require an attested, source-verified completion event from a trusted Combat/Rules orchestrator and immutable action, cause/source, target, rule and correlation metadata. Optimistic actor-specific version checks, exactly-once idempotency/replay, immutable receipts and snapshot/restore are required. A single actor may have independently sourced condition instances; same-code stacking is rejected unless explicitly approved in its ConditionDefinition. POISONED, NAUSEATED and ASLEEP are registered as status FLAGS only, never invented damage, immunity, action inhibition or cures. Optional integer game-time deadlines are considered only if source-validated, and due expiry consumes verified shared GameClock AdvanceReceipt via a separate authorised path; a real live subscription is future DES-006.5. Never expose the private ConditionEventAuthority or controller-only state to player browsers, untrusted tools or LLMs. Source-appropriate player-safe status projection requires trusted visibility permissions and conceals hidden enemy statuses. Code: aidm/combat/conditions.py; developer tests: aidm/combat/test/test_conditions.py; contract docs: docs/CONDITION_STATE_006_4.md. GitHub draft PR \#26 from COSTA branch; full PEQUOD source-matched Python + Node regression is pending. This is a Technical Story, no BON independent Functional UAT; ALEK acceptance/actual-time gate still applies.

### 28 December 2026 — AIDM-DES-017.3 DISEASED, and how to add a condition flag

DISEASED is registered in the shared condition catalogue as a status flag. To add another flag:

1. Add one `ConditionDefinition` to `DEFAULT_CONDITIONS` in `aidm/combat/conditions.py`. Do not add a registry, a store or a condition-specific handler.
2. Apply, query and remove it only through the existing typed commands, with verified event evidence.
3. Give it no deadline unless a verified rule supplies one. Registration never implies damage, restriction, expiry or cure.
4. Test that a fight with the flag and the same fight without it have the same dice, hit points and actions.

Whatever causes a condition, and whatever follows from it, belongs to the Story that owns that rule. See [DISEASED](../DISEASED_CONDITION_017_3.md).

### 26 November 2026 — DES-006.5 Combat-to-State verified-event integration (initial developer seam)

Only trusted deterministic Combat/Rules completion events may authorise state mutation. The CombatAgent/LLM proposes typed actor/condition/operation identifiers but cannot mint verification evidence, choose a condition duration or mutate HP/status directly. Inject a private RuleEventSource from server-owned rule-engine event records; exact-match a proposed actor, code, operation, source event ID and rule reference before invoking the already authoritative DES-006.4 ConditionStateService. Preserve private original player utterance and verified source provenance internally, expose only player-safe status changes to the DM/browser. The same DES-017.2.1 GameClock owns time; condition expiry consumes only identical original receipts from the current authoritative clock ledger, processing every new version exactly once. Invalid/unverified/synthetic-only sources do not demonstrate real poison/sleep/nausea mechanics; live CombatEngine does not yet produce source-verified status events, so its unsupported actions must remain BLOCKED. Developer library module aidm/combat/condition_bridge.py, scripted tests aidm/combat/test/test_condition_bridge.py, docs/CONDITION_BRIDGE_006_5.md on draft GitHub PR \#27. Full PEQUOD source-matched regression and BON independent Functional UAT are mandatory before accepting/merging/closing this Functional Story. This is a preliminary implementation convention, pending BON final design signoff and first verified playable effect producer.

## 26 November 2026 — Proposed companion Functional UAT Standard v1.0

Created a reusable cross-Story Golden Braid — Functional UAT Standard v1.0 (BON; owner approval pending). It governs DnD_Test.Test three-table SQL scenario/case/execution records, Airtable delivery fields and stage transitions, developer test SHA receipts, BON independent Functional UAT, defect retest, owner actual-hour confirmation and ALEK closure. Source: bonnie branch unified UAT SQL migration commit a316abf7406b067c44c6dc9539b3088bba73a46b. The database migration is NOT claimed deployed on PEQUOD. Technical Builds still have no mandatory BON UAT; Sprint END remains release-only. This pointer is for review, not an assertion the owner has ratified the new standard.

### 26 November 2026 — AIDM-DES-004.2.1 raw-JSON narration UAT defect: COSTA remediation (preliminary)

BON's original DES-004.2-UAT-01 live 3v3 encounter completed five rounds/party victory at old source SHA 3894e6e837d9d9d4c104e76ce613ac02b9abbbc4, but early completed rounds displayed raw model output structured as \{"narration":"..."\} while terminal output was plain prose. Specialist CombatRoundAgent.narrate() returned raw _call() text truncated to 500 characters, thus exposed wrappers and could truncate invalid structure. The prepared separate COSTA patch (not yet committed to Github, because draft PR \#27 occupies permanent costa branch) enforces a single NARRATE JSON object contract with exactly one string key narration, permits explicitly supported legacy plain prose, and rejects malformed, empty, partial, extra-field, non-string or oversized JSON-shaped output. Only validated text is trimmed to 500 characters at word boundary. On invalid narration the existing verified Combat Engine journal remains authoritative and visible; no extra DM/model call or mechanics mutation. Source patch SHA256 bd8c4e581d53abe92897af31874650fcd8bb7ad5625fd875d09a04c96e178514 matches prior main round_agent.py Git blob b243a5f9064806842101b178f6ba10b65dd9cd56. Offline Linux Python3.13 38 targeted tests passed including 4 synthetic Braider stand-in tests; pure parser coverage 98%; patch git apply check passed against exact upstream blob. New real gateway integration tests and full PEQUOD Windows source-matched JUnit/Node &gt;=90% regression have NOT executed, so Functional Story remains COSTA/In Progress; BON independent Functional UAT retest and parent DES-004.2 closure still outstanding. DnD_Test.Test.UATTestExecution is locally hosted on PEQUOD and not directly accessible through this ChatGPT environment; do not falsify SQL evidence.

#### _Independent live provider call evidence — proposed design, not yet implemented_

The existing OpenAIResponsesPolicy transport discards HTTP response headers and only keeps model output text; hence browser prose is not independent proof of a paid model call. Add a privacy-safe server-side ProviderCallReceipt for each actual Responses API request: provider-issued x-request-id header, unique optional X-Client-Request-Id caller correlation, response.id, response.status=completed, model, usage input/output/total tokens, UTC timestamp, latency, operation INTENT/NARRATE, AIDM correlation and exact source SHA. Store receipt metadata in the local server audit log and link redacted IDs to DnD_Test for BON; corroborate with provider-side request diagnostics/usage dashboard. No API keys, raw prompts or hidden actor state should be logged. Keep store:false and do not claim retrievable provider payload from response.id. Distinguish successful HTTP 200 from completed model response, successfully parsed narration, and accepted combat state. This is a follow-up design, not part of the defect fix or proved provider evidence.

### 26 November 2026 — Remote Windows CI regression and cross-machine portability baseline

COSTA prepared GitHub PR \#29, CI workflow .github/workflows/windows-regression.yml with exact source-SHA/clean-tree checks, Windows 2022/Python 3.12/Node 22, focused developer tests, canonical python -m aidm.test_runner with exact 90% line coverage gate, separate Node TAP, and 30-day source-stamped JUnit XML, coverage XML/HTML and browser TAP artifact. The first remote baseline uncovered three genuine Windows-only failures: two tests incorrectly used filename sorting to locate the newest timestamp+random report directory, and the host registry returned text/plain for .mjs ES modules. Fixed test fixture to identify exactly one newly created report by directory set difference (no threshold/test count relaxation); AIDM web app explicitly registers text/javascript for .mjs and tests a hostile MIME registry mapping. On GitHub Actions exact PR \#29 SHA dee0f9eb7d672da37dc9accb36e2ede7f55ed898, push run 45904372223 PASS (20261126T222301511706Z-c47050f0): 563 pytest +19 subtests =582 JUnit PASS, 0 fails/errors/skips; 3387/3578 94.66% coverage, 90% gate PASS, separate Node 19 PASS, focused 12 PASS and clean SHA. PR event run 45904380137 likewise PASS. Artifact aidm-regression-45904372223-1 retained 30 days. PR \#29 remains unmerged at this point; remote CI success of \#29 does NOT prove narration defect PR \#28 or live OpenAI provider. Owner review/merge \#29 first; then bring \#28 onto updated main and run source-matched CI on its new HEAD SHA; only with a green \#28 receipt should AIDM-DES-004.2.1 be returned to BON for independent live Functional UAT. No LLM credentials or private prompts are included in GitHub CI.

### 27 November 2026 — AIDM-DES-001.7.9.1 SQL reader query-boundary standard (COSTA)

Use an immutable allowlist of reviewed complete parameterized SQL statements and bounded parameters before connection; never authorize arbitrary SQL by SELECT prefix or approximate regex. Reject SELECT INTO, stacked statements and caller-defined tables/predicates; enforce caps, timeouts, cleanup and redacted errors. Agents/browser never directly execute SQL. Routine local development/UAT/release smoke may use normal non-elevated integrated authentication; app safeguards are not database-enforced least privilege. Optional hardened deployment requires independent actual process identity and effective permissions evidence. No permissions changes or source approval are implied.

Technical query-boundary regression and prior independent Functional UAT evidence belong in the relevant Airtable Story and source-matched GitHub receipts; do not confuse synthetic test results with live SQL permissions proof.

### Optional hardened SQL reader — DES-037.1

The dedicated restricted Windows reader remains an optional hardened deployment capability. When specifically required, verify actual restricted OS process identity, effective SQL SELECT and denied writes/DDL/CONTROL, exact source and redacted evidence; impersonation or offline CI alone cannot prove this. Routine local deployment and functional UAT do not require protected Reader staging, scheduled-task setup or account switching. Do not change credentials, ACLs or SQL permissions as a deployment workaround.

Hardened reader implementation/runbook and historical troubleshooting evidence are retained in DES-037.1 Airtable and GitHub docs/READER_INFRA_DES_037_1.md; refer there only when hardened execution is explicitly required. No routine local-release gate depends on this procedure.

### 29 November 2026 — AIDM-DES-001.7.4 model-interpreted, source-validated combat modifiers

COSTA isolated feature in draft, unmerged GitHub PR \#35, branch costa-monster-modifiers-001-7-4; exact source SHA ff37dd1a8f7d2b10fc7c20a662ecab5fa4e6d0d9. Permanent costa's parked DES-006.5 PR \#27 is untouched. Source of truth: pinned Mentzer Basic Rules.Monster v0.4 SpecialAttacksFeatures for Combat (GeneralDescription/Encounter behaviours must not become numeric Combat rules), and separately approved PC-side guidance. A real Braider model runtime with existing opt-in Responses transport interprets the ENTIRE natural-language guidance into typed non-authoritative proposals, with actor/target, phase/roll type, source ID/version, verbatim excerpt, signed numeric amount, true verified scene/actor/role conditions, and exclusive stacking group. Python does not contain monster-specific Orc/Goblin rule interpretation branches. Deterministic source validator rejects unknown conditions, duplicate modifiers, fake/ambiguous quoted source and model arithmetic that disagrees with a clear signed numeric quote, before the engine consumes dice. The existing generic CombatEngine then resolves the actual hit/damage dice and commits HP once, with audited per-action modifier trace. Generic 1–4 HD hit bands are source-backed; Encounter owns original actor HD, HP, AC and equipment.

Verified examples: Orc -1 to Hit only in FULL daylight (ordinary and chieftain), ordinary leader +1 weapon Damage, chieftain preauthored 4HD and +2 weapon Damage (not +3), Goblin -1 Hit only in full daylight (not artificial light); separate synthetic Fae +2 Damage when bell rings and party cleric +1 Hit when approved banner is carried, with no per-species Python switch. Authenticated state evidence: ConditionStateService actual verified DEAD status and zero HP for explicitly authored leader may trigger source-model ML 8→6 update in MoraleProcessor, before its normal first-death/half-group check, with NO extra roll; HP0 alone never equals DEAD. Trust source capability must independently approve nonempty rules guidance, and the standard loader also checks mechanics approval; unapproved SourceChecked/Active0 catalogue rows remain test-only. Model-backed Meta/CombatSession test uses scripted fake model only and does NOT establish live provider inference or BON Functional UAT.

Developer source-matched GitHub Actions Windows run 46270142664 (<https://github.com/glade90/aidm/actions/runs/46270142664>) completed SUCCESS on exact clean SHA above: canonical 749 pytest +19 unittest subtests=768 JUnit PASS; 0 fail/skip/error; 4407/4756=92.66% measured application coverage, &gt;=90% hard gate PASS; Node TAP 19 PASS, artifact aidm-regression-46270142664-1 id15314110607, expires 29 December 2026. Separate remaining gates: genuinely independent live model guidance interpretation, owner-verified encounter/light/role facts and model-safe tool contract, BON U01–U08 independent fixed dice / changed-light / leader-death / player-side / novel species UAT recorded in DnD_Test, ALEK merge and closure, owner actual hours. Airtable remains In Progress/COSTA; PR \#35 deliberately Draft and NOT merged. Do not interpret deterministic source syntax validation alone as semantic proof that a model chose the correct rule.

### 29 November 2026 — DES-001.7.4 modifier interpretation architecture correction

Owner clarified the complete workflow: the precombat Encounter Engine is eventually responsible for retrieving monsters, complete general/combat/encounter narratives, stats, roles and scene data from PEQUOD; DES-001.7.4 MOCKS this upstream handoff for Orc/Goblin/unknown monsters and player characters and does not query SQL Server during combat. The specialist Combat Agent owns the single LLM interpretation of current sourced narrative plus current scene prose, delivering an independently validated, typed ModifierDecision to CombatSessionService, which passes it to CombatEngine. The deterministic CombatEngine MUST NOT call an LLM, recognise Orc/Goblin species, parse daylight semantics, or apply an implicit FULL_DAYLIGHT predicate. It rechecks actor/target/version/round, source-excerpt, approved context and legal operation; then combines valid source modifiers with known deterministic character STR/weapon/equipment baselines (already disclosed to the model), rolls dice and commits state. Both player and monster actors share the modifier interface. Generic scope semantics: ACTION=this action only; ONCE=one matching roll, with one-use damage not spent by a missed attack; ROUND=current round; UNTIL_ROUND=inclusive explicit end round; COMBAT=throughout combat until trusted cancellation/end. Stable source/actor/effect IDs prevent reusing the same one-use instance or duplicating persistent effects. Source-verified group morale changes are LLM-adjudicated from a real ConditionState DEAD and zero HP, with no new morale roll. Future producers for potion/spell creation, dispels, actual condition termination and PEQUOD live retrieval remain separate and MUST NOT be inferred delivered. Scripted-model outputs are an offline oracle, not real LLM reasoning; BON must independently test the actual model. Legacy Orc-specific status/target shortcuts in prototype CombatSessionService still exist and are explicitly separate architectural debt.

GitHub Draft PR \#35 <https://github.com/glade90/aidm/pull/35> on costa-monster-modifiers-001-7-4, exact source SHA 0ff6018a9334824b04b24b37e3a0222652e73942, not merged; developer Windows Actions <https://github.com/glade90/aidm/actions/runs/46273956524> completed SUCCESS: 781 JUnit PASS, 0 fail/skip/error; measured 4580/4957=92.39% application coverage strict 90% gate PASS; Node TAP 19 PASS, artifact aidm-regression-46273956524-1 id15315361564, expires 29 Dec 2026. Orc/Goblin narrative mock specimens were sourced from repository SQL deployment scripts for PEQUOD, NOT a live PEQUOD database read. No SQL writes, model API calls or BON UAT pass. Full corrected runbook in docs/MONSTER_MODIFIERS_DES_001_7_4.md. Airtable remains In Progress/COSTA; owner Actual Time unconfirmed and ALEK merge acceptance pending.

### 29 November 2026 — DES-001.7.4 LLM modifier output-contract corrections after BON UAT

BON genuine live Responses model UAT of PR \#35 at old clean SHA 0ff6018a9334824b04b24b37e3a0222652e73942 reported 1 PASS, 5 FAIL, 2 BLOCKED due to BON mock identity inconsistency. LLM frequently interpreted a numeric rule in prose but violated the typed modifier schema. COSTA corrected the species-neutral prompt and request contract: exact trusted source IDs and literal excerpts, fact_keys only from explicitly TRUE provided fact dictionary keys (empty when context comes from scene prose); ACTION must have empty effect_id and null expires_round; ROUND, ONCE and COMBAT have a stable effect ID and null expires_round; UNTIL_ROUND alone has an inclusive integer expiry. MELEE_TO_HIT/MELEE_DAMAGE are signed ADDITIONAL increments, independent of baseline STR/weapon bonuses already applied; MORALE_SCORE/ATTACK_BAND are absolute SET values with ACTION lifetime only. Example: STR +3 Hit/+3 Damage plus separate banner +1 Hit requires a +1 Hit special modifier, not NO_MODIFIER; ML8→6 requires MORALE_SCORE amount6, not -2. Missing prerequisites remain NEEDS_RULING with \[\] effects. No monster/environmental-specific Python predicates were introduced.

Any structurally invalid model output permits at most ONE repeat request with unchanged trusted source and validation error; second invalid response is rejected without RNG/HP/state changes. Only modifier outputs receive increased bounded API output budget (700 tokens/6000 chars), leaving existing intent/narration budgets unchanged. Eight new deterministic contract tests reproduce BON failures; model-independent CI is not genuine live semantic UAT. PR35 is draft and unmerged; new exact SHA d551462bbb54768ed11f32366c6a6973dd13235e GitHub Actions Windows run 46278373361 SUCCESS: 789 JUnit PASS, 0 fail/skip/error, coverage 4598/4978=92.37%, Node19 PASS. BON must correct its Goblin/novel actor identity mismatches and independently rerun live-model UAT against this exact branch SHA. Prior failed UAT evidence retained in Airtable and bonnie SQL registry script, no false overwrite or UAT PASS. This is a contract standard for ALL narrative-derived modifiers for monsters and player characters; the deterministic engine does not interpret source prose or run the model.

### 29 November 2026 — DES-001.7.4 LLM reliability: maximum ten attempts with audited warnings and hard pause

Owner/ALEK directs that an LLM modifier error must never silently ruin a combat round. The Combat Agent now makes a MAXIMUM of ten total requests for one actor/action/authoritative scene snapshot. It retains exactly the same pinned source narratives, trusted actor/target/facts/round and deterministic baseline on each correction; never rolls dice, mutates HP or silently substitutes HOLD/zero modifiers. Every failed model response (invalid schema/source, explicit NEEDS_RULING or transport failure) emits a Python WARNING from attempt ONE and a matching sanitized private Engine MODIFIER_LLM_ATTEMPT_WARNING with source event/correlation ID, actor ID, attempt number, maximum and safe category. Player-facing logs do not show model output, private source text or credentials. These audit warnings remain if retry later succeeds.

After ten failed attempts the specialist raises ModifierRetriesExhausted; the Engine journals MODIFIER_LLM_RETRIES_EXHAUSTED and becomes NEEDS_RULING with internal PAUSED_FOR_INVESTIGATION flag, preserving pending actor, encounter version, HP, round and unconsumed dice. CombatSessionService sends the client a clear paused-for-investigation message, no target prompt, and blocks duplicate browser ACTIONs from making an eleventh LLM call. Manual operator investigation is required, no automatic action/resume. Scope includes both player and monster source narratives and verified morale events. Structurally valid but semantically incorrect LLM answers (such as wrongly claiming no modifier) cannot be detected by retry logic alone; BON actual-provider semantic UAT remains necessary.

New adjacent source-neutral tests verify: warning after first failure even if attempt two succeeds; valid decision after exactly nine failed attempts; strict ten-failure limit; ten private warning events and one terminal pause event; preservation of HP/round/version/RNG; and Meta PAUSED_FOR_INVESTIGATION with no eleventh attempt. The original magical +1 Hit was BON's fictional silver-standard UAT item, NOT a canonical item or sourced magic rule; it only illustrates separate independent +1 narrative Hit combined with already-applied +3 Strength Hit. Exact clean GitHub PR \#35 source SHA 9867ca7c257131491d6ab06c6cc824de3d6937eb, Windows Actions run 46279747571 SUCCESS: 795 JUnit PASS, 0 failures/errors/skips, 92.31% application coverage (4645/5032), 19 Node TAP PASS. PR remains draft/unmerged, Airtable UAT Testing/BON; independent live-model retest still needed. Prior BON 1 PASS / 5 FAIL / 2 BLOCKED evidence preserved.

## 29 November 2026 — Rules reference data (DES-001.7.14, implementation note)

For deterministic versioned rule tables: retain source provenance and exact version; use explicit approval and a complete validated immutable snapshot at trusted bootstrap. Reference data is not code: species statistics enter only via encounter objects, and generic deterministic rules consume them. No species constants or LLM calculations in combat lookup, no browser/Combat SQL. DB access must use an exact bounded parameterized SELECT and least-privilege read-only credentials. Offline test references remain explicitly TEST_ONLY, never a fallback after an approved-load failure. Preserve independent source verification, live permission evidence, exact source SHA and regression artifacts; no developer self-approval. This implementation note is subject to BON/ALEK review under the authorized story.

Detailed code-coupled contract: [Generic monster hit chart](../MONSTER_HIT_CHART_DES_001_7_14.md).

### Shared saving throw contract — DES-001.7.3 (implementation cross-reference, 29 Nov 2026)

Use one deterministic saving throw tool with explicit target SaveAs/class-level provenance, signed source-bound modifiers, existing raw dice and immutable idempotent receipts. Agents may propose typed decisions only; no model-generated dice, threshold, status mutation or invented rules. Distinguish later actual save events from retry of the same request. Source discrepancies fail closed until owner ruling. Code contract [PR \#38](https://github.com/glade90/aidm/pull/38), docs/SAVING_THROWS_DES_001_7_3.md. Functional developer regression and BON UAT still required; no general standards approval or completion claimed.

## 1 December 2026 — AIDM Sprint 3.3 source-control isolation exception to §§4.3–4.5 and 6.7 (ALEK operating control)

> **Superseded 28 December 2026.** The Project Owner made this practice the standing rule; it is now in §4.3. The text below is kept as the record of how it began.

**Why:** This document's original default of one permanent developer branch per developer was pragmatic, but 2026 Sprint3 showed harmful mixing of accepted and WIP Stories in PR \#23 and a persistent DAVOS branch that diverged 23 ahead/27 behind main as of 1 Dec; COSTA remained five behind current main. The user singled out out-of-sync branches and draft/ready code sharing one branch as a critical lesson. The following is a scoped AIDM Sprint3.3 workflow exception for immediate use in owner-directed Iteration3.3; preserve existing historical §§4.3–4.5, do not silently change the default for other programmes until BON/owner confirm a general standard revision.

  1. For AIDM 3.3, one Story uses one NEW short-lived feature branch created at verified accepted current origin/main SHA. Branch label story/&lt;developer&gt;/&lt;JiraID&gt;-&lt;date&gt;, one PR for that Story only. Two clean initial example branches were actually created and verified 0 ahead/0 behind at cf0a610f2aef3243056faa6d3d2581b75c57efaf: story/davos/AIDM-DES-001-6-1-20261201 and story/costa/AIDM-DES-015-5-20261201.
  2. Do NOT put new unrelated features into permanent costa/davos working branches or into an existing Draft PR branch. Retain historical branches and \#33/\#36 WIP PRs; no force-push, force-reset or unaccepted code merge to main. Developer can work in isolated git worktrees per Story if parallel.
  3. Draft PR against main = WIP for exactly its Story; ready PR = clean exact source candidate. Before BON Functional UAT and again before ALEK merge, fetch origin, compare feature to main, require behind_main=0 and a PR diff containing no other Story. If main advances, merge main into the feature branch and rerun full exact-source regression; BON reruns appropriate targeted delta UAT if changed. No blanket carrying forward a previous SHA's PASS to newly integrated code.
  4. Each developer handoff records JiraID, branch+head SHA, accepted main base SHA, changed paths, build/fixture/DB provenance, failed and passed CI receipt, Python &gt;=90% current AIDM gate and applicable Node checks, independent BON Functional UAT after developer testing (not required for Technical) and known limitations. ALEK alone accepts and merges to main and only then closes Story.
  5. Future enforcement: add GitHub main PR-only protection and required CI checks where account/admin access permits; CI PR template / automated check for Story ID and changed-file scope. Current human process is effective now; automated GitHub branch protections are NOT claimed configured. BON should review whether this AIDM practice should supersede the programme-wide standard permanently after 3.3.



Reference: AIDM Iteration3.3 Execution Plan v1.0, PLAN-023; owner instruction 1 Dec 2026 to prioritise and assign P1/P2/P3 and address mixed branch risk. This addendum supersedes historical branch WORKFLOW for AIDM 3.3 only and does not alter earlier accepted commits.

### AIDM targeting contract — DES-001.7.4.1 (1 December 2026)

DAVOS implementation note for BON technical review; not a change of governance authority. Resolve explicit combat target names, stable encounter IDs and unambiguous authored numeric suffixes against the authoritative visible roster before checking engine eligibility. Never use species-specific branches, character names or generated actor IDs; never reassign an unavailable numeric choice to another actor. Status inquiries are read-only and public-only. Use the same roster-order automatic intention policy for both sides, selecting engine-eligible opponents whose existing deterministic AC and hit-table references are supported; do not fabricate missing armour or other rules. HOLD if no supported target exists. Open-ended prose continues through the intent policy and engine validation. No new modifier interpretation, geometry or NPC perception rules.

Code-coupled contract: [DES-001.7.4.1 PR \#42](https://github.com/glade90/aidm/pull/42) (docs/GENERIC_TARGETING_DES_001_7_4_1.md). Subject to independent BON technical acceptance before ALEK merge.

## Document revision — 6 December 2026

v0.2 — ALEK / DES-030.3: integrated iteration patch checkpoints and local-first deployment into §§8 and 18, aligned lifecycle and SQL reader policy, removed superseded mandatory protected-runtime instructions. Prior release evidence remains in the individual Story and closure records.
