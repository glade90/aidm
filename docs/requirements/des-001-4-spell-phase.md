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
