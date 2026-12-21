---
title: "Architecture Standards"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-17T20:32:42Z"
updated: "2026-11-17T20:32:42Z"
---

# Architecture Standards

**Document ID:** GB-STD-ARCH-001

**Programme:** The Golden Braid · **Document Type:** Programme-wide Architecture / Python / Dependency Standard

Version: 0.1 — Initial accepted baseline · Date: 17 November 2026

**Owner:** BON — architecture and technical standards · **Programme coordination:** ALEK · **Approval authority:** Project Owner

**Status:** Initial programme-wide architecture baseline v0.1 accepted by Project Owner on 17 November 2026 (AIDM-DES-032 Complete). This remains a living standard; AIDM-specific proposed architectures, outstanding combat sequencing choices and source-rulebook decisions are not approved by this acceptance.

**Canonical location:** `docs/standards/architecture.md` in `glade90/aidm`.

## 1. Purpose, scope and authority

Define a small, reusable set of architecture, Python engineering and dependency-management rules across Golden Braid software projects, beginning with AIDM. These are **cross-project invariants** , not a prescribed platform, framework, database, AI agent topology or fixed package tree. They should enable independently developed components to work together without surrendering correctness, traceability or flexibility.

**Authority hierarchy:** Golden Braid Engineering Standards governs common engineering disciplines; this page elaborates its Architecture Standards §10. Approved project requirements and project architecture own the domain's actual behaviour and component design. GitHub source code, configuration and tests govern implementation. **Significant decisions are noted as dated footnotes in this Architecture Standards page when general, or in the relevant project architecture page when project-specific (for AIDM, AIDM - Architecture & Execution).** This replaces any proposal for a separate ADR document/template. Never silently override approved project requirements with an illustrative example from this document.

**Source posture:** AIDM – Architecture & Execution v0.3 (12 November 2026) explicitly says it is a planning proposal, not approved technical design; AIDM – Combat Engine Requirements Specification v0.1 (24 October 2026) is likewise proposed and awaiting source/rulebook reconciliation. Their recurring principles inform this standard, but their conflicting combat-control proposals remain unresolved project design questions.

## 2. Programme-wide architectural principles

### 2.1 High cohesion, low coupling and bounded responsibility

Each module, agent adapter, workflow or service should have a clear, testable responsibility and a limited public interface. Keep related decisions/data together and depend only on the minimum necessary capabilities of other components. Do not share implementation internals merely because modules run in the same Python process. Avoid premature service fragmentation, unnecessary classes and abstractions that have no demonstrated second use.

### 2.2 Declare ownership of authoritative facts and mutations

For each domain fact, identify the authoritative owner and the controlled method by which it can change. User interfaces, narrative output, prompt context, orchestrator caches, inferred summaries and read models must not become competing authoritative stores. Separate read-only projections from validated commands. Mutations must be validated and, where a retry could repeat an effect, designed to be atomic or idempotent; record enough identifying context to diagnose retries and state transitions.

### 2.3 Separate interpretation from execution

AI models may interpret ambiguous input, propose choices, plan workflows and explain results. They must not be the unvalidated source of calculation, permissions, durable state mutation or other facts for which the application has designated authoritative code and data. Convert AI suggestions into structured proposals; validate these against business rules, permissions and current state before executing. Unsupported or ambiguous operations should return explicit failure, clarification or adjudication outcomes rather than invented success.

For projects that do not use AI, the same boundary means separating business decisions from presentation, transport and storage implementation. The **architecture does not require an LLM** or a multi-agent framework.

### 2.4 Stable, explicit contracts across boundaries

Interactions between components should specify inputs, outputs, mandatory identifiers, authority/permission scopes, versioning assumptions, successful and failed statuses, retry behaviour and side effects. Use typed or validated schema-level contracts for public interfaces and important data records; protect callers from internal refactors. Do not require a universal enterprise message envelope prematurely: add fields (such as correlation IDs, session IDs, expected state versions and idempotency keys) when the interface's real risks justify them.

### 2.5 Replaceability through adapters

Business logic should not be tightly coupled to a particular UI, LLM provider, model, database engine, hosting environment or orchestration framework. Put non-domain-specific technology behind small adapters/repositories when a foreseeable replacement or reliable test double makes that worthwhile. Prefer direct Python functions and explicit calls until a framework proves useful; assess CrewAI, LangGraph and other orchestration technologies as optional implementations rather than architectural prerequisites.

### 2.6 Reproducible execution and observable effects

Persist or record the relevant versions of code, dependencies, configuration, prompts, reference data and decisions so material outcomes can be explained or reproduced. Distinguish an intended command, a rejected proposal, an executed action and a reported narrative. Preserve source provenance and event/result history where auditability or replay matters. A full event-sourced system is **not** mandatory: a consistent state store with append-only events may be sufficient. Let actual requirements determine the persistence model.

### 2.7 Separation of knowledge and trust boundaries

Callers must receive only the information they are authorised to know. Implement permission checks and safe projections in application contracts and data access, not solely through prompt reminders. Never put API keys, private work data, confidential content or restricted third-party materials into public repositories, client responses or exported logs. Treat LLM input/output, external documents and unverified extracted data as untrusted until validated.

### 2.8 Incremental vertical slices with test seams

Prefer a small executable path through the real architectural boundaries over a comprehensive speculative platform. Mock upstream/downstream dependencies behind the same stable contract that a future real component will implement. Deterministic rules and calculations must be testable with controlled inputs and without live LLM/API calls. A testable seam should enable ordinary unit, regression and risk-based integration tests; Functional UAT follows the SDLC classification under Engineering Standards §9.

### 2.9 Data and rule provenance

Whenever behaviour relies on reference tables, prescribed rules or imported records, retain an identifiable source, approval/validation status and version. Do not treat low-confidence extraction, a historical model response or a missing search result as established truth. Distinguish UNKNOWN, unsupported, invalid and explicitly approved discretionary decisions. Unverified requirements must not quietly become canonical test expectations.

### 2.10 Proportionate evolution

Record important tradeoffs and exceptions but avoid ceremonial ADRs for every implementation choice. Change a shared architecture rule only when evidence justifies doing so; communicate the effect to affected developers and existing project designs. Where two candidate control flows disagree, define a bounded experiment and acceptance tests before declaring one mandatory.

## 3. Python coding standard

Python is the default initial implementation language for AIDM's orchestrators and deterministic services, not a mandated language for every Golden Braid project. Other projects record their own language/runtime choice. When Python is used:

  - **Structure:** Organise modules/packages by responsibility or cohesive capability, not by arbitrary layers or a fixed universal directory tree. Avoid circular imports and import-time side effects such as network calls or secret loading.
  - **Contracts:** Add type hints and clear parameter/return definitions at public functions, service boundaries and nontrivial data models. Prefer structured results and explicit exceptions/errors over magic strings or loose, undocumented dictionaries.
  - **Logic:** Keep calculations/validations separated from input/output, LLM calls, storage access and UI formatting. Inject clocks, randomness, network clients and repositories where deterministic tests need control.
  - **Naming and readability:** Follow idiomatic Python naming (snake_case functions/modules/variables; PascalCase classes; descriptive names) and consistent formatting/linting. Establish one reproducible formatting/lint command in the repository/CI rather than individually chosen styles.
  - **Errors:** Fail visibly for invalid inputs, missing rules/data and failed external operations. Do not silently swallow exceptions or treat failed model calls as successful state transitions. Design bounded retries and ensure non-repeatable side effects are protected.
  - **Documentation:** Follow the approved module docstring convention in Engineering Standards §7: Purpose, useful Usage and dated Change Log with author, proportionate to code complexity. For noncommentable files place relevant notes beside the artifact.
  - **Tests:** Follow the established pytest / pytest-cov convention and distributed source-colocated test/ folders of §6. Use deterministic fixtures and mocks for external systems and LLM adapters, plus integration tests where interface risk warrants them.
  - **Interfaces and logging:** Propagate stable identifiers and structured errors through public calls; honour version/SHA identity and logging requirements in §§8 and 13. Avoid leaking secrets or protected content to logs.



Do not mandate a heavyweight type checker, code generator, object-relational mapper, dependency-injection framework, Pydantic model for every local object or fixed class hierarchy until a specific project documents the need and cost.

## 4. Dependency and environment standards

  - **Declare dependencies:** Every Python repository has an explicit, version-controlled list of direct runtime and development dependencies, with the supported Python version. Distinguish direct requirements from incidental transitive packages and avoid unnecessary packages for trivial utilities.
  - **Reproducibility:** Maintain a consistent lock/constraints mechanism where appropriate, or record resolved versions as part of release evidence when a lockfile is not yet justified. Another developer/CI should be able to reproduce the environment from documented commands. Use an isolated local environment; do not depend on undeclared packages installed globally.
  - **Controlled upgrades:** Dependency upgrades are traceable changes, reviewed with relevant tests. Security fixes can be expedited through the appropriate hotfix process; versions should not drift silently between developer and CI environments.
  - **Framework boundaries:** A dependency is not permitted to become the domain API by accident. Framework-specific code should be replaceable at the designated adapter boundary where feasible. Evaluate tools on demonstrable functionality, effort, cost, latency and observability.
  - **Secrets and config:** Supply configuration through the approved secrets/environment mechanism (§12); never commit private credentials, personal/private datasets or commercial material. Provide safe template configuration and document required values without exposing them.
  - **Provenance:** A releasable application records its own source/version (§8) and enough dependency, rule/configuration and model/prompt versions to interpret important behaviour. Do not impose a particular package manager (pip, uv, Poetry, etc.) programme-wide without an explicit decision.



## 5. Project architecture boundary and AIDM illustrations

The following examples **illustrate the shared standards** but remain in AIDM's project architecture/requirements. They are not requirements for Gang of One or other Golden Braid projects:

  - **One player-facing DM and delegated Python services:** DM handles conversation and explanation; runtime/UI manage interaction; orchestrators delegate; domain services enforce state and calculation authority.
  - **Bookkeeper as source of mutable world truth:** persistent character, inventory, HP, world position, clocks and event history with validated mutations; caches and prose do not supersede it.
  - **Geometry as deterministic spatial authority:** canonical map/topology and exact visibility/reach checks, not repeated visual inference from map scans; the proposed 10-ft cell/sub-cell scheme is AIDM-specific.
  - **Rules provenance and knowledge scopes:** Mentzer Basic + explicitly approved house rules are project authority; canonical hidden facts, mutable world state and player-known discoveries must remain distinct; source material is not redistributable by default.
  - **Combat Engine testing seam:** the same core mechanics can consume scripted, human and LLM-proposed intentions through validated contracts, using recorded dice and rules inputs to enable replay.
  - **Framework/database choice:** CrewAI, SQL Server and any specific state-store or event-sourcing strategy remain candidates, not programme standards.



**AIDM open design issue:** AIDM – Architecture & Execution v0.3 explicitly notes disagreement between previous Python-controlled phase sequencing and an agent-led combat procedure proposal; the Combat Engine Requirements Specification v0.1 describes a Python phase controller. This programme standard adopts only their **shared invariant** : every transition/mechanical effect must be legal, validated, traceable and reproducible. BON must reconcile procedure ownership in AIDM's own design with book-verified tests and a bounded spike (including invalid-action and missing-step cases), not assume either option was approved.

**Another change of context:** The two AIDM sources are earlier planning/requirements baselines and contain older P0/P1/P2 backlog and universal BON UAT text. Current Sprint-relative priority is P1/P2/P3, and current SDLC is Functional → BON UAT → ALEK, Technical → developer tests → ALEK, Hotfix → ESTER → ALEK; those current policies govern rather than superseded proposal text.

## 6. Project-level architecture document expectations

Each project keeps only the additional architecture detail necessary to build and maintain it, referencing the programme standard rather than copying it. Document: system purpose and principal boundaries; current authoritative data owners; components and public calls; trust and knowledge boundaries; inputs/outputs/errors, versioning and mutation semantics; chosen framework/database adapters; significant tradeoffs and unresolved questions; traceable implementation and test references. Distinguish **decided, proposed and deferred** design elements. No universal diagram style, tooling stack or exhaustive architecture document is required.

For AIDM, the current working project references are **AIDM – Architecture & Execution** (planning-level component map) and **AIDM — Combat Engine Requirements Specification** (combat requirements). Neither is replaced, silently approved or rewritten by this programme standard. Detailed contract design belongs under project Design Stories (such as DES-013–025 and Combat DES-001–012). The internal agent/service communication envelope is DES-033, not forced into this page.

## 7. Maintenance and change control

BON maintains this living standard; ALEK coordinates priorities and communication, and the Project Owner approves material programme-wide architecture changes. Developers raise deviations through their existing Story and give relevant verification evidence. **Document meaningful decisions as dated footnotes in the appropriate existing architecture page** rather than raising stand-alone ADR pages or creating a separate registry. Note the decision, short reason, relevant Story/approval and supersession where needed. For project-specific issues use the project architecture; general decisions belong here. Routine coding choices do not require a footnote. No additional approval process is introduced.

Every relevant downstream Design and Developer Story must reference this standard and update the affected project architecture if the implementation reveals material differences. The standard is living and should be refined after real executable slices and measured evidence, not merely stylistic preferences.

## 8. Source register and extraction notes

**Reviewed source A:** AIDM – Architecture & Execution, v0.3, 12 November 2026. Key material: §1 overall layered vision; §2 documented contradictions; §§3–5 component boundaries, validated contracts, canonical state, trust/knowledge scopes, adapters and deterministic test replay; §11 open design choices. Status in source: planning proposal, not approved technical design.

**Reviewed source B:** AIDM — Combat Engine Requirements Specification, v0.1, 24 October 2026. Key material: §3 goals G-01–G-07; §5 constraints C-01–C-09; §§6, 10 AI permissions and replaceable intent providers; §11 durable state/event and replay; §13 NFR-01–NFR-09. Status in source: proposed; rulebook reconciliation outstanding. Its Python phase-control requirement is **not** promoted to a programme requirement.

**Reviewed source C:** Golden Braid — Engineering Standards, §3 foundational principles and §§4–9 existing GitHub, CI, testing, documentation, versioning and SDLC disciplines. This architecture page elaborates §10, and does not supersede those authorities.

## Document Control

**Change History:** 2026-11-17 | BON | v0.1 — Initial programme-wide architecture, Python and dependency baseline extracted from AIDM sources; unresolved combat ownership remained project-level. 2026-11-17 | Project Owner | Acceptance — initial living baseline accepted. 2026-11-18 | Project Owner / BON | DES-038 — Adopted simple dated architecture decision footnotes within existing general or project architecture pages; no separate ADR files, template or register.

**Approval:** Initial v0.1 programme-wide baseline accepted 17 November 2026. Dated-footnote decision convention approved 18 November 2026 (DES-038). Project-specific mechanisms not thereby approved. Related: Engineering Standards §10 and §16; Documentation Standards & Templates; AIDM-DES-032, AIDM-DES-033 and AIDM-DES-038.

## Architecture Decision Footnotes

**Convention approved by Project Owner, 18 November 2026 — DES-038.** Keep material Golden Braid-wide decisions as concise, dated footnotes _on this page_. Project-specific decisions are footnotes in that project's own architecture page, including _AIDM - Architecture & Execution_. No stand-alone ADRs, ADR template files, central ADR numbering, or independent approval workflow.

**Suggested minimal footnote:** YYYY-MM-DD | Decision: … | Reason: … | Story/approval reference: … | Supersedes (if any): … . Note alternatives or consequences only when they materially explain a choice. Record an open question as TBC, not a decision. Ordinary local coding choices need no architecture footnote.

**2026-11-18 | Programme documentation decision:** Record significant architecture choices as inline/document-end footnotes in the existing relevant architecture page, rather than separate Architecture Decision Records. **Reason:** Keep the history next to its governing design and avoid overhead or duplicated sources of truth. **Source:** Project Owner instruction, AIDM-DES-038. **Status:** Accepted.

**2026-11-20 | Programme-wide Braider Agent superclass — AIDM-DES-042:** The Project Owner established **Braider** as the reusable generic superclass/agent-invocation foundation for **all Golden Braid projects** , not as an AIDM component. **Reason:** Reuse consistent model selection, injected model runtimes and safe caller-supplied context while keeping each project's workflows and domain-specific contracts independent. **Boundary:** The Braider core has no direct dependency on AIDM-DES-033 message envelopes, AIDM config/logging, D&D/game types, FastAPI or Bookkeeper. Consumers such as AIDM or Gang of One provide their own adapters and specialists. Initial implementation is a small, top-level braider Python package in the existing AIDM repository for speed; future extraction to a shared Golden Braid repository/versioned distribution requires separate planning. Model runtime may be faked offline now and backed by CrewAI or another provider adapter later; no framework/agent graph is mandated. **Status:** Programme scope approved; technical Design update recorded under DES-042, developer implementation under existing DES-042.1. **Related:** OneNote 'AIDM - Generic Agent' §6 (Braider normative technical design).

## 12 Dec — Architecture continuity, owner-directed PLAN-029

At subsequent design/build review identify architecture impact and update relevant versioned canonical documents or record no impact. Keep programme-neutral Braider distinct from AIDM-specific persona/task/skill/context bindings, native typed authority and domain data. AIDM-specific accepted resource design lives in DES-042.2 v1.4, not a mandatory cross-project directory/framework standard. No new programme-wide framework decision. Final baseline approval pending PLAN-029.
