---
title: "AIDM - Generic Agent"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-18T13:13:30Z"
updated: "2026-11-18T13:13:30Z"
---

> **Migration note (20 December 2026):** Imported from OneNote without changing its original approval status. Use Airtable for live Story status and accepted GitHub code/tests for implemented behaviour.

# AIDM - Generic Agent

**Braider — Golden Braid Generic Agent Foundation** · AIDM-DES-042 (originating Design Story) · **Version:** 1.0 initial design baseline · **Status:** Design accepted and closed, 20 November 2026, following Project Owner confirmation. Braider is a programme-wide superclass; AIDM is its first consumer, not owner. The normative technical design is §6, and the programme architecture decision is recorded in Architecture Standards. Earlier §§1–5 contain historical research; superseded AIDM-specific assumptions are not binding. Build DES-042.1 remains separate and unimplemented.

## 1. Purpose

Design **Braider** , a reusable, provider-neutral Python Agent superclass for **all projects in the Golden Braid** , including future projects and Gang of One. AIDM's CombatAgent and DungeonMasterAgent are the initial consumers; no AIDM-specific messaging, combat, Bookkeeper, rules or settings belong in the core.

## 2. Requirements to design

  - A minimal, extendable **Agent** class or equivalent reusable agent abstraction, avoiding hardwired DM, combat and browser semantics.
  - A logical **model enum/catalogue** with configurable provider and model identifiers, allowing models to be replaced without changing specialist agent code.
  - A logical **context item enum/catalogue** describing the kinds of context an agent may request. Naming an item must not grant access to hidden or sensitive information; actual context assembly/permissions remain service-controlled.
  - Provider-independent agent invocation, prompts/instructions, model parameters, structured input/output and error outcomes, with real-model adapter capability and deterministic mocks for tests.
  - Basic logging, usage and trace hooks through existing Engineering Standards and DES-035 rather than duplicate telemetry frameworks.
  - Compatibility with the already-defined internal request/result contracts (DES-033), configuration/secrets standards (DES-034) and source/test standards.
  - A small working example for both Combat and DungeonMaster specialisations, without designing either specialist's personality, tool policy or domain decisions inside the generic class.



## 3. Out of scope

Detailed DM persona, long-term conversational memory, DM's decision about when to delegate, dispatch algorithm, Combat rules, world mutations, Bookkeeper, player UI and full multi-agent frameworks. Those are owned by separate AIDM Design Stories. Do not prematurely choose a heavyweight framework or an exhaustive catalogue of model/provider variants.

## 4. Associated stories and decision point

DES-042 remains the originating Design Story in AIDM for traceability but delivers a **programme-owned** class. Existing DES-042.1 (COSTA, Sprint 2, Iteration 2.1, 1h provisional) will implement a top-level braider/ package without aidm imports, initially in the current repo. AIDM-specific request/result integration belongs in an AIDM adapter/consumer, not Braider. A future separate Golden Braid repository/distribution requires a separate decision; do not create one now.

The approved-for-design baseline is specified in §6, including the Braider class contract, alias/context vocabularies, deterministic runtime adapter, security boundaries and DES-042.1 acceptance tests. Earlier paragraphs in §§1–5 remain source research and do not override §6's concrete decisions. Any substantive change requires a normal Design/Story update, not silent developer inference.

**Change history:** 2026-11-18 — BON — initial cross-agent design scope extracted from DM Principles on Project Owner instruction.

## 4. Braider candidate — CrewAI Agent reuse review (20 November 2026)

**Status: Proposed for DESIGN investigation; no Project Owner approval of concrete framework or Build change.** The Project Owner observed an Agent class in the MIT Project NANDA tutorials and suggested using that existing implementation as a basis for the Golden Braid's reusable generic Agent, provisionally named **Braider**. The MIT IAP NANDA five-day course introduces CrewAI Agent, Task and Crew during Day 1; verify exact installed tutorial version and source import when implementing, as APIs may evolve.

**Public source documentation reviewed:** MIT tutorial repository [projnanda/5-day-course](https://github.com/projnanda/5-day-course); CrewAI official [Agents](https://docs.crewai.com/en/concepts/agents), [LLMs](https://docs.crewai.com/en/concepts/llms). CrewAI Agent supports role/goal/backstory, model configuration, tools, iteration bounds, context/memory options, callbacks/usage; the current docs describe Agent.kickoff() standalone without a Crew.

### 4.1 Proposed distinction: Braider contract versus framework implementation

Prefer a tiny application-owned Braider (or BraiderAgent) interface that can _wrap_ CrewAI execution through an injected provider/runtime adapter, rather than inheriting directly from CrewAI's evolving Agent class without a migration/test rationale. Candidate chain: CombatAgent / DungeonMasterAgent → Braider → injected AgentRuntime → CrewAIAdapter or FakeAdapter. These are proposed explanatory type names, not pre-approved class/file requirements. This must not recreate a second request/result schema already owned by DES-033.1.

**Decision to assess before DES-042.1 coding:** A) direct CrewAI subclass; B) small Braider wrapper with CrewAI adapter; C) fully framework-neutral minimal Agent with only fake adapter in first increment. Prefer B or C unless direct inheritance provides a demonstrated simple advantage with no unwanted dependencies. Do not mandate a full Crew, CrewAI memory, CrewAI router or provider API for the first offline stub demonstration.

### 4.2 Boundaries the framework must not replace

  - DES-033 request/result IDs and statuses, knowledge scopes and safe errors; DES-016 orchestration/routing decisions and permissions.
  - DES-034 model/provider credentials and configurations; DES-035 logging/usage; DES-036 source-grounded evaluation.
  - DES-017 authoritative Bookkeeper state and validated, idempotent mutation; no runtime-owned game truth or unsupported repeated tool effects.
  - DM-only versus player-known B1 facts must remain controlled by AIDM services; CrewAI memory/context compaction cannot be treated as authoritative world state.
  - Scripted/offline CombatAgent and DungeonMasterAgent stubs must remain possible without live model calls or CrewAI orchestration.



### 4.3 Recommended narrow design check

Before final DES-042 approval, write a minimal example using a fixed synthetic message (for example, player says 'I swing at the orc') with fake model outputs and injected, source-independent context. Demonstrate how Braider preserves correlation IDs, handles deterministic ERROR/BLOCKED, controls allowed tools, and allows two specialist classes to use the same invocation interface. Compare wrapper versus direct CrewAI subclass complexity. Capture dependency size, developer explanation, reproducible offline tests and a no-provider-key path. Then reconcile the **existing** Sprint 2 AIDM-DES-042.1 Build Story; do not duplicate or silently expand its current 1-hour estimate. Any real-provider or multi-agent features require separate agreed scope/capacity.

**Updated decision (20 Nov 2026):** Golden Braid-wide Braider superclass, with ordinary Python composition and injected model runtime, no CrewAI dependency in first increment. First consumers are AIDM specialists but Braider itself has NO AIDM dependencies. An optional CrewAI adapter may be built later under its own Story. No custom agent graph or persistent memory has been built.

## 5. CrewAI Agent documentation findings and COSTA design checklist — 20 November 2026

**Source reviewed:** [CrewAI official Agents reference (current published version)](https://docs.crewai.com/en/concepts/agents), especially Agent Attributes, direct kickoff, memory/context, configuration and execution settings; [LLM configuration](https://docs.crewai.com/en/concepts/llms); [Tools](https://docs.crewai.com/en/concepts/tools). These are external framework features for consideration, not AIDM commitments. Check installed CrewAI version before relying on names or defaults.

**Worth using as design inspiration:** role, goal, backstory (agent-specific identity, not in generic base); llm / function_calling_llm (separable reasoning and tool-call model), tool registration, max_iter/max_execution_time/max_rpm for bound/cost controls; step_callback and usage_metrics for DES-035/036 observability; standalone Agent.kickoff(messages, response_format=...) returning typed Pydantic result and/or raw text, plus async kickoff; real-provider configuration via environment/YAML/Python mapping. Choose the minimum that serves the first CombatAgent + DungeonMasterAgent stubs.

### 5.1 Framework defaults that may not be safe for game truth

  - CrewAI documents cache=True for tool usage by default. For mutable world, inventory, combat and dice actions, stale cached responses or cached side effects would be unacceptable. Explicitly bypass/disable cache for state-sensitive tools unless a safe version-aware policy is defined.
  - CrewAI documents max_retry_limit=2 default retries and max_iter=20 iterations. Retries must never duplicate Bookkeeper mutations; enforce command IDs/expected world versions and provider/tool boundaries. Set sensible low initial iteration/time budgets; no silently open-ended tool loop.
  - CrewAI documents respect_context_window=True automatic summarisation on oversized conversations. For AIDM, summaries can omit key room exits, light changes, spent spells or hidden-vs-seen distinctions; model context may aid narration but Bookkeeper/Geometry/Rules remain authoritative. Assess explicit approved context packets and record their versions; do not confuse summarised memory with game state.
  - CrewAI permits allow_delegation, memory, knowledge sources and tool execution. Start with no unapproved delegation or unrestricted tools. The authorised dispatcher and tool registry (DES-016/033) decide actual access; a context category is not itself a permission. Code execution must not be available to AIDM agents by default.



### 5.2 Questions COSTA should answer for the first Build AIDM-DES-042.1

  1. Can two distinct tiny specialisations (CombatAgent and DungeonMasterAgent stubs) share a common Braider invocation boundary with an injected deterministic fake, **without importing CrewAI at all in offline test mode**?
  2. Which attributes genuinely belong on shared Braider (model alias + injected runtime, permitted context descriptor, input/output, limits), and which are specialist configuration (role, goal, backstory, prompt, authorised tools)? Show minimal typed signatures, not speculative class hierarchy.
  3. Can an optional CrewAI adapter take a DES-033 request, call Agent.kickoff() and map LiteAgentOutput.raw/pydantic/usage_metrics back to an approved DES-033 result **without claiming state was committed**? Implement this bridge only if explicitly added to the Build scope.
  4. Which default behaviours must be changed or disabled to prevent stale context, unintended delegation, duplicate tool calls and runaways? Record the exact accepted defaults and how tests enforce them.
  5. How do model aliases resolve through existing DES-034 configuration, and how are model identity, cost, run limits and context-source IDs exposed through DES-035/036 rather than new duplicate telemetry?
  6. How can the same test input exercise an offline fake now and a CrewAI-backed adapter later? Establish a concrete negative test (forbidden hidden door / duplicate attack attempt / failing mock model), without ingesting B1 data into public GitHub.
  7. Compare effort/dependencies of (A) direct CrewAI subclass, (B) Braider wrapper+CrewAI adapter, and (C) standalone minimal Braider with optional future adapter. Recommend the simplest approach and its actual dependency/version risk. **Do not change the pre-raised 1-hour DES-042.1 scope without owner/ALEK planning.**



**Updated decision 20 November 2026:** Braider is Golden Braid-wide. Start with a small project-agnostic Python superclass, three logical model choices, four generic context categories, one injected fake model runtime and lightweight generic inference result. AIDM DES-033.1 request/results, DES-034 configuration and DES-035 telemetry belong to AIDM integration adapters, not the Braider core. No CrewAI, graph or live provider in initial Build.

## 6. Braider — programme-wide technical design (20 November 2026)

**Purpose:** One Golden Braid-wide Python agent superclass with independent model invocation and injected context, implementable once and used by AIDM, Gang of One and future projects. AIDM supplied DES-042/042.1 Stories and two first consumers; it does not set the superclass's API or authority rules. This is a Design specification; no Braider code is claimed complete.

### 6.1 Architecture choice and boundaries

**Core ownership:** Braider is a normal Python superclass using composition with a replaceable ModelRuntime. Domain classes such as CombatAgent(Braider), DungeonMasterAgent(Braider) and a non-AIDM ResearchAgent(Braider) may inherit. Braider does not import aidm, DES-033 types, Bookkeeper, Mentzer/D&D, FastAPI, another project logger/configuration, CrewAI or LangGraph. No custom agent graph in this increment. Framework adapters may be evaluated later.

**Invocation boundary:** Braider applies a single selected model invocation to supplied instructions and pre-authorised generic context, producing a generic model inference result/error. It does not route between agents, fetch state or sources, execute tools, own project permissions, mutate domain state, maintain durable memory or launch HTTP. AIDM uses its own **adapter** to translate DES-033.1 InternalRequest/InternalResult and correlation into/from generic Braider inputs/results. Other projects create their own adapters; there is no duplicate universal service envelope in Braider.

### 6.2 Small logical model catalogue

Define ModelChoice as a string-valued enum with exactly these initial logical names: ECONOMY ('economy'), BALANCED ('balanced') and CAPABLE ('capable'). These describe relative budget/quality intent, not a guarantee of latency/accuracy, and are **not provider IDs**. No requirement to use all three in early tests. Default logical choice: BALANCED unless an agent explicitly requests another permitted choice; fail clearly if its configuration mapping is absent.

**Model mapping:** resolve ModelChoice to an injected opaque provider/model target and optional supported parameters. The core does not load environment values, API secrets or AIDM-DES-034 itself; AIDM-DES-034 is merely one consumer's configuration source. Use only synthetic test provider IDs and raise safe missing-mapping failures.

### 6.3 Context vocabulary and authority

**Generic ContextItem enum (four initial string values):** RECENT_CONVERSATION='recent_conversation'; TASK_CONTEXT='task_context'; REFERENCE_MATERIAL='reference_material'; WORKING_STATE='working_state'. AIDM may supply encounter as TASK_CONTEXT, approved rules as REFERENCE_MATERIAL, party state as WORKING_STATE; a research agent may supply a question, approved documents and its working notes. RPG-specific PARTY_STATE, ACTIVE_ENCOUNTER, RULES_PROFILE do NOT belong in the universal enum; project adapters may define finer vocabularies.

**Trusted context:** A ContextItem label cannot grant access. A project-specific trusted context provider assembles and filters the approved payload before Braider sees it. Braider never fetches or elevates access. The first Build includes only synthetic permitted data and a forbidden-context test. AIDM must protect DM-only/undiscovered dungeon facts; other projects must protect their own confidential data. Braider enforces the caller-supplied allowed context envelope without being a general authorisation service.

### 6.4 Core Python interface — conceptual pseudocode, not extra schema

**Generic API:** Braider's method takes simple Python inputs and returns a small typed model inference result, not AIDM-DES-033 service requests/results. For example invoke(input_text: str, \*, approved_context: Mapping\[ContextItem,str\], trace_id: str | None = None) -&gt; BraiderOutput. BraiderOutput includes proposed text or safe error, selected model choice/target and optional trace identifier; it cannot claim service COMMITTED events. Consumer adapters translate to domain-specific service envelopes outside the core.

class ModelChoice(str, Enum):￼ ECONOMY = "economy"￼ BALANCED = "balanced"￼ CAPABLE = "capable"￼￼class ContextItem(str, Enum):￼ RECENT_CONVERSATION = "recent_conversation"￼ TASK_CONTEXT = "task_context"￼ REFERENCE_MATERIAL = "reference_material"￼ WORKING_STATE = "working_state"￼￼class ModelRuntime(Protocol):￼ def invoke(self, \*, model_target, instructions, input_text,￼ approved_context): ...￼￼class Braider:￼ def __init__(self, \*, runtime: ModelRuntime, model_resolver,￼ model_choice=ModelChoice.BALANCED,￼ instructions=""): ...￼ def invoke(self, input_text: str, \*, approved_context,￼ trace_id: str | None = None): ... \# BraiderOutput

**Interpretation:** BraiderOutput is a small generic inference response, not InternalResult or a second service message format. Exact class/file names may be adjusted by COSTA for smallness. AIDM's DES-033.1 contracts do not gate building the independent core; any AIDM adapter that needs them must wait for the actual completed contract and must not duplicate its types. A simple synchronous model runtime suffices for the offline fake; specialist instructions remain specialist-owned.

**Result meaning:** 'Success' in Braider means a model responded, **not** that a tool, game event or external action was committed. Error/forbidden context produces a safe generic failure without raw exception or secrets, and rejected context never reaches the fake. No domain HP, event ID, transaction or D&D rule semantics in the core. The AIDM adapter must map the generic result to DES-033.1 statuses and preserve request/correlation; other projects map to their own results.

### 6.5 Initial adapter and execution rules

**First adapter:** A deterministic FakeModelRuntime injected in tests, accepting fixed synthetic response or a controlled error. It must run without network, provider libraries, API credentials or CrewAI import. Include both a normal response and a deliberately failing response. The fake may be placed in a test helper rather than production code if that best fits existing project style.

**First execution policy:** one model invocation, no agent graph, autonomous tool loop, automatic retry, context retrieval/compaction, delegation, memory or caching of mutable state. The core can pass opaque trace metadata without importing AIDM's DES-035 logger or any other project-specific observability package. Future adapters must enforce resource limits and guard their own project's state-changing tools. Never silently inherit CrewAI's caching/retry defaults.

### 6.6 FIRST BUILD — exact boundaries of existing AIDM-DES-042.1

**Included in COSTA 's 1.0-hour first increment** | **Excluded / owner**  
---|---  
Independent top-level braider package with reusable class, model/context enums, runtime protocol and fake | No AIDM imports, real provider APIs, CrewAI/agent graph or full specialist agents  
Injected synthetic model mapping, deterministic success/error and generic trace ID | No DES-034 settings loader, DES-033 messaging or DES-035 logging implementation in core  
Minimal generic inference result with no domain or event fields | AIDM's separate adapter maps DES-033.1 messages/results; other projects create their own consumer adapter  
Pre-approved generic context, forbidden-context test, 2 distinct test-only subclasses (one non-AIDM) | Domain permissions, SQL, rules, Bookkeeper, context retrieval and production Combat/DM specialisations  
Offline pytest/test_runner evidence, PR and full SHA, developer pre/post explanation | New shared repo/distribution, extra framework, BON Functional UAT  
  
**Initial package:** top-level importable braider/ inside the existing AIDM repository for the thin slice, not aidm/agents/braider.py. braider MUST import without aidm, FastAPI, CrewAI, domain rules or project settings/loggers. Keep tests where current pytest/test runner discovers them, including a generic non-AIDM subclass. Project adapters and specialisations stay under aidm/. Do not create a separate repository/release as part of this 1h Build; maintain future extractability.

### 6.7 Explicit offline acceptance tests / UAT boundary

  1. **Cross-project specialisations:** Two tiny TEST-ONLY subclasses share the same Braider runtime injection: one game-like and one unrelated research/data-processing example, preserving different instructions without domain imports. Actual CombatAgent and DungeonMasterAgent remain separate Stories.
  2. **Alias mapping:** ECONOMY and CAPABLE select different injected synthetic provider/model targets without subclass code changes; BALANCED is the default; missing alias mapping fails safely.



**Allowed generic context:** a synthetic TASK_CONTEXT or REFERENCE_MATERIAL packet reaches FakeModelRuntime, with no automatic retrieval. Test with a game-like and a research-like specialist using the same Braider base.

  1. **Forbidden context:** a synthetic private/confidential note is withheld; the fake runtime is not invoked when the requested category lacks approved data, and no private content appears in the response. AIDM-specific hidden-door checks are downstream consumer tests.



**Trace identity:** a supplied generic opaque trace ID roundtrips through Braider's result; AIDM's DES-033.1 request ID and correlation ID roundtrip is tested separately in AIDM's adapter/consumer integration, not by coupling the core to AIDM.

**Generic mock success:** 'Summarise this research note' returns fixed simulated text through the same Braider mechanism as a synthetic 'I swing at the orc' phrase. No real action/attack, paid model, rules or state mutations are claimed.

  1. **Generic mock failure:** injected runtime exception produces a safe generic error and preserves optional trace ID, without raw traceback, secret, retry or fabricated action success. Project adapters map this to their own status types.
  2. **Offline/import safety:** default test runner/pytest passes without CrewAI, live LLM, provider secret, external network call, SQL, tool execution or model activity at import time.
  3. **Developer handoff:** before coding COSTA explains files, package import isolation, generic model/context enums and fake inputs/results, plus how AIDM later maps DES-033.1 through an adapter (not a Braider dependency). After coding demonstrate code, reproducible tests, a non-AIDM subclass, full Git SHA/PR and known limitations.



**Delivery:** Technical Build DES-042.1 COSTA / 1h provisional / Sprint 2 Iteration 2.1, developer BUILD/TEST then Complete/ALEK, no BON UAT. **The generic Braider core does not depend on DES-033.1 completion** ; AIDM's downstream service adapter does. Document implementation and test-runner adjustments, no extra packaging/framework/repo without ALEK replan.

### 6.8 Dependencies and future changes

**Dependency split:** Braider itself depends only on ordinary Python/runtime protocols and project-neutral configuration supplied by injection. Development is informed by programme Architecture Standards and tests. AIDM consumers depend on DES-033.1 messaging, DES-034 settings, DES-035 logging and DES-016/017 boundaries; DES-004.1 Combat stub (COSTA, iteration 2.1), DES-015.2 DM stub (DAVOS, iteration 2.2), DES-015.3 CLI and DES-041 later DM. These AIDM dependencies must **not** become imports inside Braider.

**Possible later CrewAIAdapter:** May implement the generic ModelRuntime, translate provider usage/errors into generic metadata and let each consumer map that metadata to its own logging and communication contracts. In AIDM, DES-035/033 perform that mapping. The optional CrewAI adapter must meet project knowledge/side-effect controls; not in the first 1h Build and no agent graph committed.

**Deferred, not blockers:** separate Golden Braid package repository/versioning/distribution, real provider SDK, token/time budgets, context retrieval/authorization service, async execution and project-specific message adapters. Physical files should make Braider independent and extractable now; future work is explicitly scoped and prioritised, not hidden in the first Build.

**Change history:** 2026-11-20 — BON — initial Braider Design written for AIDM stubs. 2026-11-20 — Project Owner — clarified Braider is the generic superclass for all Golden Braid projects; BON removed AIDM message/setting/logger imports and project-specific enum values. 2026-11-20 — Project Owner — confirmed Design may close; normative design v1.0 accepted. DES-042.1 remains an independent Technical Build, not yet executed. **Administrative note:** Actual Time (Hours) has not been supplied and is left blank rather than fabricated; owner/ALEK to reconcile the missing time entry as a separate timesheet action.

## 12 December — Owner-directed architecture continuity gate (PLAN-029)

12 Dec 2026 — OWNER DIRECTIVE: architecture reconciliation is a mandatory PLAN-029 closure deliverable, not a new implementation story. ALEK with BON design input reviews accepted DES-042/042.1/042.2, DES-005/005.4, DES-003/003.1/001.6.3/001.6.4, DES-035.2 and relevant existing architecture/agent contracts against exact accepted merged source, tests and runtime evidence. Inventory actual modules/interfaces and agent invocation flow; refresh canonical AIDM Architecture & Execution and Generic Agent (Braider) baseline with version, date, source SHA, component/dependency and sequence diagrams, authority boundaries, prompt/persona/task/skills/context/tools separation, configuration/provider selection, rule snapshot and state ownership, telemetry, trust boundaries and failure paths. Preserve programme-owned provider-neutral Braider; distinguish implemented, accepted design not implemented, proposed/deferred, and unresolved discrepancies. Reference detailed existing designs rather than duplicate them; update affected DM/Combat Agent, tool catalogue and standards/decision records as necessary, preserving history and owner approval authority. No new framework/MCP implementation or unsolicited refactoring. Carry forward architecture constraints into future story requirements and dev prompts; at design/build review, identify architectural impact and update relevant documentation or explicitly record no impact. Review 4.4 planned work against reconciled architecture, particularly 035.4, 036.1, 036.2, 042.3; identify gaps as backlog items, no silent scope expansion. Closure evidence: updated versioned docs and links, source SHA, current/target diagrams, decisions/gaps and future story handoffs, owner review/acceptance. Allow proposed additional 15m for reconciliation (PLAN-029 15m existing + 15m proposed; 4.3 forecast 210m approved + 15m proposed = 225m), estimate not yet changed pending owner budget disposition; escalate if more effort needed. Do not claim this final review is complete before delivery.

## PLAN-029 — Architecture stocktake v0.4-draft (12 Dec 2026)

Interim reconciliation, not final release acceptance. Reviewed merged AIDM SHA 3d80d88c7b866c3b25082dc37306b633db34cd4f and PEQUOD SHA db3f2e61ed95f0ba3e86aaf6c158715b250567e0. Current deployed v0.3.2 SHA 84baf4212703ec787c42814c3bb6bc3ce351b821 remains separate. PR56 candidate 453e73cf67911a7367422d60531581c2bd4d0844 is not merged and needs integrated regression and child functional acceptance. Final release source identity and owner acceptance pending. This dated reconciliation supersedes conflicting historical planning assumptions only where supported; retain detailed accepted designs and source history.

DES-042.1 generic foundation implemented in braider/core.py; earlier historical 'unimplemented' statement no longer current. Keep §6 approved generic contract and programme ownership. DES-042.2 v1.4 accepted extension, not deployed: two personas, five skills, single task binding JSON and manifest; runtime host resolves resources and separately supplies TASK_CONTEXT. No resource loading or AIDM-specific context policy in generic Braider unless separately approved. Structured output, provider-neutral adapter and fake runtime remain stable. Accepted detailed task design. DES-035.2 merged offline telemetry foundation in aidm/telemetry.py, not part of generic domain or live model transport yet. DES-035.4 and DES-042.3 inherit these boundaries.

### Component and execution view

Current: browser → typed DM gateway → CombatSessionService → scoped player facts → DM semantic model (information response, no mutation) OR specialist round/intention proposal → host validation → deterministic combat engine / rule tools → verified public events → narration → browser. Model adapter via Braider; SQL catalogue/bootstrap before gameplay, not player direct access. Shared technical logger alongside execution; new telemetry wrapper not yet wired to live calls.

Target: host task ID → immutable resource manifest → single task JSON binding → shared authority + persona + task + allowed ordered skills → Braider/ModelRuntime; separately assemble code-owned versioned context → strict code-owned response contract → validation/authorized host operation → authoritative state/verified result. Correlated telemetry records resource identity, model, usage and outcome; no raw secrets. Model_tools remains empty in current tasks; host_operations are references, not executable config. Reject missing/incompatible resources or unauthorized context before invocation. On rejection preserve action/dice/state, use only bounded host-authorized repair; no implicit fallthrough.

Knowledge boundary: full approved monster snapshot belongs to catalogue/encounter; CombatMonsterProfile mechanical subset only; DM public facts name/status currently, future reviewed observable descriptions through DES-015.5.1; do not expose hidden traits, AC/HP, or entire record. Geometry/illumination determines visibility when implemented.

### Next iteration dependency and acceptance continuity

4.4: 035.4 (live receipt integration) → 036.1 (evaluation design) → 036.2 (evaluation harness) → 042.3 (versioned resource extraction); 042.2 already accepted, all other existing predecessors retained. 180m estimate; no added scope or semantic voice activation assumed. Source-pinned implementation and design are different statuses. Every future design/build review records architecture impact or no impact; update canonical documents and preserve approved constraints. Design reference: DES-042.2 v1.4. Final closure must reconcile merged PR56 or explicit carryover, final exact CI and live smoke, architecture diagrams/readback and owner acceptance.
