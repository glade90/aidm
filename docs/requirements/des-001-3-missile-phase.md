---
title: "AIDM — Missile Phase Design — DES-001.3 v0.1 (Working)"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-21T01:52:48Z"
updated: "2026-11-21T01:52:48Z"
---

> **Migration note (20 December 2026):** Imported from OneNote without changing its original approval status. Use Airtable for live Story status and accepted GitHub code/tests for implemented behaviour.

# AIDM — Missile Phase Design — DES-001.3 v0.1 (Working)

**Golden Braid / AIDM / BON | 21 November 2026 | Status: WORKING DESIGN; not yet owner accepted, funded or implemented.**

## 1. Decision and scope (owner direction)

Implement the 1983 Mentzer Basic **missile-phase sequence and source-verified mechanical modifiers** using configured weapon/character profiles and injected deterministic test facts. Do **not** wait for full Bookkeeper (AIDM-DES-017) or Geometry (AIDM-DES-018). Avoid local duplicate persistent world/inventory/geometry authorities. Base rule profiles and house-rule overlays remain distinct. Maintain existing Combat controller's chronological side initiative and phases: morale (if due) → movement → missile → magic → melee for first side, then second side. Whether a combatant can combine or switch particular actions is rule-dependent and must be source-cited, not assumed.

## 2. Weapon and character fixture additions

**Actor** | **Owner-specified weapon** | **Fixture provenance / safeguards**  
---|---|---  
Sho-Rembo (Halfling) | Shortbow | In addition to existing handaxe/shield fixture; do not assume shortbow in-hand, shield protection or weapon switching timing while bow is used. Validate class permissibility and resolved equipment state under rule profile.  
Ralt (Magic-User) | Thrown dagger | Owner-specified future missile test, in new extended encounter fixture. B1 Expedition 14 opening 4/4 HP, 1231 XP, player character, joined. Owner separately identifies Magic Missile for DES-001.4; does not imply prepared spell or a free cast-and-throw in same round. Level, DEX, AC, exact dagger quantity and casting slots not supplied; mark unknown or use clearly tagged synthetic test-only inputs, not invented campaign facts.  
  
The accepted Alho/Evro/Sho vs three orcs 3v3 fixture and its regression receipts remain immutable. Add a **separate** variant (e.g. extended 4-party synthetic 4v3 or 4v4), tagging each owner-supplied fact versus synthetic test value; do not silently insert Ralt into existing snapshots.

## 3. Immediate and future capabilities

**Capability** | **DES-001.3 slice** | **Deferred story**  
---|---|---  
Ordered missile phase, who may act, selection and validation, deterministic hit/damage/modifiers, weapon/range bands | Implement after source verification; record raw dice, adjustments, rule references, effect/HP/journal and both-side sequence | Design approved Build child to be raised and estimated after DES-001.3 sign-off  
Weapon definitions and actor-held availability | Mock from explicit immutable fixture/weapon profile; no new full equipment API | Existing DES-024 Character Creator and DES-017 durable equipment ownership  
Ammunition stock and per-shot consumption | Inject a deterministic, session-local AmmoProvider fake configured with declared ammo. Check availability before shots and record a local provisional consumption event exactly once per accepted shot. Never claim durable campaign inventory or Bookkeeper committed effect | AIDM-DES-017.1 — Bookkeeper ammo balance and atomic issue/consumption  
Distance, visibility, cover, blockers and line of sight | Inject explicit authored per-target range/distance and visibility/cover facts (not computed geometry). UNKNOWN or absent required fact blocks resolution with clear typed reason. No coordinate computation or guessed LOS | AIDM-DES-018.1 — Geometry-backed ranged query adapter  
  
## 4. Proposed seams / rules boundary

MissileAction(actor_id, weapon_profile_ref, target_id, declared intent, expected_version/action_id) → trusted legality validation → RangeVisibilityFactsProvider.get(actor, target, weapon, world_snapshot_ref), MockAmmoAvailabilityProvider.check_and_reserve(actor,ammo_type,shot_id), RulesResolver (verified 1983 table/profile and overlay) → deterministic dice → approved combat state effects + chronological safe journal. These names are conceptual, not approved frozen APIs. A future Bookkeeper-backed provider replaces local mock and commits inventory only through a validated versioned command/idempotency boundary; Geometry replaces the explicit-facts provider and supplies per-target distances/visibility/cover without importing rules engine mechanics. Rule modifiers always belong to Combat/Rules, not Geometry or LLM.

## 5. Initial UAT/golden test candidates

  1. Same initiative/phase order from DES-001.1, missile decision in correct side/round; no duplicate turn or magical concurrent melee without a sourced rule.
  2. Sho valid shortbow with explicit clear line, fixed authored range band and enough synthetic arrows: exact raw d20, DEX and situational modifier breakdown; deterministic to-hit, damage only on success, event and HP changes once.
  3. Ralt thrown dagger with explicit short-range facts and one declared owned dagger: independent test of missile weapon profile and rules-valid Magic-User permissions; do not require Magic Missile spell to be cast.
  4. Out-of-range, absent ammo, already defeated target, missing weapon permission, impossible switch or stale token: no dice consumed, no duplicated damage/ammo event.
  5. Visibility UNKNOWN or cover undefined when needed: blocked/needs ruling, not assumed clear, not claimed geometry pass.
  6. After a valid shot the mock local ammo count changes exactly once per committed shot; replay does not double-spend; never claim durable Bookkeeper/character sheet update. Trace source profile, mock provenance and original vs derived state.
  7. Any later rule allowing or forbidding two-handed shortbow + shield and concurrent magic/throwing actions must be source cited and encoded as a test, not inferred.



## 6. Sources and design gates

Existing OneNote 'AIDM — Mentzer Combat Sequence Design — DES-001.1 v0.1' cites 1983 Basic Players Manual combat table p.36 and sequence pp.57–60; verify exact missile attack/range/Dexterity/rules text and authorized weapon profiles against a suitable owner-approved reference before acceptance. No B1 module contents or spoilers; Ralt's participation row is user-supplied and not a rulebook. Create Build story/dependency estimates only after BON design and owner review; ALEK decides sprint/iteration capacity. Other specific deferred integration designs will remain Project Backlog / Unprioritized.

## 7. Per-round intentions, equipment and late target choice — source check (21 Nov 2026)

**Mentzer 1983 sources checked directly:** [Basic Dungeon Masters Rulebook p.3](https://anyflip.com/cmjgl/umwm/basic/51-100), ORDER OF EVENTS IN COMBAT, puts intentions FIRST (DM asks each player what the character intends to do for the coming round), initiative SECOND, then morale/movement/missile/magic/melee. [Basic Players Manual p.58](https://anyflip.com/cmjgl/gohd/basic/51-68) lists choosing targets DURING each post-initiative missile, magic and melee phase. Its compact chart starts at initiative, in contrast to the DM book's preceding intentions instruction. The books do not explicitly require hard-locking an intended target before initiative.

### 7.1 Mandatory AIDM story requirement (owner)

Each regular round: collect an intention for each human-controlled player and separately from relevant NPC/monster controllers **before rolling any side initiative dice**. The structured intention records action class and weapon/spell reference: Alho melee/flail, Sho missile/shortbow, Ralt missile/thrown dagger (future separate fixture), Evro agent melee/longsword; other classes supported only when designed. If a required intention is missing/ambiguous, stop for player input without advancing round or consuming initiative dice; duplicate input cannot double-advance. Explicitly store source and controller in round receipt, avoid inventing AI intent for a human. Only when complete, roll side initiative then advance ordered phases. Each new round repeats intention collection. Check surprise opening separately against its specific rules. Recording exact equipment reference is an AIDM contract built upon but not literally specified by the printed intentions instruction.

**Targets:** Optional preinitiative preferred target is a hint, never automatically binding; obtain final legal target at the actor's missile/magic/melee phase per Players Manual p.58. Use latest permissible state, redacted to the player's knowledge, and ensure range/cover/LOS facts are known and weapon action remains declared. No unsupported free change of weapon/action or spell-vs-dagger swap.

### 7.2 Owner decision required — preferred target defeated before attack

**Proposed AIDM adjudication / overlay, NOT explicit Mentzer RAW:** If Sho planned to shoot Orc 1 using shortbow and Orc 1 falls before Sho chooses target or resolves an attack, allow Sho to shoot a DIFFERENT legal opponent using the SAME shortbow action. If no legal target survives, SKIP without hit/damage dice or arrow consumption. No retroactive redirected roll once the attack is resolved. Retarget rule requires project-owner acceptance before promoted from proposal. If initiative is tied, preserve the source's simultaneous-exchange behaviour (Players Manual pp.57–58): attackers eligible at the start of the tied exchange still attack even if the other side would kill them in that exchange; defer casualty effect until exchange resolves.

### 7.3 Test oracle / architectural impact

  1. Every new regular round: all required human intentions and declared weapon refs before initiative dice; stale/missing declarations leave RNG unchanged
  2. Evro agent and hostile actors use their proper controller identities, never simulate user input
  3. Sho shortbow, Ralt thrown dagger in new extended fixture, preserve accepted existing 3v3 unchanged
  4. Phase-time legal target selection with optional preinitiative target hint; Orc 1 falls first, SHO chooses still-live Orc 2 under explicitly approved policy, no free different action
  5. No other target: safe no-attack result, no dice/shot spend; invalid or hidden/dead target blocked
  6. Tied initiative: dying actor's eligible attack still resolves simultaneously; no premature target invalidation
  7. Ralt Magic Missile vs thrown dagger separately declared; spell preparation/interruption and spell-target details remain DES-001.4



**Scope gap:** Accepted 001.1/.2 initial melee slice currently prompts at action points; it does not demonstrate full preinitiative intention collection. Preserve their completed status and explicitly design the extension in DES-001.3 / a future separately estimated Build child after owner review and ALEK schedule. Airtable requirements for DES-001.3, parent DES-001, and spells DES-001.4 updated with these same source references.

## 8. OWNER CORRECTION: Conversational DM, typed intentions, late target choice (21 Nov 2026)

**Normative replacement for §7 's proposed retarget house rule and repetitive prompt examples.** AIDM is a **chat-based Dungeon Master interface**. Mentzer's every-round _intentions before initiative_ are an internal Combat controller precondition, **not** an instruction that the DM must interrupt every player to ask every individual what they are doing every round. The DM conversationally interprets the player's current message and retained legitimate context into a **fresh typed round-intention batch** with player/controller authority and source/provenance per actor, then validates it against the current state before initiative. Ask one targeted clarification only if required by ambiguity, invalid equipment, timing, permissions, or insufficient context.

### 8.1 Required natural-language delta example

**Player:** “We repeat what we did last round, except Sho changes to his handaxe.”

**DM semantic interpretation:** identify the actors legitimately covered by “we” and inherit the **action type + weapon** each previously used wherever still valid; **override Sho-Rembo** from previous MISSILE + SHORTBOW to MELEE + HANDAXE and place that action in the correct future combat phase. A single player's “we” does not automatically dictate agent-controlled NPC/monster intentions beyond actual player authority or delegated control; the responsible agent proposes Evro's intention separately. Do not repeat past specific attack targets, damage results, dice or effects, and do not invent shots or ammo use from Sho's old shortbow. If Sho cannot legally switch weapons or the prior intent is now unavailable, clarify or return a safe ruling BEFORE any initiative dice. If the player did not explicitly say 'repeat' or give a standing policy, do not unilaterally make every actor repeat old intentions.

**Illustrative conceptual data, not a frozen code API:** RoundIntentBatch(round=R, source=PLAYER_CHAT) with per-actor \{actor_id, action_kind, weapon_ref, source=EXPLICIT | INHERITED | AGENT_PROPOSED\}. Combat validates every action/weapon/control/availability and materialises one immutable round-scoped declaration receipt, then rolls initiative. The LLM's interpretation is untrusted; no dice, HP, combat outcome, slot or ammo changes by the model.

### 8.2 Targets are chosen at attack phase — no unnecessary retarget mechanic

**Correction:** In the normal Mentzer target choice flow, the **actual legal target is selected/validated during the acting character 's missile/magic/melee phase, immediately before resolution**. A preferred foe named in conversational intention may guide the DM but does **not** become a stale preinitiative attack lock. If Orc 1 has already died before Sho reaches his missile phase, simply select Orc 2 there if visible and legal; this is ordinary phase-time target choice, NOT 'retarget after a committed attack' and needs **no new house-rule overlay**. Withdraw the §7.2 PROPOSED 'retarget-if-killed' house rule and its approval request. No legal target means no attack/hit/damage RNG or ammo cost; exact no-target action status remains to be implemented safely. Once an attack has actually begun/resolved, never retroactively redirect it. Source-verified initiative ties remain simultaneous; do not cancel a combatant's eligible attack merely because they fall in the same exchange.

### 8.3 Acceptance examples and edge cases

  1. First round explicit “Sho shoots his shortbow; Ralt throws his dagger” → valid round intent receipt complete before any initiative RNG, with named weapon and owner/control verified
  2. Later round “repeat what we did last round” → one natural phrase expands to new legally validated actor intentions, no redundant questions; no previous target copied as irreversible lock
  3. Later round “repeat, except Sho uses his handaxe” → Sho MELEE/HANDAXE and not MISSILE/SHORTBOW, no bow ammo consumed, correct phase sequencing
  4. “We” scope respects actor control rights; NPC Evro intentions come from its permitted controller unless explicitly delegated
  5. Weapon not actually held, switching disallowed at that stage, dead/incapacitated actor or resource exhausted → safe targeted clarification/ruling, no dice before valid preflight, no copied illegal action
  6. At execution, choose a CURRENT legal target immediately before hit roll; a prior target casualty does not force extra house-rule; unknown LOS, dead or hidden enemy blocks attack
  7. Replay/duplicate chat request cannot reroll initiative, double-consume ammo or create two action receipts; simultaneous ties preserve eligible reciprocal actions



**Change control:** This §8 supersedes the conflicting retarget policy and repeated individual player interrogation in earlier §7. Existing closed DES-001.1 and DES-001.2 are not retroactively claimed to implement the new full-round chat-intention batch; the session/DM adapter and typed Combat boundary are scoped for DES-001.3's later Build after BON design approval and ALEK iteration/funding decision. Ralt CAST/spell resource checks remain DES-001.4.

## 9. Developer Build handoff — AIDM-DES-001.3.1 (21 November 2026)

**Created in Airtable:** AIDM-DES-001.3.1, **Build — Missile combat phase, mocked ranged providers and conversational round intentions**. Stage Project Backlog; Priority Unprioritized; proposed accountable developer COSTA for deterministic Combat Engine, with DAVOS providing the chat-based Meta/DM adapter; exact ownership split and iteration/sprint admission await ALEK. No hours or delivery commitment inferred.

**Build scope:** add source-verified Mentzer Basic missile/throwing phase with typed rounds, pre-initiative validated per-round intentions from narrative/agent proposals, current target choice at appropriate attack phase, shortbow (Sho) and thrown dagger (Ralt) separate fixtures, deterministic hit/damage with sourced adjustments, explicit mocked per-target range/LOS/cover facts and session-local ammo availability and exactly-once debit. Preserve original 3v3 and all simultaneous initiative, tie and safe journal rules. Browser DM must understand 'repeat last round, except Sho uses handaxe' without per-character repetitive prompting. Geometry and Bookkeeper implementations remain later separately raised DES-018.1 and DES-017.1; no invented state authority.

**Developer acceptance:** exact source-cited weapon/range/ability/class/weapon-switch rules before implementation; Python and Node tests including every-round intent preflight, normal range hit/miss, dead target late choice, no legal target, out of range, unknown LOS, exhausted ammo, stale/replay, session isolation, simultaneous ties and a genuine browser spoken-delta roundtrip. Full regression on current accepted main, BON independent Functional UAT before Complete, owner-confirmed actual hours. The complete T01–T09 technical and U01–U10 UAT contract is stored in AIDM-DES-001.3.1 Airtable record. Parent DES-001.3 still requires owner design review and source-verification; build not yet funded.

## 10. Source-verified shortbow and dagger profiles — Owner sign-off / handoff (21 Nov 2026)

**DES-001.3 owner Actual Time confirmed:** 30 minutes (0.50 hours). Design handoff accepted for Build creation, parent Stage Complete/ALEK; AIDM-DES-001.3.1 Build separately in Project Backlog/Unprioritized pending ALEK scheduling.

**Clarification:** Mock means **ownership/equipment** , ammunition count, exact scenario visibility/cover/distance, and fixture actors are supplied through deterministic test providers; it does **NOT** mean the rules-derived damage or weapon range numbers are invented. The following real Mentzer Basic numbers are verified against [1983 Basic Players Manual, pp.59–60](https://anyflip.com/cmjgl/gohd/basic/51-68) (MISSILE FIRE and VARIABLE WEAPON DAMAGE tables):

**Weapon** | **Short max ft** | **Medium max ft** | **Long max ft** | **Damage**  
---|---|---|---|---  
Sho shortbow | 50 | 100 | 150 | 1d6 (arrow)  
Ralt dagger, thrown | 10 | 20 | 30 | 1d4 (dagger)  
  
Attack modifiers: short +1, medium 0, long -1; also include class/source-permitted Dexterity adjustment (Sho DEX 9 → 0, Ralt DEX not yet supplied), scenario-authored cover penalty -1 through -4 where applicable, and magic adjustments only if configured and validated. Shooter/bow targeting within 5 ft has source-specific restrictions; do not simply assume all shots possible. Any LOS fact UNKNOWN must fail closed, rather than imply safe line-of-sight.

**Source nuance to resolve in Build design:** the p.60 Variable Weapon Damage table marks fired arrows/bolts as two-handed and indicates shield unavailable plus 'always loses initiative'. Exact interaction with AIDM's side-wide d6 initiative and tie flow must be determined through source-context interpretation and owner design approval before affecting the controller; do not invent an algorithm. Keep this bounded question visible to ALEK/COSTA.

**References:** Player Manual p.59 MISSILE FIRE TABLE and modifier rules; p.60 VARIABLE WEAPON DAMAGE TABLE; p.50 DEX ability adjustments. Build requirements updated in Airtable 001.3.1. Next BON design 001.4 Ralt's spells, with separate CAST vs THROWN DAGGER intent.

## Owner clarification — shared pairwise graph for missile combat (21 Nov 2026)

**Canonical graph correction:** node = combat participant (player, monster, retainer) or relevant object/area anchor; direct edge between every two participants holds PRECOMPUTED distance_ft and pairwise LOS/cover, authored at encounter start and updated on movement/obstacle events. Combat checks current versioned edge values at the actual missile attack phase; no repeated coordinate calculations or graph shortest-path inference for each shot. Position is an attribute, not the graph node identity. Missing facts remain UNKNOWN. Shared technical mock AIDM-DES-018.2; future geometry DES-018.1 produces updates. Existing 001.3.1 mechanics and tests remain otherwise unchanged.

## Final owner scope correction — simple shared mock spatial graph (21 Nov 2026)

**Supersedes any more elaborate initial mock graph contract described above.** The shared technical Build AIDM-DES-018.2 builds a minimal graph: each combatant or relevant object is a node; direct edges contain fixture-authored **distance_ft** and **has_line_of_sight** Boolean, initially **true for every edge**. Missile/throw attacks retrieve the stored edge distance and LOS; the Combat Engine, not the graph, applies weapon ranges and rules. Generic IDs and an injectable provider should allow future extension, but there is NO requirement now for true geometry calculations, obstacles/cover, automated movement updates or sophisticated graph versioning. These belong to later DES-018/018.1 work. Separate graph Design Task DES-018.3 was raised unnecessarily, is superseded and must not gate 018.2. Existing 001.3.1 scope, tests and ALEK scheduling authority remain unchanged.

## 28 December 2026 — Owner-approved spellcasting reconciliation

The owner confirms under [DES-001.4.11 R6](des-001-4-spell-phase.md) that releasing a previously cast Magic Missile uses the caster's combat action for that round, in the magic phase, and cannot accompany a dagger attack. No second memory spend. It is not ordinary missile combat and does not use physical ammo/weapon range bands, delayed bow lanes or attack-roll modifiers by analogy. This does not extend DES-001.3.2 scope to spellcasting; existing physical missile acceptance remains prerequisite to final DES-001.4.11 acceptance.
