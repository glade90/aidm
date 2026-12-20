---
title: "AIDM-DES-020 — Sprint 5 Encounter requirements v1.0"
notebook: "Courses"
section: "Golden Braid"
created: "2026-12-15T22:12:08Z"
updated: "2026-12-15T22:12:08Z"
---

# Encounter requirements

AIDM-DES-020 | Sprint 5 | 15 December 2026 | ALEK

Version 1.0 — owner brainstorm captured as a proposed design baseline. Original-source verification and design acceptance precede implementation. Combat Engine development continues in parallel.

## 1. Objective and scope

Make the encounter, rather than the battle, the playable unit. A party can meet creatures, fight, negotiate, evade, obtain information or assistance, and progress to another encounter with its prior consequences intact. Combat is a subordinate process within an Encounter; a fight need not occur.

## 2. Lifecycle and Combat interface • DES-020.1

**REQ-E01** Support two mocked triggers: WANDERING_POSITIVE (the future Expedition has already determined a positive wandering check) and PLACED_APPROACH (room entry or proximity). Input includes trigger and encounter IDs, adventure/expedition/location keys, current party, state and clock versions, scene/environment, source provenance and approved rules profile. Retry must not reroll or duplicate actors.

**REQ-E02** Explicit lifecycle: initialise → awareness/surprise → disposition → player choices → parley, evasion, combat or no-combat → resolve Combat result if invoked → wrap up → commit remaining consequences → return to mocked Expedition. Hostility need not force a fight; players may attack friendly groups. Combat may return to parley and re-enter combat without resetting actors/resources. Clarification or invalid/failed actions must not close an encounter.

**REQ-E03** Reuse existing CombatStartRequest or approved equivalent: stable IDs, current HP/resources/conditions, equipment/abilities, geometry/positions/occupancy, movement rates, affiliations, objective, clock/version, rules/source profile, surprise and opportunity consumption. Return authoritative final actor/spatial/resource state, termination reason, time and committed event receipts. Encounter decides surrender, remaining conversation, escape or loot eligibility; no double damage, time or expenditure.

### Authority boundaries

**Component** | **Responsibility**  
---|---  
Encounter | Orchestration, disposition transitions, closure and handoff.  
Combat / Geometry | Legal combat actions and spatial adjudication; return typed facts.  
LLM / DM | Interpret player intent, roleplay NPCs, propose actions and narrate committed outcomes.  
Bookkeeper | Deterministic authoritative state, versions, domain transactions and receipts.  
  
## 3. Generation, awareness and surprise

DES-020.2 — deterministic encounter initialisation

**REQ-E04** Wandering: use the applicable approved location-specific module table, then general module table, then applicable Mentzer default dungeon-level table (proposed precedence, subject to source verification). Roll table selection and wandering-specific number appearing; generate HP/other instance facts only where not already defined. Do not reroll the positive wandering trigger. Placed: fixed/pre-generated occupants or explicitly authorised random stocking; honour module objectives, behaviour, treasure and previous world state. Missing or unapproved data fails closed.

**REQ-E05** Establish legal distance, direction, positions and occupancy using scene geometry and authoritative actor facts. Establish awareness from light, noise, cover, senses, concealment, alertness and source exceptions; avoid revealing hidden actors. Resolve surprise before any first-round opportunity is used.

**Party surprised** | **Other side surprised** | **Default opportunity** | **Probability\***  
---|---|---|---  
No | No | Normal initiative | 44.4%  
Yes | No | Other side alone may act | 22.2%  
No | Yes | Party alone may act | 22.2%  
Yes | Yes | Neither acts that round | 11.1%  
  
\* Candidate Mentzer rule: independent d6 per side, 1–2 = surprised; unmodified probabilities. The unsurprised side may speak, move, attack or flee when legal. Both surprised: normal initiative follows the lost round. Persist rolls, awareness, exemptions, elapsed time and opportunity consumption. Combat must not reroll or replay surprise. BON verifies original PM 57–58 and DMR 3, 22–23, specific monster/module rules, distance/awareness order, special exceptions and timing.

## 4. Reaction and disposition

DES-020.3 — Python determines rule outcomes; LLM interprets them.

**REQ-E06** Use source-approved fixed behaviour where applicable; otherwise apply the Mentzer reaction procedure for wandering and placed encounters. Working initial 2d6 bands: 2 attack; 3–5 possible attack; 6–8 uncertain; 9–11 possibly friendly; 12 friendly. Branch-specific follow-up rolls, up to three in total, with at least one round between subsequent rolls. A party attack interrupts reaction checks. Verify exact follow-up tables, terminal branches, speaker Charisma when understood, behaviour adjustments, clamping, timing and language. No arbitrary LLM override or indefinite rerolling.

Working source: project file Mentzer_Basic_Combat_Rules.md, §2; a consolidated rules summary, not independent certification of the original books. No new house rules approved.

## 5. Adventure-aware parley

DES-020.4 — roleplaying and lawful transitions

**REQ-E07** The LLM is the roleplayer and tactician; Python is the referee. Supply NPC-scoped adventure facts, motives, knowledge, language, physical situation, awareness, disposition, relevant alignment, previous dealings and legal transaction/ability constraints. Use original player declarations. Do not invent adventure facts, expose hidden information, force scripted outcomes or decide rolls directly. LLM proposes speech, intentions, terms, discretionary inputs and structured outcomes; tools validate and commit. Narrate success only after authoritative receipt.

**REQ-E08** Permit unresolved negotiation, haggling, refusal, threats, attack, flight, peaceful departure, information, trade/bribe, agreed passage, assistance, temporary joining, surrender and ceasefire. An uncertain group transitions only when behaviour or approved mechanics warrant it. Combat surrender or ceasefire may return to parley. No permanent retainer system in this scope. Invalid proposals or missing information produce bounded repair/clarification, not fabricated outcomes. Use existing Braider, prompt registry and provider telemetry.

## 6. Closure and cross-encounter continuity

DES-020.5 — extend the existing DES-017 combat-only design

**REQ-E09** Encounter owns closure and outstanding consequences; Combat commits its own adjudication. Bookkeeper owns deterministic domain state and exact-once receipts. Preserve stable IDs, HP, supported ammo/spells/items/gold, conditions and expiry, clock, positions, living/dead occupants, disposition, information learned, agreements, assistance and membership. Keep prior placed occupants cleared/dead or injured as appropriate on re-entry. No duplicate ledger or arbitrary state setter; expected versions, safe retries, rejection without partial effects and explicit visibility.

Temporary companions retain identity, actual statistics, allegiance, control/autonomy, reason for joining and exit conditions. Include them in later eligible combat rosters. Determine supported inventory and resource operations; do not silently implement new mechanics. In-memory multi-encounter session is sufficient initially; persistent SQL Save Game deferred.

## 7. Test harness and delivery boundary

**REQ-E10** Mock Start Encounter and Next Encounter in desktop/mobile browser; preserve existing Start Battle regression path. Fixed dice and mocked LLM outputs for deterministic tests; genuine conversations for live BON UAT. Synthetic module fixtures clearly labelled, actual B1 fixtures from approved private source only. Record initial state, provenance, expected transitions/calls/rolls, permitted and forbidden effects, time, visibility and known-answer oracles in DES-036. Live UAT tests legal outcomes and grounding rather than exact wording; provider receipts without private prompt or secret exposure.

Out of scope: complete Expedition navigation and wandering scheduler, full Adventure generation/import, durable saves, permanent retainers, full pursuit/chase (existing DES-001.5.3), unrelated rule expansions. Mock external triggers and callers; continue the Combat roadmap separately.

## 8. Acceptance scenario matrix

**ID** | **Candidate test scenario and acceptance focus**  
---|---  
E01–02 | Positive wandering and fixed/random placed approach: approved generation, quantities, identities, combat handoff or peaceful exit.  
E03 | All four surprise combinations, awareness exemptions, legal noncombat opportunity, no reroll or double-spent opportunity.  
E04 | Every reaction band/follow-up route, modifiers, round spacing, fixed behaviour, player attack interruption.  
E05–06 | Uncertain group negotiates; accept/refuse/haggle, or parley fails/player attacks friendly group → combat.  
E07–08 | Grounded information/assistance, no hidden leak; companion joins, later roster includes them, lawful departure.  
E09–11 | Surrender returns to parley; combat closure and next encounter preserve HP, resources, time; re-entry retains dead/surviving occupants.  
E12–14 | Language barrier; evasion with explicit pursuit boundary; stale/duplicate/missing data and invalid proposals leave state consistent.  
  
## 9. Design packages and sequence

**Story** | **Scope / dependency**  
---|---  
[DES-020.1](https://airtable.com/appG1E9VVbXBS7ZB0/tbldKU3ktbKos3ZaQ/recgPELRUbgSXBwmG) | Lifecycle, interfaces and handoff; first, co-design with .2/.3/.5.  
[DES-020.2](https://airtable.com/appG1E9VVbXBS7ZB0/tbldKU3ktbKos3ZaQ/recFiEXoF6aVFalua) | Generation, geometry, awareness and surprise; parallel rule research.  
[DES-020.3](https://airtable.com/appG1E9VVbXBS7ZB0/tbldKU3ktbKos3ZaQ/recXsrlm3yJQXHG1H) | Reaction mechanics and disposition; parallel with .2.  
[DES-020.4](https://airtable.com/appG1E9VVbXBS7ZB0/tbldKU3ktbKos3ZaQ/recKq8UJuNYZZ4pM0) | LLM parley; depends on .1/.3/.5 interfaces and .2 context.  
[DES-020.5](https://airtable.com/appG1E9VVbXBS7ZB0/tbldKU3ktbKos3ZaQ/recY9fmPhfwLEdsSe) | Closure and continuity; co-design with .1/.4, extends DES-017.  
  
BON owns five design tickets (Sprint 5 backlog, P1). ALEK/owner reviews; COSTA/DAVOS Build stories allocated after design acceptance. Each design produces source citations, authority and interfaces, test oracle and downstream Build/UAT stories. Coordinate existing DES-016.8 dispatch profile (not a new duplicate), DES-002, DES-003/019, DES-017/018, DES-021/023 and DES-033/035/036/042. No estimates, iteration or capacity allocation yet.

### Open decisions for source review / owner approval

Table precedence and applicable default ranges; distance/surprise/reaction sequencing and special cases; surprise time and consumption; reaction modifiers and timing; knowledge/transaction bounds; noncombat closure time; treasure and resource scope; temporary companion authority/exit; multi-group interruptions and pursuit boundary. No implementation or release approved by this document.
