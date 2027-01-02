---
title: "AIDM — Spell Phase Design — DES-001.4 v0.1 (Working)"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-21T10:32:52Z"
updated: "2026-11-21T10:32:52Z"
---

> **Migration note (20 December 2026):** Imported from OneNote without changing its original approval status. Use Airtable for live Story status and accepted GitHub code/tests for implemented behaviour.

# AIDM — Spell Phase Design — DES-001.4 v0.1 (Working)

**Date:** 21 November 2026. **Owner:** BON. **Parent story:** AIDM-DES-001.4. **Status:** working design, pending owner sign-off; Sprint 2 planning/2.END remains with ALEK. Proposed Builds for Sprint 3 planning, not committed.

## 1. Scope and primary sources

1983 Mentzer BASIC set, not AD&D/5e. The twelve 1st-level MAGIC-USER spell names and detailed spell rules are in the _Players Manual_ pp.37–40, while the _Dungeon Masters Rulebook_ p.3 supplies the combat order (preinitiative intentions, then initiative, movement, missile, magic, melee). Clerical spells, 2nd-level spells, alternate rulesets and persistent DB migration are deferred; each spell profile retains a source/ruleset version and separately layered house rules.

Primary text reference: [Mentzer 1983 Basic rules facsimile](https://anyflip.com/cmjgl/gohd/basic/); [transcription, pp.37–40](https://pdfcoffee.com/dampd-basic-rules-mentzer-1983-pdf-free.html); [DM Rulebook combat, p.3](https://pdfcoffee.com/dampdbasicset-dmsrulebookbecmiedbasicpdf-pdf-free.html). Use short paraphrases of game mechanics, not wholesale spell prose.

## 2. Complete first-level Magic-User spell catalogue

Classification describes a spell's normal gameplay function, NOT permission to cast during combat. A spell can be declared in the magic phase if prepared/available and otherwise legal, even when primarily useful for exploration. No generic 'combat-only spell list' restricts legal casting.

**Spell** | **Combat relevance** | **Required effect and test focus**  
---|---|---  
1. Charm Person | Combat-direct | Eligible person; save vs spells; charmed relationship, break/recheck; no unconditional mind-control  
2. Detect Magic | Combat-situational | Reveal magic auras within permitted visibility/context; cannot reveal obscured secrets  
3. Floating Disc | Utility; castable during combat | Temporary carrying platform; explicitly cannot attack or count as a weapon  
4. Hold Portal | Combat-situational | Seal an eligible nearby door/gate; validate portal and authored geometry  
5. Light | Combat-direct | Illuminate area/object or target creature's eyes; saving throw and blinded/no-attack effect  
6. Magic Missile | Combat-direct | Visible target within 150 ft, automatic hit, 1d6+1; Shield interaction; duration text conflict  
7. Protection from Evil | Combat-direct | Defensive -1 enemy hit rolls and +1 saves; enchanted-creature constraint; reduced barrier if caster attacks  
8. Read Languages | Utility; castable during combat | Read eligible inscriptions/codes; no direct attack effect  
9. Read Magic | Utility; castable during combat | Read magical writing/scroll; scroll-cast is a distinct consumable path  
10. Shield | Combat-direct | AC2 vs missile / AC4 vs other, save against each Magic Missile  
11. Sleep | Combat-direct | Area/status by Hit Dice; undead excluded; 2d8 HD; no initial save; status follow-on  
12. Ventriloquism | Combat-situational | Voice illusion at location; no automatic forced enemy behavior  
  
## 3. Core spellbook semantics

  1. **Ruleset spell definition** exists once per ruleset/source version, independent of any particular character.
  2. **Character Spellbook** records known written spells and acquisition provenance; a first-level Magic-User begins with two level-one entries under 1983 Basic, subject to owner-specific character records.
  3. **Memorized/prepared spells** are specific usable spell instances chosen after rest and study, limited by level/experience (a first-level Magic-User normally has one prepared casting). A known/book spell is NOT automatically castable. Casting expends that instance; spell interrupted after declaration of casting is also lost under the rules.
  4. **Scroll inventory** is independent from memorized spells. A scroll-based casting pathway may consume a scroll, with Bookkeeper ownership later. Do not merge it with spellbook.
  5. **Encounter state** references spell definitions, available prepared instances, and ongoing active effects. Combat consumes verified typed intent and commits roll/status/resource events exactly once. Unprepared/unavailable/unsupported spells reject without fake results.



## 4. Proposed reusable typed model

SpellDefinition: spell_id, ruleset_id, ruleset_version, rules_source, caster_classes, spell_level, name, tags, targeting_spec, range_spec, duration_spec, save_spec, effect_profile_ref, implementation_status, decision_refs￼SpellbookEntry: character_ref, spell_id, acquired_from_ref, present_in_book￼PreparedSpellInstance: character_ref, prepared_instance_id, spell_id, level, state = AVAILABLE|CONSUMED|LOST￼SpellCastIntent: actor_id, source = PREPARED|SCROLL, prepared_instance_id|scroll_ref, spell_id, optional_target_preference, target_refs_at_phase, round_id, action_id, expected_state_version￼ActiveSpellEffect: effect_id, spell_id, source_cast_id, affected_targets, start_time, expiry_rule, current_conditions￼SpellResolution: legality, source_ref, roll_refs, saving_throws, deterministic_effects, resource_events, safe_narrative_facts 

Exact field naming remains developer implementation detail. Definition data and rules-specific effect evaluators MUST be separate; do not bake Magic Missile/Sleep into a universal Spell class. The architecture must admit later clerics, higher-level spells and independent rulesets without redefining an individual character’s spellbook.

## 5. Execution procedure and mocks

  1. DM conversationally interprets any player's combat instruction under generic DM Build 015.4 (non-authoritative). Scripted/typed fixture adapter can be used first; spell Build need not await live LLM.
  2. Player-controlled caster declares CAST + named spell every round before initiative. Validate spellbook/preparation/casting capability without consuming the spell early. If not possible, ask a targeted clarification.
  3. After initiative, use existing Combat magic phase to check caster still eligible, no illegal movement, interruptions, valid phase target, range and visibility from explicit mocked Geometry facts. Apply the spell's own saving throws and special exceptions, not a generic attack roll.
  4. Once authoritative resolution is committed, spend exactly the permitted memorized instance (including interrupted cast, per source rule); emit auditable rolls, conditions, durations and player-safe summary. Active effects can continue between rounds and end deterministically.
  5. Bookkeeper integration later replaces mock prepared-spell and scroll persistence. No LLM invents spell outcomes, enemies' traits, or hidden geometry.



## 6. Ralt test fixture

Ralt, Magic-User, owner-reported Magic Missile in his repertoire; B1 expedition 14; E14 opening 2026-11-12; HP 4/4; XP 1231 carried from E13; no E14 end HP/XP awards on record. Level, INT, other spellbook entries, memorized spell instances and scrolls remain UNKNOWN and must not be derived from XP. Fixture casting of Magic Missile requires an explicit owner-confirmed preparation or a separately marked synthetic test override. Do not alter the completed Alho/Evro/Sho vs three Orcs baseline; use an extended separate fixture.

## 7. Source ambiguity requiring rules decision

Magic Missile text is internally inconsistent: Players Manual p.38 gives a hovering missile up to one game turn (10 minutes), whereas the detailed first-level spell entry on p.40 labels the duration one round. Record both source references and obtain an owner/Rules Referee decision; do not silently implement either as unquestioned Mentzer RAW. All active-duration logic must be testable against the chosen rule profile/overlay.

## 8. Build decomposition and acceptance

**001.4.1** SpellDefinition catalogue for all 12 + reusable spellbook/prepared instances, typed cast intent/effect model, deterministic data validation and fixtures; no DB migration. Tests for exact all-12 names, unique IDs, class/level/source, spellbook vs memorization, slots/cast failure, rule-set layering.

**001.4.2** Combat magic-phase rules/effect handlers for all six direct-impact spells and the situational/utility cast effects as needed; one scenario for each of the 12 spells, plus negative and interaction scenarios (Charm save, Light blind, Sleep immunity and area, Magic Missile/Shield, Protection from Evil barrier, interrupted spells, durations, scroll separations, stale state/replay). Functional BON UAT; actual source-derived expectations before closing.

**001.4.3** Future persistent database audit/integration: inspect EXISTING spells table and related schema, compare to model, versioned migration/seeding only where necessary, avoid new duplicate tables; spellbook/character known/prepared state and scroll/inventory ownership coordinated with Bookkeeper. Not in present scope.

All child Builds start in Project Backlog Unprioritized for ALEK's later Sprint 3 consideration; developer/estimate not assigned. Design 001.4 stays working pending owner review and actual design time.

## 9. OWNER RULES DECISION — Magic Missile duration (21 Nov 2026)

**Approved:** Follow the apparent Mentzer 1983 Basic intent: a Magic Missile can remain hovering, unreleased, for **one game turn (10 minutes)** after casting, then be released during that interval. The one-round duration in the detailed spell listing is treated as an apparent internal inconsistency, not the chosen implementation rule. This is an interpretation of the original printed rules approved by the Project Owner, **not** a new one-round house-rule override. Preserve all printed references for traceability: Players Manual p.35 summary / p.38 hover explanation versus p.40 one-round listing.

**Build consequences:** Casting consumes its memorized spell resource when legitimately cast, not when a hovering missile is subsequently released. Create an active pending-missile effect with source_cast_id, caster_id, created_at_game_time, expires_at_game_time, released flag and provenance. A legal release within the turn applies the verified attack/effect exactly once; expiry discards an unreleased effect without applying damage or refunding the casting. Use a deterministic elapsed-game-time clock independent of initiative rounds; do not re-cast on release. Cover expiry, immediate release, delayed release in combat/expedition, release after target has moved, invalid target, double release and session/replay in tests. Preserve save exception when Shield applies. The DM merely narrates verified state, and Bookkeeper later persists active spell state; test fixture provides a temporary state seam.

**Story scope:** AIDM-DES-001.4.1 defines duration metadata and typed pending effect; AIDM-DES-001.4.2 implements release/expiry/one-time effect plus tests. No change to Sprint/Iteration scheduling; design remains BON In Progress pending review and actual time.

## 10. Detailed first-level spell review — 1/12: Charm Person (21 Nov 2026)

**Primary rule sources:** 1983 Mentzer _Players Manual_ p.39 (spell description) and _Dungeon Masters Rulebook_ p.14 (Charm Person Spells). Reference transcription <https://pdfcoffee.com/dampd-basic-rules-mentzer-1983-pdf-free.html>.

**Classification: combat-direct control, with long-lived relationship and discretionary NPC behaviour.**

**Spell profile:** level 1 Magic-User; 120-foot casting range; one living eligible person; Saving Throw versus Spells negates effect; successful charm makes target regard caster as a trusted friend. No damage, attack roll, blanket mind control or unconditional party membership.

**Eligibility per DM Rulebook:** Humans/demihumans and appropriate social humanoids, including ORCS, can be affected. DM guide excludes animals, undead, creatures with 6 or more Hit Dice and fantastic creatures such as gargoyles/medusae/thouls. DM guide treats orcs as low-intelligence (unless authored otherwise). A monster definition must expose a rules-source-backed charm eligibility and intelligence tier, but unknown categories must not be hallucinated.

**Persistence:** Charmed creature is entitled to further saves based on its intelligence: HIGH once per day, AVERAGE once per week, LOW once per month. Duration is not one combat round or one fixed turn, and a successful initial save gives no charm. The caster attacking the victim, whether weapon or spell, automatically breaks it; allies attacking the victim cause the victim to fight normally (do not wrongly remove charm automatically). A new save is needed at scheduled times; use encounter/local mock clock until Bookkeeper game-time services are built.

**Behaviour:** Charmed person may follow spoken suggestions if the caster speaks an understood language. Orders against its nature may be resisted and suicidal orders are refused. This is discretionary role/intent adjudication, not a numeric combat modifier or unconditional enemy-to-party controller switch. The deterministic effect records CHARMED relation to caster; Encounter/DM/Rules Referee decides legal NPC intent using permitted knowledge and source restrictions; never allow the LLM to mutate allegiance, world state, or dice directly.

**Fixtures and tests:** Distinct extended mocked encounter with orc target; caster synthetic Charm Person prepared spell (do not ascribe it to Ralt without owner evidence). Test (1) orc within 120ft fails save and gains caster-specific CHARMED; (2) orc makes save, no state effect; (3) animal or undead ineligible; (4) six-Hit-Dice creature excluded; (5) known caster attack automatically breaks charm; (6) party ally attacks, orc may defend itself, no automatic charm ending; (7) impossible commands refused; (8) high/average/low re-save cadence and successful repeat save removes charm; (9) unknown LOS/target authorization safe failure, no initial spells spent on rejected preflight; (10) duplicate/stale action and spell resource idempotency; (11) player-safe narrative never exposes hidden intelligence/statistics and fabricated allegiance.

**Implementation boundary:** DES-001.4.1 SpellDefinition holds profile and duration/re-save strategy keys, DES-001.4.2 Combat resolves spell, saving throws and effect state, while long-running persistence belongs to DES-001.4.3/Bookkeeper. No new Design Story or Sprint commitment. **Review status:** spell 1 detailed; next 2/12 Detect Magic.

## 11. Detailed first-level spell review — 2/12: Detect Magic (21 Nov 2026)

**Source:** Mentzer 1983 Players Manual p.39. **Classification:** situational information-gathering, permitted during combat if legally memorized and cast.

**Mechanics:** caster only (range 0), lasts 2 game turns (20 min), reveals magical objects, creatures and places within 60 feet by a glow perceptible to caster. The example makes clear that an obstructed magic wand inside a chest is not revealed through the chest; the door and visible potion can be seen glowing. Do not reinterpret Detect Magic as unrestricted x-ray vision.

**Combat contract:** cast via ordinary preinitiative magic intent; spend prepared instance upon casting; create caster-specific DetectMagic active effect (expiry, detection range). For each query, return only currently perceivable magic-aura facts supplied by mocked visible scene/geometry/knowledge provider. Neither Combat nor DM may infer hidden magical inventory or creature traits. This may inform subsequent decisions but never grants automatic hit, damage, saves or tactical actions.

**Tests:** true positive visible magic within 60 feet, occluded magic behind closed chest hidden, out-of-range magical object omitted, ordinary nonmagical object omitted, 2-turn expiry, wrong caster denied perception, invalid/unprepared cast blocked, replay safe. Fixture explicitly supplies aura and occlusion data; geometry service not required.

## 12. Detailed first-level spell review — 3/12: Floating Disc (21 Nov 2026)

**Source:** Mentzer 1983 Players Manual p.39. **Classification:** utility spell, legally castable during combat, NOT an attack.

**Mechanics:** range 0; lasts six turns (one hour of game time); creates an intangible floating carrying platform approximately small-shield size, at caster waist height, remains within six feet, maximum burden 5,000 coin-weight (500 lb). Cannot be conjured occupying a creature or object. Follows caster as caster moves. On expiry disappears and carried objects fall. It specifically cannot be used as a weapon.

**Combat contract:** support typed CAST+create disc and stable ActiveSpellEffect plus mock carried object refs/load; no damage or weapon profile. Spatial/weight legality requires explicit synthetic fixture facts pending Geometry and Bookkeeper; never infer free space or carried inventory. Effect remains through ordinary combat rounds according to game time and can outlast an encounter. Disappearance produces a fall event; damage from falling items is not invented without applicable source/ruling.

**Tests:** legal conjure in unoccupied space, illegal overlap blocked, 4999/5000/5001 coin weight threshold, follow-on movement maintains within six feet with explicit mocked movement, no disc attack allowed, expiry releases load (without invented damage), duplicate cast/replay safe, one-hour game-time expiry. Avoid using Ralt's canonical record for this unless owner adds Floating Disc to his actual spellbook/preparation.

## 13. Owner-approved shared spatial graph requirement — mock first (21 Nov 2026)

**Purpose:** Combat must receive an encounter-initial spatial snapshot and query current distance and sight facts for spellcasts and missile/throw attacks. Use same data contract for both subsystems, with future actual Geometry replacing authored mock facts. This is not permission to redesign the completed Combat Engine or the canonical 3-v-3 melee regression.

**Data structure:** position or area nodes; actor placements referencing nodes; explicit pairwise relation facts _(observer/attacker position, target position, distance in feet, LOS CLEAR/BLOCKED/UNKNOWN, optional cover and provenance)_ ; encounter and spatial snapshot versions. A single LOS boolean on a combatant node is incorrect: visibility concerns a relationship between observer and target and can change by viewpoint, lighting and movement. Unknown stays UNKNOWN. Store source-authorized exact facts with no automatic graph-hop inference of straight-line distance.

**Lifecycle:** create a graph-shaped snapshot with encounter start. Approved movement changes placement and updates state/snapshot version; request new or explicitly updated mock relation facts. Monster death changes live targeting eligibility, not the geometry node. Revalidate at the actual spell/missile resolution phase against current state, avoiding stale preinitiative target locks. Preserve safe/redacted public view.

**Two separate responsibilities:** the shared SpatialFactsProvider returns factual distance, visibility/LOS, cover and location; the Combat Engine applies the ruleset and per-spell target/range/LOS/area constraints and performs saves/effects. Do NOT impose a universal LOS test on caster-only or any other spell unless its sourced targeting rule calls for one. Treat blocked/UNKNOWN visibility and unknown positions as distinct; require explicit ruling/facts rather than default CLEAR.

**Interface ownership:** new shared TECHNICAL Build **AIDM-DES-018.2** mocks the spatial graph using existing completed DES-006.2 ActorPlacement/EXPLICIT_RELATIONS and exposes an injectable typed query. Parent Geometry DES-018 and existing Design 018.1 later implement real distance/LOS/cover and replace the adapter; ranged Build DES-001.3.1 and magic Build DES-001.4.2 reuse the same contract. All remain unscheduled Project Backlog unless ALEK chooses them.

**Required magic acceptance additions:** for Charm Person (120 ft), test spell-legal target within range, out of range and visibility as specifically required by the spell's verified target rule. For Magic Missile (150 ft), test in range/CLEAR, out of range, BLOCKED/UNKNOWN, delayed-release target moving into/out of range and LOS by release; ensure source-cited definition of release phase. For Sleep, validate the spell's casting distance AND explicit selected point/area and its occupants at resolution (not just distance to one monster). Shield and other caster-target spells must not be rejected for missing enemy LOS. Re-run applicable range/position/visibility constraints upon movement before the next action; no damage/resource spending for an invalid or unresolved action where the base rule prohibits casting, and correctly handle disrupted casts separately.

**Mock fixtures:** synthetic example Ralt at position A, Orc1 B at authored 90ft CLEAR, Orc2 C at authored 140ft BLOCKED, Sho at D with independent relation facts; all facts illustrative not the user's live expedition. Tests confirm actor movement invalidates old pairwise relation, death removes target eligibility without erasing node, missing relations UNKNOWN and no hidden position leakage.

## 14. OWNER SPATIAL GRAPH CORRECTION — ENTITY NODES AND PRECOMPUTED PAIRWISE EDGES (21 Nov 2026)

**This section supersedes §13’s position-node model wherever inconsistent.** Position/coordinates remain optional attributes on entities, but the canonical encounter graph has **one node per combatant or relevant spatial object/area anchor**. The graph **materializes an edge for every pair of participating combatants** (and applicable object/anchor pairs), storing their current direct separation distance in feet, line-of-sight per observer direction, cover and provenance. A sample mock edge is Ralt ↔ Orc 1 = 20 feet; this is illustrative and not a real B1 Expedition 14 distance.

**What Combat queries:** O(1) direct actor/object-pair edge lookup at resolution time for magic, missiles and throw attacks. It does **not** recalculate pair distances from coordinates, count graph hops, or call Geometry to run range mathematics every time a player casts. Unknown edge facts are typed UNKNOWN rather than assumed zero/clear. Range legality, spell-specific LOS/area/target requirements and modifiers remain with Combat/Rules.

**What changes when moving:** at encounter start publish a complete versioned graph snapshot. On movement, the graph producer updates all incident pairwise distances and visibility/cover attributes for the moved entity; on a door or illumination change, it updates all affected edges, and atomically publishes the new graph version before future actions. The mock producer receives explicit updated edge data from fixtures rather than calculating geometry; eventual Geometry DES-018/018.1 will calculate updates at state-change time. Death does not erase the position/object node; Combat independently handles target eligibility, and obstruction changes require explicit facts.

**Data terms:** SpatialEntityRef(entity_id, entity_kind COMBATANT|OBJECT|AREA_ANCHOR, optional position_ref), PairSpatialEdge(entity_a, entity_b, distance_ft, LOS_by_observer, cover, source, version), EncounterSpatialGraph(encounter_id, version, nodes, pair_edges). Direct spatial distance, not route-walking distance. Each participating combatant pair has an edge, including an edge explicitly marked UNKNOWN. Small encounter O(n²) edge storage is intended.

**Story mapping:** AIDM-DES-018.2 Technical Build now defines this shared mocked graph; DES-001.3.1 missile and DES-001.4.2 spell handlers consume it, and DES-018.1 later elaborates the actual spatial update producer. All unscheduled by ALEK. Tests cover initial every-pair materialization, Ralt-to-Orc lookup, changes on movement, blocked versus unknown LOS, stale graph version, object/area spell targets, and player-safe hidden-data protection.

## 15. FINAL OWNER SCOPE CORRECTION (21 Nov 2026) — SIMPLE MOCK GRAPH, NO SEPARATE DESIGN

**This owner decision supersedes the more elaborate initial mock graph requirements in sections 13–14 above wherever they conflict.** AIDM-DES-018.2 directly implements the prototype; a separate up-front graph Design Task is NOT required. The newly raised AIDM-DES-018.3 is superseded and must not block 018.2.

**Prototype:** each combatant or relevant battle-arena object is one node, with stable entity ID. Each relevant pair has an edge holding an explicitly authored **distance in feet** and a simple **has_line_of_sight Boolean**. For the initial mock, set ALL line-of-sight Booleans to **true**. The graph materializes the current distances; missile and magic actions simply read the edge instead of calculating geometrical distances. Return a safe missing-data result if no edge exists. Make data structures generic, without fixed participant counts, so future improvements can build on them.

**Deferred:** actual LOS calculation, obstacles and cover, movement-triggered updates, advanced topology and scalability of the real Geometry Engine; these belong to future DES-018/018.1 Design/Build work. A simple test may demonstrate replacing an authored edge value, but not require a movement subsystem or full versioning architecture now.

**Integration:** Spell Build 001.4.2 checks a spell's source-based range against this stored distance; ranged Build 001.3.1 uses the same interface. Each spell's separate targeting requirements still apply; caster-only spells require no enemy-pair edge. Keep existing melee regression intact and do not change ALEK's Sprint 2 allocations.

## 16. Detailed first-level spell review — 4/12: Hold Portal (21 Nov 2026)

**Primary source:** Mentzer 1983 Players Manual p.39. **Classification:** combat-situational / environmental control. **Range:** 10 ft. **Duration:** 2d6 game turns (20–120 minutes). **Target:** one door, gate or similar portal. **Save/damage:** no saving throw or direct damage specified.

**Verified special interactions:** Hold Portal magically holds the targeted portal shut. A Knock spell opens it. A creature or character with three or more Hit Dice/levels above the caster can break it open in one round; if allowed to close again before duration expiry, the hold reasserts itself. Keep this as active effect on an OBJECT node, not on an enemy combatant. The printed spell does not explicitly say it closes an already open portal; do not silently add a forced-close effect or exact door-closing procedure without a ruling.

**Prototype graph integration:** the door is a relevant graph entity node; the caster-to-door edge has fixture-authored distance_ft and has_line_of_sight=true, like all other mocked LOS edges. At casting, Combat looks up the distance, enforces 10 ft and validates that the object is a portal in a suitable state. Door open/closed/held is separate mutable object state, not an edge attribute. Roll 2d6 once when effect starts, register expires_at based on game-time turns, and return spell outcome from verified rules. No general pathfinding, collision or doorway movement engine.

**Required tests:** (H01) caster–door edge 5ft and prepared spell produces held portal; (H02) edge 11ft invalid/out of range; (H03) target is orc or ordinary object rather than portal, reject; (H04) duration fixed-dice 2d6=2 and 12 turns, expires correctly; (H05) ordinary creature unable to open held portal while magical hold applies; (H06) caster-level+3 creature can break open in one round, relock when reclosed within duration; (H07) Knock overrides held lock for opening and magical hold may reassert on closing; (H08) blocked/unknown sight in later Geometry profile treated by verified targeting rule, whereas initial all-TRUE LOS mock cannot demonstrate blocked line of sight; (H09) stale/repeated cast IDs cannot double consume the spell or create effects; (H10) ordinary door/area status and player-visible facts correctly projected without hidden information.

## 17. Detailed first-level spell review — 5/12: Light

**Primary source:** Mentzer 1983 Players Manual p.39. **Classification:** direct-combat when aimed at a creature's eyes, also environmental light. **Range:** 120ft. **Duration:** 6 turns plus one turn per caster level. **Area:** 30ft diameter light. It can be placed on an object and then move with that object.

**Combat impact:** if cast at a creature's eyes, that creature receives a saving throw; a failed save causes BLINDED until the effect ends and a blinded creature cannot attack in Basic. A successful save results in light appearing behind the creature, without blinding the target. No weapon hit roll or damage applies. The two modes (object/area illumination vs creature's eyes) share SpellDefinition but require distinct target/effect profiles and tests.

**Prototype graph:** use caster-to-target edge distance for 120ft; all existing mocked sightlines are TRUE. Light attaches to an entity object or authored area anchor and changes only authorized lit/dark scene facts, not a general Geometry illumination engine. Combat applies a BLINDED condition in the attack eligibility validator; safe narrative distinguishes success from save.

**Tests:** (L01) legal object at 100ft receives moving light; (L02) 121ft is out of range; (L03) creature fails spell save and cannot attack; (L04) creature makes save, no blind, light appears behind; (L05) duration at caster level 1 = 7 game turns, with fixed-game-time expiry; (L06) no invented hit/damage; (L07) unprepared spell not consumed; (L08) repeated cast/target attempts safe; (L09) 30ft radius/diameter semantics are source verified (30ft DIAMETER, not radius), with authored area membership until Geometry exists.

## 18. Detailed first-level spell review — 6/12: Magic Missile

**Primary source:** Mentzer 1983 Players Manual p.35 summary, p.38 discussion and p.40 detailed spell entry. **Classification:** direct damage. **Range:** 150ft. **Damage:** 1d6+1 per missile with automatic hit on a visible target under normal rules. **Special defence:** Shield grants Saving Throw vs Spells for each missile. **Number:** one missile at first through fifth level, then two additional missiles per five caster levels.

**Previously approved OWNER rule decision:** Magic Missile may be CAST and held as a hovering unreleased missile for one GAME TURN (10 minutes), later released at an eligible target; p.40 lists one round but the one-turn wording and hovering explanation are adopted as the intended Basic interpretation. Casting spends the memorized instance; firing a held missile does not spend a second. The engine stores active missile effect and one-time release flag, and removes it on expiry if unfired. The exact eligible release timing within combat-round procedure should be checked against Mentzer's initiative/magic-phase instructions rather than invented as a new free-action rule.

**Prototype graph:** caster-to-target edge checked at actual release, not only at original casting, for 150ft and has_line_of_sight=true; this is important if target changes. Fixture-authored distances are precomputed; no spatial calculations at cast or release. For a caster preparing a self-held missile, no enemy edge or target is needed merely to cast. Combat determines target eligibility, Shield, fixed-dice damage and expiry, not the DM LLM.

**Tests:** (M01) release to visible eligible target 149ft automatic hit and fixed 1d6+1; (M02) 151ft blocked; (M03) normal target no saving throw, Shield target makes one save per missile; (M04) delayed release within ten minutes; (M05) expired missile cannot release or do damage; (M06) casting consumes one prepared instance but delayed firing consumes none; (M07) target change between cast and release checked against current edge, not stale distance; (M08) repeat/stale release commits once; (M09) cannot cast when preparation unavailable; (M10) other caster levels/multiple missiles supported by generalized count logic, source-cited tests; (M11) release timing is not silently promoted to an unsupported free action.

## 19. OWNER SCOPE DECISION — Hold Portal deferred from initial combat Build (21 November 2026)

**This section supersedes all prior statements in this working document that the initial combat implementation or UAT must fully implement and test all twelve spells.** The overall level-one Magic-User **SpellDefinition catalogue still contains ALL TWELVE** spells, including Hold Portal as a valid original Mentzer Basic spell. However, the initial **functional Combat Build AIDM-DES-001.4.2 implements and tests ELEVEN spells only** , excluding Hold Portal. Hold Portal is explicitly **DEFERRED/UNSUPPORTED for gameplay** in this slice; it may appear as catalogue data but must not conjure a door or invent a held door effect, and unsupported casting attempts must fail safely.

**Owner rationale:** The current mocked battle has no movement and no door objects. Testing Hold Portal now would force artificial door-and-movement behaviour into an otherwise small combat prototype, which is outside the Sprint 3-ready scope.

**New separate deferred Build:** AIDM-DES-001.4.4 — Build Hold Portal once the environment supports meaningful door interactions. Before 001.4.4: (1) implement movement/traversal as appropriate under existing Geometry/Expedition workstreams AIDM-DES-018 and AIDM-DES-021; (2) AIDM-DES-018.4 — Build Door objects and basic open/close/movement interactions, representing doors as real scene entity nodes; (3) only then implement Hold Portal with 10ft target-range check, source-verified 2d6-turn duration, door HELD state, Knock and stronger-creature interactions and functional UAT.

**Revised near-term acceptance:** AIDM-DES-001.4.1 includes all 12 definitions, including Hold Portal with implementation_status=DEFERRED/UNSUPPORTED. AIDM-DES-001.4.2 includes eleven spell handlers, each with positive and negative tests, and a defensive test ensuring Hold Portal never invents unsupported mechanics. Remove the older Hold Portal gameplay tests H01–H10 in section 16 from current 001.4.2 UAT; move them to future 001.4.4, to be revalidated when real movement/door contracts are available. Ralt does not gain Hold Portal simply because it is in the global catalogue. No door fixture is required in the immediate magic-phase scenario. Existing mocked entity graph AIDM-DES-018.2 remains simple (pair distances and LOS boolean true). ALEK owns timing, priorities and Sprint assignments; all newly created dependent Builds are Project Backlog Unprioritized.

## 20. OWNER SCOPE DECISION — Read Magic deferred to independent exploration Build (21 November 2026)

**Supersedes the earlier immediate combat/playable spell count.** The all-twelve first-level Magic-User **SpellDefinition catalogue (AIDM-DES-001.4.1)** continues to include Read Magic and Hold Portal. Owner expressly chose to **defer READ MAGIC from the initial combat implementation** and requested its own Story, now created as **AIDM-DES-001.4.5 — Build Read Magic spell for exploration and magical inscriptions**. Hold Portal was separately deferred to AIDM-DES-001.4.4. Accordingly **AIDM-DES-001.4.2 implements/test TEN spells** : Charm Person, Detect Magic, Floating Disc, Light, Magic Missile, Protection from Evil, Read Languages, Shield, Sleep and Ventriloquism. Read Magic and Hold Portal must be explicitly marked deferred/unsupported by the current gameplay path; do not invent effects or consume resources from an unsupported preflight action. Any older 11-spell, 12-playable-spell or Read Magic combat-UAT wording is obsolete.

**Primary Mentzer source correction:** 1983 _Basic Players Manual_ p.40 states **Read Magic Range 0; Duration 1 turn** , NOT one turn per caster level (the previous oral description was inaccurate). It lets the caster read, not speak, magical runes and writing on scrolls, magical objects and spellbooks; prior writings deciphered via Read Magic may later be understood without another casting, per source. Do not conflate with Read Languages, learning/transcribing new spells or casting from scrolls; source text needs a real authored and authorised object/inscription source.

**Future AIDM-DES-001.4.5 functional acceptance:** use real exploration/text/inscription or item fixtures; valid and invalid cast, one-turn timekeeping, object/scroll text source protection, player-safe redaction, previously deciphered text, separation from inventory/scroll-casting mechanics; BON independent UAT when scheduled. Project Backlog Unprioritized. No Sprint or iteration commitment or change to Sprint 2. The next detailed review remains spell nine, Shield, unless the owner chooses a different spell.

## 21. SLEEP SHAPE VERIFICATION AND USER AREA-ORIGIN GRAPH PROPOSAL (21 NOV 2026)

**Verified primary source:** Mentzer 1983 Basic _Players Manual_ p.40 describes Sleep as covering a **40-foot by 40-foot SQUARE area** , not a circular radius (casting range 240 feet). Its shape must not silently become a 20-foot radius; that would be a separate deliberate house-rule decision, NOT a source correction. Source: <https://anyflip.com/cmjgl/gohd/basic/> .

**Owner 's reusable idea:** create a temporary focal/impact point as a graph node in the battle arena, then author pairwise distance_ft edges from it to all relevant combatants. For radial/circular spells or explosions (including future fireballs where rules specify a radius), the Combat Engine can use a single origin-to-combatant distance lookup to determine inclusion. This preserves the simple graph and makes the interface extensible without full geometry.

**Why Sleep needs one additional mock fact:** an equal distance from a point does NOT imply the same membership in a square. Example: if a 40x40 square is centred on a chosen point, a target 19 feet along an axis is inside; one 21 feet along that axis is outside; a target about 25.5 feet along the diagonal (offset 18ft,18ft) can still be inside. Therefore the initial fixture stores the spell-origin node and all pairwise distances as proposed, PLUS an explicit **in_effect_area** membership Boolean per target for Sleep's square footprint, until the Geometry Engine supplies square containment. It is not a universal area boolean for the whole world; it is keyed to a spell/area instance. Initial LOS edge Boolean stays TRUE as already approved. SpellDefinition preserves shape=SQUARE and width=40ft,height=40ft with primary-source ref; other future spells can have shape=CIRCLE and radius.

**Acceptance:** validate 240ft caster-to-focal-point range via graph edge, target membership via square membership mock, then 2d8 Hit Dice pool, immunity and no-saving-throw mechanics. Tests include two combatants at the same radial distance, with different square membership, and an invalid far focal point. Update AIDM-DES-018.2 simple graph seam and AIDM-DES-001.4.2 Sleep functional acceptance. No new separate Geometry Build, movement logic, or house rule is approved. Any proposed radius reinterpretation is a future owner rules decision, not implicit.

## 22. OWNER-APPROVED HOUSE RULE: Sleep uses 22.5-foot-radius circle (21 November 2026)

**Final owner decision: APPROVED** — AIDM's selected house-rule override changes Sleep's effect footprint to a circle with radius **22.5 feet** (diameter 45 feet), independent of any compass/grid orientation. Surface area: π×(22.5ft)² ≈ 1,590.43 sq ft, versus 1,600 sq ft for a 40×40-ft square (about 0.60% smaller). The purpose is equivalent coverage and straightforward deterministic area evaluation using the agreed mock spatial graph.

**Keep base rules distinct:** 1983 Mentzer Basic _Players Manual_ p.40 continues to define Sleep as a **40×40-foot SQUARE**. The 22.5-ft circle is an explicitly documented owner-approved AIDM house-rule overlay and MUST NOT overwrite the Mentzer base SpellDefinition. Implement configuration resolution so base and overlay stay separate, with ruleset/version, active overlay ID, provenance and approval date. All other Sleep mechanics (240-ft casting range, 2d8 creature Hit Dice, eligibility, saving throws, duration) remain governed by sourced Mentzer rules until separately amended.

**Mock geometry design:** create a spell target location as a temporary node _AREA_ORIGIN_ in the entity-to-entity graph. Give it authored distance_ft edges to the caster and combatants, and has_line_of_sight=true as for the rest of the initial fixture. Combat checks caster-to-origin distance ≤240ft, then selects eligible targets whose origin-to-target edge distance ≤22.5ft, inclusive. Do not recompute positional geometry at cast time. The previously proposed special square-membership Boolean is **NOT NEEDED for selected AIDM circle mode** ; reserve it or an eventual square containment provider only for a future run using untouched Mentzer square mode.

**Tests and story mapping:** AIDM-DES-001.4.1 tests base square metadata versus separately layered circular house-rule override. AIDM-DES-018.2 technical mock tests impact node and direct edge retrieval. AIDM-DES-001.4.2 BON functional UAT verifies targets at exactly 22.5ft included and beyond 22.5ft excluded, same-distance targets in different directions treated equally, origin within/beyond 240ft range, missing spatial facts handled safely, 2d8 HD selection/no-save/creature exclusions and no duplicate effects. Earlier square-footprint acceptance for the active AIDM fixture is superseded. The number of immediately implemented spells remains TEN, with Hold Portal and Read Magic separately deferred. No Sprint/iteration commitment has been made.

## 24. OWNER DECISION: Ventriloquism deferred to encounter/exploration (21 November 2026)

**Approved:** Ventriloquism is a voice-displacement/deception utility whose casting conditions can be deterministic but whose listener reactions are DM/Encounter/Expedition adjudications. The owner approved deferring playable implementation and independent BON functional UAT from the first combat Build. Created future Functional Build **AIDM-DES-001.4.6 — Ventriloquism for encounter and exploration deception** , in Project Backlog, Unprioritized, not scheduled. Preserve versioned Ventriloquism SpellDefinition as one of all twelve first-level Mentzer Magic-User spells under **AIDM-DES-001.4.1**. In the current combat engine, Ventriloquism must return DEFERRED/UNSUPPORTED before consuming a prepared spell or fabricating a monster reaction.

**Updated in-scope count:** **NINE** playable spell effects in AIDM-DES-001.4.2: Charm Person, Detect Magic, Floating Disc, Light, Magic Missile, Protection from Evil, Read Languages, Shield, Sleep. Separately deferred: Hold Portal (001.4.4), Read Magic (001.4.5), Ventriloquism (001.4.6). These supersede all previous ten/eleven spell counts. The original all-twelve technical catalogue remains intact. No existing sprint/iteration commitment altered.

**Remaining review:** Read Languages was skipped and is next for source-level mechanic and Build scope review. Avoid claiming all twelve mechanically reviewed until that review is completed.

## 25. OWNER DECISION: Read Languages deferred from combat (21 November 2026)

**Owner explicitly decided:** Read Languages is an exploration/written-text utility, not a combat spell. No further lookup or additional owner sign-off is needed to defer it. Its **playable implementation and BON functional UAT are removed from the current combat Build**. New separate future story: **AIDM-DES-001.4.7 — Build: Read Languages spell for exploration and written texts** , Project Backlog, Unprioritized. Source-specific range/duration and limitations will be verified under that Story; do not invent them now.

**Current authoritative scope, superseding all older nine/ten/eleven/twelve-spell gameplay count statements:** all **TWELVE** Mentzer Basic first-level Magic-User spell definitions remain in the versioned catalogue AIDM-DES-001.4.1, but only **EIGHT** spell effects are playable in immediate combat Build AIDM-DES-001.4.2: Charm Person; Detect Magic; Floating Disc; Light; Magic Missile; Protection from Evil; Shield; Sleep.

**FOUR separately deferred functional spells:** Hold Portal (AIDM-DES-001.4.4, requires real doors and movement); Read Magic (AIDM-DES-001.4.5, exploration/magical inscriptions); Ventriloquism (AIDM-DES-001.4.6, encounter/DM reactions); and now Read Languages (AIDM-DES-001.4.7, reading ordinary nonmagical foreign-language texts). Combat must handle an attempted deferred spell as DEFERRED/UNSUPPORTED before expending prepared spell or constructing fictitious effects; source rules for Read Languages are to be checked when its story is scheduled. The existing golden 3v3 combat fixture and Sprint 2 work remain untouched.

**Story synchronization complete:** AIDM-DES-001.4 Design, AIDM-DES-001.4.1 twelve-spell catalogue and AIDM-DES-001.4.2 eight-spell combat Build now reflect the owner's decision. Spell review can proceed to any unfinished mechanics only if the owner wishes; Read Languages is closed for current combat-scope decision.

## 26. OWNER DECISION — Detect Magic and Floating Disc out of combat (21 November 2026)

**Latest authoritative owner scope, superseding all earlier 8/9/10/11/12 playable counts:** initial Magic-User combat Build **AIDM-DES-001.4.2 implements SIX spells only:** Charm Person; Light; Magic Missile; Protection from Evil; Shield; Sleep. Both **Detect Magic** and **Floating Disc** are primarily exploration/logistical effects and were explicitly removed from the first combat slice by the owner.

**Six deferred functional effects:** Hold Portal — AIDM-DES-001.4.4; Read Magic — AIDM-DES-001.4.5; Ventriloquism — AIDM-DES-001.4.6; Read Languages — AIDM-DES-001.4.7; **Detect Magic — NEW AIDM-DES-001.4.9** (future magical discovery/exploration with scene and visibility facts); **Floating Disc — NEW AIDM-DES-001.4.10** (future carried loads, encumbrance, Bookkeeper and Expedition movement).

**Catalogue scope stays TWELVE:** Technical catalogue AIDM-DES-001.4.1 still retains source-backed definitions for all twelve first-level Mentzer Magic-User spells, including the six deferred spells. Implementations in combat must safely reject deferred functionality before expending prepared spell resources or creating fabricated effects; positive gameplay tests and independent BON UAT belong to each future Build. No change to Ralt's actual known or memorized spells, accepted 3v3 fixture, Sprint or Iteration.

**Record alignment:** AIDM-DES-001.4 parent design, AIDM-DES-001.4.1 catalogue and AIDM-DES-001.4.2 renamed six-spell combat Build all updated to reflect owner choice. New deferred Builds .4.9 and .4.10 are in Project Backlog Unprioritized, with no assigned developer, estimate or Sprint. The approved AIDM Sleep house-rule radius of 22.5ft remains unchanged and is a separate overlay on the source Mentzer 40ft × 40ft square.

## 23. Six-spell playable Combat prototype UAT and active-effects/time design (21 Nov 2026)

**OWNER DECISION:** build six spells: **Charm Person, Light, Magic Missile, Protection from Evil, Shield, Sleep**. All 12 Mentzer definitions remain in catalogue 001.4.1. The six other spells retain separate deferred work. UAT record **AIDM-DES-001.4.2** now contains detailed U01–U06; each is a separate Ralt synthetic preparation/encounter fixture, not proof that canonical Ralt memorised all spells. Preserve original Alho/Evro/Sho 3v3 regression.

### UAT case matrix

**Case** | **Positive, negative and state/time oracle**  
---|---  
U01 Charm Person | Eligible orc within 120ft: fixed failed Spells save creates CHARMED status and changes hostile behaviour only to source-backed extent. Successful save: no effect. Invalid creature, out-of-range, retry, periodic save schedule tested as supported by Mentzer.  
U02 Light | Cast at an orc's eyes within 120ft. Failed saving throw: BLINDED and cannot attack; passed save: not blinded, source-defined light appears behind. Expiry after 6+caster level turns, no unintended persistence. Environmental illumination stub does not require full lighting geometry.  
U03 Magic Missile | 150ft source range; seeded d6=4 yields 5 damage upon legal release without Shield; cast spends preparation once. A held missile persists up to 1 game turn per approved interpretation, then expires. Later-target range/visibility rechecked; duplicate releases have one outcome. Shield allows its special save for each incoming missile.  
U04 Protection from Evil | On Ralt: incoming attack -1 and Ralt save +1, verified by raw/modified fixed dice and journal; reversion on expiry. Ordinary orc can still attack. Source-eligible enchanted contact barrier, its exception if Ralt attacks and lack of double-stacking tested in separate synthetic variant.  
U05 Shield | On Ralt: AC 2 missiles, AC 4 other attacks, special Saving Throw vs Spells for Magic Missile. Attack result differences evidenced using fixed dice. End at source-backed 2 turns; base AC untouched and effective AC restored; interactions and duplicate commands safe.  
U06 Sleep | Ralt casts on temporary AREA_ORIGIN graph node within 240ft. Pairwise authored origin-to-actor distances include inside at 22.5ft and outside at 22.6ft; selected AIDM house rule overrides original Mentzer 40x40-foot square with circle radius 22.5ft. 2d8 HD dice from fixture; source-verified creature eligibility, no save, ASLEEP prevents actions, approved waking/expiry; no invented square containment when house overlay inactive.  
  
### Minimum active-effect architecture — now, AIDM-DES-006.3

Every combatant/monster has authoritative ActorState and **zero to many effect instances** , with stable ID, source, target, ruleset/overlay, applied time, expiry, parameters, and one-time event identity. Support CHARMED, BLINDED, ASLEEP, SHIELDED, PROTECTED_FROM_EVIL, unreleased hovering MAGIC_MISSILE; an AREA_ORIGIN is a **spatial graph node** , not a condition. Effective AC, saving throws, attack eligibility and temporary modifiers are **derived** from active effects rather than mutating permanent stats and reversing the delta later. Distinguish HP-derived alive/dead and broad 'healthy' state from additive effect instances; extension allows Poisoned, Paralyzed, Drunk etc later, but these mechanisms are NOT built merely for this six-spell slice.

Current Combat Engine supplies a **minimal deterministic in-game clock** with round/phase ticks, exact-once effect lifecycle and explicitly controlled passage of turns; never equate one round to one 10-minute turn. Multiple effects may overlap and expire independently. Define a future periodic on_tick contract (e.g. HP loss per round) but don't invent a poison damage mechanic or wall-clock scheduler. Replays and duplicate clock advances do not process ticks twice.

### Deferred master game clock — AIDM-DES-017.2

A new **Design Story** is in the unprioritised Project Backlog for the eventual cross-module timekeeper spanning Combat, Expedition, Encounter, rest, Bookkeeper and durable actor/object effects. It will own canonical game-time progression, pause/resume, timed events crossing encounter boundaries, persistent effects, per-round state updates with source-backed mechanics, replay and versioned provenance. It must reuse rather than replace the narrow 006.3 effect/clock interface. Not a dependency for initial spell UAT.

### Proof/evidence

For every UAT case capture browser user phrase and player-safe DM response through current Meta/DM/Combat flow, fixture and synthetic Ralt spell preparation, source and AIDM house overlay, encounter state before/after, spatial graph facts, prescribed dice and effects/time expiry events, actual vs expected result, code SHA/build and runner result. Direct deterministic Combat fixture is the exact-rule oracle; browser integration is functional smoke evidence with unsupported claims prevented. No assertion of implementation or UAT PASS until developer code exists and BON has tested it. UAT occurs in a scheduled iteration before Complete, never in release End. ALEK owns scheduling and capacity.

## 24. Owner approval — sequencing and demonstration (21 Nov 2026)

**APPROVED.** AIDM-DES-006.3 (minimal combatant active effects and deterministic clock) is a **hard Technical Build prerequisite** for AIDM-DES-001.4.2 (six functional Magic-User spells). Developer must show Ralt successfully casting each of six spells through the EXISTING Browser → Meta → DM → Combat → DM → Browser prototype, with fixed-dice deterministic oracle and archived before/after actor states, timed-effect/expiry journal, graph evidence where relevant and exact source SHA/test receipt. BON carries out independent Functional UAT U01–U06 only after developer TEST and demonstration, within a normal iteration and prior to Complete. No UAT in 2.END release. Master game-timekeeper Design AIDM-DES-017.2 is non-blocking and deferred. No Sprint, developer or time assigned here: ALEK retains project scheduling authority.

## 25. FINAL RECONCILIATION AND DESIGN CLOSURE — 21 November 2026

**AUTHORITATIVE FINAL BASELINE.** Project Owner approved completion of AIDM-DES-001.4; actual design time **2.00 hours** ; Airtable Stage **Complete**. This signed-off summary supersedes historical provisional spell counts, outdated future-build commitments and square-area mock instructions where they conflict. It closes Design only, NOT developer Builds or UAT.

**Catalogue:** AIDM-DES-001.4.1 defines ALL TWELVE Mentzer Basic Magic-User first-level spell definitions, versioned/source-cited, with separate known spellbook/prepared-spell/casting/resource models. **Functional six-spell Combat Build AIDM-DES-001.4.2:** Charm Person; Light; Magic Missile; Protection from Evil; Shield; Sleep. **Deferred six:** Hold Portal .4.4; Read Magic .4.5; Ventriloquism .4.6; Read Languages .4.7; Detect Magic .4.9; Floating Disc .4.10. Deferred spells remain defined, are UNSUPPORTED for executable combat actions, and must not falsely spend preparations or generate effects. Later DB integration .4.3 and Cleric review Design .4.8 are separate.

**Prerequisite sequence:** 001.4.1 catalogue + 018.2 mocked spatial graph + existing dice/Combat/HTML path; **006.3 actor multiple-active-effects and minimal deterministic Combat clock is a hard Technical Build prerequisite of 001.4.2** ; then developer code/tests, six demonstrations of synthetic Ralt casting each via Browser → Meta → DM → Combat → DM → Browser, evidence capture, and independent BON Functional UAT U01–U06 in normal iteration before Complete. Original 3v3 regression remains untouched. No current prototype spell PASS implied. The future full cross-module timekeeper **Design 017.2 is NON-BLOCKING** ; persistent house rule DB 003.1 also deferred.

**Owner-approved rules:** Mentzer Sleep base area is 40×40-ft square (1,600sqft); selected AIDM house-rule overlay is a 22.5ft radius circle (approximately 1,590sqft) centred on temporary AREA_ORIGIN spatial graph node with explicit caster/target distances. Preserve base separately; no blanket automatic rectangular-to-circular conversion. Magic Missile may hover unreleased for one game TURN (10 minutes) under owner-selected source reading; note printed one-round conflict, spend prepared resource at cast only, release or expire exactly once. Every combatant can have multiple typed timed effects; effective AC/condition/bonuses derive from active effects while base state is preserved. Minimal combat clock handles proper round/turn timing and exact-once expiry, without prematurely implementing full timekeeper or invented poison/DOT/drunkenness mechanics.

**Six Ralt acceptance suites:** U01 Charm (eligible orc, fixed success/fail save and changed behaviour), U02 Light (blind vs successful save, expiry), U03 Magic Missile (fixed 1d6+1 damage, delayed release, Shield save and expiry), U04 Protection from Evil (attacks −1, saves +1, enchanted contact rules), U05 Shield (AC2 missiles / AC4 other attacks, special Magic Missile saves and expiry), U06 Sleep (240ft caster-to-area-origin, 22.5ft inclusive radial membership, 2d8 HD eligibility/no save, timed sleep and waking). Each uses independent synthetic Ralt preparation and fixed dice, captures HP/AC/resources/effect state before/after, graph and clock events, source SHA, deterministic oracle and browser evidence. Detailed case requirements maintained in Airtable 001.4.2 and preceding OneNote section 23.

**Developer-stage verification not design blockers:** cross-check exact Mentzer 1983 Players Manual pp.35 and 37–40 and DM combat procedure p.3 for Charm duration/repeat saves, Light targeting/expiration, Shield and Magic Missile special saves, Protection enchanted creature barrier, Sleep HD selection and waking, and condition stacking. Mark uncertain rule cases TBC until verified; don't import AD&D/5e. No hidden claim of finished executable tests. ALEK retains Sprint/Iteration, developer, prioritisation and estimate authority; all child future work stays backlog until planned.

## 23 November 2026 — OWNER DECISION: SPELL CATALOGUE, SPELLBOOK, MEMORISATION

**Current owner-governing amendment.** Three separate spell concepts are mandatory: **(1) all spells in the supported ruleset master catalogue; (2) the individual character 's known-spell spellbook; (3) spells the character has actually memorised/prepared for casting.**

**Responsibility** | **Authoritative owner** | **Story** | **Boundary**  
---|---|---|---  
Master SpellDefinition catalogue | Existing PEQUOD SQL Server DnD spells schema, audited/migrated as needed | AIDM-DES-001.4.1 | Source/ruleset-versioned definitions, independent house-rule overlay, all supported levels/classes extendable; initial 12 verified first-level Magic-User spell definitions; no auto-grant to a character  
Per-character spellbook entries (spells known) | PEQUOD SQL Server, linked to canonical spell definition and character | AIDM-DES-001.4.1 | Permanent known-spell membership and acquisition provenance; a known spell is not necessarily memorised or available to cast  
Memorised/prepared and expended spells | Expedition Orchestrator as functional owner; Bookkeeper/authoritative character-state API for durable mutable resources | AIDM-DES-021 and new AIDM-DES-021.1 | Source-valid selection, preparation, casting expenditure, recovery on valid expedition/rest events; shared Timekeeper only supplies elapsed game time  
Spellcasting effects in Combat | Deterministic Combat Engine consuming source spell definition and authorised prepared availability | AIDM-DES-001.4.2 | Validate, consume via resource-owner API, execute six approved playable combat spells; synthetic preparation fixture permitted until Expedition implementation, not claim of full lifecycle  
  
**PEQUOD implementation caution:** 001.4.1 must INSPECT existing spell table and related character/known-spell schema before writing DDL, agree owner-approved migration/rollback, seed verified initial definitions idempotently and link actual character spellbooks. Do not create a second parallel Python-only canonical catalogue, duplicate source definitions per character, assume a table layout, or invent Ralt's memorised slots. Existing 001.4.3 original database-integration Build is now a candidate for descope because its scope has merged into revised 001.4.1; current Airtable Stage not changed pending owner grooming.

**Non-change:** six executable current Combat spells remain Charm Person, Light, Magic Missile, Protection from Evil, Shield, Sleep. Six other first-level definitions remain in master catalogue but gameplay is deferred to individual stories. Sleep's approved house-rule circle is an overlay, not a replacement for original Mentzer square. This amendment supersedes earlier Python fixture-only and Spellbook/PreparedSpell-in-one-Story clauses; historic text retained to preserve decisions.

**Planning:** 001.4.1 expanded SQL/persistent scope requires re-estimation and Functional BON UAT; new 021.1 remains Project Backlog Unprioritized, no Sprint3 allocation. Bon elaborates contract and developer backlog. User's PEQUOD database has not been modified by this OneNote/Airtable grooming action.

DES-001.7.3 implementation cross-link (29 Nov 2026): [shared saving throw tool](https://github.com/glade90/aidm/pull/38) supplies target SaveAs lookup, signed source-bound modifiers, selected d20 and replay-safe result. DES-001.4.2 should invoke it after verifying legal spell target/phase and apply its own verified consequence. Charm Person and eye-targeted Light use the same save category; Sleep does not gain an initial save. Current tests exercise prospective interfaces only; actual spell runtime not yet built.

## 27 December 2026 — BON design reconciliation (DES-001.4.11)

**Status:** Design submitted for ALEK review; not finally accepted. The DES-001.3.2 missile integration/G17 gate remains open (COMBAT-012 and COMBAT-013, Ralt fixture pending). Do not promote the casting story until the prerequisite and owner rulings below are satisfied. No runtime implementation, SQL write, migration or functional UAT is included here. This amendment governs the next build over earlier design drafts where they conflict.

**Evidence baseline:** main `f4101837eef001b430a45ab07315575c8350fe3b`; existing December 23 Airtable design; approved Mentzer Basic combat compilation and previous owner decisions; SQL catalogue export `Spells-export(1).csv` dated 19 October 2026 (not a live PEQUOD query). Consult the exact active SQL key (ruleset MentzerBECMI, Magic-User, level 1, spell identity/version) and verified rule excerpts at execution, not a copy of this matrix. Catalogue documentation: [DES-001.4.1](../SPELL_CATALOGUE_DES_001_4_1.md); [saving throws](../SAVING_THROWS_DES_001_7_3.md); [illumination](../ILLUMINATION_018_2_3.md); [conditions](des-006-combat-state.md); [Bookkeeper](des-017-bookkeeper.md). Prior owner overlays: Magic Missile one exploration turn (DES-001.4.1:OWNER-2026-11-21:MISSILE-TURN-v1); Sleep circular area (HR-001:v1:OWNER-2026-11-21, radius 22.5 ft). The raw spell entries retain the original rules. Verify exact edition/page locators against approved source before prompt release; differences in page indexing are not new rule authority.

### 1. Authority and implementation inventory

| Capability | Exists in reviewed main | Required delta |
|---|---|---|
| Spell source and preparation | spell_catalogue.py exact active reference lookup and overlay selection; spell_handoff.py test-only prepared-instance / spend contract | DES-001.4.2 integrates these with legal declarations, spend receipts and authoritative phase execution. No extra spellbook or catalogue. |
| Conditions | ConditionStateService, sealed event authority, apply/remove/expiry, versioned receipts; CombatConditionRuntime and committed melee trigger bridge; ASLEEP already used in action/movement checks | DES-006.3 extends same service with source criteria, instance identity, composition and generic eligibility hooks; attach in all encounter configurations, including without lighting. No second condition ledger. |
| Clock | GameClock: 10-second combat rounds, 600-second exploration turns; existing minimum combat time settlement and Bookkeeper sync | Process effect deadlines on authoritative clock advancement/checkpoints, including end-of-combat settlement. Never a second clock or wall time. |
| Saves | SavingThrowTool / CombatSaveResolver, Save As reference, signed modifiers, deterministic d20 and replay | Extend context with active effect criteria and applicable save modifiers; actual spell calls in 001.4.2. No duplicate saving-throw engine. |
| Combat modifiers | CB-06 batch modifiers, source-bound evidence, standing/round scope and dependency invalidation; currently primarily melee hit/damage | Extend/reuse shared interface for action permissions, derived AC, missile/other hit and save contexts; no hardcoded spell-name cases. |
| Geometry and light | Reviewed mandatory movement; computed positions, distances, LOS, per-observer visibility, illumination; Bookkeeper light source/clock lifecycle, fixed or anchored sources | Reuse geometry facts; add generic point/area query and trusted dynamic magical source registration/removal if missing. Existing SQL light profile is Cleric Light; do not treat its 12-turn duration as MU Light or add SQL migration in this story. |
| Magic execution | Engine has magic phase scaffold, rejects unimplemented active magic; ordinary missile scheduler and tied initiative exist | 001.4.2 activates typed CAST/RELEASE, phase and tied-initiative handling. No spellcasting in 006.3. |
| Model contracts | Versioned/hash-pinned prompt registry, typed combat plans, evidence validation | Extend in-place with separate reviewed version and typed effect proposal/criteria; retain old no-effect behavior. No unreviewed prompt release. |

### 2. DES-006.3 — reusable encounter-scoped effects contract

Names below are logical interface names, not a mandate for new classes in isolation. COSTA should adapt the existing services and preserve their authority boundaries.

- **Rule input:** immutable source identity, ruleset/edition/version, active SQL text snapshot, source references and approved overlay IDs, caster/recipient/source actor IDs, verified target facts (class/level, creature type, HD including bonus, intelligence, allegiance, equipment, conditions), authoritative spatial and clock facts. Missing or contradictory facts are UNKNOWN; no inference from creature name, current HP or narration. Present actor-visible facts only to player/NPC planners; referee/effect resolver may see authoritative facts as necessary.
- **Effect proposal:** source-bound typed plan returned by LLM; supported generic operations include APPLY_CONDITION, APPLY_MODIFIER_CRITERIA, APPLY_DEFENCE_CRITERIA, GRANT_PENDING_RESOURCE, CONSUME_PENDING_RESOURCE, CREATE_LIGHT, REMOVE_EFFECT, DAMAGE, SAVE_REQUEST, SELECT_AREA_MEMBERS. Each operation names typed recipients/anchors, evidence, formula or bounded dice specification where applicable, dependencies and timing. No executable code or arbitrary expressions. Python validates legal operation, authorization, exact source linkage, subject/account/resource ownership, mode, state/clock version, range/visibility and numeric bounds. Distinguish source interpretation from mechanical validation: Python cannot prove arbitrary prose semantics; approved spell fixtures and owner review are mandatory for semantic correctness. Unknown/conflicting rules return NEEDS_RULING; invalid/stale proposals refuse without mutation.
- **Canonical effect instance:** effect_id; encounter_id; source_action_id/cast_id; source rule identity/version/hash, exact natural-language criteria plus overlay references; condition/effect type (data, e.g. ASLEEP, CHARMED, PROTECTED_FROM_EVIL, SHIELDED, BLINDED); source/caster ID; subject actor/object/point reference; activation game timestamp; expiry deadline or event-driven/indefinite marker; optional next-check deadline; structured parameters including rolled quantities and remaining uses; stacking group/policy; lifecycle state, version, removal reason, child IDs (e.g. light source). Keep immutable criteria and source facts alongside current state. Store instance-wise, not one overwriteable boolean per actor; expose aggregate active conditions through existing read API. No side or owner reassignment merely because an effect is applied.
- **Authoritative operations:** preview(proposal, context/version) is read-only and spends no dice/time; apply(validated authority, event_id), remove(effect_id, verified reason, event_id), consume_use(effect_id, quantity, event_id), process_due(clock receipt), query_effects(subject/context), derive_action_permissions(context), derive_defence(context), derive_modifiers(context). All mutators run through Bookkeeper/condition authority, return changes plus receipts, and are idempotent by logical event IDs; changed payload on same ID conflicts. Use existing combat state and journal transaction/checkpoint machinery, including deterministic dice and replay. Model cannot write HP, AC, condition state, time, visibility, or roll values directly.
- **Resource/effect arithmetic:** LLM selects source-authorized damage formula, dice count/sides, modifiers, allocation and conditional consequence; Python rolls, computes, applies and logs. Reuse bounded typed arithmetic (integer constant/add/multiply and validated dice pools), existing hit/damage and saving-throw pathways. Validate entire proposed logical step before RNG; replay reuses already committed rolls/receipts. Failed save applies only the authorized consequence. No fabricated damage on miss, illegal attack, successful negation or expired resource. Ordinary ongoing effects are not a new spell cast and consume no additional prepared slot.
- **Criteria evaluation:** pass natural-language criteria, not merely condition labels, to the LLM modifier/permission assessment with attack kind, source/target, enchantment classification, save category, current positions, conditions and relevant event facts. Model proposes scoped signed modifiers, allowed/denied action predicates, effective AC candidate and events; Python validates scope/source and applies deterministic aggregation. No arbitrary model rewrite of base AC/HP or bypass of existing geometry/engagement rules. For descending AC use minimum of current applicable effective base AC and a protective AC candidate (no double counting equipment/DEX); derive per incoming attack context. No duplicate contribution from same effect/source; conflicting same-group effects fail closed until stacking policy approved; independent effects coexist and remove independently. Restrictions intersect (denial wins); modifiers from distinct authorized sources combine according to reviewed profile; do not blindly stack duplicate copies of same spell. Do not call model per rendering frame or time tick: reuse approved predicates and invalidate cached assessments when relevant rule, condition/effect, geometry, equipment, target, action or clock facts change.
- **Lifecycle:** exact expiry when authoritative now >= deadline; repeat-save/event triggers are separate verified events and not expiry by themselves. Remove only identified instance and linked child sources; no reset of unrelated conditions or equipment/base AC. Duration is in game time; round/turn conversion from GameClock, not count of LLM turns. Reconcile after each relevant committed clock/position/state event and before actions. For longer-than-encounter states report remaining effect and next due event at encounter close; this design does not persist, simulate off-screen time, or imply a Charm expires merely because the encounter ended. Expedition persistence remains deferred.
- **Magical illumination adapter:** create/remove a trusted ephemeral light record linked to effect_id using existing Bookkeeper/LightLedger and geometry projection. Actor/object anchors follow authoritative movement, point anchor remains fixed, radius exact, no hands/fuel or normal torch manipulation, no FULL_DAYLIGHT. Use validated MU-specific duration/radius from active spell source, not the Cleric SQL profile. If existing ledger profile validation prevents it, introduce generic source-validated transient profile/registration, no DDL, duplicate timer, or second spatial implementation. Expiry/removal is exact once; viewer, visibility and target legality refresh from same position/light fact snapshot. Unseen sources/subjects remain private; public damage/redacted journal behavior preserved.
- **Integration checkpoints:** read-only declaration and NPC planning must see current criteria and legal actions. Revalidate at committed movement and action resolution, after hostile/ally effects and expiry, and for both tied-initiative lanes under existing simultaneous exchange semantics. A state change cannot undo an action from an already-resolved prior phase. Keep private referee receipts and redacted player output consistent. Model transport/semantic repair failure does not invent an effect; preserve committed steps, prevent duplicate dice/actions; bounded repair or actionable unresolved receipt.

### 3. DES-001.4.2 — actual casting contract (separate build)

All six use pre-initiative natural-language declaration with exact caster/source spell/prepared instance, target mode and target/point as required. Caster must be authorized, conscious and able to speak, gesture and concentrate; casting is stationary and uses the round action, not a simultaneous physical attack or move. Validate against active conditions, geometry and preparation before accepting. Invalid pre-declaration, ambiguous targeting or unauthorized orders consume no slot, dice, initiative or clock. On legal cast or verified interruption losing the spell, consume the prepared instance exactly once via the existing test handoff/receipt. Known spell does not imply prepared; do not invent Ralt's real slots. At phase, revalidate current target facts; loss of target and interruption cases not settled by the approved rule need explicit policy before execution (R1/R2 below). No 5e concentration checks.

Use Mentzer side sequence morale/movement/missile/magic/melee; winning side completes its sequence subject to existing approved delayed-missile overlay/tied behavior. Extend scheduler with magic lane rather than abusing melee/missile or applying all effects at declaration. In simultaneous same-phase exchanges use the existing snapshot/commit semantics; no arbitrary actor-order advantage. Earlier committed effects may change later legal actions. Current delayed-missile ordering crossing a new magic phase needs explicit review (R2). Model interprets verified spell text into typed proposals; Python validates, requests saves, rolls and applies authorized effects through 006.3. Prepare synthetic Ralt slots per independent fixture; keep canonical known/master catalogue and real current preparation unchanged. No Expedition, spell recovery, leveling, SQL changes or additional spells in scope.

### 4. Six-spell reconciliation

The following mechanics are source-backed or previously approved overlays. Specific unresolved cases are isolated in section 5; do not silently translate a recommendation into an owner ruling. Each spell has the common declaration, interruption and single prepared-spend contract above. Durations start on successful activation unless the source says otherwise.

| Spell | Delivery and saves | Effect, duration and expiry |
|---|---|---|
| Charm Person | One eligible living human-like creature, <=120 ft; save vs Rods/Staves/Spells on cast. Exclude animals, magical creations, undead and non-person/fantastic creatures per verified source; approved draft excludes HD >=6 and larger than ogre; eligible orc fixture. Recheck target visibility/LOS per R3. | Failed save creates CHARMED linked to caster. Treat caster as friend, obey understandable simple commands subject to nature/self-preservation; no direct party/ownership flip, guaranteed obedience or new hardcoded AI doctrine. Caster harming subject breaks charm; attacks by others permit defence, not automatic global removal. Repeat saves: INT 13–18 daily, 9–12 weekly, 3–8 monthly (calendar convention R4); successful repeat removes only that charm. No fixed short combat duration. |
| Light (MU level 1) | <=120 ft to allowed point/object/creature eyes; eyes only save vs Spells; success does not blind and light appears behind victim (placement needs R5). Other normal illumination uses no creature save. | Illumination radius 15 ft (30-ft diameter). MU duration 6 + caster level exploration turns; level 1 = 7 turns = 4200 seconds, NOT Cleric 12 turns. Failed eye save applies BLINDED; cannot attack under source; movement/casting boundary R5. Light source vs eye condition use linked effects as appropriate to reviewed rule; expire at same lawful deadline. No daylight; anchor follows object when applicable; no fuel/hands. |
| Magic Missile | Visible legal victim <=150 ft at release, no attack roll; automatic damage per missile 1d6+1, unless negated by Shield save. Level 1–5 one missile, +2 per five further levels where verified. Not an ordinary bow shot: no physical range-band, cover hit, DEX attack or engagement penalty by analogy; visibility and spell-specific defenses still apply. | Pending magic missile(s), approved one-turn lifetime = 600 seconds rather than raw one round. Immediate or later release each missile once, no additional prepared spend. Each Shield-protected missile gets special save vs Spells; success negates that missile, failure rolls damage. Protection from Evil does not block Magic Missile. Release action/phase R6 approved 28 Dec: an immediate release is part of casting's magic action; a later release uses that round's combat action in the magic phase, no second preparation spent. No damage if expired or no valid target. |
| Protection from Evil | Self; no initial save, no ranged target. | PROTECTED_FROM_EVIL for 6 turns = 3600 seconds. Enemies' attack rolls -1 against protected caster; caster saves +1. Enchanted creature contact barrier with source-authorized exceptions including missiles; ordinary non-enchanted foes may still attack. Caster attack can end contact protection; numeric modifiers remain, barrier extent R7. Do not treat all monsters as enchanted or prohibit magic missiles. |
| Shield | Self; no initial save. | SHIELDED for 2 turns = 1200 seconds; descending AC 2 vs missiles and 4 vs other attacks, keep better current applicable defence. No permanent AC overwrite or physical hand occupation. Special save vs Spells for each Magic Missile; coexist with PFE save modifier once. Expiry recomputes without changing base equipment/statistics. |
| Sleep | Area origin <=240 ft; raw 40 x 40-ft square, approved HR-001 circular radius 22.5 ft inclusive. Geometry determines members at execution, not token drawn size. Roll 2d8 total HD budget; eligible living creatures <=4+1 HD; excludes undead and source-specified large creatures. No initial save. Target visibility/area policy R3 and HD allocation R8. | ASLEEP: incapacitated, cannot move/attack/act; one 4d4-turn duration roll per cast (source-backed duration, proposed shared result), independent target instances sharing cast ID/deadline. Verified physical waking removes only that subject's sleep; no invented wake on noise. Source allows killing sleeping creatures with edged weapon in one blow; timing/attack resolution R8. No generic automatic death rule for all incapacitated conditions. |

### 5. Owner/source decision register (must not be silently resolved)

- R1 — Interrupted casts: source establishes stationary concentration and loss when interrupted. Confirm exact interrupt events (damage vs any successful hit, forced movement, inability to speak/gesture, condition applied before magic), and whether a target becoming unavailable after declaration loses the slot or permits re-selection. Recommended invalid declaration never spends; verified interruption spends; no new target unless explicitly authorized.
- R2 — Initiative: confirm ordering of existing HR delayed missile lane relative to magic and tied simultaneous effects (e.g. a simultaneous Sleep and another cast). Preserve existing accepted phase behavior; propose same-phase snapshot for simultaneous effects, earlier phases committed before later.
- R3 — Visibility: targeted unseen attacks prohibited by owner; Magic Missile explicitly visible. Confirm Charm/eye-Light target visibility and LOS; confirm whether a known unlit point may be used for non-eye Light/Sleep area and whether obstruction blocks delivery. Do not broaden the rule to all self/area effects automatically.
- R4 — Charm: confirm exact calendar definition of monthly repeat saves, missing INT and HD classification boundaries from approved edition; no off-encounter scheduler. No assumed month seconds. Daily/weekly scheduling supported where clock facts suffice.
- R5 — Light: specify successful eye-save placement "behind" when no authoritative facing, and whether failed eye Light also illuminates surroundings. Confirm BLINDED beyond no attack (ordinary movement, spellcasting), given broader compiled blindness text. Do not invent facing or movement rules.
- R6 — Magic Missile release: one-turn lifetime approved; action cost and phase resolved by owner 28 Dec (see controlling amendment below): immediate release within cast's one magic action, delayed release declared as one magic action with no additional preparation spent. Invalid-target handling is source/context adjudicated; multi-missile ordering beyond first-level fixture scope. No free additional attack.
- R7 — Protection from Evil: confirm whether caster attack permanently drops the entire contact barrier, only against attacked creature, or allows contact under other source-specific conditions; numeric benefits continue per rule. Enchanted classification must be sourced, not a creature-name heuristic.
- R8 — Sleep: confirm source-backed HD allocation order, tie-break, leftover budget, plus/fractional HD and PC/NPC conversion; confirm whether 4d4 duration shared and exact wake/edged-weapon action/roll mechanics, including simultaneous effects. Proposed lowest eligible HD first if verified; no source-backed tie rule yet. Never substitute HP for HD; no invented auto-hit or random tie rule.

Approved overlays (one-turn missile, 22.5-ft Sleep radius) are not reopened. Owner rulings must be recorded with source/overlay/version before dependent runtime acceptance. Generic 006.3 mechanics can be developed after ALEK's scope approval using synthetic typed effect plans without pretending unresolved spell details are settled.

### 6. Acceptance — DES-006.3 technical, deterministic (no live spellcasting)

| ID | Scenario | Expected result |
|---|---|---|
| E01 | Source-linked synthetic effect on an actor, valid and invalid provenance; replay and changed payload | Exactly one authoritative effect/receipt; full natural-language criteria recoverable; invalid/stale/no-authority fails closed; no dice/time or partial mutation. |
| E02 | Two independent effects, repeated same source, remove one | Independent IDs; explicit stacking policy; duplicate contribution prevented; remaining effect and base stats intact. |
| E03 | 10-second clock advances, exact deadline boundary, exploration-time settlement crossing multiple deadlines | Valid before deadline, removed at equality, exactly once; no read/prompt/wall-clock expiry; works with and without physical light. |
| E04 | Synthetic condition with criteria restricting attack/move; then remove | Eligibility determined from validated criteria, not spell name; NPC/planner and execution agree; unrelated actions and state preserved; no attack dice on refusal. |
| E05 | Attack-context descending AC candidates with baseline AC 9 then AC 1 | Missile AC2 vs other AC4 where supported; AC1 not worsened; expiry restores underlying defence; no permanent AC mutation or double DEX. |
| E06 | Source-scoped -1 enemy hit, +1 target save plus independent defence | Correct signed modifier only in applicable context; dedup, dependency invalidation, exact dice/result; existing save path reused. |
| E07 | Verified event-driven removal, repeat-save due event, pending use with deadline | Only named instance/quantity changes; repeat event once, successful negation/no damage; expiry invalidates remaining uses; duplicate receipt never rerolls. |
| E08 | Generic geometry point/anchor light radius 15, lifetime 4200; continuous movement/expiry | Exact in/out boundary, source follows object, fixed points remain fixed, no fuel/hand/daylight, viewer/LOS/target legality refresh; no mutation to SQL or Cleric profile. |
| E09 | Invalid model proposal, transport failure, mixed effects and current-state change before commit | No unauthorized state; bounded repair/status; preserve committed receipts and existing phase rules; no leaked unseen identity. |
| E10 | Existing condition, damage, melee/missile, illumination and no-effect encounters | Accepted behavior unchanged; canonical full CI on exact candidate; no spell cast, preparation spend or migration in this story. |

Use fixed dice and stubbed source-backed proposals for mechanics; a small approved versioned model-contract evaluation demonstrates criteria actually supplied to interpretation, not just injected expected modifiers. Keep test fixtures explicitly synthetic. No functional UAT of actual spells in 006.3.

### 7. Acceptance — DES-001.4.2 functional (after rules, E01–E10 and missile dependency)

| ID | Independent Ralt fixture | Expected observable result |
|---|---|---|
| U01 Charm | Eligible orc at 120 ft, out of range, ineligible creature; fixed success/fail and break/repeat event | Invalid no spend/dice; success negates; fail CHARMED with caster-specific criteria, no side rewrite; verified break/repeat removes only own instance. |
| U02 Light | Point/object at 120 ft, inside/exact/outside 15-ft radius; eye success/fail; move anchor, expire | Valid illumination and immediate GeoGraph/visibility updates; failed eyes BLINDED and cannot attack; successful save no blind; placement per R5; expires at 4200s (not 7200), no daylight. |
| U03 Magic Missile | Visible at 150 ft, beyond/dark; fixed d6=4, release now/later/expiry, Shield success/failure | 5 damage without attack roll on unprotected legal release; Shield success 0, failure 5; one prepared spend, no reroll/double release, expired missile cannot fire. |
| U04 Protection | Self cast; ordinary/enchanted attackers, contact/missile, fixed saves, caster attack and expiry | -1 attack/+1 save once, correct contact restriction/exception and R7 removal, 3600s expiry; no block of Magic Missile. |
| U05 Shield | Incoming missile/other, stronger base AC, overlap PFE, multiple magic missiles | AC2/4 or better base; per-missile save, PFE +1 where applicable; no permanent equipment changes; 1200s expiry independently. |
| U06 Sleep | Origin 240 ft, exact/just outside 22.5 ft; eligible/undead/large and mixed HD; fixed 2d8 and 4d4; wake/expiry | Correct deterministic area membership/budget per R8, no save, ASLEEP inhibits actions, independent waking and expiry; no overspend or hidden target leakage. |
| U07 Cross-spell | Unprepared/unknown spell, invalid hands/conditions, interruption, different initiative outcomes, duplicate/retry, expiry and combat settlement | Common declaration/spend/phase contract; no unauthorized spend or mutation; same-phase behavior and lost spell per R1/R2; unaffected actions retained; trace and viewer agree. |

Record source SHA, pinned prompt/model/profile, test fixture and dice, exact prepared instance/spend receipt, state versions, clock, geometry/visibility and private plus redacted public trace, individual PASS/FAIL. Natural-language tests must exercise actual live route, not only referee lab buttons. No requirement for live walls/doors, persistent effects between sessions, additional spells, or Expedition.

### 8. ALEK handoff and gates

Recommend DES-006.3 as a reusable Bookkeeper-supported effect lifecycle and modifier/eligibility integration story, including generic dynamic illumination adapter and area query; no CAST/RELEASE, actual spell execution or consumption workflows. Reuse existing typed infrastructure, no parallel rules engine. COSTA should inspect and propose smallest code change, identify prompt contracts needing approval, build E01–E10, provide exact-SHA CI and review artifacts. DES-001.4.2 then implements the six spell declarations, source interpretation, actual dice/saves/resource spending, phase scheduling and U01–U07. Ralt is the test magic-user, not granted fictional permanent spells.

The scope now includes meaningful integration work; ALEK should reassess original one-hour 006.3 estimate rather than quietly expand cost. No estimate/sprint/priority change in this design. DES-001.3.2 remains an explicit prerequisite; do not declare DES-001.4.11 finally accepted until it passes and owner decisions are recorded. This is a design review submission, not release acceptance or evidence of tests having run.

## 28 December 2026 — Owner clarification and primary-source reconciliation (controlling amendment)

Owner has specified the normal player casting workflow and clarified R1 and R3. The below supersedes conflicting wording in the 27 December draft, especially any suggestion of a closed list of interruptions, a spell-specific Python switch, or a requirement to see every area recipient. Primary sources checked directly against the owner's saved Mentzer 1983 Players Manual (PM printed pp.38–40, PDF pp.40–42) and Dungeon Masters Rulebook (DMR printed pp.3,14,21,24, respective split PDF pp.5,16,23,26; blindness text also in combined PDF p.93). These are source checks, not new house rules.

### Owner casting workflow — DES-001.4.2

1. Player declares a spell through the **ordinary natural-language combat conversation**, either individual or whole-party mode. Reuse existing DM intention collection; no separate spellcasting dialogue or mandatory button. Resolve authorized caster and canonical spell identity. Retain unaffected party intentions.
2. Combat Engine confirms casting is available in this encounter, taking module/environment-specific natural-language rules, active rule profile and relevant state into account through a source-bound LLM rules assessment. An explicit fixture capability of spellcasting ENABLED is sufficient for this iteration; production cannot assume enabled in all modules or turn the capability flag into permission for every actor. A module-specific restriction may prohibit all or some casting. Unknown authority is clarified, not invented.
3. Gamekeeper/Bookkeeper checks the character's actual memorised/prepared spell availability, using the existing authorized resource interface (synthetic prepared fixture in this iteration). Master catalogue and spellbook membership are not readiness or permission to cast. A known but unprepared spell is refused. Do not spend at this check.
4. Supply actual spell rules, associated DMR guidance, selected overlays, module/environment text, active condition/effect criteria and current authorized geometry facts to the LLM. It identifies what the spell requires and which details the player already supplied. If a necessary target, point, intended mode or other material criterion is missing or ambiguous, ask the player only for that missing input through ordinary combat dialogue. Preserve the draft spell, caster, and other actors' intentions. No initiative, time, saving throw or memorised-spell consumption before the round is accepted. Self-only spells need no redundant target question. The model may propose typed targets/points and geometry-backed options, never fabricate unseen facts.
5. At the existing magic phase, recheck current eligibility, target point and conditions using the source-backed assessment and authoritative state. The Combat Engine executes the validated proposal; rolls necessary saves and dice, resolves consequences through the engine, Bookkeeper, and Geometry Service. Conditions/rules that arise during earlier phases may now prevent or interrupt casting. Do not use a closed hardcoded list of circumstance names as a substitute for interpreting natural-language facts.
6. Administer the spell exactly once: consume the actual prepared instance on execution or a verified source-defined loss during casting; record receipt; apply damage with Combat Engine; apply/remove timed states through Bookkeeper; GameClock drives expiry; Geometry updates any light or spatial effects. A failed target saving throw and a successful one both spend the legitimately cast spell. An incomplete/refused declaration before casting does not. Technical errors must not cause duplicate effects, spend or dice. Use source-backed cancellation/loss adjudication for changes after declaration, not invented automatic slot depletion. No permanent spellbook deletion. Same normal round and journal flow.

**R1 — Owner resolved the design question.** There is intentionally no finite catalogue of every possible restriction or interruption. PM p.38 requires speech, gestures, concentration, and no movement during casting; a spell spoiled during casting is lost from memory. LLM interprets these rules against current module/environment restrictions and active effect natural-language criteria; e.g., a room's prohibition on magic, magical silence, or an incapacitating condition may prevent the actor from casting. A condition is not just a name. Python consumes validated eligibility/loss proposals with source/event/version references, rejects unauthorized movements/resource spends, executes only legal actions, and owns dice and state. No condition-name/spell-name branches and no invented concentration saving throw. Apply before accepting and again at magic resolution. Distinguish not starting a cast from a verified interruption of casting; use event facts and source interpretation for cases the rule does not enumerate. Do not ask owner to enumerate every dynamic circumstance.

**R2 — Existing phase order confirmed; do not reopen ordinary sequence.** DMR p.3 and [DES-018.7 side-phase correction](../COMBAT_SIDE_SEQUENCE_DES_018_7.md) prescribe: declare all intentions, roll group initiative, winning side morale → movement → missile → magic → ordinary melee; commit and perform losing side in same order. [HR-003 v1.1](../standards/house-rules.md) uses normal/delayed lanes for MISSILE and MELEE only, preserving original dice and simultaneous ties. Delayed melee and reserved defence remain in their already-approved checkpoints. A spell is not a delayed bow/melee attack. Tied initiative retains simultaneous movement and resolution within the relevant phase/lane, with earlier committed phases affecting later eligibility and no arbitrary first-side action in a simultaneous exchange. The existing documented *narrow* mixed delayed-missile precedence conflict remains explicitly unsupported: a delayed winning missile must follow a losing ordinary missile, but winner's subsequent action must precede losing movement. Addition of winning magic can expose the same precedence cycle; retain the existing PHASE_ORDER_RULING_REQUIRED guard for a truly contradictory schedule until separately adjudicated, with no premature mutation. Do not block ordinary casting or reopen accepted phase order over this edge case.

**R3 — Owner resolved.** For external targeting, the caster must personally have both line of sight and visibility of the actual destination (actor, object or chosen point/origin) at declaration and resolution. Range is checked to that destination. For Sleep, the caster need only see the origin, not each creature or every tile of the area; Geometry determines all in-area recipients, including those unseen to the caster if the verified effect can reach them. This is not permission to disclose hidden occupants or shoot an unseen target. An unlit/invisible/blocked origin cannot be chosen, even if known; legitimate perception such as infravision may supply visibility where applicable. Self-only targeting needs no enemy LOS. Preserve ordinary wall/obstruction future scope; do not invent propagation rules through walls. Test with a visible origin and partially unseen affected region in the existing open-space fixture.

**R4 — Source verified (DMR p.14, PM p.39).** Eligible normal social human/human-like creatures, including listed orcs; exclude animals, undead, HD >=6, fantastic creatures and applicable PM exclusions. Source also supplies default intelligence classifications: high pixie/sprite; average gnome/goblin/hobgoblin/kobold/troglodyte; low bugbear/gnoll/lizard man/neanderthal/ogre/orc. Use verified monster reference/evidence, not name-switch code. For humans/demihumans, if exact intelligence is absent, the DMR permits DM selection or a roll; elves average or higher, magic-users normally high. Actual supplied INT overrides general default; use LLM proposal with source and deterministic dice if needed, preserve chosen fact in state. Save vs Spells on initial legal cast; failed save creates caster-specific relationship, repeats after high INT 13–18: 1 day; average 9–12: 1 week; low 3–8: 1 month. Caster attacking victim (weapon or spell, not merely damage) breaks charm; ally attack allows victim to fight normally; no automatic removal from ally attack. DMR also identifies human-form werewolf/wereboar exception and break on reverting to animal form, not required in initial fixtures but source interpretation must not contradict it. The sole scheduling detail not defined by source is numeric length of a month/calendar. Retain semantic one-month due interval; no invented days. Since persistent world/calendar is deferred and this slice is single-encounter, no owner blocker for 006.3 or ordinary six-spell UAT; later calendar implementation resolves date arithmetic. Test repeat-save via synthetic due facts with day/week and semantic month, not pretend month = 30 days.

**R5 — Primary text resolves gameplay, with contextual spatial adjudication.** PM p.40: MU Light creates a torch-bright sphere 30 ft in diameter, moves with enchanted object, range 120 ft, duration 6 + caster level turns. Eye target saves; failure blinds until expiry, success produces light in air behind intended victim and no blindness. DMR p.24 default blindness disallows both movement and attacks; do not enable optional reduced-movement/attack-penalty variant absent profile approval. Apply to magic blindness via supplied condition criteria; do not add blanket restrictions on every possible non-attack self action (e.g. self-target spell), assess casting via R1 and target visibility via R3. The rule supplies no precise offset/facing convention for "behind" and does not explicitly state whether failed eye-target also spreads illumination outside the eyes. These are contextual LLM adjudications from actual spell text and authoritative facts, rather than owner-fixed coordinates or a spell-name branch. For success, the model proposes a legal fixed point behind intended victim from available spatial context (e.g. along incoming casting direction when appropriate); Geometry verifies the point, no invented facing, blocked placement or arbitrary fixed offset. Ask for relevant missing facts only if necessary, otherwise deterministic validation of proposed location. On failure the mandatory blindness effect is certain; any proposed accompanying illumination must be semantically justified by source and actual situation, not manufactured by Python. Store the applicable natural-language criteria on the effect and use generic state/illumination creation. Expiry remains shared and source-bound. Existing darkness movement/visibility implementation is not blanket-rewritten by this clarification.

### Additional primary-source corrections to 27 December draft

- **R7 resolved by PM p.40:** If protected caster attacks *anything* during spell duration, enchanted creatures may then touch caster; contact barrier drops globally, not merely for attacked creature, while hit/save adjustments remain. An enchanted creature requires magical weapon to hit; silver-vulnerable lycanthrope is specifically excluded. Missiles are an exception to enchanted contact protection; Magic Missile not affected. Store criteria and event-derived effect component change; no coded spell-name branch.
- **R8 largely resolved by DMR p.21 / PM p.40:** Sleep eligible normal living creatures up to 4+1 HD; excludes undead and magical/fantastic creatures. Roll 2d8 HD capacity; ignore HD bonuses/penalties for budget (e.g. 3+1 counts 3), smallest eligible first, no partial victims or use of leftover insufficient HD. No saves. Physical force wakes sleeping targets; edged weapon blow can kill regardless of HP (do not generalize to unrelated incapacitation). Source does not specify equal-HD tie order, fractional/PC HD conversion or every wake/attack timing interaction. LLM uses approved creature/class facts, actual scene and source criteria to propose allocation/event consequence, Python validates budget, membership, dice and receipt. A stable, reviewed selection is needed for equal-HD ties/replay; do not manufacture additional random dice or pretend source gives a tie-break. Use clear-source fixtures now, separately flag unresolved reference facts when encountered. No HP-as-HD substitution.
- **R6 resolved by owner (28 Dec):** PM pp.38,40 describe creation, hovering and release, but do not specify later release action economy. The owner accepted the proposed adjudication: immediate cast and release use one magic action; later release is the caster's combat action for that round, resolved in the magic phase, with no second prepared-spell spend. No additional dagger attack or other combat action. The existing one-turn duration interpretation remains separate. See the owner ruling register and the acceptance amendment below.

### Acceptance amendments

Add scenarios to E04/E09 and U07: casting disabled by explicit module text, enabled fixture, existing memorised vs merely known spell; contextual condition criteria prohibit casting; newly applied restriction before magic is re-evaluated, verified interruption/loss once; missing destination triggers dialogue with zero time/no spend and preserves other party intentions. Add U06 visible-origin/partially unseen area and invisible/blocked origin refusal. U01 verifies source-backed intelligence tiers/caster attacking vs ally attacking; U02 checks default magical BLINDED movement and attack denial, successful save validated light point and visibility refresh. U04 verifies global barrier loss with retained numeric benefits. U06 checks DMR HD allocation examples and no fractional victim. Record validated source/effect criteria and exact consumed prepared instance in trace. No spell-specific Python conditional to accomplish any of these semantics. DES-006.3 generic effect hooks remain separate from DES-001.4.2 actual casts. No new live testing, implementation, migrations or final acceptance claimed. Missile predecessor DES-001.3.2 remains required.
### Final owner decision — R6 (28 December 2026)

Release of a previously cast, still-valid Magic Missile counts as the caster's combat action for that round. This is an owner-approved adjudication of a gap in PM pp.38,40, separate from the existing RI-002 one-turn lifetime interpretation. Immediate cast-and-release uses one magic-phase action; later RELEASE is declared through normal intentions and resolves in the magic phase, not a physical missile attack. Cannot combine with a dagger attack or another combat action in that later round; no extra prepared instance spent. Retest eligibility, range, caster visibility/LOS and pending resource at resolution. No release/damage upon expiration or invalid target; no refund or duplicate spend. Source/context adjudicates valid subsequent target choice; do not invent automatic retargeting or force an illegal release. First-level Ralt has one missile; higher-level multi-missile scheduling is outside current UAT.

U03 add fixed-dice cases: (a) immediate cast/release: one action, one memory spend, one damage resolution; (b) cast/hold R1, release R2: R1 consumes preparation, R2 consumes action but not memory, no additional dagger attack; (c) attempted release+dagger declaration refused/clarified before initiative without spending the pending missile, unaffected intentions preserved; (d) expiry and duplicate release cannot roll or damage again; (e) legal Shield saving throw remains per missile. This is design acceptance criteria, not executed UAT.

The [House Rules and Interpretations register](../standards/house-rules.md) records the new external-destination visibility/LOS rule (R3) and delayed Magic Missile release action rule (R6) separately from source-backed adjudication, existing RI-002 and HR-001. New approved decisions await governed SQL reference persistence/profile selection; no SQL migration or activation here. Final DES-001.4.11 acceptance still depends on DES-001.3.2 and ALEK review.

## Implementation — DES-001.4.2 (28 December 2026)

**Status:** built, waiting for UAT. The prompt CB-11, the referee guidance and three planner texts are **proposed**: the owner has not approved them. Until then only a test server with `AIDM_SPELL_LAB=1` can cast spells. Every other server plays exactly as before.

### How a spell is cast

1. The player says it in the ordinary combat conversation, for one character or for the whole party.
2. The round planner writes the words down as a typed order: the spell, the way it is aimed, and a creature, a carrier or a spot. It is given only what this caster can cast now, and not what a spell does or for whom it is: it judges nothing. What the player did not say stays open in the order.
3. Python checks whether he can cast it there: prepared, allowed here, line of sight, sight, range, own side. A refusal says why. Whether the spell can affect the creature is not part of this check (see below). When one detail is missing, the host asks for that detail alone, and the other characters' orders are kept.
4. The round is accepted and initiative is rolled. In the magic phase of the caster's side Python checks everything again.
5. Every die is rolled before anything changes. Then the spell is spent, and hit points, saving throws, lasting effects and the journal follow in one step.
6. The GameClock ends what lasts. The Geometry service and the light ledger carry the light. At the end of the fight each spent spell is handed back once.

| Question | Who answers it |
|---|---|
| What does this spell do, whom can it affect, what interrupts it, can it be cast here? | The model, once for each spell and set of circumstances (CB-11, `aidm.combat.spell_rules`) |
| What does the condition it leaves behind mean? | The model, once for each text (CB-10, [Active effects](../ACTIVE_EFFECTS_DES_006_3.md)) |
| Is the reading proven? | Python: each quotation, number, creature and approved ruling |
| May it be cast now, at what, and with which result? | Python: `aidm.combat.casting`, and `aidm.combat.magic_phase` in the engine |
| Which spells are prepared, and what was spent? | The synthetic Expedition hand-off of DES-001.4.1 |

**No spell, condition or creature is named in the rules code.** Names occur only in data: the catalogue, the guidance texts, the test preparations and the reviewed answers of the evaluation.

### Between the two readers

CB-11 reads what a spell does when it is cast. CB-10 reads what the condition it leaves behind means from then on. Some sentences of that condition's text belong to the casting: the light that shines, the blow that kills a sleeper, the saving throw that a Shield gives against a later Magic Missile. CB-10 has no words for them. It is told which sentences are seen to elsewhere (`handled_elsewhere`), and it asks for a ruling about any other sentence it cannot state.

Since 1 January 2027 Python decides what is on that list, and not the model:

| Sentence | Carried out by |
|---|---|
| The light that a LIGHT result gives (`settled_here`) | The light ledger |
| A blow that kills outright (`killing_blow`) | The attack |
| What the guidance marks for later spells (`for_later_spells`; today one sentence, of Shield) | The casting of the later spell |
| A later saving throw that has no deadline, as after a month (`later_save`) | The host, when it says that the month has passed |

- Before, the list was whatever the model had put into `settled_here`. A sentence it left out stopped the battle (Shield, UAT of 1 January). A rule it listed by mistake was lost without a word: in five of eight live readings of Charm Person that was the end of the charm after a later saving throw.
- The mark is in the guidance file and in no request. What the models are sent has not changed. A marked sentence must stand in the text letter for letter.
- If CB-10 still cannot keep a text, CB-11 is asked once more, with CB-10's reason and its own first reply. After a second failure the spell needs a ruling and is kept; a new battle may ask again.
- CB-10 was not extended for the saving throw against a missile. That sentence is a rule about another spell, and CB-11 already reads it when that spell arrives (`protections`).
- A test battle that begins with a spell in force and cannot be prepared answers BLOCKED with the reason. Nothing is started.

### What the journal shows

The engine records every modifier of a roll with its source, in the event itself (`calculation`). `aidm.combat.calculation` writes the lines from that record, for every attack and every saving throw and not only for spells. The page shows the finished lines and reckons nothing.

| | Players | Referee |
|---|---|---|
| Attack | The natural roll, every modifier, the sum; the source of a modifier when they know it; the armour class it met when one of theirs was attacked | What it needed, the armour class with its source and its normal value, hit or miss, and sources the players do not know |
| Damage | The die, every modifier, the sum | A blow that kills outright, with the sentence of the rule |
| Saving throw | For their own characters: category, natural roll, modifiers with their sources, sum, what it needed, success or failure | The same for everybody else. Then the result, or "no effect" |
| Spell | What happens | Which prepared spell was used up and what is left, the Hit Dice, whom it reached, whom it did not and why, and how long it lasts |
| Lasting effect | When it begins and ends | Why it ended, and effects on somebody nobody sees |

- Example: `d20 19 − 1 (Protection from Evil) = 18 against armour class 9`, and for the referee `needs 10 against armour class 9 (normal): hits`.
- An effect that gives an armour class is shown as an armour class and never as a penalty to the roll: `against armour class 4 (Shield; normally 9)`. The armour class on record is not written over. The DM's answer and the character's card on the map name both.
- If the recorded modifiers ever did not explain the recorded sum, the line would say "source not recorded".
- **The referee's lines are on the page only on a development server with `AIDM_HTML_TRACE=1`.** They never reach the DM's message, the story or a model. In ordinary play the players do not learn what an attack on an opponent needed, because that would tell his armour class ([roundtrip requirements](human-combat-roundtrip.md)).

**For a further spell or a monster's ability.** A rule that asks for a saving throw through `CombatSaveResolver` has its journal entry (`SAVING_THROW`) without any more code. A rule that carries out its own result puts `calculation.saving_throw(receipt)` into its event, as the spells do, and the same function writes the line. Any other modifier is recorded with `calculation.modifier(amount, source, known=...)`.

### What magic prevents is said

- When an effect keeps a foe from striking somebody who is in its reach, or no more than a step (10 ft) away, the players read "Living statue 1 is kept from striking Ralt by Protection from Evil". A character whose own target is protected from him gets the same answer.
- When the bearer's own act ends a part of his protection, they read the sentence of the spell that says so.
- A foe that cannot act is said to be blinded or asleep.
- These lines are also the narrator's facts.
- **Not told:** what kind of creature it is and what can hurt it; a foe that nobody sees; the name of an effect whose beginning the players were not told of ("something unseen").

### In the book, prepared, used up

This keeps apart what the owner decided on 23 November 2026 to keep apart (see above): all spells of the rules, the spells a character knows, and those he has prepared.

| Question | Answered by |
|---|---|
| Which spells does he know? | The spell book (`Spellbook.known_keys`) |
| Which has he prepared? | One `PreparedInstance` for each preparation, each with its own id. The same spell prepared twice is two of them |
| Which one does a casting use up? | The first one left of that spell, by its id and with a receipt. An interruption uses it up in the same way; a refusal uses up nothing |
| What is left at the end? | `SPELLS_SETTLED` hands back the ids that were used and those that are still prepared |

The DM says which of the three is missing: "Charm Person is not in Ralt's spell book", "Ralt knows Light but has not prepared it", or "Ralt prepared Magic Missile twice, and has none left". The last one is never said while a preparation is left.

**Limits.** The expedition that hands over the prepared spells is still the stand-in of DES-001.4.1. In the test battles the prepared spells are invented, and in the five reviewed battles with Ralt two of them are drawn at random ([DES-001.7.1.2](../MISSILE_UAT_RECOVERY_DES_001_3_2.md#two-spells-at-random)). In any other reviewed battle they are the ones a private review names. PEQUOD holds his spell book and not what he has prepared. Choosing and preparing spells, keeping them between battles and preparing anew after a rest are deferred to AIDM-DES-021 and AIDM-DES-021.1.

### Aiming and effect are separate

Owner's ruling, 30 December 2026: a magic-user can attempt a creature-targeted spell against any enemy he can legally target, whether or not that creature is susceptible.

| | Decided by | Consequence |
|---|---|---|
| **Can he cast it there?** Prepared, hands, melee, the place, line of sight, sight, range | Python, before the round and again in the magic phase | Refused with the reason; the spell is kept |
| **Does it do anything to that creature?** | The model's reading of the spell and of the kind of creature (CB-11) | Only at resolution. The spell and the action are spent, no saving throw is rolled, and the player reads "Charm Person has no effect on Skeleton 1". Why stays in the private journal |

- This holds for all six spells. An area spell already left out whom it cannot affect. Light aimed at eyes it cannot blind appears behind the creature, as after a successful saving throw. A kept Magic Missile is spent.
- A harmful spell at such a creature is still an attack by the caster, for example for his Protection from Evil.
- When the model cannot settle whether a creature is affected, the spell is not cast and is kept: that is an open rules question, not immunity.
- A creature already under the same spell is still refused before casting, because the spell is visibly at work on it.

### A charmed creature is the caster's NPC

Owner's ruling, 30 December 2026: a charmed orc attacks its own allies, and in effect it becomes an NPC under the control of the caster. For its behaviour in a fight this replaces the earlier statements in this document that a charm changes no side and gives no control.

The caster gives it orders in ordinary words, as to the party's other NPCs (DES-004.3.13): "Ralt tells the charmed Orc 3 to defend him." It plans for itself how to carry them out. The player does not choose its moves or its dice.

1. **The DM answers for the creature** (DM-01, `influence_contract`). It gets the rule of the effect, how such a creature takes orders, the kind of creature, the caster's languages and what it agreed to before. As a rule it accepts. It refuses only what the book lets it refuse: an order in a language it does not understand, one against its nature, or suicide; and what it cannot do. That somebody was its ally is no reason. The player reads how it reacts and why. This is its answer, not the deed: words, a look or a gesture on the spot. What it does is told by the round, and only then.
2. **The Bookkeeper keeps what it agreed to**, with the charm itself. It is gone in the moment the charm ends, whatever ends it.
3. **The creature plans its own round** (CB-02, `active_effects_contract`), apart from its former side. It knows its friend, its friend's companions, its former allies and the agreed instruction, and must give a reason for what it does. As far as it sees its friend, it is also told how things stand around him (`around_friend`): how near each opponent is, whether it is in melee with him, whether it came closer or attacked him last round, and a point on the way to him that is within its movement allowance. These are facts, no orders: to attack the threat, to stand by its friend or something else is its own decision.
4. **Python checks and carries out** an ordinary order: range, sight, movement, dice. It judges no order.

| Question | Answer |
|---|---|
| Who can ask? | Only the caster, while he can act. With another character selected the request is refused |
| What does it cost? | Nothing. As with standing orders (DES-004.3.13), speaking takes no action, no time and no die. A message can hold the request and the party's orders for the round, also one for the caster himself ("Ralt tells Orc 3 to attack Orc 4 and attacks Orc 4 with his dagger"). Both parts count, and only what nobody has said yet is asked for |
| Who can attack it? | Everybody. Named by the player it is a target like any other: it must be in sight and in reach, and nothing more. An attack by the caster ends the charm, hit or miss; one by a companion does not. "The nearest" never means it |
| Whom does it fight? | Its former allies: when told to, and on its own when they are a danger to the caster. Never the caster. Nor another creature that was won over for the same side. One of his companions only after that one has attacked it. Its attack never passes to somebody it did not name |
| Without an order? | It fights on the caster's side by its own judgement |
| What does it see? | What it sees itself, and what the caster and his companions see, like any companion of theirs. No longer what its former side sees. What it alone sees is not shown to the players |
| Whose initiative? | The caster's side's, from the next declaration on |
| Is it in melee with the caster or his companions? | Not by standing beside them. It never is with the caster, who can go on casting with his bodyguard next to him. With a companion only from the moment one of them attacks the other |
| What does the party gain? | "The nearest" and area spells spare it unless the player names it. The DM no longer counts it among the opponents. The fight is won when only it is left, unless it is fighting one of the party |
| What do its former allies lose? | It counts as controlled, so as lost to its group for morale, and it does not flee with them. They do not know of the charm: they can fight it once it has attacked one of them |
| When the charm ends? | Everything is as before, at once. On record it belonged to its old side all along, so nothing has to be undone |
| Which effects allow this? | Only one whose approved text says how requests are taken (`requests` in the casting guidance). Today that is Charm Person. The rules code names no spell |

The words of the request, the answer and the instruction are in the private journal as `CREATURE_INSTRUCTED`.

### Orders

- `CAST` and `RELEASE` are the whole action of the round: no movement, no weapon, no light handling.
- For an area the player names the creatures to reach, or an exact spot. The host picks a visible spot that reaches as many of them as it can and never the caster's own side. The player can accept that a companion is reached.
- A caster's words about a spell, his answer to a question about one, and an attack while he keeps magic ready always go to the round planner. The host never turns them into a weapon attack.
- Only players order spells. Foes do not cast by themselves yet.

**What is said is kept, and what is missing is asked for in plain words** (since 31 December 2026, for every order and not only for spells):

- When the planner answers an order for a spell with a refusal or a question of its own, the host sends it back once (`SPELL_ORDER_REQUIRED`). What it says then stands, because the player may really want a spell and a blow in the same round.
- When the DM has read orders for some characters and none for the others, the host keeps those orders and asks "What does Ralt do this round?" It never makes up an order and shows no code. If every word of the player is already settled, it does so without a further model call.
- An order that the rules refuse does not count as an answer to a question. The next order may lead to questions of its own. After two questions about one matter without progress, the host asks once more in its own words, and what is clear stays.
- When a named target cannot be attacked now, the DM says why: it has fallen, has withdrawn, is out of sight or out of reach, or is on the character's own side. Of a creature that the party has never seen he does not even say whether it exists.
- The technical log now has the reason for each of these cases (`validation_reason`, `host_refusal`).

### Test battles for UAT

Start the normal chat server with the live model and the switch. `OPENAI_API_KEY` must already be in the process environment. No review file is needed.

```bash
AIDM_LIVE_LLM=1 AIDM_SPELL_LAB=1 AIDM_HTML_TRACE=1 python -m uvicorn aidm.web.app:create_chat_app --factory --host 127.0.0.1 --port 8000
```

`AIDM_HTML_TRACE=1` is for the [trace log](../PATCH_0_3_5_6_TRACE.md) on the page.

"Select Battle" then lists ten short battles. In each, Ralt has exactly the prepared spells named here, and Alho stands beside him. These preparations are invented for the test and say nothing about Ralt's real spells. As in a reviewed battle, the fallen are in nobody's way and hide nobody (HR-009 v1.1).

In U02 to U06 nobody can reach Ralt or shoot at him in the first round, and in U02, U03 and the first battle of U05 not in the second either, whoever acts first. The rules of combat were not changed for that, only the distances. Interruption and melee have their own battle, U07.

| Battle | Prepared | Exact facts to use |
|---|---|---|
| U01 Charm Person | Charm Person | Orc 1 is 120.0 ft away, Orc 2 a hair further; Orc 3 stands alone 45 ft away; Orc 4 is beside Alho; a skeleton is not a person. Ralt speaks Common, Chaotic, Orc, Harpy and Hobgoblin, as on his record |
| U01 Beside a charmed orc | none left | Orc 3 is charmed before the battle begins and stands 10 ft from Alho, the nearest creature to her and to Ralt. Orc 4 is 30 ft from her |
| U02 Light | Light, three times | Dark. Orc 1 is 75 ft away in torchlight, Orc 2 is 120.0 ft away, Orc 3 a hair further. A light at the spot (75, 2) shows Orc 4 (15.0 ft from it) and not Orc 5. A spare torch lies at Ralt's feet |
| U03 Magic Missile | Magic Missile, twice | Orc 1 is 150.0 ft away, Orc 2 a hair further; the rival stands 90 ft away behind his own Shield |
| U04 Protection from Evil | Protection from Evil | An orc and a living statue 60 ft away; only magical weapons hurt the statue. Cast before they reach Ralt |
| U05 Shield | Shield, twice, and Protection from Evil | An orc 90 ft away; Ralt's armour class is 9. Time enough to cast both spells before the axe arrives |
| U05 Behind a Shield that runs out | none left | Ralt's Shield has four rounds left. An orc 20 ft away comes at him with an axe, and a goblin 40 ft away shoots at him |
| U06 Sleep | Sleep | Dark. Three goblins, an ogre (4+1) and a skeleton in torchlight, and one goblin nobody sees |
| U07 Rules of casting | Sleep, and Magic Missile twice | Shield and Hold Portal are known but not prepared; Charm Person is not in the book; Orc 1 is 30 ft away: it can interrupt a casting by attacking first, and prevents one while it is in melee with Ralt |
| U07 Silent room | Shield | The module's text says that no sound can be made here |

In the five reviewed B1 battles with all four characters Ralt begins with two of the six spells, drawn at random at every start ([DES-001.7.1.2](../MISSILE_UAT_RECOVERY_DES_001_3_2.md#two-spells-at-random)). This needs the private review file, the same switch and the approved spell records in PEQUOD.

A fight cannot be waited out in the browser, because a turn is sixty rounds. Only the second battle of U05 shows the end of a spell. That each spell ends after its full time is proven by the automated tests.

### Decisions taken while building, for the owner and BON to judge

- **What interrupts a casting.** Owner's ruling, 29 December 2026: concentration is always interrupted by an attack on the caster when the initiative is lost, or when the caster is in melee; other factors can prevent it too. Any attack before the magic phase, hit or miss, therefore spoils the spell, and it is lost. When the caster's side acts first, an attack that follows comes too late.
- **In melee.** Owner's ruling, 30 December 2026: the DM tells the player that a caster in melee cannot cast. The order is refused before the round with its reason, the player is asked what the caster does instead, and the spell is kept. When a foe reaches him before the magic phase without attacking, he does not cast and also keeps the spell. An opponent that is asleep, held or otherwise unable to act holds nobody. Letting a kept missile fly is not a casting, so melee does not prevent it.
- **Other factors.** The guidance says that whatever a text or a fact takes away of speech, gestures or attention also prevents casting. The model judges this from the texts of the place and of the effects on the caster; there is no list in the code.
- **Hands.** Owner's ruling, 29 December 2026: only one hand needs to be free. A caster with a dagger in one hand can cast; one with a torch in the other hand as well cannot.
- **Light in the eyes.** Owner's interpretation, 30 December 2026: a creature that Light has blinded also gives light, 15 ft in every direction, until the spell ends.
- **Whom Sleep affects.** Owner's house rule, 30 December 2026: Hit Dice decide, not size. It stands in the guidance text and the model applies it; no code names a creature or a size. An ogre (4+1) can fall asleep. Python only rolls the 2d8 and counts Hit Dice.
- **Sleep, equal Hit Dice.** Nearest to the centre first, then the order of the encounter. Creatures already asleep are not counted again.
- **A target that is gone.** The spell is not cast and not lost. Nobody is chosen instead.
- **A light that a creature resists** appears at the far edge of that creature's own space, on the line from the caster.
- **Light in the dark.** A spot the caster cannot see cannot be chosen (R3). A thing the caster carries always can; a companion's thing only when the caster sees that companion.
- **Character Hit Dice.** A first-level character counts as 1. Other levels are not reviewed, so an area spell that would reach one is refused.
- **Charm.** The next saving throw after a day or a week is on the clock. A month has no agreed length, so the host must say when it has passed.
- **Charm and the creature's own allies.** Owner's ruling, 30 December 2026: it attacks them, and in effect becomes an NPC under the caster's control. The book's own limits stay: a language it understands, orders against its nature, suicide. The initiative, the end of the fight, morale and "the nearest" follow from the ruling and are described above.
- **Charm and melee.** The book says that the victim fights the caster's allies when they attack it. So contact alone is no melee between a charmed creature and the caster's companions; an attack by either makes it one.

### Limits

- The live checks and their results are in the [test specification](../SPELL_TEST_SPEC_DES_001_4_2.md). On 0.8.0: 47 of 48 in three runs; the one refusal was a fault of the check, mended since. The two charm texts that changed afterwards passed 6 of 6 on `9d9bc84` (`--only charm`). After the change of 1 January 2027 between the two readers, only Shield needs a new run: `--only shield`. The automated tests use reviewed answers in place of the model. `python -m aidm.evaluation.spells --live` compares the live readings with them; it costs 16 to 32 short calls and needs `OPENAI_API_KEY` in the environment or in `.env`. The report is also saved as `reports/spell-check.txt`.
- Python proves that a reading quotes the texts and uses their numbers. It cannot prove that the reading is right.
- START takes longer, because the prepared spells are read before the first round. Nothing is read again in play unless the circumstances change.
- R3, R6 and the *Dungeon Masters Rulebook* guidance are texts in the repository. They are not in PEQUOD.
- Orders to a charmed creature: `python -m aidm.evaluation.charm_requests --live` tries them with the live model, in 13 to 39 short calls a run. On `9d9bc84`: 39 of 39 in three runs. The texts have not changed since.
- From the player's sentence to the accepted orders: `python -m aidm.evaluation.spell_orders --live`, 35 to 45 short calls a run. On `f10551a`: 39 of 39 in three runs (1 January 2027). The browser test of 30 December found faults on this way that the earlier checks could not see, because they had no round planner in them. What was found is in the [test specification](../SPELL_TEST_SPEC_DES_001_4_2.md#step-2-test-in-the-browser).
- The plan of a charmed creature is sent with `low` reasoning effort, like the plan of the side it came from (DES-035.8). Without it two of nine live replies were cut off at our own limit of 1,200 tokens. This setting is proposed, together with the texts.
- In a battle with casting the narrator may use 600 output tokens instead of 250. Four of BON's 68 live stories were cut off at 250, after 153 to 222 tokens of reasoning, and one of them was the round with the statue. This setting is proposed, together with the texts. Battles without casting keep 250 ([performance review](../PERFORMANCE_REVIEW_035_8_1.md)).
- A charmed creature that is in melee cannot simply walk away. Leaving a melee is DES-004.4.1.
- The caster's languages are known in the test battles only. For the reviewed battles they are not read from PEQUOD yet; the model then assumes what adventurers and such creatures commonly speak.
- Not built: shaking a sleeper awake, foes that charm a player's character, walls that stop an area, more than one missile at different targets, and any other spell.

### Evidence

| Suite | Tests |
|---|---|
| U01–U07, rules, dice, clock and light | `aidm/combat/test/test_spell_casting.py` |
| The journal's lines: attacks, armour class, saving throws, dice of a spell; whole fights whose lines must add up | `aidm/combat/test/test_calculation.py` |
| Between the two readers; what magic prevents; room to cast; the same spell prepared more than once | `aidm/combat/test/test_spell_uat_recovery.py` |
| Ordinary conversation, browser route, test server | `aidm/combat/test/test_spell_conversation.py` |
| A charmed creature: who can give it orders, who can then fight whom, initiative, morale, the end of the fight, its own plan, the end of the charm | `aidm/combat/test/test_charm_requests.py` |
| Each fault of a reading; one reading for one question | `aidm/combat/test/test_spell_rules.py` |
| The reviewed battles: a spell that the review names; two drawn at random; each of the six spells in each of the five battles | `aidm/test/test_reviewed_casting.py` |
| The live evaluations, offline | `aidm/test/test_evaluation_spells.py`, `aidm/test/test_evaluation_charm_requests.py`, `aidm/test/test_evaluation_spell_orders.py` |
