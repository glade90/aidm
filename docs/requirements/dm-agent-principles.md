---
title: "AIDM - DM Agent Principles and Combat-First Integration"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-18T10:38:11Z"
updated: "2026-11-18T10:38:11Z"
---

# AIDM — DM Agent Principles and Combat-First Integration

> **Related:** the fuller Project Owner guidance for Area A (identity, personality, referee ethos) and Area B (conversational continuity) is in [AIDM - Dungeon Master Agent](dm-agent.md). This document remains the combat-first scope summary.

**Document:** AIDM-PRIN-DM-001 · **Parent Design:** AIDM-DES-015 · **Owner:** BON · **Date:** 18 November 2026 · **Version:** 0.1 (initial draft for approval) · **Nature:** Vision/principles, NOT detailed DM technical implementation.

## 1. Purpose and sequencing

Define the eventual player-facing Dungeon Master and a limited Sprint 2 combat-first integration seam **without building a full DungeonMasterAgent** before the first Combat Agent/Combat Orchestrator. Original Combat requirements specify an inside-out, mechanically faithful encounter playable without an LLM, then a bounded combat LLM intent provider. The later architecture establishes a persistent single player-facing DM. These are compatible when the initial DM is a **non-LLM stub/gateway** delegating combat work to the Combat Orchestrator; combat remains independently playable in its own CLI harness. A future detailed DM Design Story will elaborate this vision after practical experience.

## 2. Six design areas: principles, not exhaustive specifications

### A. DM identity and personality

There will be one stable player-facing DM identity, approachable as a coherent storyteller rather than multiple specialist voices. Eventually establish style, personality, pacing, rules explanation, creative tone and user preferences as a versioned DM persona/prompt. **Initial Sprint 2:** do not specify a comprehensive persona; the gateway may repeat a combat specialist's player-safe description verbatim. Defer final voice design until we have narrative examples and user feedback. Personality is distinct from permissions and game-rule authority.

### B. Conversational continuity

The eventual DM should remember recent conversation, unresolved questions and relevant player-known facts, but the authoritative campaign/world/character state belongs to Bookkeeper and other designated services, not the LLM context window. Use durable identifiers and externally assembled permitted context rather than assuming unbounded model memory. **Initial:** pass session/correlation/encounter identifiers and original user text, with scripted context for a combat fixture. Do not design long-term summarisation/RAG or transcript stores now.

### C. Understanding player intentions

The DM's LLM should understand the player's natural-language intention and determine whether to converse, clarify or request help. This is a behavioural principle, not a specification for prompt design, an intent parser or an action schema. In the initial combat-first mock only, the DM gateway can pass through the player's words as a technical proof; this does not define the eventual intelligent DM.

### D. Delegation

**An intelligent delegation strategy is required:** the DM LLM must determine which internal service or orchestrator it needs to lean on to answer or act upon a player's request. The DM remains the one player-facing conversational identity; specialist agents return results through it, not directly to the player. **DES-016** owns how the LLM chooses and invokes a service and how dispatch mediation works. DES-015 does not specify that mechanism. The early combat stub's fixed routing is a test-only exception.

### E. Narration and truthfulness

The DM narrates what happens and should accurately represent the outcome. Truthful, fact-grounded responses are a **normal baseline expectation for every AIDM LLM agent** , not a distinct technical design topic here. The Combat Agent may contribute narrative returned through the DM.

### F. Generic LLM implementation — separate Design

Generic Agent class, model enum, ContextItem enum, provider/model integration, common prompts and invocation mechanics are **outside DES-015** and belong to **AIDM-DES-042 — Design Generic Agent Class, Model and Context Abstractions** , documented on **AIDM - Generic Agent**. Its first Build Story is **AIDM-DES-042.1** (existing Agent Build renumbered in place). DES-041 remains the future detailed DM-specific Design after the combat-first prototype.

## 3. Scope and authority

**In scope:** a consistent player-facing DM personality; conversational continuity requirements; interpreting player requests in natural language; an LLM-driven strategy for choosing which service to lean on; explaining and narrating outcomes to the player; referee fairness and player freedom. The DM communicates as a friend at the table while remaining neutral in its rulings.

**Out of scope:** generic LLM/Agent class and model/context architecture (DES-042); detailed DM prompt, long-term context implementation (DES-041); service routing implementation (DES-016); specific Combat rules (DES-004 and Combat services); Bookkeeper's authoritative state, inventory/HP/world facts and event records (DES-017); browser UI and service runtime (DES-014/013). Specialist agents do not own the player-facing conversation.

**Combat-first prototype caveat:** A simple non-LLM DM stub may temporarily forward an active-combat message to the Combat Orchestrator so the communication chain can be tested without building the full DM. The intended mature behaviour is still an LLM that determines which specialist service to rely on. Detailed orchestration is delegated to DES-016; deterministic Combat remains independently testable.

## 4. Example end-to-end request and the narration owner

**Illustrative flow:** The player tells the DM 'I swing my sword at the orc.' A combat-first stub relays the original words to the Combat Orchestrator and returns the specialist's description to the player. The eventual DM LLM would decide to request Combat assistance under the delegation strategy. **DES-015 defines the principle** , while DES-016, Combat and DES-042 specify how this is implemented.

## 5. Design decomposition and existing-work boundaries

**Design ownership:** DES-015 — DM's principles and in/out scope; DES-016 — LLM-directed service selection and delegation mechanism; DES-042 — generic Agent/model/context/provider design; DES-041 — deferred detailed DungeonMasterAgent specification; DES-004 — Combat Agent design; DES-017 — Bookkeeper authoritative records; DES-033 — shared internal messages; DES-013/014 — Meta Service and player UI.

**Existing implementation handoffs:** DES-042.1 — generic Agent base (renumbered from DES-015.1, same Airtable Build record); DES-015.2 — DM stub; DES-004.1 — Combat stub; DES-015.3 — CLI communication prototype. These remain Project Backlog / Unprioritized. Their existence does not mean DES-015 needs to specify their algorithms or models.

## 6. Acceptance for DES-015 and open design decisions

DES-015 acceptance is intentionally high-level: personality A, memory aspiration B, natural-language understanding C, LLM-directed delegation D, baseline truthful narration E and referral of generic LLM design F to DES-042; explicit DM in/out of scope and preservation of inside-out Combat development. The documents capture these principles without designing prompt/tool internals. Review and close DES-015 independently from Build implementations; no Sprint/Iteration changes are implied.

**Open questions deferred:** final DM personality, long-term memory/context retrieval, model/provider benchmarks, actual streaming UI, full combat procedural decision policy (agent-led vs Python sequencer requires separate evidence), precise rules validity under Mentzer, and how persistent consequences of narrated details should be represented.

**Source basis:** AIDM Architecture & Execution (v0.3, design proposal), AIDM — Combat Engine Requirements Specification (v0.1, proposed and subject to source checking), accepted Meta Service DES-013, Engineering Standards §11 (DES-033) and §13 (DES-035). This document is an initial principles baseline for BON/Project Owner review; later technical design is deliberately deferred.

**Change history:** 2026-11-18 | BON | initial principles and combat-first sequencing draft. 2026-11-18 | BON, following Project Owner guidance | narrowed C/D/E to behavioural principles, reassigned F to new Generic Agent Design DES-042 and Build DES-042.1, explicitly located detailed LLM-guided delegation in DES-016. No technical DM design or running code implied.
