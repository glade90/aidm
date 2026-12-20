---
title: "AIDM-DES-001.7 — Mentzer Monster Catalogue (B1 Review Roster)"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-21T14:23:34Z"
updated: "2026-11-21T14:23:34Z"
---

> **Migration note (20 December 2026):** Imported from OneNote without changing its original approval status. Use Airtable for live Story status and accepted GitHub code/tests for implemented behaviour.

# AIDM-DES-001.7 — Mentzer Monster Catalogue (B1 Review Roster)

**Established:** 21 November 2026 **Status:** Working design / live review. **Parent:** AIDM-DES-001.7 — Extensible Monster Special Attacks and B1 Monster Catalogue.

## Objective and source policy

**Current approved scope:** The 25 entries in B1's stocked monster list are ONLY a way to select monster species for review. All monster attributes, movement, hit points, attack modes, special abilities, leadership, and combat test cases come from the 1983 Mentzer Basic rules and explicitly approved house rules. Do not copy B1 encounter numbers, HP sequences, morale, or other values into our tests. For each monster: review Mentzer thoroughly, decide requirements and raise work items, author a deterministic test battle, then generate/save original 1980s heroic fantasy artwork for the test simulator.

**B1 roster clarification:** The module has 25 numbered stocked-monster entries but repeats species. The set represents 19 distinct monster types for species review. Preserve B1 entry numbers as selection provenance only; there is no commitment to 25 distinct battles based on B1's encounter fixtures. The six upper-level wandering entries are outside the specifically requested 25-entry review roster.

**Source roles:** Mike Carr, _B1 In Search of the Unknown_ , Monster List (printed p. 25 / uploaded PDF p. 28) is a species-selection index only. Frank Mentzer, _1983 D &D Basic Dungeon Masters Rulebook_, monster entries (Orc: printed p. 35, continuing across the following page in the extracted text), is authoritative for base rules and statistics. Separately approved AIDM house rules are recorded in the House Rules Register.

## A. Review scope — B1 stocked-monster list only

The following six upper-level wandering creatures were part of an earlier scoping idea, but their B1 encounter mechanics, HP arrays and probabilities are **not** inputs to this Mentzer-only prototype review. The 25 stock entries in Section B define the current species review roster.

**Historical source** | **Current treatment**  
---|---  
B1 upper wandering list (6 entries) | Not an active test fixture source; review species only if included in the 25 stock list  
  
**Superseded example:** B1 prints Orc movement as 90′/30′, but our simulation uses only Mentzer's 120′ per turn / 40′ per round. No B1 statistics, including its morale or hit-point arrays, are used in this review or its fixtures.

## B. B1 catalogue review roster — 25 entries (19 distinct species)

Use the following B1 names only to select what to research in Mentzer. Repeated names are the same monster species, not different B1-parameterised battle fixtures. Define one or more deterministic simulator tests as required by each distinct species' special abilities; scenario sizes and hit points must come from Mentzer/test design, not B1.

**B1 entry** | **Monster name (selection only)** | **Review**  
---|---|---  
S01 | Orcs | Orc species review in progress  
S02 | Troglodytes | To review from Mentzer  
S03 | Kobolds | To review from Mentzer  
S04 | Ghouls | To review from Mentzer  
S05 | Giant Centipedes | To review from Mentzer  
S06 | Carrion Crawler | To review from Mentzer  
S07 | Orcs | Orc species review in progress  
S08 | Crab Spiders | To review from Mentzer  
S09 | Troglodytes | To review from Mentzer  
S10 | Black Widow Spider | To review from Mentzer  
S11 | Stirges | To review from Mentzer  
S12 | Gnolls | To review from Mentzer  
S13 | Shriekers | To review from Mentzer  
S14 | Skeletons | To review from Mentzer  
S15 | Hobgoblins | To review from Mentzer  
S16 | Goblins | To review from Mentzer  
S17 | Giant Rats | To review from Mentzer  
S18 | Zombies | To review from Mentzer  
S19 | Kobolds | To review from Mentzer  
S20 | Bandits | To review from Mentzer  
S21 | Ochre Jelly | To review from Mentzer  
S22 | Gnomes | To review from Mentzer  
S23 | Orcs | Orc species review in progress  
S24 | Crab Spiders | To review from Mentzer  
S25 | Goblins | To review from Mentzer  
  
**Orc review:** B1 contains Orcs as entries S01, S07 and S23. These are only references to the same species. Our Orc battle fixtures are independently specified from Mentzer Basic, not from any B1 Orc quantities, fixed HP, or weapon equipment.

## C. First detailed review — ORCS (baseline monster)

### Mentzer Basic (1983) species profile

**Attribute** | **Base rule / interpretation**  
---|---  
Species | Orc; humanoid, Chaotic; underground/nocturnal omnivore  
Armour Class | 6  
Hit Dice | 1  
Movement | 120′ per turn (40′ per round), Mentzer Basic.  
Attacks | 1 weapon attack; weapon-specific damage where applicable  
Number appearing | 2–8 wandering / 10–60 lair (Mentzer source)  
Save as | Fighter 1  
Morale | 8 normally; drops to 6 when the group leader dies  
Leadership | One leader per Orc group: 8 HP, +1 damage; distinct tribal chieftain: 15 HP, attacks as 4 HD and +2 damage.  
Daylight | −1 on Hit rolls when fighting in daylight  
Weapons | Swords, spears, axes, clubs preferred; no mechanical weapons operated except by leaders  
XP / alignment | XP 10; Chaotic (Mentzer entry)  
Other narrative features | Bad-tempered, nocturnal, wary of stronger/larger foes; behavioural description is not automatically a new combat modifier  
  
### Orc special-ability design questions and proposed handling

  - **Daylight −1 to Hit:** conditional attack modifier driven by encounter environment; add test with daylight on/off.
  - **Leader:** Mentzer gives a standard Orc group leader 8 HP, +1 weapon damage, and a change of group morale from 8 to 6 if killed. Use these Mentzer mechanics and values for prototype fixtures; do not use earlier B1 fixed HP arrays.
  - **Morale:** reuse AIDM-DES-001.5 checks and group state; leadership changes morale score, not the timing of checks.
  - **Weapons:** Resolve by the source-backed mock WeaponDefinition provider from AIDM-DES-001.6; use Mentzer's listed sword, spear, axe, and club preferences. Do not source weapon damage or equipment from B1.
  - **Social / behavioural details:** DM narrative and decisions, not deterministic new combat mechanics without an explicit house rule.



## D. Proposed Monster class and encounter-state contract — draft, not approved

**MonsterDefinition (species/ruleset-specific, reusable):** species_id; display_name; ruleset_id and edition; sources/provenance and page; descriptive and narrative traits; size/type if supported by ruleset; alignment; AC and armour basis; HD / HD modifier; attack bonus/hit-table profile; movement modes and rates; saving throw category/level; attack profiles (count, targeting, damage expressions, weapon reference); default morale; experience value; treasure type; number appearing; special ability references and prerequisites; immunities/vulnerabilities only when sourced; optional leadership/group rules; validation and source-review status.

**EncounterDefinition / TestFixture:** fixture_id; monster species ID; selected head count and generated/fixed test HP according to the Mentzer rule profile; leader designation according to Mentzer; test environment flags; mock equipment; deterministic dice and expected events/results; original artwork asset reference; source/version and explicitly approved house-rule overlays. B1 is recorded as discovery provenance only (not encounter authority or source of simulation values).

**MonsterInstance (authoritative live state):** unique actor_id; monster_definition_id; encounter_id; HP start/current; selected equipment; conditions/effects and durations; position and movement state (when available); alive/acting flags; faction/group_id and leadership role; inventory/loot references; persistent combat events. Do not place transient HP or wounds on the global monster species class.

**SpecialAbilityDefinition / Resolver:** ability_id; triggering event; conditions; target(s); saving throws; effect; duration; stacking; cleanup; relevant sources; ruleset support; deterministic tool/action; test cases. Unsupported special abilities must be flagged rather than quietly simulated.

## E. Functional prototype builds already in Project Backlog

  - **AIDM-DES-001.7.1 — Build: B1 Battle Fixture Selector in Human Combat Test Simulator.** “Select Battle” button, chosen fixture into existing engine, preserve current 3v3 golden regression, display encounter name, errors for missing fixtures, tests.
  - **AIDM-DES-001.7.2 — Build: Generated 1980s Fantasy Monster-Set Illustrations in Combat Test Simulator.** Create and save original classic 1980s heroic-fantasy artwork per selected set, map asset to fixture, display during testing, tolerate absent assets. Images are non-authoritative and never affect rules, dice or hit points.



## F. Review and test workflow

  1. Use the B1 stocked-monster name list to identify the next distinct species; ignore B1 encounter rolls and mechanical values.
  2. Extract all relevant 1983 Mentzer monster information, including base statistics, exceptional abilities, behaviours, leaders, lair variants, and any ruleset-scope caveats, with page references.
  3. Identify every distinct ability or special effect, including triggers, saves, durations and target conditions.
  4. Classify: already supported; simple deterministic modifier; new capability needing Build; narrative-only; unresolved source/ruling.
  5. After raising all required follow-on changes, author a deterministic simulator battle/test case per monster species and special-mechanic scenario, with positive/negative tests. Generate and save an original classic-1980s-fantasy illustration for each test battle and link it in the fixture; verify the selector displays it. Complete this cycle before advancing to the next species.
  6. Approve the MonsterDefinition/EncounterDefinition/Instance separation, then raise any additional design/build stories for capability gaps.



## G. Open design questions and decisions register

  - **SUPERSEDED by the later clarification, 21 Nov 2026:** The earlier approval to preserve B1's fixed individual Orc hit points applied only while B1 was considered an encounter source. The newer instruction is more specific: B1 supplies ONLY the 25-entry monster selection roster. Orc leader and individual HP in this review now follow Mentzer's rule profile; B1 HP values are excluded.
  - Where does environmental “daylight” originate before the geometry/environment engine exists? Proposal: explicit fixture-level boolean to test the modifier; replace with authoritative expedition/environment state later.
  - Confirm monster hit tables, XP and treasure policies per ruleset; do not conflate encounter randomisation with species data.
  - Artwork assets will be generated/saved in a later Build, not assumed to exist yet. The B1 illustrations must be original rather than copied from existing module art.



**Review status:** 25 B1 list entries map to 19 distinct monster species; Orc review underway using Mentzer only. For each species, record all features, assess new requirements and raise relevant stories, specify deterministic test case, generate/store original illustration, and record outcomes in OneNote before proceeding.

## H. APPROVED DESIGN DECISION — Source and rules hierarchy (21 Nov 2026)

**General hierarchy (approved earlier):** A module may define adventure content, but it cannot silently override the selected ruleset's game mechanics. **Specific scope for AIDM-DES-001.7 (latest instruction):** B1 is used ONLY to choose the 25 monster-list entries for review; none of its adventure content, quantities, hit points, stats, or encounters is used to derive monster definitions or prototype tests. All test mechanics/data use Mentzer Basic plus separately approved house rules.

**Orc application:** From Mentzer Basic, movement is 120′ per exploration turn and 40′ per round, and a normal Orc group leader has 8 HP and +1 damage. B1's printed Orc movement and fixed HP are not inputs to this catalogue or combat simulator. The Orc source/statistics decision is now Mentzer-only for this review.

## I. Orc review — attribute and feature specification (21 Nov 2026)

**Orc review status:** 1983 Mentzer species data and all features of its Orc entry inventoried, with immediate implementation requirements and deferred encounter/tribal features noted below. Earlier use of B1 HP values is superseded by the latest project-scope instruction. Orc deterministic fixture, engineering stories and artwork are separate deliverables under the agreed per-monster workflow.

### Orc base MonsterDefinition (1983 Mentzer Basic)

**Attribute** | **Proposed value** | **Origin / implementation**  
---|---|---  
Species ID | mentzer-basic:orc | Stable identifier; catalog data, not an actor ID  
AC / HD | 6 / 1 | Base monster statistics  
Movement | 120′ exploration turn / 40′ combat round | Authoritative movement from Mentzer Basic  
Attacks | One attack; by equipped weapon | Prototype uses source-backed mock weapon profile  
Save as | Fighter level 1 | Use common saving-throw reference resolver  
Morale | 8 (leader alive); 6 after leader killed | Group state + AIDM-DES-001.5 morale checks  
Alignment | Chaotic | Base species trait  
XP | 10 | Mentzer species encounter range only; test fixture headcount selected independently  
Number appearing | 2–8 wandering; 10–60 lair in Mentzer | Mentzer profile, not B1 treasure  
Treasure | (P), D | Species reference only; B1 assigns specific adventure treasure  
Narrative | Nocturnal, usually underground, bad-tempered; swords, spears, axes, clubs typical | Narrative traits not automatically additional combat modifiers  
  
### Special features, state and deterministic tests

**Feature** | **Source rule** | **Proposed implementation** | **Test**  
---|---|---|---  
Daylight sensitivity | −1 to Hit in daylight | Attack modifier with environment.is_daylight input (mock in prototype; authoritative environment later) | Same roll in daylight and darkness: −1 only when daylight  
Group leader damage | One group leader has +1 damage (and ordinarily 8 HP) | leader role on selected Orc instance, applied on successful weapon damage | Leader +1 damage; non-leader +0  
Group morale after leader death | 8 becomes 6 when leader killed | Group state / derived morale; leader_death event changes target; no extra invented morale check | Morale is 8 before death and 6 thereafter; existing morale trigger controls when 2d6 is rolled  
Tribal chieftain | 15 HP, attacks as 4 HD, +2 damage in tribal context | Later encounter/variant definition, not automatically added to small B1 patrols | Defer; no chieftain unless scenario actually defines one  
  
### Orc test fixtures — Mentzer only; B1 used for species selection only

**Fixture inputs:** Species Orc, AC 6, HD 1, movement 120′/40′, weapons from approved mock catalogue; select a deterministic group size and individual HP from Mentzer principles. Give one designated group leader 8 HP, +1 damage; base ML 8 drops to 6 after death. Set daylight true/false explicitly in tests. Do not read B1 W01/S01/S07/S23 counts, HP sequences or movement.

**GOVERNING DECISION, superseding earlier B1 HP approval:** B1 ONLY supplies names for the 25-entry review roster. For Orcs, follow Mentzer's 8-HP group leader rule, +1 damage, and leader death reducing group morale 8 to 6. Source-specific B1 HP assignments and the proposed B1 leader selection rules have no role in the prototype; they are archived historical notes.

**Further design dependencies:** actual daylight flag belongs to future expedition/environment state (use an explicit fixture mock until then). Weapon choice should use the mock WeaponDefinition provider from AIDM-DES-001.6. Leader alive/dead and morale checks need to integrate with AIDM-DES-001.5. No new behavioural modifiers merely because Orcs fear stronger creatures.

**Review progress:** Mentzer Orc statistics, direct combat abilities, leadership, tribal and behaviour features captured. Pending this monster's full workflow: classify/raise requirements, create runnable deterministic Orc test case, generate/save original 1980s heroic-fantasy Orc illustration, and map both to the simulator selector. Do not advance to the next species before recording those deliverables.

## J. Orc special-characteristics completeness audit — Mentzer Basic, 21 Nov 2026

**Source:** 1983 Mentzer Basic Dungeon Masters Rulebook, Orc entry, printed p. 35 and continuation (text-only source has the continuation preceding the printed p. 35 content because of multi-column extraction). Scope: every attribute, mechanical feature and distinguishing descriptive/tribal trait identified in this entry; expert-set additions noted explicitly and deferred. B1 contributes only the name Orc from the 25-entry review roster.

### J1. Core definition, from Mentzer

**Orc:** AC 6; HD 1; movement 120′ (40′); one weapon attack, damage by weapon; 2–8 encountered (10–60 in lair); saves as Fighter 1; morale 8 (or 6 after group leader killed); treasure (P), D; Chaotic; XP 10. An ordinary orc group leader has exactly 8 HP and deals +1 damage. No B1 fixed hit points or equipment are imported.

### J2. Complete distinguishing features inventory

**ID** | **Characteristic or feature** | **Category** | **Prototype disposition / requirement**  
---|---|---|---  
ORC-01 | −1 on Hit Rolls when fighting in daylight | Combat mechanic | Required deterministic attack modifier; test daylight true/false; mock environment until expedition integration  
ORC-02 | One group member is the leader: 8 HP and +1 weapon damage | Combat / instance variant | Required leader designation, HP assignment and damage modifier. Separate group identity from species definition  
ORC-03 | Leader death reduces surviving group morale from 8 to 6 | Combat / group state | Required conditional morale value; reuse existing 001.5 trigger/roll timing, without an extra unscheduled roll  
ORC-04 | Wary of anything larger or stronger; may be compelled to fight by leaders | Behaviour / encounter decisions | Capture as DM/encounter AI guidance. Do not invent a new hit, damage, saving or morale modifier  
ORC-05 | Nocturnal omnivores, underground preference, bad temperament, animal-humanlike appearance | Narrative / ecological | Store descriptive profile for DM narration and future expedition encounters  
ORC-06 | Preferred weapons: swords, spears, axes and clubs | Equipment tendency | Fixture weapon choice from approved mock WeaponDefinition provider; do not hardcode new weapon combat rules  
ORC-07 | Do not use mechanical weapons such as catapults; only leaders know how to operate them | Equipment/competency restriction | Preserve as a capability restriction; siege engine simulation deferred  
ORC-08 | Often fielded in armies under Chaotic human or monster leaders | Social / large encounters | Store organisational trait; army-scale mechanics deferred  
ORC-09 | Tribal chieftain has 15 HP, attacks on 4-HD hit table, +2 damage | Combat variant / larger group | Keep as distinct role/variant, not assigned to every ordinary Orc group; specialised deterministic test when tribal fixtures supported  
ORC-10 | Tribe demographics: as many female Orcs as males; two whelps for every two adults | Lair/tribal content | Record for future authored encounter and narrative generation; not a standard melee modifier  
ORC-11 | For each twenty Orcs in a tribe, 1-in-6 chance of an Ogre present | Lair encounter composition | Defer to Encounter Engine; use its own rules, not a combat modifier or B1 fixture  
ORC-12 | If Expert rules are enabled, 1-in-10 chance of a Troll in the lair | Explicit optional Expert dependency | Document for future Expert overlay only; NOT active in current Mentzer Basic combat prototype  
  
### J3. Proposed engineering changes and deterministic test cases (not yet implemented)

**Required for first Orc prototype:** (1) monster-role/leader-instance support with ordinary Orc default and Mentzer 8-HP leader; (2) contextual Hit-roll adjustment for daylight; (3) a group morale override when leader dies, integrated with 001.5; (4) source-backed Orc weapon/equipment mock; (5) add Orc encounter to 001.7.1 Select Battle selector and link a generated original illustration through 001.7.2. These require explicit test data, expected journals and Build/UAT acceptance criteria; documentation here is not executable implementation.

  - **ORC-T01 daylight:** same fixed attack/dice/AC by ordinary Orc in daylight and darkness: −1 Hit only in daylight.
  - **ORC-T02 leader damage:** fixed hit and weapon damage for ordinary Orc vs 8-HP group leader: leader deals exactly +1 damage.
  - **ORC-T03 leader killed:** group morale target 8 before leader death; 6 afterwards; no immediate extra morale check unless one of the already approved morale-trigger conditions actually occurs.
  - **ORC-T04 source hierarchy:** no B1 HP, movement, morale or combat values are loaded by the Orc test-fixture provider.
  - **ORC-T05 later tribal variant:** 15-HP chieftain attacks on 4-HD table and receives +2 damage; deferred unless placed in first Orc Build scope.



**Workflow gate:** Requirements identified here are only design candidates until raised/approved in the task system; deterministic cases and art are specifications, not claimed to be running/created assets. For this monster, complete requirements/story allocation, runnable test creation and original art generation/save before advancing to the next species.

## K. Combat Agent briefing — Orc-specific modifiers and triggers (21 November 2026)

**Authoritative source:** 1983 Mentzer Basic Dungeon Masters Rulebook, Orc entry, printed p. 35 and continuation. The B1 module supplies only Orc as a member of the 25-entry review roster; do not source stats, encounter quantities, HP or modifiers from B1. This briefing is intended to accompany the complete Orc MonsterDefinition, equipment data and authoritative encounter state when combat begins.

### K1. Natural-language instruction for the Combat Agent

**Natural-language Orc modifier rules presented to the Combat Agent:** When an Orc is fighting in daylight, subtract one from that Orc's Hit roll; this changes neither damage nor AC. When an ordinary Orc is identified on the encounter roster as the group leader, add one to that leader's successful weapon-damage roll (not to Hit). If the group's leader is killed, change the surviving group's morale value from eight to six; apply the new value at the next valid morale check, not as an immediate extra check. Identify actors by the role and live state provided in the roster; do not infer or create their starting HP or AC. Non-leader Orcs have no leader bonus. All conditions are re-evaluated as events change during combat.

**Natural-language tribal-chieftain variation:** If the encounter roster identifies an actor as an Orc tribal chieftain, the chieftain attacks on the 4-HD monster attack table and adds two damage on a successful weapon hit; it does not stack the ordinary leader's +1 damage. The chieftain's starting HP and AC arrive already resolved as roster data and are not generated by the Combat Agent. Chieftain, ordinary leader and ordinary Orc are distinct roles; the agent must identify which role an actor actually has. In daylight, the Orc −1 Hit modifier also applies to the chieftain. Orc fear of larger/stronger creatures, nocturnal preferences and tribal context can influence narrated intent, but imply no additional numerical modifier unless an approved rule says so.

### K2. Exactly what changes from standard combat

**Condition** | **Mechanical change** | **Type / non-effect** | **State input**  
---|---|---|---  
Orc fights in daylight | −1 on the Hit roll | Attack modifier, not damage, AC or saves | authoritative daylight flag (fixture mock until environment integration)  
Actor is ordinary Orc group leader | 8 starting HP; +1 to successful weapon damage | HP is a fixed leader attribute; +1 damage does NOT also add to hit | role=leader, actor HP and weapon profile  
Designated ordinary group leader dies | Surviving Orc group morale score changes 8 to 6 | Change the score checked against 2d6; NOT a −2 modifier to the 2d6 roll or a free extra morale check | group leader-alive state and normal morale triggers  
Actor is a tribal Orc chieftain (explicit variant only) | 15 HP; attacks as a 4-HD monster; +2 weapon damage | Attack table and damage variant; do not stack ordinary leader +1 with chieftain +2 | role=tribal_chieftain, variant attack profile  
  
### K3. Non-modifier Orc characteristics to retain in the agent briefing

Chaotic alignment, nocturnal omnivore, underground preference, bad temperament, human/animal-like appearance, fear of larger/stronger opponents, leaders' ability to compel fighting, preference for swords/spears/axes/clubs, normal Orc restriction on mechanical siege weapons except leader competence, tribal demographics including whelps, possible ogre support in large tribes and conditional Expert-only troll support. These inform encounter generation, social behaviour, tactics, description and future lair functionality. They do not automatically alter dice rolls.

### K4. Agent-to-engine responsibility split and event audit

**Combat Agent (LLM) — active responsibility, clarified 21 November 2026:** The Encounter/Expedition process hands combat a ready-made roster for both sides. Each participant already has its starting/current HP, AC, attack profile, role (ordinary Orc, group leader, chieftain, etc.), equipped items and relevant identity/state. Combat does not generate or select starting HP or AC. Separately, each combatant/species carries a **natural-language bundle of rules, conditional modifiers and behaviour** (e.g., Orc daylight −1 to Hit; leader +1 damage; chieftain +2 damage; leader death changes group morale from 8 to 6). The Combat Agent must interpret these rules against the live state of **both parties** , identify and maintain currently applicable modifiers, and supply them as explicit structured adjustments with provenance whenever it asks the deterministic dice/tools to resolve a roll. It must **reassess applicability whenever combat state changes** —lighting, statuses, equipment, actor roles, leadership deaths, phases and other conditions—rather than applying the same static modifiers for the whole encounter. The agent remains accountable for recognising when a modifier starts, stops, changes or affects a new actor or target. It must not invent rules or dice results.

**Generic deterministic Combat Engine and tools — narrow responsibility:** Accept the action and modifiers chosen by the LLM Combat Agent, use the pre-established combatant roster (including HP and AC), perform basic attack/defence hit-table and dice calculations, implement ordinary damage and HP updates, and apply generic supported effects and status changes. Validate inputs, supported roll types, arithmetic and state consistency. Journal the roll and its supplied modifiers. **Do not build species-by-species deterministic code for all the monsters ' intricate rule interpretations.** Deciding whether an unusual monster rule applies, how to interpret ambiguous wording, whether an exceptional modifier or discretionary ruling should be used, and when those conditions change is the LLM's responsibility. The engine can reject unsupported actions and report failures; it does not replace the LLM with a full hardcoded creature rules oracle. Previously assigned starting HP and AC remain roster inputs, not combat-generated values. Use the existing approved morale-check mechanics for dice/check execution, with the LLM interpreting conditional species rules affecting those checks.

### K5. Orc deterministic acceptance-test outline (not yet executable)

  - Same Orc attack roll against same target with daylight true/false differs by exactly −1 to Hit; damage unaffected.
  - Ordinary Orc leader with an 8-HP starting profile adds exactly +1 damage on a hit; ordinary Orc adds no leader bonus.
  - On ordinary Orc leader death, surviving group morale threshold changes 8→6; dice-check timing remains the approved trigger sequence. Show no extra roll absent a normal trigger.
  - Explicit tribal chieftain uses 4-HD attack table, 15 HP and +2 damage, not +3 from stacking leader bonuses; ordinary Orc encounters do not spawn a chieftain by default.
  - All fixture species and mechanics are sourced from Mentzer and approved house rules only; no B1 combat data is loaded.



**Implementation note:** This establishes the requested natural-language agent briefing and modifier specification; the executable combat tests, stories, illustration and saved simulator asset remain follow-on deliverables. Do not mark the Orc review complete until those steps are carried out.

## L. Approved Combat Agent responsibility — dynamic natural-language modifier interpretation (21 Nov 2026)

**Architectural correction:** The Combat Agent is **not** responsible for creating opponent HP, choosing initial AC, or determining encounter composition. Encounter formation supplies a ready-made roster of allies and enemies with initial/current HP, AC, roles, equipment and combat-ready identity. During combat, attacks may reduce current HP, but starting values are already fixed.

**Key requirement:** Every combatant can also carry natural-language combat rules and conditional modifiers. The Combat Agent must interpret that bundle and maintain ongoing situational awareness for **both** the player's party and opponents, not merely narrate or select moves. At each relevant roll/event it must identify what applies to whom, submit explicit modifiers/conditions to deterministic resolution tools, and then reconcile its understanding after the tool reports the new combat state. It must detect modifier changes mid-combat instead of applying only initial adjustments.

**Timing** | **Agent work** | **Example**  
---|---|---  
Combat starts | Read authoritative roster and natural-language rule bundles for both sides; establish which conditional rules can apply | Three ordinary Orcs plus one identified chieftain; starting HP/AC already present  
Before a roll | Evaluate the particular actor, target, role, conditions and environment; provide active modifiers with rule-source reasoning to the tool | Daylight: Orc attack −1 Hit. The chieftain additionally deals +2 weapon damage on a successful hit, not +1  
After a combat event | Update/reconcile actor statuses, leadership, effects and modifier applicability using the deterministic event result | Leader death changes surviving group morale 8→6; morale check still only occurs when a normal trigger is reached  
Before the next relevant action | Re-evaluate both sides; expired conditions or changed environment must add/remove modifiers | If the battle moves out of daylight, the daylight −1 no longer applies  
  
**Suggested non-authoritative modifier ledger:** Each active or candidate entry records actor/group, target, rule source and short explanation, application condition, roll/effect type (Hit, damage, morale score, etc.), adjustment, and effective/expired state. It is a trace of the agent's rule interpretation, reconciled to the authoritative combat state; it must never supplant the engine's official HP, AC, turn order or dice results.

**Build/test requirement to raise during Orc review:** The Combat Agent must correctly recognise active and changing modifiers from natural-language Orc descriptions and use deterministic dice resolution throughout the fight, for player and enemy actors. Tests must cover (a) daylight attack change, (b) ordinary leader +1 damage versus chieftain +2, (c) leadership death and next valid morale check, (d) removal of daylight penalty when conditions change, (e) simultaneous modifiers with independent application scopes, and (f) a case where a required state value or rule is unresolved so the agent does not silently guess. This is an important functional capability, not merely Orc-specific hardcoded logic. No claim that current prototype implements it yet.

## M. APPROVED ARCHITECTURE DIRECTION — Generic Combat Agent capability versus monster-specific delivery objects (21 November 2026)

**Design principle:** AIDM must support hundreds of monster/enemy types without hardcoding separate combat algorithms for every species. During the monster-by-monster review, classify each discovered requirement into (a) generic functional Build capability, implemented once and reused across all combatants, or (b) monster-specific behaviour/rules packaged in that monster's own delivery object. Where a species reveals a genuinely new tool or engine capability, raise the corresponding generic Build requirement; otherwise extend only the species package, not core code.

### M1. Monster delivery object — what the Combat Agent receives

Each species/variant can provide a complete natural-language combat briefing: identity and descriptive characteristics; standard attack/defence behaviour; special abilities; situational triggers, prerequisites, exceptions, modifiers and consequences; leadership roles/variants; how to decide when each rule applies; source citation/ruleset version; and examples or acceptance scenarios. This narrative/rule package is readable and interpretable by the LLM, not merely an opaque numeric lookup table. It can optionally include structured identifiers and typed references to support auditing, tool invocation and tests, but such structure must not replace the LLM's decision-making over natural-language rules.

**Separate runtime encounter input:** Before combat begins, the Encounter/Expedition process has already decided the participant roster, current/starting HP, AC, roles (e.g., three ordinary Orcs and one chieftain), equipment and other identity/state. The monster delivery object's rule description tells the Combat Agent what those roles and circumstances _mean_ ; it does not generate the encounter's HP or AC.

### M2. Generic capabilities to capture as functional Build requirements

  1. **Read and interpret rule bundles:** Ingest monster-specific and player-side natural-language combat rules, alongside the authoritative combat roster, without needing a species-specific agent prompt or hardcoded rule branch.
  2. **Interpret and adjudicate monster rules:** The LLM, not per-monster deterministic code, reads natural-language rules and makes the contextual judgment about when an exceptional rule applies, including legitimate discretionary rulings where Mentzer is open to interpretation. Identify relevant combatant/target, roll/effect, and justified modifiers; use the governing ruleset and house rules as boundaries, but do not require every nuance to have a bespoke programmed resolver.
  3. **Maintain continuous modifier awareness:** Reassess active rules for both sides after significant state changes (daylight changes, casualties, leader death, equipment or conditions); retire modifiers that no longer apply, introduce newly applicable ones and avoid duplicates.
  4. **Delegate deterministic execution:** Supply chosen action, modifier type/value and rule/source explanation to deterministic dice/combat tools. The tools execute dice, validate permitted inputs and record results; they do not silently decide the entire natural-language rule interpretation instead of the LLM.
  5. **Trace and test:** Journal the Combat Agent's choice, source rule, trigger/condition, active actors, roll affected, numeric modifier, tool arguments and tool outcome. Fixture and regression tests must demonstrate correct interpretation and updates across multiple turns, for enemies _and_ party members.
  6. **Exercise bounded discretion and handle unsupported actions:** Where the rules leave room for a DM judgment, the Combat Agent makes a reasoned, recorded ruling consistent with Mentzer and approved house rules. It should not interrupt combat for every nuanced interpretation. When rules clearly prohibit an action, needed facts are absent, or the generic dice/tools cannot perform the requested operation, surface the exception and use the established clarification/Rules Referee pathway if needed. Do not invent unrelated new mechanics or silently disregard a rule.



### M3. Orc-specific delivery-package content, not separately hardcoded engine logic

The Orc package tells the Combat Agent: apply −1 to the Orc's Hit roll while fighting in daylight; a designated ordinary group leader gets +1 to successful weapon damage; upon that leader's death, surviving group morale becomes 6 instead of 8, checked only at ordinary morale triggers; a specifically identified tribal chieftain attacks on the 4-HD table and deals +2 weapon damage (do not stack the ordinary leader's +1). Standard starting HP and AC are already present in each participant's encounter input. The agent derives the active rules from this package and live circumstances. This is the pattern to repeat for the other monster types.

### M4. Per-monster delivery and acceptance workflow

For each distinct monster species in the 25-entry B1-derived name roster: (1) exhaustively review Mentzer Basic for attributes, descriptions and special features; (2) identify and raise **generic** Build capability gaps versus **monster-specific** package requirements; (3) write/version the monster's natural-language delivery object, including conditional rule descriptions; (4) specify and create deterministic combat test cases that exercise the LLM's rule recognition, application, removal and tool calls; (5) create an original 1980s heroic-fantasy illustration of the monster/test encounter and associate its saved asset with the fixture; (6) run/review results before marking the monster delivered. B1 supplies only the monster list, never mechanical test data.

**Scope/approval note:** This architecture distinction and workflow reflect user instruction. Specific schemas, Story IDs, developer implementation, and acceptance outcomes remain to be designed or raised, and no completed functional implementation is implied by this note.

## N. Combat baseline contract — generic deterministic mechanics versus LLM rules (21 November 2026)

**Design instruction:** Build a small reusable deterministic combat kernel, not a species-specific catalogue of attack logic. Monster definitions can hold broad standard attributes. Encounter setup has already supplied every combatant's HP, AC, identity, number and roles before combat starts. Combat resolves mutable state and actions, not pre-combat monster population or starting HP assignment.

**Field or feature** | **Source / timing** | **Combat responsibility / treatment**  
---|---|---  
Armour Class (Orc example AC 6) | Encounter roster, decided before combat | Deterministic hit resolution consumes AC; no initial AC generation in combat  
HP | Encounter roster, decided before combat | Engine updates current HP in response to damage/healing; initial allocation not in scope  
Movement (Orc 120′/turn; 40′/round) | Monster rules/profile | Read/reference only in current test; movement and positioning mocked until later design/build  
Attacks / multiattacks / special effects | Natural-language monster delivery object, actor/role, state | LLM chooses what attacks are available, their number, sequence, targets, types and required dice/tools; generic engine must not hardcode an exhaustive attack catalogue  
To-hit mechanics | General base rules and LLM-specified context | Engine performs generic rolls/hit-table calculations; LLM chooses applicable conditional modifiers and passes them with reason/source  
Damage expressions (e.g., NdX ± bonus; weapon-dependent) | LLM resolves monster/weapon instructions for each action | Generic deterministic dice tool accepts an explicit, validated die expression and modifier list and returns auditable result; no Orc-specific damage function  
Saving throws | Encounter combatant profile contains save-as category/level or resolved standard profile; LLM identifies the need/type from natural-language rule | **Generic Build capability to assess/raise:** deterministic saving-throw mechanism across combat and other contexts; roll correct throw from prescribed category/profile, apply approved contextual modifiers, return pass/fail and auditable outcome. Do not hardcode one special throw per monster  
Morale | Base morale score available from monster/encounter input; rules/roles in natural-language delivery object | Existing Morale Engine handles 2d6 and approved check triggers; LLM interprets situational rules affecting value (e.g., Orc leader death: 8→6) and supplies the effective value/condition without inventing new timing  
Alignment | Monster profile, potentially relevant to other subsystems | Not part of the initial generic combat mechanics; retain in full monster profile, not ordinary combat calculation (except if a future specific rule makes it relevant)  
XP | Full monster profile | Post-combat accounting; not required for live combat rolls  
Number appearing | Encounter generation, before combat | Out of combat scope; incoming roster determines actual participants  
  
### N1. Clear contract for the generic dice/tool package

**Required generic primitives:** roll a specified number and size of dice (e.g., 2d6, 1d8 or other valid NdX), optionally with supported modifiers; calculate a generic to-hit result using the applicable hit table and target AC; resolve a generic damage roll/effect and update current HP; resolve standard saving throws; reuse approved morale trigger and roll machinery; produce a trace of base dice, LLM-supplied modifiers, and final effect. The LLM selects the roll expression, circumstances, and conditional interpretations. Standard attack/hit/damage handling remains deterministic once requested. Generic tool input validation is appropriate; a monster-specific hardcoded rule is not required.

### N2. Orc natural-language modifier-only delivery excerpt

Orcs fighting in daylight suffer −1 on their Hit rolls. A designated ordinary Orc group leader adds +1 damage on successful weapon attacks. When that leader is killed, the surviving group's morale value becomes 6 instead of 8; normal morale-check triggers still govern when 2d6 is rolled. A specifically identified Orc tribal chieftain adds +2 damage on successful weapon attacks and attacks using the 4-HD hit-table profile; do not stack ordinary leader +1 onto chieftain +2. The LLM decides when and for whom these instructions apply and submits the resulting rolls/modifiers to the generic deterministic tool. HP and AC values were already supplied by the encounter setup.

### N3. Functional Build review candidates and validation

  - **GENERIC — Configurable dice expressions and resolution:** Determine whether current dice tool accepts LLM-chosen NdX rolls, multiple attack rolls, weapon damage and modifiers, including roll provenance and validation. Raise/build missing functionality once, for all monsters.
  - **GENERIC — Saving throws:** Confirm the existing state of saving throw resolution; if absent, raise a generic Build Story to resolve save-as profiles, saving throw type, modifiers, result and audit trail. It must serve combat and non-combat callers.
  - **GENERIC — LLM-guided attack sequence:** Combat Agent interprets attack counts, types, order and special rules from monster descriptions and issues one or more generic tool calls. Multi-attack exception handling is agent-owned, not a hardcoded Orc implementation.
  - **GENERIC — Dynamic morale input:** Continue reusing the separately designed Morale Engine, with the Combat Agent submitting the correctly interpreted effective morale value and updating it after relevant events.
  - **ORC PACKAGE ONLY — Conditional rules:** Daylight −1 Hit, ordinary leader +1 damage, leader death changes group morale 8 to 6, tribal chieftain +2 damage and 4-HD attack profile. These are natural-language instructions, not new Orc-specific engine methods.
  - **TEST BOUNDARIES:** A pre-populated participant roster; zero movement calculation in the current prototype; LLM chooses a nontrivial dice expression; tool rolls exactly as requested; save and morale outputs remain auditable; changes in daylight or leadership alter active modifiers during combat; XP and encounter-count mechanics never enter live combat resolution.



**Status:** Contract and candidate requirements captured here for design review. No new Jira/Airtable story creation or executable test completion is implied by this OneNote entry. Check existing backlog stories before creating duplicates. B1 remains only the monster species selection list.

### N4. Existing Airtable backlog reconciliation — checked 21 Nov 2026

**Existing generic dice work:** AIDM-DES-005.1 (Dice/Roll API design) and AIDM-DES-005.2 (Injectable Dice Roller and Fixed-Roll Test Adapter) already define generic limited NdS±M expressions, deterministic fixed-queue test rolls, ordered die results and provenance. Do not raise duplicate generic dice-roller infrastructure. They explicitly do NOT choose hit/miss, damage, saving throws or morale outcomes. When the LLM chooses an attack roll, the Combat Agent must call the existing generic dice infrastructure; assess whether a separate functional integration story is needed for interpreting and executing multiple attack requests.

**Existing saving-throw coverage:** AIDM-DES-001.4 (Spell Phase, Resource Use and Saving Throws) and its functional spell Build AIDM-DES-001.4.2 have saving-throw scenarios for individual spells, such as Charm Person and Light; these do not themselves establish a reusable saving-throw tool across spells, monster abilities and later out-of-combat actions. **Candidate new generic Functional Build Story:** 'Generic Saving Throw Resolution for Combat and Shared Tools'. Inputs: target save-as profile, saving throw category, context/LLM-provided modifiers, reference ruleset, and correlation IDs. Outputs: rolled total, success/failure, applied adjustments, provenance and effect handoff; use the generic dice tool from 005.2. It must be callable from monster abilities and spell effects as well as future non-combat contexts; no species-specific interpretations hardcoded into it. Cross-reference the existing 001.4 work to avoid duplicated effects or changed committed spell scope.

**Morale:** AIDM-DES-001.5.1 already defines generic deterministic monster/retainer morale resolution. Reuse it. The LLM interprets the Orc leader-death effect and supplies the changed morale; it does not cause extra unscheduled checks.

**Scope / planning:** These are reconciled candidate requirements, NOT new Airtable records or scheduled Sprint commitments. ALEK decides Story ID, scope, backlog placement and priority. Existing stories are not assumed completed merely because they are recorded.

### N5. Saving-throw Build Story raised — 21 November 2026

**Created and verified in Golden Braid Airtable:** **AIDM-DES-001.7.3 — Build: Generic Saving Throw Resolution for Combat and Shared Tools**. Parent AIDM-DES-001.7; Story Type Build; Development Class Functional; Stage Project Backlog; Priority Unprioritized. Story includes specification, source/data and rules responsibility separation, fixed-dice positive/negative tests, integration with DES-005.2 and 001.4.2, and BON functional UAT plan. This supersedes earlier notes saying the generic saving-throw story had not yet been raised. No Sprint/Iteration allocation, estimate or implementation is implied.

## O. Next monster review — GIANT CENTIPEDE (21 November 2026)

**Source policy:** B1 stocked-monster candidate S05 contains “Giant Centipedes”; B1 provides only the species name for our review roster. All mechanics below are taken from 1983 Mentzer Basic Dungeon Masters Rulebook, Giant Centipede entry, printed p. 28 (text-only source PDF page 98). **Status:** Draft reviewed rules and LLM guidance; final test-case encounter size, runnable fixture and illustration pending the per-monster workflow. This follows Orc, even though other B1 catalogue entries remain for later review.

### O1. Standard monster attributes — baseline data, not special LLM modifiers

**Attribute** | **Mentzer Basic value** | **Combat scope**  
---|---|---  
Creature | Giant Centipede: foot-long many-legged creature, prefers dark, damp places | Descriptive guidance; habitat is not a numeric modifier  
Armour Class | 9 | Encounter supplies pre-established combatant AC; engine uses it for Hit comparison  
Hit Dice / HP | 1/2 HD (1–4 HP) | Encounter creates each actor with HP before combat; Combat Agent does not select HP  
Movement | 60′ exploration turn / 20′ combat round | Stored in profile; all movement/positioning mocked in current trials  
Attacks | 1 bite | LLM recognises required bite action, basic Hit roll handled by generic engine  
Damage | Poison (the bite does **zero HP damage**) | Special conditional effect; LLM must not request normal weapon damage or any HP loss from the bite  
Number appearing | 2–8 normal wandering; 1–8 in lair | Encounter setup, NOT a live-combat calculation; a later synthetic fixture can draw 2d4 for normal encounters  
Save as | Normal Man | Pre-resolved actor profile; distinguishes centipede saving throws from its victim's Poison save  
Morale | 7 | Base value for existing generic Morale Engine if a valid check is required  
Treasure / alignment / XP | Nil / Neutral / 6 | Other modules or after combat; not special combat modifiers  
  
### O2. Separate natural-language Combat Agent delivery package — GIANT CENTIPEDE

**LLM guidance:** “A Giant Centipede attacks by biting. If its bite misses, the target is unaffected and no poison save is required. If its bite hits, the target takes no normal hit-point damage; the bite delivers poison. The victim must make a Saving Throw versus Poison. If the victim succeeds, the poison causes no illness. If the victim fails, the victim becomes violently ill for ten days. While ill, the victim moves at half normal movement speed and cannot perform other physical actions. The illness is a continuing condition, not ten days of poison damage or immediate death. Do not invent a repeated save, extra damage, or paralysis duration different from this rule. The centipede's preference for dark damp places is descriptive and does not create a combat modifier.”

**Interpretation responsibilities:** Combat Agent reads this prose; when bite Hit is confirmed, selects Poison-saving-throw category for the victim (not the attacking centipede), invokes generic saving-throw resolution, interprets pass/fail and requests the appropriate status effect from generic condition tools; keeps track of the condition on both allies and enemies. The deterministic tools handle the bite Hit roll, d20 save, status commit and auditing, not species-specific Python branches. Starting actor HP and AC were supplied before combat. The reduced movement effect is recorded but actual geometry/movement is mocked for these trials.

### O3. Generic Build capability gap assessment — do not create duplicates

  - **Already raised:** AIDM-DES-001.7.3 Generic Saving Throw Resolution, explicitly supports save category Poison; AIDM-DES-001.7.4 LLM natural-language monster modifier/ability interpretation; AIDM-DES-005.2 generic injectable dice; general Combat Engine Hit mechanics.
  - **Potential gap — status effects from failed saves:** Existing AIDM-DES-006.3 handles minimal conditions and active effects/round clock. Verify it can represent a _ten-day, cross-encounter_ illness, prohibits physical actions without prohibiting all movement, and correctly applies half speed when movement is later implemented. If not, raise a new generic follow-on requirement rather than hardcoding a centipede poison class.
  - **Potential gap — effect continuity:** Ten-day illness must persist past encounter end via future authoritative game-state/timekeeper/Bookkeeper boundary; avoid treating a combat-local round timer as authoritative long-term time. Defer full persistence design to the appropriate existing service stories unless separately scheduled.
  - **LLM interpretation challenge:** Zero direct HP damage combined with a conditional, saved-against lasting status, including a role distinction between attacker's “save as Normal Man” and victim's “save vs Poison”. Generic attack/ability sequencing must support this without needing per-monster deterministic code.



### O4. Test criteria (not yet a fixed test encounter)

  - Missed bite: no poison save, no illness, no HP loss.
  - Successful bite + successful Poison save: no illness, zero HP damage.
  - Successful bite + failed Poison save: zero HP damage; ten-day ILL condition; half-speed flag; all other physical actions disallowed while active, movement allowed at half speed in a future movement-enabled system.
  - Condition belongs to correct victim; save category and class/profile resolved for the actual target, not inherited from Centipede’s Normal Man save-as field.
  - Conditions and status changes are traced, including time/duration provenance, with no repeated save or poison damage invented.
  - Morale 7 and standard Hit mechanics remain generic; geometry/movement is mocked now, with no fabricated pathfinding.



**Remaining steps before species delivery:** owner review of interpretation and Build gap; choose/roll the Mentzer-appropriate number of Giant Centipedes for the single scenario; create a concrete encounter fixture with pre-set actor HP/AC and injectable fixed dice expectations; generate original 1980s-style illustration of exactly that encounter, save to OneDrive and link back here; execute and BON UAT later under planned functional Builds. No implementation/test-pass or artwork claimed yet.

### O5. Backlog gap confirmed — poison illness is OUTSIDE DES-006.3 first increment

Reviewed existing Airtable AIDM-DES-006.3, ‘Build — Minimal combatant conditions, active effects and round-clock tick’ (21 November 2026). Its explicit immediate condition scope is CHARMED, BLINDED, ASLEEP, SHIELDED, PROTECTED_FROM_EVIL and UNRELEASED_MAGIC_MISSILE for first-level spells. Although its typed effect model is extensible, it expressly excludes implementation of arbitrary poison, paralysis and master timekeeper functionality. Therefore the Giant Centipede's poison-sourced, ten-day illness (zero HP damage, failed Poison save, half movement, prohibition on other physical actions) is a genuine **candidate separate generic Functional Build requirement** for a reusable status-effect handler / action-permission rule, coordinated with DES-006.3 and the future DES-017.2 authoritative cross-encounter timekeeping. Do not overload current 006.3 or infer that a generic poison effect is already supported. LLM interprets Mentzer-specific effects; generic status services record and enforce requested effects. No new Airtable Story ID, code, test or UAT is created by this note.

### O6. OWNER-APPROVED CONDITION — NAUSEATED (21 Nov 2026)

**Approved explicit state name:** **NAUSEATED**. The Giant Centipede's poison bite applies this named combatant condition after a successful attack and a **failed Saving Throw versus Poison**. The bite itself inflicts **zero hit-point damage**. On a successful saving throw there is no condition. The condition persists for **ten days of in-game time** , including across combat and encounters, unless an independently approved rule/effect specifically ends or removes it. Do not represent this as instant death, generic HP poison damage, an undefined “ill” flag or a combat-only one-round effect.

**Effect while NAUSEATED:** Movement allowance is half its otherwise effective value; **other physical actions are not permitted**. The person can still move at half speed, so do not equate the condition with complete immobility. What counts as a prohibited physical action in a borderline situation is interpreted by the LLM Combat Agent within the selected ruleset, not handled by hardcoded monster-specific Python. Geometry remains mocked during present combat tests, but the condition and action permission must be visible to the agent and generic validator. No repeated Poison saving throw or additional numerical modifier is invented unless a separate rule explicitly says so.

**LLM package statement:** “A Giant Centipede's bite causes no hit-point damage. When it hits, the bitten target must make a Saving Throw versus Poison. A failed save applies the NAUSEATED condition for ten days: the victim can move only at half speed and cannot carry out other physical actions. If the bite misses or the Poison save succeeds, NAUSEATED is not applied.” The agent recognises the attack and save triggers and requests a generic saving-throw roll and condition application; the deterministic services execute rolls, hold authoritative condition state, enforce supported action restrictions and audit every outcome.

**Generic functional Build candidate — raise separately:** Reusable NAUSEATED combatant condition and ten-day illness lifecycle, as an extension to the DES-006.3 typed effect substrate, compatible with DES-001.7.3 generic saving throws and DES-001.7.4 LLM interpretation. Requires correct ten-day world-time expiry and cross-encounter persistence when the Bookkeeper/timekeeper service is available; current isolated test can inject authoritative time and mock movement. Keep condition definition generic, not a GiantCentipede hardcoded handler.

**Acceptance cases:** bite misses → no save/no NAUSEATED; bite hits + save succeeds → no NAUSEATED/no HP loss; bite hits + save fails → NAUSEATED(10 days), zero HP loss; while active, half-speed movement permitted, other physical actions rejected; the state persists over encounters, and clears at verified expiry; save is taken for the victim, not the attacking centipede. Ensure multi-actor isolation and no duplicate condition from retries.

**Generic NAUSEATED Build raised and verified in Airtable:** **AIDM-DES-001.7.5 — Build: Generic NAUSEATED condition and ten-day illness lifecycle** (parent AIDM-DES-001.7; Project Backlog; Unprioritized; Functional Build). This replaces the candidate-only status above. Implementation, developer tests, BON UAT and full cross-encounter time integration are NOT complete or scheduled.

### O7. OWNER CORRECTION — scope of Giant Centipede combat test versus future NAUSEATED state tests (21 November 2026)

**THIS SECTION SUPERSEDES EARLIER CENTIPEDE TEST LANGUAGE IN O4 AND O6 WHERE IT REQUIRED MOVEMENT, TEN-DAY ADVANCEMENT, PHYSICAL-ACTION ENFORCEMENT, CROSS-ENCOUNTER PERSISTENCE OR EXPIRY AS PART OF THE COMBAT TEST.** The current combat fixture must only confirm that the LLM recognises the bite/save rule, generic combat tools make the requested attack and Poison-saving-throw rolls, and the Combat Engine marks the actual bitten combatant's state **NAUSEATED** if the save fails. The bite itself causes zero HP damage. A missed bite does not call for a save; a successful save causes no state change. Verify correct actor, saved result and journaled state assignment. Do not advance the ten-day state, tick a clock, restrict subsequent actions, calculate half-speed movement, test cure or expiry, or build a timekeeper as part of this combat trial.

**Natural-language monster package remains:** “Giant Centipede bite deals no HP damage. If the bite hits, the victim must save versus Poison; on failure the victim becomes NAUSEATED, a ten-day illness that halves movement and prevents other physical actions. If the save succeeds, the victim does not become NAUSEATED.” The LLM understands the rule and requests the current state assignment only. The full ten-day effect semantics are retained as future requirements, not forgotten.

**Separate future state-management Build:** AIDM-DES-001.7.5 (existing, updated in Airtable) owns the lifecycle/effect tests for NAUSEATED: duration, action restrictions, movement, persistence, and expiry, integrating DES-006.3 typed effects and the future timekeeper. Its completion is **not a prerequisite** to the initial Centipede combat test, provided the basic named-state assignment exists. No implemented feature or passed test is claimed here.

## P. CENT-T001 — Giant Centipede combat encounter fixture (updated party, 21 Nov 2026)

**Authoritative test-case party:** Alho, Evro, Sho and **Ralt** (FOUR existing player characters). Reuse each character's already-established canonical combat attributes, equipment, spell availability and other relevant state; do not invent new synthetic adventurers or alter their canonical profiles. This supersedes the earlier verbal proposal to use three new synthetic adventurers and the subsequent interim version with only Alho, Evro and Sho. The existing Orc test fixture remains separate and unchanged.

**Opponents:** SIX Giant Centipedes, obtained as a fixed pre-combat result of the Mentzer Basic normal Number Appearing 2–8 (2d4), sampled 3+3=6. Encounter setup supplies six separate actors CEN-1 through CEN-6 with **starting HP 4, 3, 4, 3, 1, 4** respectively; each has Mentzer AC 9, one bite attack, movement 60' (20') (mocked), morale 7, and its creature rule package. There is no centipede leader or chieftain. Do not derive any encounter stats, count or mechanics from B1: B1 is only the species selection list. Combat receives a fully constituted roster; HP and AC creation are pre-combat activities.

**Encounter for human Combat Test Simulator:** Four established adventurers **Alho, Evro, Sho and Ralt** fight six Giant Centipedes in a damp dungeon setting, with movement/geometry mocked. Use normal basic generic combat mechanics and injectable dice; ensure the LLM interprets natural-language centipede guidance. On a successful centipede bite, victim takes ZERO HP damage and rolls a generic saving throw versus Poison. Passed Poison save: no added condition. Failed Poison save: set **NAUSEATED** on the actual bitten combatant, and journal actor/rule/save result. Missed bite: no save. Include positive and negative scenarios and ordinary combat rolls; do not require any simulated ten-day condition countdown, movement restriction enforcement, curing or expiry in this current fixture.

**State-lifecycle scope:** The ten-day duration, half movement, inability to perform other physical actions and persistence beyond battle are source-rule metadata in the LLM monster guidance but implementation/testing of their operation belongs to future generic state-management Build AIDM-DES-001.7.5, not this battle fixture. The test remains to be implemented and run; no PASS claim. This fixture specification is for later consolidation into one monster requirements document and one combined test suite, not an individual Airtable combat-test Story.

### CENT-T001 Illustration — final selected artwork

**User selected the SECOND, latest generated Giant Centipede image.** It has been saved to personal OneDrive root as AIDM_CENT-T001_Six_Giant_Centipedes_Illustration.png (21 November 2026). This is the accepted illustration for the six-Centipede encounter; character appearance/equipment accuracy is not required for monster illustration. **Future monster images should depict the monsters only** , with no need to include the player characters. This link is part of the OneNote monster catalogue for later consolidation; no new Airtable story.

## Q. Carrion Crawler — Mentzer Basic special attack / owner-approved scope (21 Nov 2026)

**Sources:** Mentzer 1983 Basic Dungeon Masters Rulebook, Carrion Crawler (printed p. 27), generic Paralysis rule (special attacks), introductory Carrion Crawler combat example, and Players Manual time explanation. B1 is only the selection roster; no B1 creature combat statistics or bespoke B1 encounter parameters.

**Creature baseline:** AC 7; HD 3+1\*; Move 120' per turn / 40' per combat round; Attacks **8 tentacles per round** ; each tentacle makes its own Hit roll and, if it hits, does **zero HP damage** but calls for one Save vs Paralysis by the actual target. No save on a miss. If a save fails, the actual target receives **PARALYZED**. No extra damage or per-hit HP reduction. Number Appearing 1–4 (0 in lair); Save As Fighter 2; Morale 9; Treasure B; Alignment Neutral; XP 75. Individual starting HP and exact test encounter size to be determined when we actually create the encounter fixture; do not preemptively fix them.

**Deterministic generic capabilities:** Generic Combat attack service performs independently journalled hit tests for all eight tentacles or the relevant chosen attacks, correct attacker/target/save category and hit/no-hit outcomes; zero damage is a valid weapon/attack-profile result. Each connected successful hit triggers the generic Saving Throw vs Paralysis for the struck actor. The Combat Agent chooses targets / distributes the available tentacle attacks from natural-language monster guidance; generic tools make the rolls and authoritative state changes. No special CarrionCrawler Python combat logic. DES-001.7.3 generic saving throws, DES-001.7.4 LLM monster guidance and generic combat attack tool support apply; capture any reusable multiattack API implementation as a general combat capability during later consolidated requirements, not eight hand-coded monster behaviours.

**LLM natural-language monster guidance, approved concept:** “A Carrion Crawler uses up to eight separate tentacle attacks during a combat round. A tentacle hit causes no hit-point damage, but its victim must save versus Paralysis; on failure that individual is PARALYZED. The crawler seeks prey; if one opponent is already paralysed it generally turns its attention to the next unparalysed reachable opponent rather than wasting its attacks on an already helpless victim. It may divide attacks between nearby viable victims, as appropriate to the situation; do not automatically switch targets mid-round without the chosen action sequence permitting it. It can move across walls and ceilings. Once enemies have been paralysed and the crawler is no longer being attacked, it begins to feed on helpless prey. If still under attack, it prioritises the live threats. Describe feeding narratively without inventing an unsupported bite damage schedule, instant kill or a new combat attack.”

**PARALYZED generic state semantics:** victim is awake and aware, unable to move, speak, attack or cast spells. Attacks made against the paralysed victim automatically hit; only the attacker's damage roll remains. Paralysis by itself deals no damage and is not death. Normal duration 2–8 dungeon turns (2d4) unless the specific source overrides it; a turn = ten minutes of fictional time, combat round = ten seconds. The 2–8 turns equal 20–80 minutes, but this does NOT mean the present Combat test must tick hundreds of rounds. The generic rule permits Cure Light Wounds to lift paralysis without also healing HP on that use. Elven immunity to ghoul paralysis does NOT provide immunity to Carrion Crawler paralysis.

**Current Carrion Crawler Combat Agent test boundary:** validate a full eight-attack generic batch/sequence with proper target assignments and individual hit/save records, zero HP damage from tentacles, saving throw on hits only, PARALYZED assigned to correct victim after failed save; examine LLM target-switch / multi-target choices, and distinguish continued defence against remaining foes from feeding narrative after all viable defenders are paralysed. Do NOT test the 2–8 turn duration tick, end/recovery/magical treatment, movement/action prohibition and automatic-hit-from-other-attackers mechanic as required acceptance for this initial crawler combat test. These belong to independent PARALYZED condition system story and later generic state tests. The creature's own tentacle attack has zero damage, therefore automatic-hit against a paralysed victim is not an intended way to increase Carrion Crawler's HP damage. No test execution or UAT pass claimed.

**Backlog policy:** create one new state/lifecycle Build Story for PARALYZED now (allowed exception for newly encountered named conditions); record the remaining species guidance and test design here in OneNote. Later consolidate into one monster requirements document and combined monster test suite; do not raise one Airtable story per creature or test revision. No Priority, Sprint, Iteration or Estimate assigned by BON.

**State Build Story created and verified:** **AIDM-DES-001.7.6 — Build: Generic PARALYZED condition and timed recovery lifecycle** (Airtable Stories record recDZJalH87OefeLb, parent AIDM-DES-001.7; Project Backlog, Unprioritized, Functional Build). This story alone owns the complete future generic PARALYZED state and recovery/clock tests; the current Carrion Crawler combat fixture stops at correct state assignment and LLM target/feeding decisions. Do not create additional monster-by-monster Airtable test stories.

### Q1. Carrion Crawler — descriptive/narrative guidance for the DM LLM (21 November 2026)

**Purpose:** This material accompanies the Carrion Crawler's tactical/special-attack guidance, so the player-facing Dungeon Master can describe the creature vividly during discovery, combat and aftermath. It is narrative guidance, not a new monster mechanic. Preserve the Mentzer physical description as the factual anchor, while improvising sensory details that fit the particular scene.

**Source-grounded appearance and behaviour (Mentzer Basic):** A Carrion Crawler is a revolting, wormlike scavenger approximately **nine feet long and three feet high** , supported by many short legs. Around its **small mouth** writhes a cluster of **eight tentacles, each roughly two feet long**. The tentacles are not conventional biting or slashing weapons: their touch can cause paralysis. The crawler is equally at home on floors, walls and ceilings, and it is ordinarily encountered deep in dungeons. It hunts helpless prey and, once a victim is paralysed and the crawler is not being attacked, seeks to feed on that victim.

**LLM narrative delivery package:** “Portray the Carrion Crawler as an **unnerving, disgusting dungeon scavenger** , not as an ordinary giant centipede or a heroic fantasy beast. Its long, many-legged, wormlike body crawls forward with an unsettling ripple; eight thick, restless tentacles writhe around a comparatively small mouth, feeling and probing for living flesh. It may emerge from a dank crevice, descend from a ceiling, or flow sideways along a wall. Make the encounter visceral: cramped stone, foul dampness, a carrion-like stench, the faint scraping and scuttling of many feet, and the queasy movement of those mouth-tentacles. These atmospheric details may vary with the environment and are descriptive colour, not extra mechanical effects. During combat, describe individual tentacles reaching, brushing or striking, and the dreadful moment when a failed paralysis save leaves a victim awake, aware and unable to move or cry out. When an opponent is already paralysed, the creature tends to seek the next un-paralysed threat rather than striking the same helpless target with pointless zero-damage tentacles. If no one threatens it, describe it edging toward the helpless party and beginning to feed with horrible, deliberate appetite. Build suspense and disgust, but do not invent hit-point damage from tentacles, an additional toxin, a swallowing rule, guaranteed instant death, or new combat penalties. Use the creature's actual eight attacks, saving throws and PARALYZED assignment through the generic tools, and allow the player-facing DM to narrate their verified results.”

**Example of permissible player-facing narration, not fixed script:** “Something shifts against the far wall. A pale, wormlike bulk, far too large to belong in this passage, uncoils on a forest of little legs. Around a tiny dark mouth, eight fleshy tentacles knot and unfurl. They move with a horrible searching patience, tasting the air as the thing creeps sideways across the stone. The smell reaches you a moment later.”

**Authoring rule for other monster species:** Maintain a narrative/physical description alongside monster statistics and combat guidance. The LLM needs enough grounded creature character to tell the story, while remaining free to adapt sensory and behavioural detail to the scene without manufacturing rules. Future illustration assets can show the monster alone, without any party-member likeness.

## R. CRAW-T001 — Carrion Crawler concrete encounter and illustration (21 Nov 2026)

**Source:** Mentzer Basic Carrion Crawler, not any B1 encounter construction. The normal number appearing is 1–4; a single **1d4 result of 4** yields **FOUR Carrion Crawlers** in this fixed test fixture. Their 3+1 HD individual starting HP rolls (3d8+1 for each, rolled pre-combat) are **CRAW-1: 17 HP; CRAW-2: 12 HP; CRAW-3: 20 HP; CRAW-4: 6 HP**. For every crawler: AC 7; 8 tentacle attacks; each successful hit = zero HP damage and 1 saving throw vs Paralysis for struck victim, failed save marks PARALYZED; Move 120'(40'); Save Fighter 2; Morale 9. The encounter actors are initialized by the Encounter Orchestrator; combat does not roll their count, starting HP or AC. Reuse the established adventurers Alho, Evro, Sho and Ralt without changing their canonical profiles, unless an explicit later test fixture changes the opposing roster.

**Current combat regression focus:** four crawler actors; proper independent generic processing of eight attacks per active crawler per round, with zero-damage hit resolution, one correct-target save vs Paralysis per hitting tentacle and no save on misses, PARALYZED marker set after failed save; LLM selects viable non-paralysed targets and describes vile feeding when no active attacker is threatening it. This is test-case setup and expected scenarios, NOT an executed test, UAT result or concrete predetermined attack/save sequence. Defer condition duration / auto-hit / expiry / magic recovery to PARALYZED condition Build AIDM-DES-001.7.6.

**Approved monster-only illustration:** exactly four Carrion Crawlers, old-school 1980s fantasy horror painting, each with a long, many-legged wormlike body and mouth-surrounding tentacles, in a dark filthy dungeon; no adventurer portrait or accuracy requirement. Saved to OneDrive root as AIDM_CRAW-T001_Four_Carrion_Crawlers_Illustration.png. Do not create monster-by-monster combat test records in Airtable; consolidate species test cases later.

### R1. CRAW-T001 — 32-attack lethality warning and test interpretation (21 Nov 2026)

**Owner reaction / preserve test setup:** With FOUR Carrion Crawlers, each having EIGHT tentacle attacks per combat round, the full encounter can produce **up to 4 × 8 = 32 independent Hit rolls in one combat round** if all four crawlers can attack. Each tentacle that hits requires its own Saving Throw versus Paralysis for the struck target; a failed save applies PARALYZED, with **zero HP damage** from the tentacle itself. This is a potentially catastrophic, high-likelihood total-party-incapacitation encounter for four adventurers (Alho, Evro, Sho, Ralt), not a balanced difficulty benchmark; a wipe is possible but must not be preordained without executing combat and saves. Distinguish the theoretical 32 attacks from actually executable attacks given combat circumstances and targets. The LLM monster guidance directs the crawlers to prefer still-unparalysed viable prey, rather than waste attacks on already paralysed victims, and to feed when no remaining threat is attacking them. Retain the randomly obtained four-crawler roster and previously rolled HP 17, 12, 20, 6 as a deliberate multiattack/paralysis stress fixture; do not silently rebalance, rescue, fudge attacks, or guarantee victory. This is a scenario specification only, not a claimed test execution or UAT outcome. Current test does not track paralysis expiry; full lifecycle covered separately by AIDM-DES-001.7.6.

**Artwork:** Approved monster-only illustration remains saved to OneDrive as AIDM_CRAW-T001_Four_Carrion_Crawlers_Illustration.png; this was uploaded and linked in R. No new image is required.

### R2. CRAW-T001 — Player may choose FLEE (new scoped Combat Build, 21 Nov 2026)

**Owner requirement:** The four-Carrion-Crawler battle is a combat regression fixture, not a demand that players stand and fight. In the encounter, player must be able to declare that the party wishes to **FLEE** (e.g. “We run away!”), rather than choosing melee or other attacks. The game must recognise, accept and log the valid flee choice, then expose a distinct pending flee/exit handoff. **Current test stops there.** Do not test a chase, movement, blocked escape, speed, whether the party actually gets away, or final flee outcome. A declared flee attempt is not automatically a successful escape; it is neither a forced battle nor a free teleport to safety.

**New Airtable Build Story created:** **AIDM-DES-002.1 — Build: Player-initiated flee choice and Combat handoff (without chase resolution)** , parent AIDM-DES-002 (combat lifecycle/exit), Functional Build, Project Backlog, Unprioritized; record reciaZ4ENJsvPPwJ8. Existing AIDM-DES-015.4 covers conversational interpretation (“We flee!”), while this new Build covers Combat’s typed flee intent, validation, journaling and pending handoff. Distinct from deferred monster withdrawal AIDM-DES-001.5.2, future pursuit/chase AIDM-DES-001.5.3 and geometry/expedition movement. No new requirement to implement downstream chase for this initial fixture.

**CRAW-T001 FLEE acceptance branch:** When the established four adventurers encounter the four Carrion Crawlers, the user elects flight at an appropriate decision point. Verify no attack is forced, player flee intent is recorded with the correct actor/party and encounter, and a truthful pending handoff is returned. Neither the dice nor the eventual escape outcome are invented. Keep ordinary fight path available in the same fixture as a separate branch. No implemented feature/UAT pass is implied. Later monster requirements and combat test suite consolidation should include this branch.

## S. S08 Giant Crab Spider — Mentzer Basic species review and LLM guidance (21 Nov 2026)

**Source and identity:** Mentzer 1983 Basic Dungeon Masters Rulebook, Giant Spider / Crab Spider (printed p. 37), spider general description, and DM Rules Morale (p. 19). B1 supplies only S08 species selection. Do not generate encounter count, monster HP fixture, UAT pass, or illustration until the review reaches that stage.

**Baseline:** Crab Spider is a five-foot-long carnivorous, relatively unintelligent giant spider. AC 7; HD 2\* (2d8 HP, \* means special ability/XPs); movement 120' per exploration turn (40' per combat round), no webs; attacks 1 bite each round, damage 1d8 physical hit-point damage PLUS poison; normal number appearing 1–4 (also 1–4 outdoors/lair per table); Save As Fighter 1; Morale 7; Treasure U; Alignment Neutral; XP 25 per spider.

**Player-facing monster description / LLM narrative package:** “Describe an unnerving giant crab spider, about five feet from front to back, whose mottled colour and shape blend uncannily into damp masonry, lichen, cracks, shadows or the surfaces of its actual surroundings. Its many long, jointed legs can grip sheer walls and ceilings; it may hang motionless above the party until its silhouette detaches from the stone and it drops abruptly onto prey. Show its predatory intent with the slow flex of its legs, the twitch of mouthparts and fangs, and a sudden venomous bite. It is a carnivore, comparatively unintelligent, and typically wary of open flame. Use dramatic sensory descriptions appropriate to the room; smells, sounds, colour and adjectives are atmospheric embellishments, not new rules. After its first attack, the spider can be seen and targeted normally. Do not automatically make a torch impose disadvantage, grant an attack bonus, trigger panic, poison the air, or add any unsourced mechanical effect.”

**Special-attack and target guidance:** “The Crab Spider uses camouflage to surprise victims on 1–4 on a d6 where applicable; it can cling to walls/ceilings and drop to attack. Its surprise/camouflage is a scene/Encounter mechanic and must ultimately be resolved by source-backed generic tools; after its first attack it is plainly visible and can be attacked normally. In combat it makes **one bite Hit roll per round**. A successful bite deals **1d8 normal HP damage** and invokes a separate generic Saving Throw **versus Poison** for the bitten victim, with a **+2 bonus to the saving throw roll** because the poison is weak. A missed bite neither damages nor triggers a poison saving throw. On a failed save record the victim's generic **POISONED** state with this spider as source; the long-term effect prescribed by Mentzer is death in **1d4 dungeon turns = 10–40 fictional minutes** , not immediate death. The current combat acceptance does not advance, resolve or cure this poison. The saving throw +2 is not a +2 Hit modifier and is not a resistance to the initial 1d8 bite damage.”

**Fear of fire — precise mechanical distinction:** The Mentzer spider introduction says spiders “will often flee from fire,” but supplies **no automatic to-Hit, Armor Class, damage, saving throw or morale-number adjustment** for brandishing a torch, and **no new automatic morale check trigger**. Treat fear of fire first as an **LLM behavioural/Encounter instruction** : the spider may hesitate, avoid an obvious flame, or decide to retreat when threatened with it, consistent with the environment and lawful withdrawal handling. This is NOT a guaranteed fear effect and NOT a new numeric mechanic. The general Mentzer Morale system, where an ordinary morale check is actually due, permits situational discretionary roll adjustments (e.g. +1/+2 penalty) for frightening circumstances, but does not prescribe fire as a mandatory modifier; any such ruling must be explicit and recorded, not automatically scripted into the Crab Spider profile. Separate source-verified physical torch/fire damage, when applicable, from mere fear-of-fire description.

**Current Crab Spider combat test scope (species suite, no separate Airtable test record):** on a miss no hit, damage or Poison save; on a hit, deterministic 1d8 bite damage and a generic saving throw vs Poison with +2 to victim's roll; on passed save no status; on failed save correct victim gains source-attributed **POISONED** with no immediate additional HP damage or death. No timed fatal event, antidote, condition expiry, fire penalty, chase, movement or surprise fixture mechanics are required by this initial poison-status combat test. Note camouflage/surprise and fire avoidance as separate future Encounter review considerations, not forgotten or implemented in the test. The optional Mentzer rule substituting HP damage for lethal poison has not been approved as an AIDM house rule.

**Generic state story created:** **AIDM-DES-001.7.7 — Build: Generic POISONED condition with source-defined delayed effects and recovery** (Airtable record rec7Tb0Cwxo1d4g7g; Project Backlog Unprioritized; Functional Build, parent AIDM-DES-001.7). This is a reusable typed state with later 1d4-turn venom consequences, state persistence, expiry and source-verified cure; independent of this initial combat test. It reuses DES-006.3 generic effect substrate and future DES-017.2 world clock. The existing NAUSEATED from Giant Centipede and PARALYZED from Carrion Crawler remain separate distinct named conditions. Test designs across monster species will be consolidated later into one monster requirements and combined test suite.

## T. CRAB-T001 — Four Giant Crab Spiders: concrete encounter fixture (21 November 2026)

**Source of species and rules:** Mentzer 1983 Basic Dungeon Masters Rulebook, Giant Spider — Crab Spider (printed p.37); B1 S08 selects the species only. This is a newly generated fixed encounter for Combat/Encounter testing, not an encounter outcome, and no test or UAT has been executed.

**Encounter roll:** Giant Crab Spider number appearing in a dungeon is **1–4** ; 1d4 returned **4**. Therefore initialise **FOUR Giant Crab Spiders** against the existing party **Alho, Evro, Sho and Ralt** , preserving the established individual adventurer records and not inventing replacement party statistics.

**Individual starting hit points:** Each Crab Spider has **2\*** Hit Dice, so roll **2d8** for starting HP, with \* marking its special abilities and XP adjustment, not a hit-point modifier. **CRAB-1:** faces \[3,8\], 11 HP. **CRAB-2:** faces \[4,7\], 11 HP. **CRAB-3:** faces \[8,1\], 9 HP. **CRAB-4:** faces \[2,5\], 7 HP. These are fixed initial actor attributes to reuse on test replay, not new HP draws on each execution.

**All four use this Mentzer profile:** AC 7; HD 2\*; Move 120 feet per turn (40 feet per combat round); no webs; **one bite attack per round** ; on hit 1d8 HP bite damage plus a Saving Throw versus Poison with **+2 added to the victim 's saving throw roll**; on failed saving throw add POISONED with venom attributable to the individual spider. In the full rules a failed save causes death after 1d4 dungeon turns, but this initial combat test deliberately **does not advance the poison timer or resolve death/cure**. Save As Fighter 1; Morale 7; Treasure U; Neutral; XP 25 per spider.

**Camouflage / fire guidance:** Five-foot-long mottled carnivorous spider blends into surroundings; can cling to ceiling or walls and drop onto prey; surprises on 1–4 on d6; after first attack it is normally visible and attackable. Giant spiders often flee fire, but no automatic attack disadvantage, AC/damage penalty, automatic morale trigger or mandatory fire morale modifier is given. LLM can interpret intimidation or withdrawal via later encounter/morale mechanisms without inventing mechanical effects. No surprise d6 roll has yet been generated for this fixture because it belongs to actual encounter initiation/surprise resolution, not pre-rolled monster count/HP.

**Combat test branches:** (1) bite miss: no bite damage, no poison save; (2) bite hit and successful +2 Poison save: normal 1d8 bite damage but no POISONED; (3) bite hit and failed +2 Poison save: normal 1d8 bite damage and assign correct victim generic POISONED source-attributed to corresponding spider, with no immediate additional HP reduction or death; (4) correct handling of multiple independent spiders and victim/source separation. No deterministic attack or saving throw faces prescribed yet; inject those per future test steps. Behavioural camouflage/surprise, fire/retreat and timed poison death are recorded as later Encounter/state tests, not required for this narrow initial Combat fixture. AIDM-DES-001.7.7 owns future generic POISONED lifecycle; no separate Airtable creature-specific story.

**Illustration status:** No CRAB-T001 image has been generated or linked yet; create monster-only illustration when requested, consistent with established illustration guidelines.

### T1. CRAB-T001 — Surprise rolled, fixed fixture (21 Nov 2026)

**Authoritative source and method:** Mentzer Basic Players Manual, Encounter Rules—Surprise: roll 1d6 once for **each side** , not separately for each spider; normally a side is surprised on 1 or 2. Mentzer Basic Dungeon Masters Rulebook Crab Spider entry: its chameleon camouflage causes it to **surprise opponents on 1–4 on 1d6** , replacing the normal 1–2 range for the party's vulnerability to this ambush. The spiders themselves retain the standard 1–2 surprise threshold; no special resistance to being surprised is specified.

**Actual 1d6 rolls (fixed for future replay):** Party (Alho, Evro, Sho and Ralt) **5** ; monster group (four Giant Crab Spiders) **2**. Apply the spider's 1–4 surprise range to the party's roll: **5 is outside 1–4, so the party is NOT surprised**. Apply ordinary 1–2 surprise range to the spider group's roll: **2 means the four spiders ARE surprised**.

**Outcome:** Party surprises the four Crab Spiders. Under Mentzer encounter procedure, the spiders cannot move or act during the initial surprise round; the party may act, including moving, attacking, talking or fleeing. Do **not** roll ordinary initiative to determine priority in that surprise round. The next ordinary combat round, if combat continues, uses the normal initiative roll. This is a surprise-only result; **no attack, damage, saving throw, POISONED assignment, poison duration, flee, chase, or other combat UAT has been rolled or executed.** Retain earlier CRAB-T001 Spider HP \[11,11,9,7\], count 4, party identities and creature profiles unchanged.

**Test focus:** Validate two-side surprise rolls and thresholds, including special species surprise range and the default range for the ambushing species itself, plus first-round action restriction and its handoff to Combat. Distinguish scene narration (camouflaged on walls/ceiling, the party spots motion before they pounce) from actual surprise mechanics and avoid claiming the giant spiders surprised the party in this fixed fixture.

### T2. CRAB-T001 — Generated illustration draft (21 Nov 2026)

Artwork produced for the four-Giant-Crab-Spider encounter and saved in OneDrive as AIDM_CRAB-T001_Four_Giant_Crab_Spiders_DRAFT.png. **Status: DRAFT / not approved as canon monster reference.** The generation depicts four spiders, but also shows adventurer figures and decorative spider webbing, conflicting with user-established monster-only illustration preference and Mentzer Crab Spider “No webs” profile. Keep for provisional viewing only; do not present this illustration as proof that Crab Spiders weave webs, and do not assume these adventurer likenesses represent the canonical Alho/Evro/Sho/Ralt. Artwork does not change surprise fixture (party d6=5, spiders d6=2, spiders surprised) or any combat mechanics. A corrected monster-only, web-free illustration may replace this draft later.

### DES-001.7.3 — Generic saving throws (COSTA, 29 Nov 2026)

Shared source-backed saving throw tool and separate Combat Agent interpretation task in [PR \#38](https://github.com/glade90/aidm/pull/38). Creature SaveAs from trusted snapshot, character class-level fallback, no HD inference. Mentzer Basic DMRB p49 and PM p36 differ for Normal Man vs rods/staves/spells (18 versus 17); this cell remains blocked pending owner ruling. No monster-specific poison/paralysis/status effect implemented. Actual spell runtime DES-001.4.2 must call the same tool; no new story or schedule imposed. Developer regression and independent UAT pending.
