---
title: "AIDM - Mock Battleground and Combat State Fixtures"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-20T16:50:10Z"
updated: "2026-11-20T16:50:10Z"
---

> **Migration note (20 December 2026):** Imported from OneNote without changing its original approval status. Use Airtable for live Story status and accepted GitHub code/tests for implemented behaviour.

# AIDM - Mock Battleground and Combat State Fixtures

**Document:** AIDM-CMB-STATE-001 · **Design Story:** AIDM-DES-006.1 · **Version:** 0.3 — canonical 3v3 combat, shared CombatSide/Combatant, sourced modifiers · **Date:** 20 November 2026 · **Status:** ACCEPTED / COMPLETE — Project Owner signed off 20 November 2026 · **Actual Design Time:** 1.00 hour, owner-confirmed (historical 0.25h estimate retained) · **Parent:** DES-006 full combat state model remains open · **Existing Technical Build:** DES-006.2, COSTA, Sprint 2 Iteration 2.2, provisional 1.0h estimate at risk, NOT implemented. Normative §§10–11 supersede earlier simple/fixed-roster readings. Rules procedure/effects remain DES-001.1/.2. No campaign data changed.

## 1. Scope and source traceability

**Purpose:** Supply an entirely synthetic, reproducible **configured battleground and combat-state fixture** for two or more characters fighting at least two opponents over at least two sequential rounds. Support independently inspectable initial, intermediate and terminal snapshots; actor identity and side membership; safe per-actor access to context; stable turn/encounter IDs; validation of simple data and scripted state changes; and fixed dice data compatible with DES-005.1 v0.3. These types let the future deterministic combat controller and local human-driven DM/HTML prototype run the same starting encounter without creating a full geometry, Bookkeeper, persistence or rules engine now.

**Sources:** OneNote _AIDM — Combat Engine Requirements Specification_ ENC-02 to ENC-07, SEQ-01 to SEQ-07, MEM-01 to MEM-03, NFR-01, AC-01 to AC-08; approved _Sprint 2 — Finalized Plan v1.0 — Human-Driven Mentzer Combat_ (20 Nov), particularly Iteration 2.2's DES-006.2 prerequisite and 2.3's human-driven source-verified combat goal. DES-005.1 v0.3 supplies dice expression and individual die-identity provenance; DES-003 defines base rules plus house-rule precedence; DES-001.1 independently verifies the sequential Mentzer round procedure; DES-006/007/017 retain long-term authority/history; DES-010 later governs broader golden mechanics fixtures. **No Mentzer table number or turn phase is being inferred from this mock fixture.**

**Not delivered:** rules-compliant hit/damage/movement/line-of-sight/initiative/morale, LLM decisions, verified spells, geometry engine, pathfinding, SQL persistence, event-sourcing, cross-expedition Bookkeeper, free-form scene authoring, UI widget, real monster stats or a full encounter victory algorithm. This Design documents pure mock data and testing behaviour. No proprietary B1 adventure material or copied rule tables in GitHub fixtures.

## 2. Authoritative versus mock state

**Authority boundary:** AIDM Bookkeeper (DES-017) is the planned durable authority for character/world state. During DES-006.2's isolated test session, MockEncounterState is the _single writable in-memory copy for that test encounter_ , constructed from immutable FixtureDefinition. It never writes back to a real campaign or claims persisted truth. The future combat controller submits rules-approved effects through a validated application boundary; the mock mutation helper accepts only explicitly **scripted fixture-authorised effects**. Client/UI/DM must not mutate HP/equipment/positions directly. A future integration replaces mock in-memory authorisation with Bookkeeper's expected version and event semantics.

**Snapshots:** make immutable/copy-on-write serialisable snapshots of initial state and every scripted fixture transition, with encounter_id, round_index, synthetic checkpoint label, state_version, actor values, pending declared actions, fixed-roll cursor metadata where relevant and declared outcome. Never return a live mutable reference as a snapshot. During tests, validate the complete expected snapshot, not just HP totals.

## 3. Minimal typed contracts — proposed

**Type** | **Essential fields and validation**  
---|---  
**FixtureDefinition** | schema_version ('0.1'), unique fixture_id, synthetic session_id, encounter_id, rules_profile_ref, rules_verified=false, house_rule_overlay_refs separate, battleground, two sides, 2+ combatants, initial immutable actor values, ordered scripted intentions/effects, fixed roll inputs and expected_checkpoints. Include original/non-proprietary provenance.  
**Battleground** | location_id, spatial_mode=EXPLICIT_RELATIONS, nonempty named zones, each actor's zone_id, optional authored pairwise distance_ft, visibility=CLEAR/BLOCKED/UNKNOWN, terrain_tag and lighting descriptor. Distances/visibility are **given scene facts** not derived by Pythagoras, movement rates, terrain rules or line-of-sight simulation. If absent, represent UNKNOWN, never guess.  
**EncounterSide / Membership** | Unique side_id, label PARTY or OPPONENTS, member actor IDs. An actor has exactly one side; a monster group_id may be retained separately for later rulebook-prescribed **group** morale. No individual invented morale score or inferred roll trigger.  
**ActorState** | Unique stable actor_id, kind PLAYER/NPC/MONSTER, side_id, synthetic name/type, hp_max&gt;0, hp_current integer 0..hp_max, armor_class integer synthetic (not asserted Mentzer table), movement_profile_ref or nullable movement allowance with unit, position zone, status tags, equipment reference strings, action capability references, knowledge_scope or visibility metadata. Player class/level and monster type ID are optional source-labelled fields; do not invent verified derived values. State mutation is not triggered by a model narrative.  
**Round/PhaseCursor** | round_index positive integer for scripted fixture checkpoints, cursor_label like PRE_ROUND / AFTER_SCRIPTED_ROUND / TERMINAL_FIXTURE; pending_action_ids, last_approved_effect_id, state_version. Labels are TEST checkpoints **not** approved Mentzer phases. The real phase enumeration and ordering remain DES-001.1.  
**DeclaredAction** | Unique action_id, actor_id, original player/script text, optional target_id, proposal_type (e.g. ATTACK/MOVE/UNKNOWN), source=SCRIPTED_FIXTURE/HUMAN, validation_state (UNVALIDATED, REJECTED, FORWARDED). Do not accept proposal as successful resolution and do not silently normalise into mechanical effects.  
**ApprovedFixtureEffect** | Unique effect ID, fixture-scoped source=SCRIPTED_TEST, expected_state_version, optional originating action_id, one or more explicit actor state changes with before/after values and synthetic note. Only the test harness/mocked controller can call apply_scripted_effect. No dice-to-damage computation and no fake assertion that the book allowed a hit.  
**MockEncounterState** | start(fixture), snapshot(), record_proposal(...) (append pending only), apply_scripted_effect(effect) with optimistic version check and validation, advance_scripted_checkpoint(...), set_scripted_terminal(outcome) only from trusted fixture harness. No arbitrary public set_hp. On invalid action or effect, return a safe structured error without changing any fields/version.  
  
**Uniqueness:** session_id scopes one test run, encounter_id stable for this combat, actor_id immutable per actor instance, action_id unique per declared action, effect_id unique per accepted fixture effect. Avoid reusing a persistent character ID as a per-encounter instance ID: store a separate optional character reference. Use DES-033.1 request/correlation IDs **at component boundary only** ; do not copy its InternalRequest/InternalResult classes into every internal dataclass.

## 4. Mock battleground choice: explicit zones/relations, not an invented grid

**Deliberate scope choice:** use two simple, authored symbolic zones (near-entry and far-side) and optional relations. This yields a configured scene and stable positions in tests without assuming 5-ft squares, diagonal movement, reach, attack range, line of sight or terrain costs. For example distance_ft(near-entry,far-side)=20 may be a synthetic scene datum; **no movement, weapon-range or hit legality** may be derived from it until source rules and the relevant Geometry/Rules services approve an algorithm. If a caller needs a fact not supplied, reject/flag UNKNOWN rather than default to zero distance or unobstructed visibility. A pure fixture may demonstrate a synthetic scripted zone change with an explicit authorised effect, not claim the actor moved legally under Mentzer rules.

## 5. Player-safe versus authoritative views

Store **one complete private encounter state** with both party and opposition; expose intentionally reduced, safe read-only projections. view_for_player includes the player's known party details, visible opponent descriptions/identifiers and supplied public position facts, without hidden opponent HP, AC, special abilities, unrevealed statuses, group tactics or unseen zone references. view_for_controller is only available to trusted controller/harness. A caller-supplied label 'DM' or 'player' is not authorisation; a trusted caller provides the eligible projection. Every projected result must be a new object, not a reference to secret-containing full ActorState. Future knowledge scopes and discovered-fact registry are separately specified in DES-015/016/033/017.

## 6. Required synthetic golden fixture — two-round WIN case

**Fixture ID:** synthetic-encounter-two-round-win-v1; schema 0.1; only fictional encounter facts. Two test-only player members and two synthetic monsters, with IDs below. **Numbers are deliberately invented fixture data** , not transcribed Mentzer monster or player-rule values. Dice fixed queue may be stored separately (e.g. \[14, 4, 12, 5\] as illustrative data) and associated to the fixture by DES-005.1, but do **not** interpret those faces as a successful attack or damage in this Story. Scripted HP changes are independent verification of state plumbing and snapshots.

**Actor ID / side** | **Initial HP** | **After round 1** | **After round 2** | **Zone**  
---|---|---|---|---  
pc-alpha / party | 7/7 | 7/7 | 4/7 | near-entry  
pc-beta / party | 6/6 | 5/6 | 5/6 | near-entry  
mob-1 / opponents (group G) | 3/3 | 1/3 | 0/3 | far-side  
mob-2 / opponents (group G) | 4/4 | 4/4 | 0/4 | far-side  
  
**State transitions:** checkpoint initial state_version=0, round_index=1, outcome=ONGOING; apply trusted scripted fixture effect batch for round 1, update HP exactly to \[7,5,1,4\], state_version=1 and set round_index=2; apply trusted scripted fixture effect batch for round 2, HP \[4,5,0,0\], state_version=2, outcome=PARTY_VICTORY, terminal=true. All accepted effects carry fixture source SCRIPTED_TEST and unique effect IDs; each snapshot is immutable. **Outcome is an expected fixture assertion supplied by the test** , not combat-engine rules inference. No bonus, wound, morale or initiative rule is claimed.

**Independent LOSS branch:** separate synthetic fixture synthetic-encounter-two-round-loss-v1 starts with same actors but a different controlled sequence: after round 1 party HP \[3,2\], monsters unchanged \[3,4\]; after round 2 party HP \[0,0\], monsters unchanged; explicitly scripted PARTY_DEFEAT. Do not hardwire 'HP zero means victory/defeat' as universal game law. These are test outcomes for state presentation; official terminal conditions and surrender/fleeing are future DES-001/002/006 rules.

## 7. Negative cases and invariants

Reject: duplicate actor or side ID; actor not in any side or in multiple sides; unknown target or wrong actor ID; malformed / negative or above-maximum HP; missing required AC/equipment reference for a _fixture 's declared supported operation_ rather than guessing; unknown zone; invalid/spurious movement claim; unsupported monster special power silently interpreted as normal attack; inconsistent rules_profile_ref/house overlays; stale expected_state_version; repeated approved effect_id; direct UI/player role state mutation attempt; unauthorised private-view request. Failed validation must leave snapshot/state_version and fixed roll cursor unchanged; only the mock controller can advance the state. A proposal rejected by validation is recorded separately as diagnostic data, not as an approved combat effect. Do not duplicate DES-007 real event store or retry/idempotency mechanisms.

## 8. Exact developer test oracles — F01 to F12

**Test** | **Input** | **Expected**  
---|---|---  
F01 load fixture | Valid synthetic encounter with two party and two monster actors in two named zones | Validated, distinct IDs; starting snapshot matches 7/6/3/4 HP; mode=EXPLICIT_RELATIONS, rules_verified=false, no DB/network  
F02 initial isolation | Two instances from same immutable FixtureDefinition, two different session_ids | Deep-independent mutable copies, identical initial state but mutation of one does not affect other  
F03 fixed round-one step | Scripted trusted effect expected_version=0 applies round-one changes | Exactly \[7,5,1,4\], version=1, checkpoint round_index=2; initial snapshot remains 7/6/3/4  
F04 two-round victory | Second effect expected_version=1 and outcome PARTY_VICTORY | Exactly \[4,5,0,0\], version=2, terminal=true, outcome scripted; results reproducible from same start fixture  
F05 two-round loss branch | Separate LOSS fixture, two approved scripted rounds | Final party HP \[0,0\], monsters \[3,4\], terminal PARTY_DEFEAT; no mechanics asserted  
F06 rejected actor/action | Unknown actor, foreign target ID, out-of-phase/unvalidated proposal, or action from a nonmember | Safe error/REJECTED; no approved effects, no version increment or HP changes  
F07 stale or duplicate update | Wrong expected_version, repeated effect_id | Fail without changing state or producing second effect  
F08 invalid HP/IDs | hp -1, hp_current above hp_max, duplicate actor ID, absent side or missing zone | Fixture reject before session starts or before effect; exact prior snapshot preserved  
F09 visibility/secret boundary | Request player-safe view with opponent AC and HP and hidden trait in authoritative state | Player-safe projection contains NO undiscovered HP/AC/hidden trait, while trusted controller receives accurate complete state  
F10 distance UNKNOWN policy | Only zone relation near-entry to far-side known; request unsupplied zone/range/LOS fact | UNKNOWN/unsupported, never assume line of sight, reach, adjacency or legal attack  
F11 dice provenance seam | Attach synthetic 005.1 fixed result with ordered faces, optional die_ids, request/correlation to fixture's test action | Record association for later integration without interpreting die as hit/damage, using new RNG or claiming persistent Bookkeeper event  
F12 snapshots/safety/restart | Serialise each approved snapshot, load/recreate initial session and rerun same trusted scripted effect order | Identical state progression and final outcome, snapshots immutable, no real LLM/rules/SQL/Geometry required  
  
## 9. Developer Build boundary and release evidence

**Existing child only:** DES-006.2, Technical Build, in Sprint 2 Iteration 2.2, provisional COSTA, estimated TOTAL 1.00h. Update **that same Airtable record** ; do not create a duplicate child. First Build implements only a small typed fixture loader and in-memory encounter state module, scripted effect application, safe projection and initial/two-round/final snapshots, with tests F01–F12 and minimal documentation. This does not include the full rules controller DES-001.2 (scheduled Iteration 2.3) or client/UI integration DES-025.2, and does not mean the 1-hour estimate is guaranteed. Avoid web/UI, DB, unverified movement/initiative/hit/morale or extra package scaffolding. Reuse DES-033.1 request/correlation only at actual component boundaries, and DES-005.2's synthetic rolls when available. If the time estimate proves insufficient, ALEK/Owner replan the 20-hour capacity and scope transparently before implementation.

**Developer explanation:** Before code COSTA demonstrates the proposed file(s), type names, data authority/visibility boundary, exact win/loss fixtures and test outputs to the Owner in plain English; after code records full SHA/PR, reproducible python -m aidm.test_runner report ID, counts, line coverage, code walkthrough and limitations in Airtable Release Notes. Technical developer TEST → Complete assigned ALEK (no BON Functional UAT for this isolated mock state). The owner supplies actual working hours before completion. DES-006.1 itself is Design only and awaits owner review/actual time before closure.

**Design choices pending later source verification:** official Mentzer sequence, move costs, physical distance/range/reach/LOS, surprise, group morale conditions, class-derived attack/save values, monster attacks and terminal results. We deliberately model these as data references/TBC and do not turn unknowns into invented mechanics. All fixtures contain original synthetic data appropriate for a public test repository.

**Change record:** 2026-11-20 — BON — initial detailed mock battleground and state Design: two authored symbolic zones, safe authoritative/player projections, two+ actor groups, 2-round scripted victory and defeat fixtures, immutable snapshots and version checks, 12 exact tests, constrained DES-006.2 implementation scope and explicit rules/geometry deferrals.

## 10. Normative extensible aggregate model — owner review correction (20 November 2026)

**Decision:** The two-zone, 2-party/2-monster mock is merely ONE test fixture, never the core schema's upper bound or data architecture. Section 3 initially listed flattened fields for convenience but did not explicitly identify the structured, extensible party/battleground/counterparty aggregates. This section clarifies and **supersedes any reading of §§3–8 that implies a fixed 2×2 structure, flat actor-list design or battleground composed of just two zones.** All Build acceptance must implement these minimal aggregate boundaries now, without prematurely building persistence, geometry or rule logic.

### 10.1 Domain aggregate graph

￼EncounterDefinition￼ encounter_id, session_id, rules_profile_ref, house_rule_overlay_refs￼ party: EncounterParty￼ party_id, members: tuple\[PlayerCombatant, ...\]￼ encounter_actor_id, character_ref, combat_snapshot￼ opposing_forces: tuple\[OpposingForce, ...\]￼ force_id, groups: tuple\[MonsterGroup, ...\]￼ group_id, monsters: tuple\[MonsterCombatant, ...\]￼ encounter_actor_id, monster_definition_ref, combat_snapshot￼ battleground: BattlegroundDefinition￼ area: AreaRef / AreaDescriptor￼ initial_placements: tuple\[ActorPlacement, ...\]￼ spatial_model: EXPLICIT_RELATIONS (first fixture), future variants￼ fixture_provenance: synthetic / unverified￼￼MockEncounterState￼ definition_ref, state_version￼ actors_by_id: encounter-specific mutable ActorCombatState￼ placements_by_actor_id: mutable placement state￼ round_cursor, pending_actions, scripted_effects, outcome￼ immutable_snapshot() -&gt; EncounterSnapshot￼ 

**Names are conceptual:** COSTA should choose concise, idiomatic Python dataclasses or equivalent, not hardcode this textual tree into long specialised class hierarchies. EncounterParty, OpposingForce and BattlegroundDefinition are **real domain container types** , not bare lists with implicit meanings. The fixture supplies those types with synthetic member instances. Typed references, composition and unique stable identifiers are more important than inheritance. A common Combatant protocol or shared value type can avoid duplicated combat fields; do not insist on heavyweight Player(Combatant)/Monster(Combatant) inheritance if simple typed composition covers the same contract.

### 10.2 Distinguish persistent entities, encounter instances and combat values

**Concept** | **Meaning / boundary**  
---|---  
**PlayerCharacter** (future persistent character object) | Bookkeeper/campaign-owned character with identity, class, inventory, spell state, progression and potentially appearance. It is **referenced** by a PlayerCombatant in an encounter, not constructed or persisted by DES-006.2.  
**EncounterParty** | An **arbitrary-sized roster** of player-character combatant instances for this encounter, each with unique encounter_actor_id and stable character_ref. Party may have 1, 3, 6 or more; 2 is the golden fixture only.  
**MonsterDefinition** (future reusable creature type) | Rules/profile-owned species/type statistics and abilities. Combat never mutates this template; MonsterCombatant is a fresh instance with own HP, status and encounter_actor_id. Multiple monsters can refer to one definition while staying distinct.  
**OpposingForce** / **MonsterGroup** | One or more enemy groups, containing any number of monster instances, with group identity distinct from individual monster ID and from entire opposing side. Supports future neutral/allied NPCs, multiple opposing sides, separate group morale checks **only when actual rules require them**. Initial fixture has one force/one group/two monster instances.  
**BattlegroundDefinition** | References an AreaRef or future area object and owns initial_placements keyed by encounter_actor_id (not indexes in party/monster lists). Future richer Area, map, terrain, geometry, dimensions, obstacles, lighting and navigation attach here without changing the party or opponent schema.  
**ActorPlacement** | encounter_actor_id, typed PositionRef (for now a named zone; future grid, continuous coordinate or theatre-of-mind position), optional known orientation/elevation. One actor has one placement per state version; all refs must point to actors in party or opponent groups. **Do not duplicate mutable position as unrelated data on both actor and battleground.**  
**EncounterDefinition** | Immutable encounter setup joining the party, one or more opposing forces, battleground, rules/profile references and starting snapshots; general case permits varied counts and area configurations.  
**MockEncounterState** | Mutable **per-encounter** state with validated, versioned actor HP/status and placement changes, round cursor, proposals and fixture-only effects. Ultimately replaced or backed by authoritative Bookkeeper integration, not a second durable authority.  
  
### 10.3 Explicit relationship and referential integrity constraints

  - All encounter actors have distinct encounter_actor_id across party and ALL opposing forces/groups; references to persistent characters and monster definitions use separate character_ref/monster_definition_ref.
  - **Membership:** each encounter actor belongs to exactly one encounter group/side initially; opponent grouping is separate from side membership, so group morale mechanics can be handled later without conflating a monster with a group.
  - **Placement:** each actor has one and only one initial ActorPlacement in the battleground, no orphan placements, no unknown actor IDs, and its PositionRef must use the currently supported spatial model/area. Multiple actors MAY share a zone when that abstraction permits it; exact occupancy/collision rules are deferred.
  - **Counts:** the schema imposes no 2-player/2-monster limit; tests must include a different roster shape and multiple monster groups. Appropriate engineering upper bounds may be added later for safe resource use but do not masquerade as game rules.
  - **Isolation:** two instances of the same MonsterDefinition each have distinct mutable instance HP/status; an encounter must not change the source MonsterDefinition or persistent PlayerCharacter itself. Different encounter sessions instantiated from the same immutable definition must not share mutable actor/placement state.
  - **Projection:** player-facing read-only view iterates the aggregate with permissions applied to each actor/placement/fact; adding additional opponents/hidden area features must not leak secrets due to a generic dataclass serializer.
  - **Snapshots:** include IDs, member roster, area/location reference, actor placements, actor combat state and version; replay supports multiple actor counts and preserves groups/positions.



### 10.4 The first implementation can remain small

**DES-006.2 must establish minimum structural types now:** EncounterParty and typed party members (with external character refs), OpposingForce/MonsterGroup and monster instances (with external definition refs), BattlegroundDefinition/AreaRef/ActorPlacement, EncounterDefinition and MockEncounterState. Use small frozen dataclasses and tuples for immutable definitions where suitable; store mutable HP/position in the state object. The synthetic fixtures continue to be 2×2 for F01–F12, but COSTA must demonstrate a different-sized roster/area grouping without changing class definitions. No monolithic flat dictionary of unrelated records as the only public contract, no hard-coded party slots, and no duplicated positional truth.

**Still deferred:** real PlayerCharacter persistence, inventory/spells/skills, reusable MonsterDefinition rules tables, deep Area map/geometry implementation, full Bookkeeper integration, real combat mechanics, multi-party diplomacy and general encounter creation UI. Placeholders/references are deliberate seam design, not a claim those classes already exist.

### 10.5 Added developer test oracles F13–F17

**Test** | **Input** | **Expected outcome**  
---|---|---  
F13 — Variable roster | 3 player combatant instances, 4 monster instances across 2 groups in a 3-zone AreaRef | All loaded by the same typed constructors, with no changes to schema/class shape or assumptions about member counts  
F14 — Independent monster instances | Two distinct monsters reference the same synthetic MonsterDefinition key | They retain different encounter_actor_id, HP/status and placement; effects on one do not mutate the other or their definition ref  
F15 — Placement referential integrity | Duplicate placement for one actor, orphan placement actor ID, missing placement, nonexistent zone | Each fails validation before mutating a running state; legitimate multiple actors in one zone permitted under EXPLICIT_RELATIONS mode  
F16 — Multi-group ownership | Two monster groups, two player side instances with distinct stable IDs | Correct per-group/side membership retained in snapshots and safe player view; no individual morale checks or implied hostility mechanics  
F17 — Data-model seam for future area type | AreaRef with one named-zone position and a future spatial model marker/placeholder | Current EXPLICIT_RELATIONS fixture works; unsupported model explicitly rejected as NOT_IMPLEMENTED, not silently coerced to a zone or fabricated distance. PositionRef/AreaRef contract documents where future geometry attaches.  
  
**Schedule/estimate note:** This changes the structure of the already-planned DES-006.2 first Build, **not** its deliverable category. Retain COSTA/P1/Sprint2/Iteration2.2/1.0h as CURRENT planning fields but explicitly flag the estimate as **at risk**. ALEK/Owner must review any increased time before COSTA implements a larger footprint. Avoid adding unrelated functionality to hide cost. No new Build Story created solely for class-boundary clarification.

**Decision record:** 2026-11-20 — Owner asked whether the simplistic mock design could eventually support party:\[player,player,...\], battleground:\[area,placements,...\] and counterparty:\[monster1,monster2,...\]. BON clarified the missing architecture, separated persistent models from encounter instances, and specified proper composite container types before accepting DES-006.1. This §10 supersedes flat/fixed-roster readings in previous sections. v0.2 remains pending owner acceptance.

## 11. Canonical 3-v-3 encounter, unified sides and rule-modifier inputs (Owner change 20 November 2026)

**Scope correction:** The canonical next combat integration encounter is **Alho, Evro and Sho-Rembo versus three distinct orcs** , all equipped for melee. The earlier 2-player/2-monster example is retained as a basic mock regression only. **Party and Counterparty are the SAME****CombatSide****type** , not separate classes; all six members share a common Combatant interface. Species/class/rules source, equipment and control policy are data. This §11 supersedes §10's suggestive distinct PlayerCombatant/MonsterCombatant class hierarchy, though typed identities and external definition references still apply.

### 11.1 Aggregate classes and decisions

￼EncounterDefinition￼ encounter_id, session_id, rules_profile_ref, house_rule_overlays￼ sides: tuple\[CombatSide, ...\] \# two in this encounter, extensible￼ battleground: BattlegroundDefinition(area_ref, initial_placements)￼￼CombatSide￼ side_id, label, members: tuple\[Combatant, ...\], group_refs￼ default_controller_ref￼￼Combatant￼ encounter_actor_id, display_name, source_ref￼ origin: CHARACTER|CREATURE|NPC￼ class_level_ref | monster_hd_ref | save_profile_ref￼ control_endpoint: HUMAN|AGENT|SCRIPTED￼ ability_scores (optional), hp_current/max, conditions￼ equipped_items/slots, attack_profiles, special_action_refs￼ movement_profile_ref, group_id, side_id, validation/provenance￼￼MockEncounterState￼ versioned current HP, conditions, placements, action intents,￼ rules_phase_cursor, fixture-authorised effects, snapshots￼ 

**Common footprint, distinct rule lookups:** Both party and orcs use the same CombatSide and Combatant contracts, with independent per-actor control (a retainer on the player side can be agent-controlled). Characters may use class/level hit and save tables; monsters may use HD and monster save category; rules engine decides from rule-profile metadata, not an Orc-specific switch. A MonsterDefinition may be shared by many Combatant instances while each has independent HP/status. **Control never grants write authority** to the DM/agent; state changes follow validated controller/Bookkeeper interfaces.

### 11.2 Party: source data, scenario overrides and equipment

**Source:** uploaded owner 18-Oct-2026 character records and 12-Nov-2026 B1 Expedition 14 opening roster. Imported scores are **Alho STR12, Evro STR16, Sho STR9** ; HP **Alho 8/8, Evro 8/8, Sho 9/9**. The user specifies **Evro STR18** for the test: record explicit ScenarioOverride(Evro.strength, source=16, effective=18, owner_directive_date=2026-11-20) without modifying the persisted character sheet. The user's 'Avro' is interpreted as Evro. Alho/Evro Human Fighter 1, Sho-Rembo **Halfling 1** (not Fighter 1). Evro is a Retainer in the uploaded expedition roster; default control AGENT, with trusted human override; Alho and Sho HUMAN.

**Actor** | **Scenario melee weapon** | **HP / Strength** | **Defence / unresolved fields**  
---|---|---|---  
alho | Flail | 8/8 · STR12 | Current equipped armour/AC UNKNOWN. Sheet BaseAC9 is unarmoured base, not confirmed equipment. Flail damage NOT in verified 1983 Basic weapon table: require explicit approved house-rule profile, no invented value.  
evro | Longsword (normal sword candidate 1d8) | 8/8 · source STR16, scenario STR18 | Backstory mentions plate and ordinary shield after trading magic shield; provisional equipped scenario plate AC3 minus shield1 = AC2, validate equipped loadout.  
sho-rembo | Handaxe (1d6) | 9/9 · STR9 | Backstory names plate mail and enchanted +1 shield. Provisional plate AC3 - ordinary shield benefit1 - magic enhancement1 = AC1, if equipped; distinguish this from BaseAC9 and do not double-count.  
  
**Always preserve provenance:** character records vs encounter-selected weapon vs narrative inventory vs owner scenario override vs verified rules profile must remain distinct. If the official game-state field is unresolved, use NOT_PROVIDED and block official mechanics; an explicit synthetic fixture-only value may be used for a structural test but must never masquerade as the owner's actual campaign item or a verified Mentzer weapon.

### 11.3 Orc definition and 3 instance records (OWNER-provided stats)

Shared MonsterDefinition('owner.orc.2026-11-20') attributes: AC 6; HD 1; \#AT 1; damage 1d6 or by weapon; movement 90' (30'); Save F1; ML 8; user-selected short sword (1d6 by 1983 Basic variable weapon table). One group orc-group-01, with ML8 stored for applicable group rule checks, not 3 invented independent morale checks. **Do not use the unfinished B1 adventure module as a monster source.**

**Instance** | **HP** | **Equipped weapon** | **Controller**  
---|---|---|---  
orc-01 | 6/6 | short sword (1d6) | AGENT, scripted fake in tests  
orc-02 | 4/4 | short sword (1d6) | AGENT, scripted fake in tests  
orc-03 | 3/3 | short sword (1d6) | AGENT, scripted fake in tests  
  
All six Combatants have unique encounter actor IDs, one CombatSide each and one authored ActorPlacement per actor in AreaRef='synthetic-melee-arena'. Initial positioning establishes an explicit fixture-authorised central-melee engagement relation for pairs, avoiding premature geometry/diagonal/reach rules. A generic AttackProfile plus SpecialActionRef later permits natural attacks, multiple attacks and special conditions without hardcoding creature species in the combat engine.

### 11.4 Combat modifiers are rules-derived, auditable contributions

**Separation:** Actor objects store unmodified ability values, equipped item instances, conditions and source refs; deterministic Rules service evaluates which modifiers apply to the current action. ModifierContribution records source_id, type (ABILITY / ITEM / MAGIC / CONDITION / SITUATION / HOUSE_RULE), affected operation (MELEE_TO_HIT / MELEE_DAMAGE / ARMOR_CLASS / SAVE etc), signed value, rule ID, relevant state version and whether applied. A modifier is counted exactly once, in a defined order; no class-specific hardcoding of Evro's Strength or Sho's shield into final stat fields.

**Concrete numeric checks sourced to 1983 Mentzer:** Strength 9–12 contributes 0 to ordinary melee hit/damage; STR16–17 gives +2; STR18 gives +3. Therefore Evro's source STR16 would give +2, but owner scenario STR18 gives +3 to appropriate melee attack and successful damage. Sho's magic +1 shield reduces descending AC by an additional 1 beyond the ordinary shield's -1 when equipped (plate3 -&gt; AC1). Normal longsword is 1d8, handaxe/short sword 1d6 under variable-weapon option; Alho flail profile is UNRESOLVED pending separately approved house rule. No modifier effects may be stored twice or applied to unrelated rolls.

**Future action path (DES-001.2, NOT DES-006.2):** validate attacker/target/equipped weapon and rules; choose correct class-level or monster-HD hit table; derive defender effective AC from armour, shield, magic and conditions; gather transparent hit modifiers; draw d20 once; if hit draw weapon damage and apply valid damage modifiers exactly once; validate HP change; commit through authoritative mutation and event log. Log individual die IDs, face values and roll source, all contribution provenance and pre/post state. No damage on miss unless a verified rule requires it.

### 11.5 Mentzer 1983 verified sequence and deferred P3 phases

**Rule source:** 1983 _D &D Basic Players Manual_, Combat Sequence Table p. 36 and order/combat discussion p. 58. Surprise is an encounter-start concern. Each round A) side initiative d6; B) winning side: (1) applicable monster/NPC morale, (2) movement/defensive manoeuvres, (3) missile target/hit/damage, (4) magic target/saves/effects, (5) melee target/hit/damage; C) losing side repeats these; D) DM addresses retreat, surrender and special outcomes. Initiative tie is **simultaneous** , not an arbitrary winner. These are source-backed high-level phases; detailed action timing, exceptions and golden rules reference matrix remain DES-001.1.

**Owner 's melee-first slice:** Use real source-verified side initiative and legal melee (when the weapon/loadout is resolved); stationarily authored melee placement; visit and log the Movement, Missile, Magic and Morale phases with explicit SKIPPED_BY_SCENARIO, NOT_DUE or DEFERRED_UNIMPLEMENTED reason. Do not describe a due but unimplemented morale check as 'passed', and do not invent an initiative tie resolution. Treat unsupported scenarios as a safe halt if needed. Retain all phase enum members in the controller and chronological journal. The **finalized Sprint 2 v1.0 previously demanded complete applicable Mentzer combat procedures** ; this owner's changed scope must be rebaselined visibly by ALEK before claiming 2.3 full-procedure acceptance.

**P3 Sprint 2 stretch candidate Design Stories, no hours committed:** AIDM-DES-001.3 ranged/missile; 001.4 spells; 001.5 group morale/retreat; 001.6 polearm/two-handed weapon rules; 001.7 general monster special attacks and later owner-approved B1 monster catalogue. These are separate future source-verified designs to avoid inflating the current 20-hour Sprint capacity; no protected B1 scenario spoilers ingested.

### 11.6 Exact tests and scope partition

**DES-006.2 FIRST state-only Build — F18–F23:** F18: same CombatSide and Combatant class models party and orcs with independent HUMAN/AGENT endpoints; F19: import 3 real character records HP8/8/9 and class Fighter/Fighter/Halfling with source STR16 and fixture override STR18 (without mutating source); F20: 3 orc instances HP6/4/3 with single shared Orc definition; F21: weapons, shield, provisional armour and unresolved Alho profile retained distinctly; F22: source/effective modifier input fields with no calculated double apply; F23: 6 valid placements and stable state versions, extendible membership/area shape. Previous F01–F17 remain useful structural regression fixtures, but 3×3 is canonical integration fixture. COSTA/Technical 006.2 existing Sprint2 Iteration2.2 1h estimate at HIGH risk; request ALEK replan before unapproved work.

**DES-001.2 deterministic RULES/PHASE Build — R01–R06:** R01 Strength 18 -&gt; +3, STR16 -&gt; +2 comparison for eligible hit and damage, zero for STR9/12; R02 equipped plate+magic shield yields Sho AC1 and ordinary shield yields Evro provisional AC2 without duplicate effects; R03 source-verified sword, handaxe and orc shortsword attacks use correct hit tables/weapon damage, with misses not generating damage; R04 unsupported flail blocked until approved house-rule; R05 initiative side order and tie safe behaviour; R06 ordered phase audit trail for both sides showing skipped/mocked/rules-completed accurately, no invalid automatic morale/spells/retreat and no leaked monster hidden data. Results require independent source-cited approved combat tables before claims of full Mentzer compliance.

**Administrative status:** DES-006.1 still In Progress pending owner review and actual hours. DES-006.2 and DES-001.2 are already-created separate Builds, not yet implemented. No B1 module content opened, no user's canonical character STR/gear changed, no new combat engine executed.

**Change record:** 2026-11-20 BON — owner 3vs3 orcs request, unified CombatSide footprint, source/provenance conflict, STR/shield modifier seam, verified phase skeleton and P3 phase extensions incorporated.

### 11.9 Complete imported ability-score snapshot (source preservation, not combat recalculation)

The owner-supplied character TSV dated 18 October 2026 contains these six ability scores. The separate expedition roster dated 12 November 2026 supplies level 1 and latest HP/XP/role. All scores below are source imports, before the encounter override. Character XP does not affect this test's HP or level unless the campaign-authoritative character service has separately approved advancement; do not recompute/overwrite historical XP or HP. In a real application, the fixture should point to immutable character version/reference rather than copy biographical backstories into round logs.

**Character** | **Race / class** | **STR** | **INT** | **WIS** | **CON** | **DEX** | **CHA** | **E14 opening HP / banked XP** | **E14 role**  
---|---|---|---|---|---|---|---|---|---  
Alho | Human / Fighter | 12 | 10 | 9 | 11 | 12 | 12 | 8/8 · 118 | PlayerCharacter  
Evro | Human / Fighter | 16 source; 18 scenario-only | 9 | 16 | 12 | 11 | 9 | 8/8 · 66 | Retainer  
Sho-Rembo | Halfling / Halfling | 9 | 11 | 9 | 18 | 9 | 15 | 9/9 · 1033 | PlayerCharacter  
  
**Import policy:** keep actual equipped item inventory separate from biographies; no assumption that BaseAC9 equals final AC. Use the E14 opening HP as the encounter start only when owner selects this source version; no new XP awarded by mock fixture. Evro's STR18 remains a visibly overridden fixture value, not a correction to uploaded STR16. This table is owner-controlled source data, not copy of protected B1 adventure material.

## 12. Post-acceptance owner house-rule addition — Alho flail 1d6 (20 November 2026)

**Owner-approved house-rule:** HR-WEAPON-FLAIL-001 (overlay v1.0): flail base melee damage **1d6** for the configured Mentzer Basic + owner house-rules profile. This resolves the unresolved DAMAGE PROFILE of Alho's flail in canonical 3v3. It is not claimed to be a verified 1983 Basic weapon-table entry. No additional flail special mechanics were approved.

**Design effect:** retain Alho's encounter equipment reference (flail) and STR12 unchanged; the deterministic combat RulesEngine in DES-001.2 finds damage die 1d6 in the approved rules overlay and uses the DiceRoller's unmodified raw face. No ability/weapon effects are to be computed by structural MockEncounterState. The profile must supply provenance and explicit version. With a source-verified hit and raw damage d6=4, Alho normal STR12 bonus is zero, so result is 4 damage absent other validated adjustments; if missed, no damage die and no HP delta. Without the overlay, still report unsupported rather than silently invent.

**Administrative boundary:** This is a post-approval addendum to accepted DESIGN DES-006.1; the already completed BUILD DES-006.2 and its prior test receipts are unchanged. Any additional fixture-code work needs a scheduled Build change; no retroactive claim of implementation. DES-001.2 is the intended initial implementation consumer.

## 15. Future Spellcasting Fixture — Ralt (AIDM-DES-001.4) — Owner Data, 21 Nov 2026

**Purpose:** Preserve an actual B1 expedition player-character participation record for future spell-phase design/testing. This is a **separate candidate caster fixture** , NOT an alteration to the accepted baseline Alho/Evro/Sho vs three orcs 3v3 combat fixture, nor a claim that spellcasting has been implemented. Design 001.4 awaits planning/admission to an Iteration.

### Supplied expedition participation row (values preserved)

**RecordDate** | 2026-11-12 | **CharacterName** | Ralt  
---|---|---|---  
**AdventureCode** | B1 | **ExpeditionNumber** | 14  
**Active** | 1 | **CharacterAdventureRecordDate** | 2026-10-18  
**ExpeditionRecordDate** | 2026-11-12 | **ParticipationRole** | PlayerCharacter  
**ParticipationStatus** | Joined | **StartHP** | 4  
**EndHP** | NULL (unrecorded) | **StartXP** | 1231  
**MonsterXP** | NULL | **TreasureXP** | NULL  
**OtherXP** | NULL | **PrimeRequisiteBonusXP** | NULL  
**EndXP** | NULL | **TreasureShareCopper** | NULL  
  
**NotesMarkdown (owner verbatim):** E14 opening: full 4/4 HP; banked XP carried from E13: 1231. No E14 monster/treasure/other/PR/total XP awarded yet. No separate cash allocation or payout.

**Separate owner declaration:** Ralt is a **Magic-User** with **Magic Missile** spell. The class and spell are not fields in the participation record; retain as owner-supplied profile/spell-knowledge facts, not inferred from XP.

### DES-001.4 design implications / unresolved setup

Keep source row start-of-E14 only, do not overwrite EndHP/EndXP or fill XP/cash NULLs with zero. No character level, INT, equipment, armor class, spellbook, memorized/prepared spell, available slots or whether Magic Missile has already been cast is supplied. Do not infer level from 1231 XP or spell-cast eligibility without the rules and full character sheet. Spell timing, target selection, hit/damage (if any), saving throws (if any), resource consumption and journal must be independently verified from Mentzer Basic / approved house-rule overlay during 001.4 design and spelled out in tests; do not invent those specifics now. Use a dedicated spell-capable scenario with stable character reference and mock/provider provenance, not a silent change to completed 3v3 fixture. Bookkeeper/event persistence and database remain future work.

## 16. Owner Ranged Fixture Directions — DES-001.3 (21 November 2026)

Owner specifies **Sho-Rembo has a shortbow** , and **Ralt (Magic-User) can throw a dagger**. These are fixture facts for future missile test cases, NOT evidence that the existing 3v3 regression suite already handles ranged combat. Sho's existing handaxe, plate and magic shield remain present in original melee baseline. Whether a shortbow is currently readied, whether shield protection applies while using it, weapon-switch costs, throwing legality and damage/range tables need 1983 Mentzer source verification and equipment-state tests. No invented simultaneous weapon actions.

**New isolated fixture:** extend party only in a separate fixture (e.g., 4 party vs original orcs) to include Ralt Magic-User from B1 Expedition 14 with owner-provided opening HP 4/4 and StartXP 1231; exact level, ability scores (especially DEX), AC, dagger quantity/availability and inventory linkage are not supplied; label any synthetic testing substitutes. Magic Missile is separately owner-provided for DES-001.4 spell phase. Do not infer that Ralt has a prepared casting slot or can throw dagger and cast in same round. Keep all original 3v3 fixture IDs and test oracles unchanged.

**Missile dependencies:** Existing weapons are configured mock equipment/attack profiles, not persistent inventory. DES-001.3 implements source-backed missile phase and modifiers with injected explicit range/LOS/cover scene facts (UNKNOWN blocks) and mock session-local ammunition checks, but no authoritative Bookkeeper or real geometric derivation. New unprioritized Project Backlog Design children **AIDM-DES-017.1** will specify Bookkeeper ammunition balance and atomic consumption, and **AIDM-DES-018.1** will specify Geometry-backed ranged distances, LOS and cover. Parent DES-017 and DES-018 remain intact. Parent DES-010 must add scenario/golden test coverage. No new Build, iteration or owner time is implied.

Working design in OneNote: AIDM — Missile Phase Design — DES-001.3 v0.1 (Working).
