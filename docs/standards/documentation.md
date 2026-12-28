---
title: "Documentation Standards & Templates"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-17T17:52:18Z"
updated: "2026-11-17T17:52:18Z"
---

# Documentation Standards & Templates

**Document ID:** GB-STD-DOC-001

**Programme:** The Golden Braid

**Type:** Engineering / Project Management standard

Version: 2.1

**Owner:** BON (technical documentation); ALEK (programme reports)

**Status:** Active — initial AIDM-DES-029 baseline

Last updated: 28 December 2026

**Approved by:** Project Owner through DES-029 design approval and 28 December 2026 document-creation direction

**Purpose:** Supply reusable document structures while avoiding duplicate requirements, unnecessary explanations and ceremonial documentation.

## 1. Documentation Governance

Keep one authoritative location for each artifact. GitHub is authoritative for migrated AIDM governance, requirements, engineering policies, architecture, maintained engineering prompts, source, tests, setup, executable configuration and code-coupled specifications. Airtable is authoritative for live Stories, assignments, acceptance evidence, Test Results and concise Story Release Notes. OneNote remains the home of sprint plans, other Golden Braid strands and archival material not yet migrated.

**New standalone maintained documents require explicit Project Owner approval before creation.** Update or consolidate into existing canonical documents by default. A Story assignment is not permission to create a separate document. Propose new documents and consolidation in the existing Story; record approval before creation. The [Documentation Review Standard (GB-STD-DOC-REVIEW-001)](documentation-review.md) defines the recurring checklist, approval, exceptions and evidence. This policy supersedes any older instruction implying a new document is routinely required for a Story. Keep normally authorised plan/release and generated evidence artifacts in their established formats.

Use references between sources rather than copying the same authoritative text into multiple places. Update documents when material behaviour, interfaces, decisions, requirements or operations change; do not rewrite merely for ceremony. Historical baselines must remain identifiable. A normal Developer Story does **not** require its own technical document: the Story, code/docstrings, tests, Test Results and Release Notes usually suffice.

Use stable, readable titles and IDs: programme/project prefix, document-type abbreviation, subject and sequence where useful. Do not rename approved document IDs without recording the change. **Document revision version** (e.g. Sprint baseline v1.1) is not the **application release version** (e.g. AIDM v0.1.0); do not conflate them. Application versions, Git tags and release control are governed by Engineering Standards §8 / DES-030. Maintain ownership and relevant change history in the authoritative artifact.

Do not link a document, code file or prompt back to itself; link only to genuinely distinct related resources. Do not duplicate detailed parameter prose that is obvious from code or a schema. Prefer concise, verifiable language.

## 2. Common Document Header, Footer and Outline

**Standard header (human-facing documents):** Title; Document ID; Programme / Project; Document Type; Version; Owner / Author; Status; Last Updated; Approval/Decision authority (where relevant); optional one-sentence Purpose. Record "not assigned" explicitly if a field cannot yet be established. Do not imply an approval has occurred without evidence.

**Standard body:** Purpose and audience; scope/boundaries; numbered subject-specific sections; assumptions and open decisions if applicable; acceptance/review requirements if applicable. Use informative headings rather than enforcing one identical outline on every type.

**Standard footer:** Concise Change History (date, author, succinct meaningful change); approval / decision record as applicable; \*external\* Related Documents when useful; outstanding questions, limitations or carryovers when applicable. Avoid links to the same document, empty boilerplate and redundant references.

**Exception — executable agent prompts:** Put the highest-priority instructions and authority boundaries wherever they best support reliable model execution. Metadata, change history and supporting references can move to the end. No visually mandated header/footer order may compromise prompt efficacy.

## 3. Code Artifact Documentation Standard

Every hand-maintained source artifact must contain a concise file-level header. For Python code, use a **module docstring** at the top of the source module (after any required shebang, coding declaration or language-mandated preamble). This includes production scripts, support modules and test modules. Other source languages use their valid equivalent file comment or documentation syntax.

**Required fields:** Purpose (stable responsibility), Usage (two or three short and valid examples wherever executable), Change Log (YYYY-MM-DD | Developer | short material-change summary). Optional enduring constraints or dependencies may be included only when necessary. Keep the header updated when the module's public responsibility or usage changes.

**Python example — illustrative interface only:**

"""￼Purpose:￼ Resolve combat actions deterministically using authoritative state.￼￼Usage:￼ from aidm.combat import engine￼ result = engine.resolve(action, state)￼ result = engine.resolve(action, state, dice=fixed_dice)￼￼Change Log:￼ 2026-11-17 | COSTA | Initial implementation.￼ 2026-11-19 | DAVOS | Added group-morale resolution.￼"""

**Exclusions:** No parameter-by-parameter essays for self-explanatory interfaces; no transient "changed this line today" comments beside code; no self-links; no copied Git commit logs. Inline comments should capture stable non-obvious reasons, algorithms or invariants, not change events. Git and PRs retain detailed technical history; the file changelog is a succinct human-facing summary.

**Non-commentable formats and generated files:** Do not invalidate JSON, binary assets or other formats by inserting unsupported comments or docstrings. Put the file's purpose, intended usage and change history in the nearest meaningful README or source-coupled documentation, rather than a self-link or fake syntax. Generated/vendor files are documented at the generator/source level, not modified manually. Trivial configuration may be covered by the package README when no embedded comments are supported.

## 4. Requirements Specification Template

**Header:** Common header, Sponsor / Product Owner, approving authority.

**Suggested outline:** 1 Executive Summary / Purpose; 2 Problem and Context; 3 Goals and Success Measures; 4 Scope (In / Out); 5 Actors and Stakeholders; 6 Numbered Requirements; 7 Non-negotiable Constraints and Source Authorities; 8 Data, Interfaces and External Dependencies; 9 Acceptance Criteria and Verification Method; 10 Assumptions, Risks and Open Decisions; 11 Traceability / Delivery Phasing where necessary.

Requirement record: Stable ID; testable statement; priority/phase when established; source; acceptance/verification. For a Functional Build Story, BON defines explicit UAT scenarios, inputs and expected user-visible results at Story creation; the developer hands off to UAT Testing assigned to BON, and BON moves a passed Story to Complete assigned to ALEK. For Technical Build, specify unit-test/technical verification expectations; COSTA/DAVOS may run tests themselves or assign testing to another developer, then move directly to Complete assigned to ALEK without BON UAT. Hotfix follows ALEK → ESTER → ALEK. Do not invent priorities or duplicate detailed implementation tests.

**Footer:** Change History; approval decisions; relevant other documents and unresolved requirements. The existing AIDM Combat Engine Requirements Specification is the initial reference example; migrate it only through a separate authorised revision.

## 5. Release Notes Standard

Airtable Story Release Notes are authoritative at Story level. ALEK records accepted scope at each internal iteration patch checkpoint and aggregates completed, classification-appropriately accepted Stories into the formal Sprint Closure Report. GitHub publication is optional for internal patches and required for the formal Sprint release; its summary links to the report. Follow Engineering Standards §8 and Sprint Reporting Standard.

**Story Release Notes structure:** Story ID/type and Build classification, date, implementing and testing developers, delivered functionality/change, key decisions/artifacts, executed test categories and evidence, known limitations/deferrals, and child Story IDs if relevant. **Functional:** include BON UAT outcome and handoff to Complete assigned to ALEK. **Technical:** include developer-led unit/CI/regression evidence, peer testing if applicable, explicit UAT N/A and completion assigned to ALEK—not BON. **Hotfix:** include ALEK-authorised restoration and verification evidence. ALEK aggregates completed released Stories for the Sprint closure/release report; do not represent unfinished work as released.

Keep notes concise, factual and readable. A completed Design Story records its accepted design and Developer Story handoff, and must not claim the code is operational before implementation. A Developer Story records verified implemented behaviour and accepted tests. Do not duplicate all requirements or full commit history.

**Example structure:** "AIDM-DES-NNN — completed YYYY-MM-DD | Owner: BON. Delivered: \[specific design and published section\]. Decisions: \[1–3\]. Tests/UAT: \[status or not applicable\]. Follow-on: \[Developer Story ID\]. Limitations: \[if any\]."

## 6. Technical Specification Template

**Header:** Common header plus owning Design/Build Story, **Development Classification** (Functional / Technical / Hotfix, for Build work), developer and implementation status. Keep classification separate from Story Type (Plan / Design / Build).

**Suggested outline:** 1 Purpose and Requirement Traceability; 2 Scope and Boundaries; 3 Component Responsibilities; 4 Data Contracts / Schemas; 5 Interfaces, Inputs and Outputs; 6 Behaviour and State Transitions; 7 Error and Failure Handling; 8 Dependencies and Security/Knowledge Boundaries; **9 Unit Testing (mandatory for testable code)** ; **10 Acceptance and Other Testing** (Functional: BON-written UAT cases with expected user outcomes; Technical: no mandatory UAT; Hotfix: ALEK-defined restoration verification); 11 Decisions, Risks and Open Issues. Identify applicable regression, integration and performance tests when risk or requirements warrant them.

  1. **Test Scope and Traceability:** Which requirements, behaviours and invariants must the developer verify? Include stable reference IDs where supplied
  2. **Test Cases:** Normal, boundary, invalid and regression scenarios; important inputs and expected outcomes; avoid imaginary requirements
  3. **Fixtures and Controlled Dependencies:** Test datasets; seeded or injected dice/random values; mocks/fakes/stubs; independence from live API keys/LLMs where unit tests are expected
  4. **Location and Discovery:** Source-relative _test/_ folder, test_\*.py naming, repository-wide pytest discovery
  5. **Execution, Reporting and Coverage:** Standard report-producing command; independent run ID; passed/failed/skipped/errored results, line-coverage percentage and durable report reference; no numerical threshold until approved
  6. Acceptance and Ownership: Developer BUILD/TEST criteria, Airtable Test Results, standing CI/regression gates, integration/performance tests where justified. Functional: developer moves Story to UAT Testing assigned to BON; BON executes pre-specified UAT, then moves successful work to Complete assigned to ALEK. Technical: developer performs or delegates unit and applicable technical testing to another developer, then moves directly to Complete assigned to ALEK; no BON UAT stage. Hotfix: ALEK → ESTER → ALEK with proportionate evidence. Engineering Standards §9 governs.



**Standard Unit Testing section — required subsections for applicable testable code:** Keep unit testing standardised across Functional and Technical Stories, and give Hotfix work proportionate verification. This section does not create mandatory BON UAT for Technical Stories; the distinct Functional UAT acceptance plan is specified by BON at Story creation (see Section 10 of the Technical Specification outline and Engineering Standards §9).

Technical test design describes observable outcomes rather than arbitrary internal implementation. Actual tests/reports live in GitHub or designated artifacts. Engineering Standards §6 governs pytest, fixtures and report generation; §9 governs Functional UAT, Technical completion, Hotfix routing and risk-driven Regression, Integration and Performance testing. Existing CI quality gates remain mandatory regardless of Development Classification.

**Footer:** Change History; decisions; links to other documents and follow-on Stories, not to the same document.

## 7. Agent Prompt Template

**Goal:** Keep prompts operationally effective while versioned, auditable and unambiguous. The prompt is an executable behavioural contract rather than a bureaucratic report.

**Recommended content modules (ordering may vary):** Agent Identity and Role; Authoritative Sources; Objectives and Success Criteria; Authority and Escalation Boundaries; Non-negotiable Constraints; Available Tools and Data; Workflow / Handoff Protocol; Required Outputs and Evidence; Error, Conflict and Uncertainty Handling; Relevant Examples; Prompt Version and Change Log.

Place highest-salience instructions and authority constraints early when that improves reliability. Avoid duplicated instructions or references that point the prompt to itself. Keep usage examples short and representative. Record prompt version, owner and brief dated change history, potentially as a footer when beneficial to context efficiency.

**Maintenance:** `docs/prompts/` holds authoritative persistent engineering-role prompts. Deployed runtime prompts remain under `aidm/resources/` beside executable code. Avoid independently maintained contradictory copies. Separate Braider conversations receive explicit handoff content; do not assume they automatically inherit context.

## 8. Sprint Reporting Standard — Separate Authority

Use the current Sprint Reporting Standard for baseline revisions, workload/capacity, iteration patch checkpoints, formal Sprint target, publication-before-formal-closure and accepted Story Release Notes aggregation. Document revisions and software versions are independent. Internal checkpoints require exact source, acceptance and runtime evidence but not public publication. Agent prompts reference the governing standards, not contradictory duplicate instructions.

## 9. Extensibility and Standards Changes

New document types can be added as justified by real delivery needs. BON proposes technical template changes, ALEK coordinates programme reporting changes, and the Project Owner approves material policy changes. Update the governing template, then update dependent documents only as needed; keep prior baselines available. Avoid unplanned proliferation of document types.

## Document Control

Change History: 2026-11-17 | BON | v1.0 — Initial document templates, source headers and prompt conventions (DES-029). 2026-11-17 | BON | v1.1 — Sprint release/report alignment and separate document/application versions (DES-030). 2026-11-17 | BON | v1.2 — Functional/Technical/Hotfix documentation and upfront Functional UAT (DES-031). 2026-11-17 | BON | v1.3 — Corrected handoffs: Functional to BON for UAT then Complete/ALEK; Technical self/peer developer testing then Complete/ALEK without BON UAT (DES-031). 2026-11-17 | BON | v1.4 — Corrected Hotfix developer identity to ESTER (DES-031).

**Approval:** Project Owner agreed the standard's structure and substantive rules during DES-029 discussion; implementation recorded in OneNote.

**Related:** Engineering Standards §§6–7; Sprint Reporting Standard; ALEK and BON role prompts; AIDM Combat Engine Requirements Specification.

## 6. Historical OneNote index and retrieval standard — v1.5 (superseded for AIDM)

The following section records the former OneNote routing system. For AIDM it is superseded by `docs/READ_FIRST.md`, the generated `docs/INDEX.md` and category/database indices. It remains useful only for locating material that has not yet been migrated.

**Owner instruction:** The Golden Braid now maintains a **two-level OneNote document navigation system** to prevent unnecessary context loading and mixing unrelated Strand materials: **Golden Braid — READ FIRST — Document Router (GB-IDX-ROUTER-001)****and****Golden Braid — Full OneNote Page Registry (GB-IDX-FULL-001)****. They are separate from actual technical authority (Engineering Standards, accepted project Design, GitHub code, and Airtable Story decisions). This is a manual document index + scoped retrieval standard, NOT an automatic embedding-based RAG pipeline.**

### 6.1 Classification and publication

Each Golden Braid OneNote document receives a registry row with: **exact OneNote title + web link + page ID, scope tag (AIDM / SHARED-GENERIC / EDUCATION-Strand 3 / PERSONAL / STRUCTURE), document function, authority hint, last-metadata-check**. New maintained documents should explicitly state programme/project, Strand, owner, document ID/version, and status (Working, Approved/Current, Superseded/Historical) in their header. If a Design document is still Working, index entry cannot grant approval. A document titled AIDM - Generic Agent is the programme-wide Braider superclass design and classified SHARED-GENERIC despite its original identifier.

### 6.2 Mandatory selective retrieval

Braiders start from their assigned role and Story, open the short Router on first task context, select **one project/Strand** , retrieve the live Airtable Story, then the specific accepted OneNote design(s) and relevant programme-wide standard sections. The Full Registry is opened **only when a document needs locating, version/authority disambiguation or registry maintenance**. Never paste the full register, all notebooks or all academic papers into a task prompt. OneNote page ID shortcuts and section-scoped title lists are preferable to unbounded notebook-wide search. Read only the relevant portions of large documents; cite document IDs/sections and note any missing sources. Personal D&D play notes and unrelated educational papers must not be loaded into AIDM developer context unless explicitly authorised.

### 6.3 Maintenance RACI / lifecycle

**ALEK (Accountable and Responsible):** on every new/renamed/moved/superseded/approved OneNote page, update or reconcile the Full Registry; update Router only for default-route changes. Check registry against a scoped OneNote section listing during Sprint baseline planning and each iteration transition as part of existing PLAN tasks, without inventing new mandatory ceremonies or spending time rewriting unchanged rows. **BON (Consulted):** notify ALEK with new or revised technical documents, scope, authority and predecessor; ensure no cross-project contamination. **Developers (Informed/Notify):** flag stale links/missing docs and report new code-coupled docs, which ordinarily live in GitHub rather than OneNote. **Project Owner:** resolves any material scope/approval dispute. Index updates require no separate Project Owner signoff when merely recording facts; accepted new engineering rules still follow normal governance.

**Source precedence:** Airtable current Story/acceptance, approved OneNote programme policy and project-specific Design, GitHub merged source/tests; mark unresolved contradictions and consult owner rather than cherry-picking older baselines. The registry is a locator and cannot supersede content, approval evidence or test results. The initial scoped Golden Braid section snapshot contained 82 pages, plus the new Router and Registry meta pages. This standard covers that OneNote section, NOT an automatic inventory of all GitHub files, Airtable fields, Project files or notebooks.

**Document control:** 21 Nov 2026, ALEK — GB-STD-DOC-001 v1.5 addendum, owner-requested index/agent retrieval governance. Supersedes prior absence of a canonical discovery path without changing prior standard templates or claiming automatic indexing.

## 10. Repository index and lifecycle standard — v2.0 (20 December 2026)

`docs/READ_FIRST.md` is the mandatory AIDM entry point and `docs/INDEX.md` is the single repository document map. Category indices under `docs/standards/`, `docs/requirements/` and `docs/prompts/`, plus `docs/database/INDEX.md`, are generated from repository contents by `python scripts/update_doc_indices.py`.

ALEK is accountable for index currency. BON and developers update or identify affected source documents as part of delivery. Every iteration close-out must run the generator and `python scripts/update_doc_indices.py --check`, update routing prompts when locations or authority change, and commit source documents and indices together. CI runs the same check on every pull request. The detailed gate is `docs/process/iteration-closeout.md`.


**Document control:** 2026-12-28 | ALEK | v2.1 — owner approval gate for new standalone documents; consolidation-first recurring review under GB-STD-DOC-REVIEW-001.
