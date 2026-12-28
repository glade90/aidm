---
title: "AIDM - Architecture & Execution"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-17T14:25:47.216Z"
updated: "2026-11-17T14:25:47.216Z"
---

> **Migration note (28 December 2026):** Imported from OneNote without changing its original approval status. It remains the working component map, but it is a planning proposal and does not describe the implementation. Use Airtable for live Story status and accepted GitHub code/tests for implemented behaviour.

The Golden Braid — AIDM Architecture & Execution Re-baseline

Owner: ALEK (programme planning)

Design and delivery lead: BON

Status: Planning proposal for review; not an approved technical design

Version: 0.3 — 12 November 2026

Scope: Personal AI Dungeon Master strand (AIDM); the Citi Capital Engineering and academic strands remain part of the Golden Braid master plan but are not rebaselined here.

1. Decision in one paragraph

Build AIDM as a persistent application with a single player-facing, conversational LLM Dungeon Master. A small meta/runtime service starts and manages the backend; an HTML/browser interface hosts chat and, progressively, the map, character views and dice interface. The DM interprets the player, narrates and delegates to Python orchestrators. Orchestrators may call specialist LLMs and deterministic tools, but authoritative geometry, rules calculations and game-state mutations live in tested services and data stores, not unverified prose. The current priority is to demonstrate a browser-to-DM-to-tool-to-browser loop, then integrate the existing Combat Module design and B1-derived regression fixtures. The application must play 1983 Mentzer Basic D&D plus approved house rules, not create additional mechanics.

Important: This is a refinement of user-spoken architecture and the uploaded discussion documents, not a completed or agreed technical design. BON will validate interfaces, sequencing and framework choices before spawning Developer Stories.

2. What changed since the earlier combat-led plan

Earlier framing | Refined framing | Planning impact  
---|---|---  
Combat Agent is the first interface to the player | One persistent DM is the _only_ player-facing identity; Combat is a delegated workflow | Add DM and UI foundation before full combat integration  
Combat and encounter initially built against mocks | Keep mocks, but place them behind shared tool/service contracts | Retain existing Combat DES-001–012; do not restart the design backlog  
Geometry is a mocked combat dependency | Geometry becomes a central shared service, built from canonical Cartographer output | Cross-cutting Geometry design must precede spatially faithful combat/exploration  
Persistence is an encounter concern | Bookkeeper owns durable state across adventure, expedition, encounter and combat | Introduce Bookkeeper cross-module ownership and event standards  
Framework selection potentially drives architecture | Python contracts remain framework independent; CrewAI may be evaluated as adapter | No commitment to CrewAI until a small executable spike passes  
UI could remain in ChatGPT | User now explicitly wants an HTML interface | Build a minimum browser chat early; richer visuals later  
  
Source-of-truth and contradiction policy

The two uploaded AI_DM_Combat_Sequence_and_Encounter_Traces\*.md files are byte-identical. They are one combat-trace reference. The uploaded addendum is a discussion recap, not a final specification. Some earlier documents recommend a fully Python-enforced combat-phase sequence, while the existing Combat Module requirements v0.2 deliberately make the agent responsible for selecting procedural steps. Do not silently choose one. BON should assess a bounded agent-led loop, Python mechanical validators and independent transcript-level rule-compliance tests. This resolves the disagreement through implementation evidence rather than a premature framework decision.

3. Conceptual layers and component register

This preserves the user's original component names and 4a–4i labels while refining boundaries.

Ref | Component | Primary job | Intelligence / authority | Must not do  
---|---|---|---|---  
1 | Meta Service / Runtime | Start, health-check, reconnect and stop application services; load config, register tools, handle logs and errors | Ordinary Python application/server process | Keep an LLM generating tokens when nobody is interacting; become a game-rules engine  
2 | HTML Interface | Player chat, session controls; later maps, character sheets, rolls and action history | Browser UI | Be the authority for HP, hidden rooms, rolls or legal moves  
3 | DM (LLM) | One continuous conversational personality; decide when to narrate, ask, or delegate; summarise player-safe results | LLM with bounded, authorised tools | Update SQL/state directly; invent mechanics, loot, damage or map connections  
4a | Adventure Orchestrator | Adventure/campaign creation and configuration; objectives; parties; initiate expeditions; town/inter-expedition workflows | Python workflow plus optional LLM interpretation | Run minute-by-minute dungeon movement or overwrite expedition state  
4b | Expedition Orchestrator | Active play loop; movement, exploration, search, clock, encounters; return results to DM | Python workflow with optional specialist decisions | Invent room contents; handle combat resolution inside a conversational summary  
4c | Character Creator | Guide character creation, advancement and party assembly using rules and character data | Mostly deterministic process, optional conversational LLM | Alter canonical characteristics outside approved creation/advancement rules  
4d | Geometry Engine | Sparse 10-ft addressable world, connectivity, path/reach, LOS, cover, light, visibility and collision | Authoritative deterministic spatial service, with optional LLM for ambiguous interpretation flagged for review | Re-infer walls from a map image each turn; presume adjacent squares connect  
4e | Rules Referee | Retrieve versioned Mentzer and approved house rules; answer ambiguities; locate rule tables and provenance | Rule repository + interpretive LLM as needed; deterministic calculators | Quietly manufacture house rules or change rules during an encounter  
4f | Bookkeeper | Durable game/world state; HP, inventory, positions, doors, clock, discoveries, event history and transactions | Authoritative service and database with typed operations | Trust a freeform narration as a state mutation; expose unseen DM facts to player UI  
4g | Encounter Orchestrator | Encounter generation/activation, surprise, reactions, range, negotiation and hostility decision; initialise combat only when needed | Deterministic tables + contextual adjudication | Assume every encounter becomes combat; reroll fixed monster HP on handoff  
4h | Combat Orchestrator | Accept complete combat context; manage Mentzer combat procedure and monster intentions; call mechanic/space/rule tools; return events/state | Agent-led procedure is candidate; Python authoritative calculators and validators | Calculate hit/damage through prose or mutate state outside tools  
4i | Cartographer | Before-play map/module extraction, room-key reconciliation and canonical geometry/stocking validation | Offline import workflow, optional LLM extraction with review gates | Publish uncertain topology/stocking as canonical truth or reveal secrets to player  
  
Functional gap to design: searching

The latest spoken model places searching inside 4b, using Geometry and Bookkeeper. The uploaded summaries propose a separate Searcher because the prior DM sometimes declared “nothing found” without checking indexed contents. Proposal: design a named SearchAdjudication _workflow/tool contract_ within Expedition first. It must query an exact location/object and canonical frozen contents; it may later become its own specialist agent if evaluation warrants that. Do not silently add a tenth live LLM agent. The same principle applies to narration: begin with the DM, extract an independent narrator only if useful.

4. Handoff map

Arrows show contract-level interaction, not permission for every component to call any other freely. Any action that changes state should pass through a privileged, validated Bookkeeper interface (possibly via atomic domain-service methods). Read-only results and DM-only facts require separate permissions and projections.

Minimal cross-service contracts BON should define

  - Common request envelope: session_id, campaign_id, expedition_id (where relevant), caller, action/intent, correlation_id, world_version, authorised knowledge scope.
  - Common result envelope: status (COMPLETED, NEEDS_PLAYER_INPUT, BLOCKED, NEEDS_RULING, ERROR, HANDOFF), player-safe summary, structured events, next action and updated version.
  - CombatStartRequest: fixed actor IDs/stats/HP, equipment, known and hidden context as _separately authorised_ fields, battlefield reference, light, rules profile, unresolved surprise if applicable.
  - CombatEnded: resolution reason, actors/positions/resources affected, corpse entities, event refs, pending XP eligibility; no automatic loot or final XP award.
  - Rules query: ruleset/version, source citation, determination vs discretionary ruling, house-rule provenance.
  - Spatial query: map/level/10-ft cell and, when necessary, sub-cell position, room/corridor space_id, boundary/edge geometry, line of sight and illumination.
  - State mutation: expected world version and unique event/command ID; retry must not apply a change twice.

5. Non-negotiable principles

  - Mentzer Basic 1983 + explicit approved house rules, no mechanically richer AI-made game.
  - One DM persona in front; specialist work is normally invisible to the player.
  - World state is authoritative outside LLM context, with event records and recoverable session state.
  - Three world views remain distinct: canonical hidden map/stocking, mutable live world, player-known discoveries.
  - Exact indexed search, not an empty RAG result interpreted as 'nothing is there'.
  - Spatial truth from a validated map, not inference from a scan every move; 10-ft address cells plus finer geometry where needed.
  - Player/monster knowledge boundaries enforced in tool responses, not just instructions to keep secrets.
  - Scripted dice and fixed decisions can replay tests, even if live play uses an LLM; preserve true historical uncertain data as UNKNOWN.
  - Rules and calculations are validated programmatically; agent leadership and procedural sequence remain an evidence-based design choice.
  - No full module contents in the public GitHub repo unless use/redistribution rights permit it.
  - Caches are disposable: an orchestrator cache is not the source of truth; every mutation uses version-aware state.
  - Frameworks are adapters: CrewAI is a candidate, not a prerequisite for reusable Python tools.

6. Programme plan — existing work

  - PLAN-001: Create Combat Engine Requirements. Previously produced; should be reviewed/rebased, not recreated from scratch.
  - PLAN-002: Create Combat Engine Epic Plan. Existing open/planned PLAN task; now must reflect the wider app dependencies and revised DM handoff model.
  - AIDM-DES-001 through AIDM-DES-012: Existing Combat Module Design Stories assigned to BON. Keep their identifiers and work already done. Reconcile specifically DES-002 (combat handoff), DES-004 (agent contract), DES-005 (tool catalogue), DES-006/007 (combat state/events), DES-008 (CrewAI spike), DES-010 (test harness), and DES-012 (integration/handoff). Do not create clone tickets.

A Design Story is not closed when the document is written. BON owns its work breakdown, linked Developer Stories, developer BUILD and TEST handoffs, BON's own UAT, and reports all accepted child stories to ALEK. ALEK closes the Design Story and updates the master plan. Keep the same Developer Story for BUILD → TEST → UAT, recycling failures to BUILD/TEST.

7. New ALEK PLAN actions (proposed IDs; verify against live board)

ID | Title | Priority | Definition of done  
---|---|---|---  
PLAN-003 | Rebaseline AIDM application architecture | P0 / Now | Owner reviews 1–4i boundaries, layer ownership, unresolved decisions; one approved architecture charter  
PLAN-004 | Reconcile Combat Epic and existing 12 Design Stories | P0 / Now | No duplicate Design Stories; change log identifies which DES briefs need revision; PLAN-002 receives updated dependencies  
PLAN-005 | Define the first browser-to-DM vertical-slice milestone | P0 / Now | Explicit demo script, minimum capabilities, mock dependencies, acceptance gates and scope exclusions  
PLAN-006 | Establish B1 fixture, rules provenance and content-release policy | P1 / Next | Identify source-verified tests vs historical rulings, source status and private/public boundaries  
PLAN-007 | Create/refresh Golden Braid master plan and link AIDM epics | P0 / Now | Epic register, milestone dependencies, Design Story links, completion/reporting method established  
  
8. New BON Design Stories (proposed IDs; do not clone existing Combat DES work)

ID | Title | Priority / release | Design output (before Developer Story decomposition)  
---|---|---|---  
AIDM-DES-013 | Meta Service / reusable runtime harness | P0 / Slice 1 | Lifecycle, config, service registration, health, logging, exception and restart contracts  
AIDM-DES-014 | HTML player interface minimum contract | P0 / Slice 1 | Chat input/output, session controls, tool-result states, minimal browser UX, security boundary  
AIDM-DES-015 | Conversational DM identity and delegation | P0 / Slice 1 | Persona continuity, LLM API call boundary, tools, context construction, player-safe summaries and pause/resume  
AIDM-DES-016 | Shared dispatcher and orchestration contracts | P0 / Slice 1 | Registered commands, request/response envelopes, auth, knowledge scopes, correlation, errors, delegation pattern  
AIDM-DES-017 | Cross-module Bookkeeper and game-state ledger | P0 / Slice 2 | Persistent world/character state, event model, version checks, snapshots, cache invalidation; coordinates with combat DES-006/007  
AIDM-DES-018 | Shared Geometry Engine and spatial queries | P0 / Slice 2 | 10-ft sparse addressing + subcell geometry, edges, LOS, reach, light, movement, player-safe visibility API  
AIDM-DES-019 | Rules Referee service and authority model | P1 / Slice 2 | Versioned Mentzer/house rules, lookup retrieval, discretionary rulings, provenance; coordinates with combat DES-003/009  
AIDM-DES-020 | Encounter Orchestrator and hostility transition | P1 / Slice 3 | Surprise, reaction, negotiation and no-combat branches; complete CombatStartRequest; coordinates with combat DES-002  
AIDM-DES-021 | Expedition Orchestrator and search workflow | P1 / Slice 3 | Active expedition loop, movement/search/clock, exact indexed search and handoffs to Encounter/DM  
AIDM-DES-022 | Cartographer import and canonical world publication | P1 / Slice 4 | Map+room key import, semantic spaces, edge validation, frozen stocking, provenance, human review and player map projection  
AIDM-DES-023 | Adventure and inter-expedition orchestrator | P2 / Slice 5 | Adventure setup, party assignment, goals, expedition spawning, town/inter-expedition boundary  
AIDM-DES-024 | Character Creator and party assembly | P2 / Slice 5 | Rules-valid character generation and advancement, sheet persistence, party formation and authorisation  
AIDM-DES-025 | End-to-end integration and acceptance design | P1 / progressive | Cross-service acceptance path: UI → DM → Encounter/Combat/Expedition → Bookkeeper → UI; permission and replay tests  
  
These are ALEK's _proposed_ Design Stories only. BON must decide how to break each into optional design Tasks and linked Developer Stories, write independent UAT, assign developers and manage their BUILD/TEST/UAT cycles. We are not asserting that every Design Story needs its own LLM agent.

9. Delivery milestones — progressive, not waterfall

Milestone | User-visible demonstration | Real dependencies | Not required yet  
---|---|---|---  
Slice 1 — Talking application | Start server, open browser, talk to persistent DM, DM calls one registered mock Python tool and truthfully narrates structured result | Meta, HTML, DM, dispatcher, minimal logging | Real maps, SQL Server, full combat, CrewAI crew  
Slice 2 — First verifiable combat | From a scripted CombatStartRequest, attack one known monster; track player/monster HP, die receipts, event and restart recovery | Combat DES, minimal Bookkeeper, mocked spatial/rules sources | Cartographer import, town, full UI  
Slice 3 — One full encounter | Replay a corrected B1 Room 51 three-orc case or staircase case using known geometry/rolls; show rolls, no double turns, no invented HP or treasure | Rules verification, encounter contract, geometric mock, scripted decisions and persistence | Full dungeon map import  
Slice 4 — Movement, searching, encounters | DM moves party on a small approved map, searches exact objects, encounters creatures, may fight or negotiate | Expedition, Geometry, SearchAdjudication, Encounter and Bookkeeper | Full adventure creation  
Slice 5 — Adventure-ready world | Cartographer imports verified map/key and exposes a spoiler-safe exploration view | Cartographer and world-data publication controls | Generated adventure library  
Slice 6 — Campaign lifecycle | Set up characters/party, adventure, expedition, town return and next expedition | Adventure + Character Creator + prior services | Multiplayer, animated game  
  
A separate integration test should ensure the DM cannot write HP by prose, the UI cannot see undiscovered dungeon content, and retrying a mutation cannot apply it twice.

10. Iteration operating model

  - ALEK owns PLAN work, programme roadmap and assignment/closure of Design Stories.
  - BON owns a Design Story from analysis through DEV work breakdown, specification, independent UAT design, developer assignment, clarifications and all linked DEV acceptance.
  - Each Developer Story follows BUILD (developer) → TEST (developer) → UAT (BON); rejected UAT loops back on the same story.
  - Developers may create Tasks beneath their stories; BON may create design Tasks beneath her story.
  - Once every linked Developer Story is accepted, BON returns the parent Design Story to ALEK for closure and master-plan update.
  - Design, development and UAT overlap on different stories; no requirement to finish all platform design before the first coding spike.

Immediate iteration (proposed)

ALEK: PLAN-003 and PLAN-005 active; review PLAN-002 compatibility; begin PLAN-007 master plan.

BON: activate DES-013 and DES-015; start contract/design discussion for DES-014/016 with narrow scope. Existing Combat DES-001–012 remain on board.

Developers: as soon as BON creates DEV children, build a minimal Python server and HTML chat with a model tool call to a harmless _mock_ game action; instrument calls and return states.

Demo gate: a browser user says “What happens if I attack the orc?”; DM queries a mock attack tool; the UI shows a response that matches tool data, without a fabricated HP change. This is a tool-use proof, not a correct combat round.

Following iteration (proposed)

BON: advance DES-017/018, reconcile existing combat DES-002/005/006/007 with common contracts, design player-safe state and mock geometry.

Developers: implement a fixed encounter fixture, authoritative attack/hit mechanics, event append and state read; add scripted test dice.

Demo gate: one real, rules-checked sword attack from a small fixture; verified state and dice history survives reloading. Sequence ownership remains subject to the CrewAI/design spike and regression measurements.

11. Critical design decisions for BON and owner

Decision | Why it matters | Proposed handling  
---|---|---  
Agent-led vs Python-mandated combat sequence | Existing records disagree, and full Python control may obstruct house-rule flexibility | Narrow implementation spike and sequence-conformance tests; no silent reversal of Combat v0.2  
CrewAI or simple API tool calling | Orchestration overhead, latency and cost | Benchmark a short, interactive two-turn flow against a lightweight direct tool dispatcher  
Framework/runtime | Older summary considered C\#/.NET, user currently specifies Python orchestrators | Python preferred for first vertical slices; BON records decision and any legacy-language boundary  
Database | SQL Server experience exists; need quick local test/replay | Repository interface first; mocked/in-memory initial state; select persistent database based on integration need  
Search specialist | Searching errors were a major B1 failure | Distinct search-adjudication contract in Expedition now; defer separate LLM role until proven necessary  
Tactical geometry precision | 10-ft squares alone may not express two-abreast doors, reach or cover | Sparse 10-ft semantic cells plus boundaries and sub-cell movement/LOS detail  
Rule provenance | Historical adjudications may be wrong | Tag PUBLISHED, APPROVED_HOUSE_RULE, PROVISIONAL_RULING, UNKNOWN; verify before golden tests  
Content ownership/public release | Module and rulebook material may have redistribution restrictions | Private content fixtures; public code, original examples and redacted regression descriptions  
  
12. B1 test corpus: specific regression priorities

The Expedition 13 trace file contains cases C01–C08, plus the _noncombat kobold encounter_. Highest-priority replay controls:

  - C05, Room 51 orcs: fixed monster HP before attacks; doorway width; legal target continuation; corrected player dice must not produce duplicate attacks; actual LOS, not blanket cover rules.
  - C06, staircase orcs: formation changes, two-abreast geometry, spells and spent slots, first-death and half-group morale, simultaneous tie resolution, exact actor-to-roll association.
  - C07, troglodytes: multiple attacks, failed stench saves, retreat when morale fails, target in range but outside lantern visibility; no invented ranged attack or missile use.
  - C08, giant centipede: precombat surprise opportunity, later initiative, early lethal hit, no subsequent phantom damage/counterattack.
  - Noncombat kobolds: a creature encounter is _not_ automatically a combat start.

The uploaded traces clearly flag historical uncertainties, including overlapping morale triggers, situational cover/higher ground and missing early positions/rolls. They are source observations, not canonical Mentzer correctness oracles until BON verifies the text of the rules and the campaign's approved variants. Never expose undiscovered B1 content as test fixtures.

13. Planning outputs and acceptance

This rebaseline is ready for project-owner review and assignment, not unilateral deployment. The accompanying spreadsheet contains two import-ready sheets matching the Microsoft Lists fields:

JiraID | Stage | Title | board choice | Epic | Description | Agent

  - New Actions: only proposed PLAN-003–007 and AIDM-DES-013–025 (no duplicate import of existing tickets).
  - Existing Reference: PLAN-001–002 and AIDM-DES-001–012 to aid board reconciliation; do not paste these again unless missing from the actual board.

First ALEK action: agree the architecture rebaseline and first demonstration slice. First BON action: prepare the narrow work breakdown for Meta Service + DM + UI + dispatcher, while mapping the current Combat DES backlog into that architecture.

14. Source register

  - AI_DM_Architecture_Addendum_After_Last_Summary_2026-11-12.md — latest documented conversational DM-first architecture; specifically notes open routing and framework decisions.
  - AI_DM_Project_Discussion_Summary.md — earlier class-based harness, spatial data, combat and B1 failure analysis; an earlier and partly superseded perspective.
  - AI_DM_Combat_Sequence_and_Encounter_Traces.md — eight B1 Expedition 13 combat cases, one noncombat control, correction register and proposed regression fixtures.
  - AI_DM_Combat_Sequence_and_Encounter_Traces-1.md — exact duplicate of item 3.
  - AIDM_Combat_Module_Requirements_v0.2.md — prior agent-led combat requirements and design posture.
  - AIDM_BON_Design_Jiras_v0.1.md — existing 12 Design Stories, retained for reconciliation.
  - Golden_Braid_Development_Process_v0.1.md — PLAN → Design Story → Developer Story BUILD/TEST/UAT → BON acceptance → ALEK closure operating model.

⋮⋮⋮⋮

From &lt;<https://chatgpt.com/g/g-p-6adbad1c5a0c81919f07bc7733eafd43-the-golden-braid/c/6ada81ad-7bc0-83ed-8dce-a19f06cbe59f>&gt; 

## 15. AIDM Architecture Decision Footnotes

**Convention adopted 18 November 2026 (AIDM-DES-038):** Material **AIDM-specific** architectural decisions are recorded here as dated footnotes, not in separate ADR documents. Record the decision, concise rationale, source approval/Story and any supersession; leave unresolved choices visibly TBC. General Golden Braid architectural choices belong as footnotes in _Architecture Standards_. These notes supplement, and do not silently rewrite or fully approve, the original v0.3 planning proposal above. A dated approved footnote takes precedence over a contradictory older proposal only for the particular decided question.

**2026-11-18 | Meta Service transport:** Adopt **FastAPI + Uvicorn** for the local AIDM Meta Service/HTTP adapter. **Reason:** Small typed API boundary with request/response validation, automatic /docs, and a replaceable transport seam; avoid running two web servers. **Alternative considered:** Flask, which remains viable but is not chosen for the initial Meta Service. **Approval/source:** Project Owner accepted AIDM-DES-013; the definitive detailed requirements and Build boundaries remain in its approved Design and 013.1/013.2 Stories. **Scope:** AIDM only, not a Golden Braid-wide Python framework rule. **Status:** Accepted design; separate implementation not implied by this footnote.

**2026-11-18 | Prototype browser/DM/combat handoff:** The generic HTML chat client communicates with the Meta Service, which passes the player turn to the **DungeonMasterAgent stub** ; that stub delegates to the Combat prototype and relays the result back through Meta to the browser. The browser does not call Combat directly. **Reason:** Preserve one player-facing DM gateway and keep the browser independent of Combat implementation. **Source:** Project Owner acceptance of AIDM-DES-014 and DES-015 principles; DES-014.1/015.2/004.1/013.2 are separate implementation Stories. **Status:** Accepted prototype design, not proof of running integration.

**2026-11-18 | Flexible agent interaction topology:** Do not freeze the complete network of inter-agent calls; the DM may use any appropriately available capability and specialist agents can return to DM, with exact caller/receiver relationships established progressively as components are designed. **Reason:** Avoid premature constraints before working interfaces exist. **Source:** Project Owner direction, AIDM-DES-016 (closed Design) and its living dispatch register / DES-016.1–.10 Design Tasks. **Status:** Accepted design principle; individual connections remain TBC.

**2026-11-18 | PEQUOD expedition recovery direction — DES-040:** The Project Owner selected a **preferred prototype approach** for a single-user, locally running AIDM application: load the active expedition into Python memory under Bookkeeper's validated state-change interface; save consistent local recovery checkpoints approximately every 60 seconds while changed and at completed major boundaries such as combat resolution; write durable SQL Server Save Game/End Expedition when explicitly requested. After a crash, choose the latest valid compatible state by expedition/state revision rather than simply file timestamp; report possible progress lost. **Reason:** Minimise repeated working-state queries while retaining simple Minecraft-like local recovery. **Qualifications:** This is a preferred, measurable direction, not a locked file format, DB-write cadence or claim that local pooled SQL is slow. Snapshot serialization, backup, restore and idempotence remain to be designed under DES-017 and DES-037. No live crash-recovery code is claimed. **Detailed operating specification:** AIDM - Local Deployment and Recovery (AIDM-OPS-001). **Status:** Accepted prototype direction; engineering mechanism TBC.

## 20 November 2026 — Project Owner sequencing decision: engines first; hard-coded prototype data as recorded technical debt

AIDM delivery sequence now explicitly prioritises functioning Combat and Encounter engines using limited, local, mocked or hard-coded reference data. This includes approved flail house rule base damage 1d6 (HR-WEAPON-FLAIL-001). The current hard-coded data seam is tracked as TD-AIDM-DATA-001; initial values should be isolated behind a small provider/catalogue rather than spread through rule resolution. Only later implement a comprehensive persistent DB of weapons, monsters, characters, equipment, rules profiles, adventure/encounter definitions and all currently mocked information.

Next develop Adventure and Expedition orchestration. Adventure manages creation/configuration and expedition spawning; Expedition manages the active expedition, exploration, movement, searching and encounter progression. Bookkeeper remains single authoritative persistent state/ledger owner; static catalogues live behind reference-data access rather than direct service-specific SQL. Compatibility/replay tests must verify that switching data providers does not change same-input combat outcomes. The already-approved local prototype recovery design DES-040 is a distinct concern from the eventual full game-content DB and is not cancelled. Candidate backlog: DES-003, DES-017, DES-020, DES-021, DES-023, DES-037. Schedule only via ALEK; no DB technology selected by this decision.

## 12 December — Owner-directed architecture continuity gate (PLAN-029)

12 Dec 2026 — OWNER DIRECTIVE: architecture reconciliation is a mandatory PLAN-029 closure deliverable, not a new implementation story. ALEK with BON design input reviews accepted DES-042/042.1/042.2, DES-005/005.4, DES-003/003.1/001.6.3/001.6.4, DES-035.2 and relevant existing architecture/agent contracts against exact accepted merged source, tests and runtime evidence. Inventory actual modules/interfaces and agent invocation flow; refresh canonical AIDM Architecture & Execution and Generic Agent (Braider) baseline with version, date, source SHA, component/dependency and sequence diagrams, authority boundaries, prompt/persona/task/skills/context/tools separation, configuration/provider selection, rule snapshot and state ownership, telemetry, trust boundaries and failure paths. Preserve programme-owned provider-neutral Braider; distinguish implemented, accepted design not implemented, proposed/deferred, and unresolved discrepancies. Reference detailed existing designs rather than duplicate them; update affected DM/Combat Agent, tool catalogue and standards/decision records as necessary, preserving history and owner approval authority. No new framework/MCP implementation or unsolicited refactoring. Carry forward architecture constraints into future story requirements and dev prompts; at design/build review, identify architectural impact and update relevant documentation or explicitly record no impact. Review 4.4 planned work against reconciled architecture, particularly 035.4, 036.1, 036.2, 042.3; identify gaps as backlog items, no silent scope expansion. Closure evidence: updated versioned docs and links, source SHA, current/target diagrams, decisions/gaps and future story handoffs, owner review/acceptance. Allow proposed additional 15m for reconciliation (PLAN-029 15m existing + 15m proposed; 4.3 forecast 210m approved + 15m proposed = 225m), estimate not yet changed pending owner budget disposition; escalate if more effort needed. Do not claim this final review is complete before delivery.

## PLAN-029 — Architecture stocktake v0.4-draft (12 Dec 2026)

Interim reconciliation, not final release acceptance. Reviewed merged AIDM SHA 3d80d88c7b866c3b25082dc37306b633db34cd4f and PEQUOD SHA db3f2e61ed95f0ba3e86aaf6c158715b250567e0. Current deployed v0.3.2 SHA 84baf4212703ec787c42814c3bb6bc3ce351b821 remains separate. PR56 candidate 453e73cf67911a7367422d60531581c2bd4d0844 is not merged and needs integrated regression and child functional acceptance. Final release source identity and owner acceptance pending. This dated reconciliation supersedes conflicting historical planning assumptions only where supported; retain detailed accepted designs and source history.

**Layer** | **Current merged state** | **Accepted design / next increment**  
---|---|---  
Generic Agent | braider/core.py: provider-neutral Braider, ModelRuntime protocol, ModelChoice/Target, ContextItem, structured output/error and FakeModelRuntime. CombatRoundAgent subclasses Braider; ResponsesBraiderRuntime takes TASK_CONTEXT. No AIDM imports in generic interface. | Preserve programme-owned foundation; AIDM-specific task and rules policy outside core.  
DM/Combat | Single browser-facing DM gateway; scoped DM conversation and specialist combat planning/proposals, deterministic service/engine owns validated execution. Legacy fake DM gateway path not live inference. Exact live provider via env/settings. | Two personas and five skills, task-selected by trusted host, not separate LLM pipeline; revised DM voice activation separately reviewed.  
Prompt/context | Inline instructions, fixed code-owned schemas and scoped TASK_CONTEXT; no general callable model tools. Opponent conversational facts lack physical appearance. | DES-042.2 v1.4 accepted: package manifest indexes exact revision/hash of Markdown resources and one JSON binding per task. Binding owns persona, ordered/conditional skills, context/response contract, model_tools (empty currently), host operation refs. Stable order shared authority → persona → task → skills; typed context separate. 042.3 parity extraction first; no hot reload or fallback. DES-015.5.1 future observable description, not full monster record.  
Rules/data | PEQUOD approved versioned monster catalogue, selected B1 review and original five fixtures; merged runtime exact IDs and explicit reviewed/live guard; prototype mechanics still present in merged main. | PR56 candidate immutable roster-scoped SQL-backed rule snapshot shared by engine and agent; single AttackDamage, existing source charts and profile overlay. Isolated 5/5 readback reported; not deployed; no SQL in combat or silent fallback. Separate DEX and PC attack chart corrections require acceptance.  
Tools/authority | Native typed Python host calls, validated proposals; no model-owned dice, state or direct SQL. Bookkeeper/state ownership and geometry boundaries remain project-specific. | DES-005/005.4 retain native catalogue and deferred educational MCP geometry pilot; no framework change or model-selected arbitrary file/tool.  
Observability | Merged DES-035.2 WorkflowTelemetry/TaskIdentity/TraceConfig offline foundation, shared technical logger, actual instruction hash/length, usage unknowns, scoped trace, no live provider wiring. Windows trace directory ACL operator responsibility. | 035.4 wire existing transport once, use metadata only by default; explicit live smoke. Protect mutation/idempotency if diagnostic I/O fails; never retry effectful calls simply because logging failed. 036.1/036.2 evaluate actual prompt/model/source/contract and distinguish deterministic/fake/live evidence.  
Deployment | Managed immutable source and normal-user runtime. PR57 and panel PR5 guards merged; PR6 icon merged. Neither new release nor panel installed yet. | PLAN-029 combined panel config/install and v0.3.3 activation after approved migration, post-merge CI and all accepted included work. Actual phone guard/selector/visual smoke; old approved release remains rollback candidate.  
  
### Component and execution view

Current: browser → typed DM gateway → CombatSessionService → scoped player facts → DM semantic model (information response, no mutation) OR specialist round/intention proposal → host validation → deterministic combat engine / rule tools → verified public events → narration → browser. Model adapter via Braider; SQL catalogue/bootstrap before gameplay, not player direct access. Shared technical logger alongside execution; new telemetry wrapper not yet wired to live calls.

Target: host task ID → immutable resource manifest → single task JSON binding → shared authority + persona + task + allowed ordered skills → Braider/ModelRuntime; separately assemble code-owned versioned context → strict code-owned response contract → validation/authorized host operation → authoritative state/verified result. Correlated telemetry records resource identity, model, usage and outcome; no raw secrets. Model_tools remains empty in current tasks; host_operations are references, not executable config. Reject missing/incompatible resources or unauthorized context before invocation. On rejection preserve action/dice/state, use only bounded host-authorized repair; no implicit fallthrough.

Knowledge boundary: full approved monster snapshot belongs to catalogue/encounter; CombatMonsterProfile mechanical subset only; DM public facts name/status currently, future reviewed observable descriptions through DES-015.5.1; do not expose hidden traits, AC/HP, or entire record. Geometry/illumination determines visibility when implemented.

### Next iteration dependency and acceptance continuity

4.4: 035.4 (live receipt integration) → 036.1 (evaluation design) → 036.2 (evaluation harness) → 042.3 (versioned resource extraction); 042.2 already accepted, all other existing predecessors retained. 180m estimate; no added scope or semantic voice activation assumed. Source-pinned implementation and design are different statuses. Every future design/build review records architecture impact or no impact; update canonical documents and preserve approved constraints. Design reference: DES-042.2 v1.4. Final closure must reconcile merged PR56 or explicit carryover, final exact CI and live smoke, architecture diagrams/readback and owner acceptance.

### 13 December 2026 — DES-017 bounded state ownership / Sprint 4 (proposed, ALEK acceptance pending)

BON reconciled integrated main dabd2b2deffc45fb1c4a275ce88f32ed88847363. See AIDM-BK-001 v1.0. Bookkeeper is a host-owned deterministic ownership and versioned in-memory handoff boundary; reuse CombatEngine, ConditionStateService and GameClock, not a second writable store. Normal handoff retains same campaign clock and condition authority; controlled stable actor identity and roster binding required. Existing engine diagnostic/fixture snapshots are not complete recovery contracts; fresh encounter/session and condition-runtime composition require narrow extension. DES-006 to specify typed carry-state, version/receipt, compatible snapshots, close/start and recovery-safety invariants, without private-field restore or duplicate effects. Preserve current test fixture RESET behavior and block it for expedition-owned state. Proposed scope is boundary-only in memory; full DES-007, DES-040 recovery files, SQL, Save Game/End Expedition and resource-specific DES-017.1/.4 remain deferred. No implementation or new agent/service implied; no approved architecture replacement until ALEK accepts. Existing future durable Bookkeeper direction remains intact.

### 13 December — DES-017 v1.1 owner scope correction (supersedes earlier Sprint 4 proposal)

AIDM-BK-001 §8 defines Bookkeeper as deterministic Python scoped read/validated outcome-write interface, reusing the actual Engine, condition service, shared clock, and Geometry authority. Sprint 4 design limited to ONE combat encounter: actor/HP, equipment/ammo, explicit prepared/expended resources when approved, conditions/effects, spatial facts and receipt integrity. LLMs interpret/propose only; no mutation authority. No second state store or generic write API, no cross-encounter export/import, campaign actor registry, persistence or recovery implementation. Earlier v1.0 campaign design retained for future reference only; does not gate DES-006, Geometry, spells or DISEASED acceptance. Retain current 017→006 design dependency, 15m each; ALEK review before implementation. Proposed interface semantics, not implemented APIs.

### 13 December 2026 — ALEK accepted DES-017 v1.1

AIDM-BK-001 §8 combat-only logical read/validated-write contract accepted, source dabd2b2deffc45fb1c4a275ce88f32ed88847363. Deterministic Python only; reuse Engine, ConditionStateService, GameClock, Geometry and pinned source catalogue; no duplicate writable state, arbitrary model mutations or new mandatory facade. Domain versions and receipt/replay safety. DES-006 unblocked. Earlier campaign-wide handoff proposal is deferred; no cross-encounter, SQL or Save Game implementation. Owner-authorized 017.2.2/.3 activate existing clock in test sessions with explicit fixture starts and render authoritative read-only clock. Accepted design, implementation pending.

### 13 December 2026 — DES-006 single-encounter combat state design (proposed, ALEK acceptance pending)

AIDM-CMB-STATE-002 v1.0 reconciles accepted DES-017 §8–9 and integrated main dabd2b2deffc45fb1c4a275ce88f32ed88847363. Immutable Combatant definition separate from live Engine HP/selection/ammo; shared typed ConditionInstance, existing spatial nodes/edges and graph version, GameClock and explicit future prepared-instance resource seam. Distinct domain versions, coherent scoped reads, existing validated commands and receipts, simultaneous commit and failure reconciliation; no duplicate mutable ActorState, coordinates or clock. Future Geometry and magical-effect builds consume these contracts; 017.2.2/.3 proceed independently. No standalone build, cross-encounter continuity or persistence. Design only pending ALEK acceptance.

### 13 December 2026 — DES-006 accepted

AIDM-CMB-STATE-002 v1.0, source dabd2b2deffc45fb1c4a275ce88f32ed88847363. Accepted single-encounter immutable definitions vs live Engine/condition/clock/geometry/resource authority, domain version and receipt safety. Geometry owns coordinate and graph state using encounter_actor_id, no duplicate actor coordinates. Future legal movement and prepared resource authority remain separately scoped. DES-018 unblocked; no new Build, persistence or cross-encounter scope.

### 13 Dec — DES-018 Geometry architecture (proposed, ALEK acceptance pending)

AIDM-GEO-001 v1.0 reconciles main 907c15c6ddb3205223f4f01e79920e6e62362f22, accepted DES-005/006 and current mock. One deterministic encounter-local spatial provider, stable actor/object IDs, local feet XYZ, indexed versioned pair relations, authored versus calculated provenance, independent geometry/illumination/knowledge, scoped projections. Existing legacy mock remains compatible; computed fixtures opt in. Refresh affected relations atomically including third-party occlusion on obstacle change; no LLM/browser calculation or writes. Detailed mechanics in 018.1/.6/.2.4; 4.6 object/relations/movement and 4.7 lighting/inspector existing stories. 2D XY first release with Z retained per 6 Dec baseline; 3D orbit extension retained, no wall/door/topology, cross-encounter or new framework. No new build or test execution.

### 13 December 2026 — DES-018 accepted

13 DEC 2026 — ALEK FINAL DESIGN ACCEPTANCE PASS: AIDM-GEO-001 v1.0 reviewed directly against accepted DES-006/017 and source-pinned geometry.py and missile.py at 907c15c6ddb3205223f4f01e79920e6e62362f22. Accept deterministic encounter-local Geometry authority, local feet XYZ, stable actor/object IDs, indexed versioned graph, explicit authored vs computed provenance, scoped safe projection, independent geometric LOS/illumination/visibility and directional cover, atomic refresh including third-party obstacle effects. Preserve authored legacy fixtures and current consumer semantics; computed mode explicit. DES-018.1 must resolve individual UNKNOWN facts without coercing Boolean legacy fields, numerical metric/tolerances/reach, directional CoverFact and rule authority; .6 owns legal movement. G1–G8 future test oracles, not executed. Open-space only; no walls/doors, topology, duplicated state, production MCP or new Build. 4.7 planned XY inspector with Z retained does not authorize removal/regression of existing rotatable prototype; richer 3D scope remains separate. 30m estimate retained; no actual effort inferred. DES-018 Complete/ALEK, DES-018.1 released to BON.

### 13 December — DES-018.6 design accepted

13 DEC 2026 — ALEK FINAL DESIGN ACCEPTANCE: AIDM-GEO-003 v1.0 §§1–12 with owner-approved §§7–12 taking precedence. Reviewed OneNote movement design and House Rules Register RI-003/004, HR-006–009, checked source 907c15c6ddb3205223f4f01e79920e6e62362f22 repository Monster.sql, CharacterAppearance.sql and catalogue_combat.py. Accept DB-owned verified footprints and movement data, Bookkeeper-owned effective allowance, Combat phase/budget/attack legality, deterministic Geometry path/first-contact and atomic graph publication, LLM tactics only under existing Skills/Tools/Prompt Registry. Accept normal move+one melee or missile attack, stationary spellcasting, source withdrawal/retreat limits, DEFEND_POSITION yields initiative (approaching attacker first), same movement legality for both sides, tied movement together with first-contact stops and cascading third-actor rechecks. No arbitrary priority, overlap or runtime dimension/speed fallback. Preserve existing approved legacy fixtures and rule profile activation governance. Remaining BUILD readiness: DES-018.1 separately pending ALEK acceptance; live PEQUOD read-only metadata and approved footprint/encumbrance/allowance data preflight; stale Monster.sql existing-table validation names SizeX/Y/ZFeet vs current D1/D2/Z noted, do not run DDL; reconcile exact noncircular collision approximation, contact timing/multi-actor algorithm and HR-003 delayed/tied DEFEND_POSITION interactions before activation, return genuine ambiguity to owner. No new schema/seed authorization or silent approximation. Future M oracles and owner-added cases not executed. Design Complete/ALEK by owner acceptance; no build bypass, .016.5 awaits .018.1 acceptance; .018.5/.7/.8 remain scheduled 4.6 with original gates. 45m estimate retained, actual not inferred; no implementation, SQL, paid calls or UAT claim.

### 13 December — Geometry design chain accepted

13 DEC 2026 — ALEK FINAL DESIGN ACCEPTANCE: owner explicitly accepts AIDM-GEO-002 v1.1 §§1–8; reviewed OneNote, prior source-pinned geometry/missile review 907c15c6ddb3205223f4f01e79920e6e62362f22 and current geometry.py at a632e3919d5a57eda363aa9c2c3fd3e430d726ed. Accept Euclidean reference-point distance, 1e-9 ft technical contact tolerance only, closed-box tangent blocking, capability-specific UNKNOWN, ordered reach/actor LOS/cover, DB-owned dimensions, approved taller-over-halfling/dwarf exception, version/provenance and legacy authored mode. Combat/Rules owns range, legality and modifiers, illumination separate. Accept geometric convention for bounded scope, not universal combat reach. Live computed reach requires verified source/profile input, approved DB footprint data and compatible cover mapping; no default or automatic activation. D01–D09 future tests not run. DES-018.1 Complete/ALEK, DES-016.5 predecessor satisfied. No code, new scope or actual time.

13 DEC — ALEK FINAL DESIGN ACCEPTANCE DES-016.5 v0.1: reviewed 4d profile and GEO-01–07 directly, accepted after DES-018.1 and .6 closure. Native deterministic Geometry, DES-033 scoped typed read handshake, Combat-mediated verified movement and receipts, Bookkeeper allowance, pinned DB facts, existing DES-005 skills/tools and DES-042 prompt separation. No direct LLM writes, raw private graph, production MCP or parallel dispatcher. Accept candidate evaluation oracles, not executed tests; exact APIs, data readiness, source-backed live reach, noncircular/contact and delayed defend interactions, map/light and historical B1 extraction remain downstream gates/TBC. Reuse existing 018.\* builds; no added story/estimate. Complete/ALEK.

Owner accepts DES-017.2.2 backend and waives further functional UAT. Existing integrated desktop evidence and CI retained, remaining tests not asserted as PASS. DES-017.2.3 already accepted; normal release smoke remains. Both builds accepted; no new scope.


From &lt;<https://chatgpt.com/g/g-p-6adbad1c5a0c81919f07bc7733eafd43-the-golden-braid/c/6ada81ad-7bc0-83ed-8dce-a19f06cbe59f>&gt; 

## 15. AIDM Architecture Decision Footnotes

## 20 November 2026 — Project Owner sequencing decision: engines first; hard-coded prototype data as recorded technical debt

## 12 December — Owner-directed architecture continuity gate (PLAN-029)

## PLAN-029 — Architecture stocktake v0.4-draft (12 Dec 2026)

### Component and execution view

### Next iteration dependency and acceptance continuity

### 13 December 2026 — DES-017 bounded state ownership / Sprint 4 (proposed, ALEK acceptance pending)

### 13 December — DES-017 v1.1 owner scope correction (supersedes earlier Sprint 4 proposal)

### 13 December 2026 — ALEK accepted DES-017 v1.1

### 13 December 2026 — DES-006 single-encounter combat state design (proposed, ALEK acceptance pending)

### 13 December 2026 — DES-006 accepted

### 13 Dec — DES-018 Geometry architecture (proposed, ALEK acceptance pending)

### 13 December 2026 — DES-018 accepted

### 13 December — DES-018.6 design accepted

### 13 December — Geometry design chain accepted
