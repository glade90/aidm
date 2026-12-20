---
title: "AIDM - Request Dispatch and Orchestration"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-18T13:48:54.122Z"
updated: "2026-11-18T13:48:54.122Z"
---

> **Migration note (20 December 2026):** Imported from OneNote without changing its original approval status. Use Airtable for live Story status and accepted GitHub code/tests for implemented behaviour.

# AIDM - Request Dispatch and Orchestration

**Requirements Register · AIDM-DES-016**  
**Draft version:** 0.1 · **Date:** 18 November 2026 · **Owner:** BON · **Status:** Initial component catalogue and expansion plan; no detailed interaction topology approved.

## Purpose and scope

This page is the living reference for how the Dungeon Master and AIDM's specialist agents, orchestrators and services can request assistance and return results. It begins from the existing _AIDM - Architecture & Execution_ component register (4a–4i) rather than creating a new architecture. The DM is the sole player-facing conversational agent. **Relationships are not frozen** : the DM may ultimately call any permitted agent or service, and specialists may return information to the DM, but actual initiators, receivers, paths and controls are decided incrementally as each component is designed.

**Design ownership:** DES-016 governs the evolving dispatch catalogue and delegation relationships. DES-033 already defines cross-component request/result semantics and the existing first-increment Build DES-033.1. The Design Task DES-016.1 will define only dispatch-specific handshake/profile needs, reusing DES-033 rather than duplicating it. Component-specific Design Stories own internal algorithms, rules and domain models. The generic LLM Agent foundation belongs to DES-042.

## Principle 1 — Intelligent Delegation

## Principle 2 — Common Communication

## Principle 3 — Flexible Relationships

## Component register — provisional

Known responsibilities and proposed examples below are drawn from the current architecture and illustrate future uses, **not approvals of a callable API or exact hierarchy**. All unspecified fields intentionally remain **TBC**. "Potential callers" and "potential outbound dependencies" are deliberately not listed as binding edges: they are fields to be filled using evidence, tests and design discussion.

### Register summary

**Reference** | **Component** | **Existing Design ownership** | **New dispatch-profile Design Task**  
---|---|---|---  
4a | Adventure Orchestrator | AIDM-DES-023 | AIDM-DES-016.2  
4b | Expedition Orchestrator | AIDM-DES-021 | AIDM-DES-016.3  
4c | Character Creator | AIDM-DES-024 | AIDM-DES-016.4  
4d | Geometry Engine | AIDM-DES-018 | AIDM-DES-016.5  
4e | Rules Referee | AIDM-DES-019 | AIDM-DES-016.6  
4f | Bookkeeper | AIDM-DES-017 | AIDM-DES-016.7  
4g | Encounter Orchestrator | AIDM-DES-020 | AIDM-DES-016.8  
4h | Combat Orchestrator | AIDM-DES-001–012, especially DES-002/004/005/006/007 | AIDM-DES-016.9  
4i | Cartographer | AIDM-DES-022 | AIDM-DES-016.10  
  
## How a component entry is expanded

**Incremental process:** (1) Start with existing known mission/authority, leaving operational details TBC. (2) When its existing component Design Story starts, BON completes the linked DES-016.x dispatch-profile Design Task, consulting its owner and prototype evidence. (3) Identify one or two concrete user scenarios, including a failure/clarification case. (4) Confirm which other components may ask for its capabilities, which it may ask in turn, and whether DM must be involved at each point; do not extrapolate a full fixed graph. (5) Specify the smallest successful handshake and player-safe result, reusing DES-033 message contracts. (6) Record actual tools, interface/version, model need, context inputs, output/data ownership and guardrails when known. (7) Link build/evaluation evidence and decide any additional Developer Story or ADR if warranted. (8) Update this page and relevant Design Story whenever real behaviour changes. Unresolved items stay visibly TBC.

**Quality gate for an expanded entry:** At least one executable or mockable request→result example with appropriate request/correlation identity; documented status and reply handling; known data/context authority; decision about whether the chosen component may delegate onward; explicit ownership of any game-state change; specialist behaviour testable without requiring the full DM. Detailed test design is supplied only when its component's Build Story is elaborated.

## Reusable component-profile template

**Identity / role / owner:** TBC as needed.  
**Capabilities:** TBC — advertised operations and important exclusions.  
**Expected inbound callers:** TBC — which agent/service might ask, and under what situation.  
**Expected outbound recipients:** TBC — which agent/service the component may ask in turn.  
**DM interaction:** TBC — direct invocation, return of control, clarification and presentation responsibilities.  
**Invocation interface:** TBC — function/protocol/API/tool name, request/response types, sync/async, versions.  
**Successful handshake:** TBC — what a valid request includes, what constitutes success, where the result returns.  
**Failure/clarification/handoff:** TBC — error status, incomplete/unknown facts, next action, possible specialist-to-specialist handoff.  
**Tools and other APIs:** TBC.  
**Model / LLM need:** TBC — none, optional, or specific role (model choices under DES-042).  
**Context and knowledge scope:** TBC — needed facts and permissions, supplied by trusted services.  
**Authoritative data / writes:** TBC — where effects are recorded; do not mistake narration for a state mutation.  
**Examples / test fixtures:** TBC — typical, ambiguous and failure scenario.  
**Design links and status:** TBC — existing Design Story, child dispatch-profile task, version/change date, unresolved questions.

## 4a — Adventure Orchestrator

**Known purpose:** Adventure/campaign creation and configuration, objectives, parties, initiation of expeditions, town/inter-expedition workflows.  
Known execution/authority posture: Python workflow; optional LLM interpretation.   
Existing component Design: AIDM-DES-023   
Dispatch-profile task: AIDM-DES-016.2 

**Profile field** | **Initial content / status**  
---|---  
Initial capability description | Configure adventure / begin or end an expedition — **provisional** ; detailed capability names and boundaries TBC  
DM interaction | May be requested by DM; may return structured outcome / player-safe material to DM. Direct vs indirect execution: **TBC**  
Expected inbound agents / callers | **TBC** — candidate callers to be recorded when this component is designed  
Expected outbound agents / services | **TBC** — candidate service and specialist dependencies to be recorded then  
Interface / method / API | **TBC** — shared intercomponent contract DES-033 is reference point  
Good-answer handshake | **TBC** — request context, valid response, evidence/verification and follow-up action  
Errors, clarification and return of control | **TBC** — use common statuses from DES-033 as relevant; exact handling TBC  
Tools / other APIs | **TBC**  
Model / LLM | **TBC** — based on known posture above; generic model integration under DES-042  
Context and knowledge | **TBC** — domain data required, visibility/permission boundary and freshness  
State and records | **TBC** — authoritative read/write owner; mutation via approved path  
Open questions / decisions | **TBC**  
  
**Illustrative requests (not fixed interface definitions):**

  - Begin an adventure using the selected party.
  - Return the party to town and prepare a new expedition.



## 4b — Expedition Orchestrator

**Known purpose:** Active dungeon play: exploration, movement, searching, clocks, encounter triggers and returns to the DM. Searching begins as a workflow within Expedition rather than a separate LLM role.  
Known execution/authority posture: Python workflow; optional specialist decisions.   
Existing component Design: AIDM-DES-021   
Dispatch-profile task: AIDM-DES-016.3 

**Profile field** | **Initial content / status**  
---|---  
Initial capability description | Explore / move / inspect / search — **provisional** ; detailed capability names and boundaries TBC  
DM interaction | May be requested by DM; may return structured outcome / player-safe material to DM. Direct vs indirect execution: **TBC**  
Expected inbound agents / callers | **TBC** — candidate callers to be recorded when this component is designed  
Expected outbound agents / services | **TBC** — candidate service and specialist dependencies to be recorded then  
Interface / method / API | **TBC** — shared intercomponent contract DES-033 is reference point  
Good-answer handshake | **TBC** — request context, valid response, evidence/verification and follow-up action  
Errors, clarification and return of control | **TBC** — use common statuses from DES-033 as relevant; exact handling TBC  
Tools / other APIs | **TBC**  
Model / LLM | **TBC** — based on known posture above; generic model integration under DES-042  
Context and knowledge | **TBC** — domain data required, visibility/permission boundary and freshness  
State and records | **TBC** — authoritative read/write owner; mutation via approved path  
Open questions / decisions | **TBC**  
  
**Illustrative requests (not fixed interface definitions):**

  - I go north and listen at the wooden door.
  - Search the chest and tell me what I find.



## 4c — Character Creator

**Known purpose:** Character creation and advancement; party selection and assembly, using approved rules and character data.  
Known execution/authority posture: Mostly deterministic; optional conversational LLM.   
Existing component Design: AIDM-DES-024   
Dispatch-profile task: AIDM-DES-016.4 

**Profile field** | **Initial content / status**  
---|---  
Initial capability description | Create / update / validate character or party — **provisional** ; detailed capability names and boundaries TBC  
DM interaction | May be requested by DM; may return structured outcome / player-safe material to DM. Direct vs indirect execution: **TBC**  
Expected inbound agents / callers | **TBC** — candidate callers to be recorded when this component is designed  
Expected outbound agents / services | **TBC** — candidate service and specialist dependencies to be recorded then  
Interface / method / API | **TBC** — shared intercomponent contract DES-033 is reference point  
Good-answer handshake | **TBC** — request context, valid response, evidence/verification and follow-up action  
Errors, clarification and return of control | **TBC** — use common statuses from DES-033 as relevant; exact handling TBC  
Tools / other APIs | **TBC**  
Model / LLM | **TBC** — based on known posture above; generic model integration under DES-042  
Context and knowledge | **TBC** — domain data required, visibility/permission boundary and freshness  
State and records | **TBC** — authoritative read/write owner; mutation via approved path  
Open questions / decisions | **TBC**  
  
**Illustrative requests (not fixed interface definitions):**

  - Make me a first-level fighter.
  - Can my character advance to level two?



## 4d — Geometry Engine

**Known purpose:** Canonical spatial questions: 10-ft addressable spaces, edges and connectivity, path/reach, line of sight, light, visibility and collision.  
Known execution/authority posture: Deterministic spatial service; optional flagged interpretation.   
Existing component Design: AIDM-DES-018   
Dispatch-profile task: AIDM-DES-016.5 

### 4d profile elaboration — DES-016.5 v0.1 · 13 December 2026 · BON · owner-directed draft pending predecessor acceptance

Supersedes the provisional 4d fields where explicit. Accepted DES-018 AIDM-GEO-001 v1.0 and DES-018.6 AIDM-GEO-003 v1.0 including §§7–13 govern. DES-018.1 AIDM-GEO-002 §§7–8 owner corrections govern its proposed computed contract; final ALEK acceptance still pending. DES-005/005.4, 006, 017 accepted. Reviewed aidm/geometry.py at exact main a632e3919d5a57eda363aa9c2c3fd3e430d726ed and mock documentation. Current implementation is authored relation lookup, not computed gameplay. Scope open-space combat; full room/door/wall/topology/navigation/search and cross-encounter spatial model deferred.

Capabilities | Existing trusted SpatialProvider.get_relation(a,b,expected_version), MockSpatialProvider.snapshot(), update_nodes authored test seam only. Future computed mode supplies indexed distance, geometric LOS, ordered actor obstruction/reach/cover facts with provenance, scoped projection, path/contact validation and trusted atomic updates. Illumination independent of LOS, later 018.2.4/.3; no assumed visibility, no universal melee reach, no movement grid snap. Legacy authored coordinates/edges preserved, computed opt-in only. Geometry does not determine attack legality/modifiers, tactical choices, HP, clock, equipment or movement allowance.  
---|---  
Inbound / outbound / DM | Existing Combat consumers use trusted relation lookup. Proposed DM requests scoped spatial facts through existing dispatch/tool seam; receives player-safe result and resumes conversation. Combat Agent requests actor-permitted facts via DES-005 typed tools, proposes destination/intent using reusable tactical skills; Combat validates phase/action/remaining budget and orchestrates execution. Bookkeeper supplies effective movement allowance through trusted Combat path; pinned actor reference data supplies verified dimensions, rate/provenance (Rules DB authority); Geometry does not query DB per action or directly write to it. No fixed universal caller graph. Exact DM tool binding TBC, do not expose raw graph.  
Read handshake | Reuse DES-033 boundary InternalRequest/Result, request/correlation IDs, caller, capability, encounter/session scope, stable actor/object ID, local frame, expected graph version, trusted actor/rule context when required. Private typed Python calls need no duplicate envelope. Return version-matched known/unknown fact and authored/calculated provenance, units, scoped safe result. Existing full get_relation requires complete compatible facts; future capability-specific read can return known distance despite unknown reach. Ordered LOS/cover/reach where appropriate; geometric separation symmetric. COMPLETED for supported facts, BLOCKED for stale/unknown required fact, NEEDS_PLAYER_INPUT only for necessary player clarification, NEEDS_RULING for genuine rule ambiguity, ERROR for technical failure; use existing typed SpatialError mapping. No dice, clock, mutation or provider call on read.  
Movement handshake | Proposed 018.6 typed movement proposal: encounter/session/actor/action/correlation, phase/round, expected engine and graph versions, trusted profile and allowance, current node/destination/path. Model proposes only. Deterministic Geometry validates path/contact against authorised inputs; Combat owns phase, budget, eligibility and action receipts. Trusted commit under owning locks refreshes graph coherently once, including third-party affected relations. Tied sides stage together; moving footprints stop at first contact, cascading contacts rechecked; no arbitrary priority or overlap. Return actual distance, legal positions, prior/new versions and authoritative committed receipt via domain path. Duplicate/stale/foreign blocked or replay original receipt, no extra movement/time. Uncertain commit freezes and reconciles; no blind retry. Exact APIs/algorithms TBC downstream; update_nodes is not a live setter.  
Tools / model / context | Native deterministic Python only for Geometry; no LLM arithmetic, collision, coordinates or state authority. DM/Combat Agent LLM optional interpretation/tactics outside service under DES-042 versioned prompt registry and DES-005 skills/tools separation. Inputs pinned graph, verified local XYZ feet, dimensions/stature/footprint provenance and scene completeness, rules/allowance/phase via trusted callers. DB-owned dimensions no name/species fallback; missing relevant data UNKNOWN; actor obstruction includes approved taller-over-halfling/dwarf exception (PM p54 per reviewed design). Cover rules stay with Combat/Rules. No raw private scene to model/browser beyond scoped facts. Renderer read-only. No production MCP; separate 018.9 educational read-only pilot after accepted 018.8.  
  
Example A (existing): canonical synthetic 3v3 graph lookup alho/orc-01 at v1 returns authored 5ft, LOS true, melee eligible true; no calculation from placeholder XYZ or assertion about B1 map. DM can explain permitted facts, Combat alone checks action legality. Example B (future synthetic): A=(0,0,0), B=(3,4,0), complete clear scene; computed 5ft, geometric clear, no guarantee of illumination/attack legality. Example C (accepted movement policy): two circular 5ft-diameter test actors 25ft apart, equal-speed opposing paths under tied initiative; each travels 10ft and stops at contact, coherent graph. Not a universal footprint. Failure: missing DB dimensions/unknown obstacle, stale graph or foreign frame blocks dependent action, no fabricated distance/LOS or hidden blocker leakage, ask clarification or pause; independent known facts remain readable. No new developer stories/ADR: reuse 018.5 objects, 018.8 computed provider, 018.7 movement, 018.2.4/.3 light, 018.2.2 inspector, 018.9 isolated MCP. Register cases GEO-01–07. Do not change estimates/dependencies; owner-directed design work now, final acceptance held for 018.1. No code/SQL/test execution.

**Profile field** | **Initial content / status**  
---|---  
Initial capability description | Determine verified spatial facts — **provisional** ; detailed capability names and boundaries TBC  
DM interaction | May be requested by DM; may return structured outcome / player-safe material to DM. Direct vs indirect execution: **TBC**  
Expected inbound agents / callers | **TBC** — candidate callers to be recorded when this component is designed  
Expected outbound agents / services | **TBC** — candidate service and specialist dependencies to be recorded then  
Interface / method / API | **TBC** — shared intercomponent contract DES-033 is reference point  
Good-answer handshake | **TBC** — request context, valid response, evidence/verification and follow-up action  
Errors, clarification and return of control | **TBC** — use common statuses from DES-033 as relevant; exact handling TBC  
Tools / other APIs | **TBC**  
Model / LLM | **TBC** — based on known posture above; generic model integration under DES-042  
Context and knowledge | **TBC** — domain data required, visibility/permission boundary and freshness  
State and records | **TBC** — authoritative read/write owner; mutation via approved path  
Open questions / decisions | **TBC**  
  
**Illustrative requests (not fixed interface definitions):**

  - How far is that doorway from me?
  - Can I see the orc from where I'm standing?



## 4e — Rules Referee

**Known purpose:** Retrieve versioned game rules, house-rule precedence, relevant tables, provenance and discretionary rulings.  
Known execution/authority posture: Rule repository, deterministic calculators and interpretive LLM where justified.   
Existing component Design: AIDM-DES-019   
Dispatch-profile task: AIDM-DES-016.6 

### 4e profile elaboration — DES-016.6 v0.1 · 13 December 2026 · BON · proposed for owner acceptance

This elaboration supersedes the provisional TBC entries in the 4e table only where explicitly stated. DES-019 remains the internal service/authority design owner, currently backlog. DES-003 v1.0 and DES-033 accepted; DES-003.1 persistence completed. Rules DB is authoritative per owner 13 Dec; OneNote decision register is historical. Database persistence is not runtime activation.

Capabilities / exclusions | Retrieve pinned source-backed rule/table/definition and applicable selected overlay; explain applicability and provenance; request clarification or bounded proposed ruling if unresolved. Deterministic typed resolution/calculation where available; no dice, combat execution, state mutation, rule approval, or automatic activation. Not a universal interpreter of other editions.  
---|---  
Callers / return | Proposed DM direct read or ruling request, return typed result to DM for player-safe presentation. Combat/domain service may request deterministic rules data via existing provider seam (observed existing provider, not evidence of a standalone 4e call). Direct specialist dispatch beyond that TBC DES-019; no fixed call graph. DM retains orchestration; domain executor retains effects.  
Interface / good answer | Reuse DES-033 InternalRequest/Result at component boundary: request/correlation ID, caller/capability, operation, typed question or rule key, trusted profile ID/revision, applicable actor/scene scope and knowledge. Result matches IDs; COMPLETED only when supported, typed resolved fact or bounded interpretation, source rule key, edition/book/page/version, interpretation/overlay revision and applicability, safe explanation; no event receipt for read. Unknown/conflict NEEDS_RULING or BLOCKED; NEEDS_PLAYER_INPUT only for necessary player clarification; ERROR for technical failure. Proposed ruling labelled unapproved, returned to DM/owner for resolution, not committed.  
Tools / model | Reuse RuleProfile/ReferenceProvider, version-pinned SQL catalogue/decision data, existing typed deterministic rule calculators and DES-005 catalogue; exact standalone tool/API names and sync/async contract TBC DES-019. No LLM for exact lookup/arithmetic; optional interpretation via DES-042 validated proposal, never authority; model choice TBC. Existing source-backed combat seams are not proof of generic referee implementation.  
Context and authority | Selected immutable profile, current trusted actor/equipment/condition/scene facts only as required; base Mentzer Basic/Expert scope, Basic DMRB over conflicting PM, applicable verified Expert extension only, explicit selected approved overlay revisions; conflict fails closed, no implicit latest. B1 governs module-specific facts not general mechanics. Rules DB owns approved rule definitions; domain/Bookkeeper owns state and receipts, owner approves new rule/revision. No SQL writes from referee; no hidden information in player result. Current profile resolver/activation completeness TBC.  
  
Example A (existing decision RI-001 v1.0): DM asks which Normal Man Rods/Staves/Spells save target applies given conflicting Basic references. Resolve pinned source precedence, return 18 with DMRB p49 vs PM p36 17 and RI-001, no roll or state change. Example B (HR-002): DM asks Alho's flail damage under explicitly activated approved overlay; return 1d8 and HR-002/runtime alias revision with limited scope; no other 5e mechanics. If overlay not selected, do not treat it as active; unsupported baseline weapon answer remains unresolved where no verified definition. Boundary: contradictory approved same-property overlays or an invented shield rule cannot be resolved by model preference; return NEEDS_RULING/BLOCKED, no fabricated mechanics, no state change. These examples are grounded in accepted DES-003 decisions, not freshly inspected original books or verified standalone calls.

Evaluation: see 4e DES-016.6 addendum in Agent Evaluation Register (candidate RR-01–04). No new Build/ADR now: DES-019 owns service decomposition, DES-003.1/001.6.3/001.6.4 existing data/provider path, DES-042 model seam, DES-036 evaluation. Exact generic query adapter, profile activation and any newly necessary Build identified during DES-019. No implementation, source re-verification or UAT claimed.

**Profile field** | **Initial content / status**  
---|---  
Initial capability description | Retrieve rule / request ruling — **provisional** ; detailed capability names and boundaries TBC  
DM interaction | May be requested by DM; may return structured outcome / player-safe material to DM. Direct vs indirect execution: **TBC**  
Expected inbound agents / callers | **TBC** — candidate callers to be recorded when this component is designed  
Expected outbound agents / services | **TBC** — candidate service and specialist dependencies to be recorded then  
Interface / method / API | **TBC** — shared intercomponent contract DES-033 is reference point  
Good-answer handshake | **TBC** — request context, valid response, evidence/verification and follow-up action  
Errors, clarification and return of control | **TBC** — use common statuses from DES-033 as relevant; exact handling TBC  
Tools / other APIs | **TBC**  
Model / LLM | **TBC** — based on known posture above; generic model integration under DES-042  
Context and knowledge | **TBC** — domain data required, visibility/permission boundary and freshness  
State and records | **TBC** — authoritative read/write owner; mutation via approved path  
Open questions / decisions | **TBC**  
  
**Illustrative requests (not fixed interface definitions):**

  - Can I use this weapon in that situation?
  - Which approved rule applies to this unusual action?



## 4f — Bookkeeper

**Known purpose:** Durable state and event history: character attributes and HP, equipment/inventory, positions, doors, clock, discoveries and state-changing transactions.  
Known execution/authority posture: Authoritative service/database; not an LLM authority.   
Existing component Design: AIDM-DES-017   
Dispatch-profile task: AIDM-DES-016.7 

**Profile field** | **Initial content / status**  
---|---  
Initial capability description | Read current state / record validated change — **provisional** ; detailed capability names and boundaries TBC  
DM interaction | May be requested by DM; may return structured outcome / player-safe material to DM. Direct vs indirect execution: **TBC**  
Expected inbound agents / callers | **TBC** — candidate callers to be recorded when this component is designed  
Expected outbound agents / services | **TBC** — candidate service and specialist dependencies to be recorded then  
Interface / method / API | **TBC** — shared intercomponent contract DES-033 is reference point  
Good-answer handshake | **TBC** — request context, valid response, evidence/verification and follow-up action  
Errors, clarification and return of control | **TBC** — use common statuses from DES-033 as relevant; exact handling TBC  
Tools / other APIs | **TBC**  
Model / LLM | **TBC** — based on known posture above; generic model integration under DES-042  
Context and knowledge | **TBC** — domain data required, visibility/permission boundary and freshness  
State and records | **TBC** — authoritative read/write owner; mutation via approved path  
Open questions / decisions | **TBC**  
  
**Illustrative requests (not fixed interface definitions):**

  - What sword am I currently carrying?
  - What actually happened on the previous turn?



## 4g — Encounter Orchestrator

**Known purpose:** Encounters, surprise/reaction/range, negotiation, hostility decisions and initiation of combat only when required.  
Known execution/authority posture: Deterministic tables with contextual adjudication.   
Existing component Design: AIDM-DES-020   
Dispatch-profile task: AIDM-DES-016.8 

**Profile field** | **Initial content / status**  
---|---  
Initial capability description | Handle encounter / negotiation / handoff to Combat — **provisional** ; detailed capability names and boundaries TBC  
DM interaction | May be requested by DM; may return structured outcome / player-safe material to DM. Direct vs indirect execution: **TBC**  
Expected inbound agents / callers | **TBC** — candidate callers to be recorded when this component is designed  
Expected outbound agents / services | **TBC** — candidate service and specialist dependencies to be recorded then  
Interface / method / API | **TBC** — shared intercomponent contract DES-033 is reference point  
Good-answer handshake | **TBC** — request context, valid response, evidence/verification and follow-up action  
Errors, clarification and return of control | **TBC** — use common statuses from DES-033 as relevant; exact handling TBC  
Tools / other APIs | **TBC**  
Model / LLM | **TBC** — based on known posture above; generic model integration under DES-042  
Context and knowledge | **TBC** — domain data required, visibility/permission boundary and freshness  
State and records | **TBC** — authoritative read/write owner; mutation via approved path  
Open questions / decisions | **TBC**  
  
**Illustrative requests (not fixed interface definitions):**

  - I try to parley with the goblins.
  - We approach the unknown figures cautiously.



## 4h — Combat Orchestrator

**Known purpose:** Receive full combat context; manage the approved combat procedure and monster intentions, coordinate mechanics/geometry/rules, return results.  
Known execution/authority posture: Agent-led procedural selection is an open candidate; deterministic calculators/validators authoritative.   
Existing component Design: AIDM-DES-001–012, especially DES-002/004/005/006/007   
Dispatch-profile task: AIDM-DES-016.9 

**Profile field** | **Initial content / status**  
---|---  
Initial capability description | Process combat intent / resolve combat turn — **provisional** ; detailed capability names and boundaries TBC  
DM interaction | May be requested by DM; may return structured outcome / player-safe material to DM. Direct vs indirect execution: **TBC**  
Expected inbound agents / callers | **TBC** — candidate callers to be recorded when this component is designed  
Expected outbound agents / services | **TBC** — candidate service and specialist dependencies to be recorded then  
Interface / method / API | **TBC** — shared intercomponent contract DES-033 is reference point  
Good-answer handshake | **TBC** — request context, valid response, evidence/verification and follow-up action  
Errors, clarification and return of control | **TBC** — use common statuses from DES-033 as relevant; exact handling TBC  
Tools / other APIs | **TBC**  
Model / LLM | **TBC** — based on known posture above; generic model integration under DES-042  
Context and knowledge | **TBC** — domain data required, visibility/permission boundary and freshness  
State and records | **TBC** — authoritative read/write owner; mutation via approved path  
Open questions / decisions | **TBC**  
  
**Illustrative requests (not fixed interface definitions):**

  - I swing my sword at the orc.
  - I retreat behind the fighter while the orcs attack.



## 4i — Cartographer

**Known purpose:** Before-play module/map extraction, room-key reconciliation, map geometry, stocking validation and publication of canonical content.  
Known execution/authority posture: Primarily offline import pipeline; optional LLM extraction with review gates.   
Existing component Design: AIDM-DES-022   
Dispatch-profile task: AIDM-DES-016.10 

**Profile field** | **Initial content / status**  
---|---  
Initial capability description | Import / validate / publish map and room data — **provisional** ; detailed capability names and boundaries TBC  
DM interaction | May be requested by DM; may return structured outcome / player-safe material to DM. Direct vs indirect execution: **TBC**  
Expected inbound agents / callers | **TBC** — candidate callers to be recorded when this component is designed  
Expected outbound agents / services | **TBC** — candidate service and specialist dependencies to be recorded then  
Interface / method / API | **TBC** — shared intercomponent contract DES-033 is reference point  
Good-answer handshake | **TBC** — request context, valid response, evidence/verification and follow-up action  
Errors, clarification and return of control | **TBC** — use common statuses from DES-033 as relevant; exact handling TBC  
Tools / other APIs | **TBC**  
Model / LLM | **TBC** — based on known posture above; generic model integration under DES-042  
Context and knowledge | **TBC** — domain data required, visibility/permission boundary and freshness  
State and records | **TBC** — authoritative read/write owner; mutation via approved path  
Open questions / decisions | **TBC**  
  
**Illustrative requests (not fixed interface definitions):**

  - Prepare this authored adventure map for play. (future administrator request)
  - Validate the imported room exits before the party starts. (future preparation workflow)



## Scope boundaries and linked work

**Do not use this page to pre-approve:** a complete caller/receiver graph, an orchestrator-only hierarchy, mandatory DM mediation of every internal call, a mandatory LLM for each specialist, particular providers/frameworks, API method signatures, or an entire multi-agent orchestration platform. These remain open until justified by the design and implementation of individual components.

**Existing shared contracts:** DES-033 defines common message shape, statuses, provenance and trust boundaries; DES-033.1 is the first Build. **Generic Agent:** DES-042. **Deferred detailed DM:** DES-041. **Primary dispatcher:** DES-016. **Component-specific designs:** see register summary. **CLI combat proof:** DES-015.3, a temporary mock path not evidence of the final call graph.

**Change log:** 2026-11-18 — BON — v0.1: existing nine-component catalogue, three deliberately blank principle sections, common profile template, TBC fields and incremental completion process. No direct-call relationship or final API decision approved.

### 13 December — DES-016.6 accepted

13 DEC — ALEK final design acceptance DES-016.6 v0.1: owner accepted. Reviewed §4e dispatch profile and evaluation RR-01–04 directly. Accept proposed read/ruling interaction, DES-033 typed provenance/status handshake, pinned authoritative Rules DB/profile, deterministic lookup/calculation, optional bounded LLM interpretation without mutation/approval authority, fail-closed conflicts. DES-019 remains detailed service design owner; exact APIs/activation and source/B1 verification TBC. RR-01–04 are candidate oracles NOT_RUN. No new build or iteration allocation, code, SQL or actual time.

### 13 December — DES-016.5 accepted

13 DEC — ALEK FINAL DESIGN ACCEPTANCE DES-016.5 v0.1: reviewed 4d profile and GEO-01–07 directly, accepted after DES-018.1 and .6 closure. Native deterministic Geometry, DES-033 scoped typed read handshake, Combat-mediated verified movement and receipts, Bookkeeper allowance, pinned DB facts, existing DES-005 skills/tools and DES-042 prompt separation. No direct LLM writes, raw private graph, production MCP or parallel dispatcher. Accept candidate evaluation oracles, not executed tests; exact APIs, data readiness, source-backed live reach, noncircular/contact and delayed defend interactions, map/light and historical B1 extraction remain downstream gates/TBC. Reuse existing 018.\* builds; no added story/estimate. Complete/ALEK.
