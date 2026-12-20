---
title: "AIDM-DES-001.7 — Special Encounter Requirements by Monster"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-21T17:51:30Z"
updated: "2026-11-21T17:51:30Z"
---

> **Migration note (20 December 2026):** Imported from OneNote without changing its original approval status. Use Airtable for live Story status and accepted GitHub code/tests for implemented behaviour.

# AIDM-DES-001.7 — Special Encounter Requirements by Monster

**Version:** 1.0 working baseline | **21 November 2026** | **Owner:** BON | **Status:** deferred Encounter design requirements, NOT implemented or UAT passed.

**Purpose:** A small, structured register of **Encounter** -stage requirements discovered while reviewing individual monster species. Special surprise, camouflage, group generation, scene, approach/flee and Encounter→Combat handoff belong HERE rather than in the Combat test suite. The Encounter Orchestrator DES-020 is the future owner; this is a requirements inventory, not a new Build task per monster. Species rules/prose/statistics remain in **PEQUOD DnD.Rules.Monster**.

**Sources:** Original AIDM Monster Catalogue; Monster Combat Tests & Scenarios; exact user-owned 1983 Mentzer Basic manuals (Dungeon Masters Rulebook monster pp.27/28/35/37/38, Players Manual encounter/surprise). Source status: extracted owner notes and source-checked monster passages, with explicit unresolved decisions. B1 stocked list is ONLY a species review index; DO NOT seed specific B1 combat stats, starting HP or predefined attack consequences.

## 0. Generic Encounter requirements

**ID** | **Requirement / ownership**  
---|---  
ENC-G01 | Choose and load approved version-pinned species definitions from PEQUOD via a generic provider (prototype-only draft/test opt-in separately gated), then construct encounter instances: chosen species and count, individual starting/max HP, AC and other base attributes, role/leader, inventory/equipment, active scene facts, and separate natural-language rule guidance. No fetching HP or source data during Combat. PEQUOD catalog loader AIDM-DES-001.7.9; eventual orchestration AIDM-DES-020.  
ENC-G02 | Determine whether a surprise roll is required and whether a species has an **applicable** special surprise range in the actual scene (e.g. hidden among rock walls). Use generic Mentzer surprise: one 1d6 roll for each SIDE, normally surprised on 1 or 2; source-verified monster-specific range replaces the **victim side 's** normal threshold only when camouflage applies. No separate 1d6 for every member. Preserve raw dice, source and result.  
ENC-G03 | Apply surprise outcomes to the initial surprise round: surprised side cannot act; un-surprised side may act. Do not roll ordinary initiative to resolve that surprise round. If combat continues, start normal rounds with ordinary initiative. Do not fabricate combat actions or results in advance.  
ENC-G04 | Model scene visibility, cover, proximity, lighting, access/walls/ceilings, threats and encounter attitudes/intentions as authoritative or explicitly injected mock facts. Narrative LLM may interpret, but cannot invent radii, distances, failed/passed saves or unseen opponents to gain mechanical effects. Preserve ability to talk, avoid, parley, surrender or flee when allowed.  
ENC-G05 | Pass a self-contained, version-labelled CombatStartRequest/roster with encountered actor identities, current/max HP, AC, attacker profiles, source-tagged species prose, approved overlays, initial status, special surprise-round outcome if any, and explicit scene/exposure facts. Combat must not query PEQUOD, regenerate the encounter roster or repeat Encounter's surprise dice.  
ENC-G06 | Fixture cases are preserved independently from source monster definitions. Do not hardcode special spider/troglodyte d6 logic into generic Combat engine. Scene-specific outcomes are reproducible, logged, and resettable, with authorisation and player-secret protections maintained.  
  
## 1. Orc — Encounter and group/lair requirements

**Rules source:** Mentzer Basic DM Rulebook Orc entry p.35/continuation; original Monster Catalogue sections J2 (ORC-04 through ORC-12), Orc source audit, ORC-T001 design.

**ID** | **Special Encounter requirement**  
---|---  
ORC-E01 — group/role creation | Use Mentzer number appearing **2–8 normally, 10–60 in lair** as reference. When constructing an encounter, mark ordinary Orc group leader explicitly (8 starting HP and +1 damage), preserving each instance's actual HP/AC/weapons. Do not infer leader role from artwork or assign chieftain to every patrol.  
ORC-E02 — chieftain/tribal composition | Tribal chieftain is separately specified role/variant (15 HP, 4-HD attack table and +2 damage), relevant to large tribe/lair scenarios only. If Encounter instantiates it, pass explicit role and profile to Combat; do not stack ordinary leader bonus.  
ORC-E03 — environmental/night activity | Orcs are nocturnal, favour underground places and are bad-tempered. Encounter/scene supplies **daylight true/false** so Combat can apply −1 to Orc Hit when fighting in daylight; no invented darkvision, ambush or nonstandard surprise modifier. Use generic surprise threshold when relevant; original Orc notes identify **NO special 1–4 surprise rule**.  
ORC-E04 — behaviour/parley/leadership | Orcs fear larger/stronger foes; leaders can compel them to fight. Use as Encounter LLM behaviour/negotiation/surrender guidance, NOT automatic fear effect, extra Saving Throw or numeric morale check. Group morale after leader death belongs to existing generic combat/morale sequence, not extra Encounter-triggered roll.  
ORC-E05 — ecology/equipment | Typical swords, spears, axes and clubs; mechanical siege weapon competence only in leaders (defer siege simulation). Tribal demographic guidance: approximately as many female Orcs as male Orcs; two young per two adults in lair; may serve armies under Chaotic leaders. These are future tribal/encounter authoring traits, not initial combat-stat overrides.  
ORC-E06 — larger lair populations / optional Expert | One-in-six Ogre appearance for each twenty Orcs in a tribe (source note ORC-11); optional 1-in-10 Troll in lair only if Expert rules are enabled (ORC-12). Record as DEFERRED world/tribe composition. Expert overlay OFF in current Mentzer Basic. Never read B1 stocked Orc counts/HP as encounter inputs.  
  
**Test relation:** ORC-T001-A/B independently test daylight, leader/chieftain and morale transitions. Five-Orc painting is ARTWORK, not literal source count. No known dedicated Orc surprise test threshold.

## 2. Giant Centipede — Encounter requirements

**Rules source:** Mentzer Basic DM Rulebook Giant Centipede p.28; original Catalogue O / P (CENT-T001).

**ID** | **Special Encounter requirement**  
---|---  
CENT-E01 — scene and appearing count | Dark, damp dungeon habitat; Mentzer number appearing **2–8 normally, 1–8 in lair**. Species selection from B1 S05 only. CENT-T001 fixture's count is six from the fixed **2d4 3+3** , instance starting HP 4,3,4,3,1,4 assigned BEFORE Combat.  
CENT-E02 — surprise | Original species review documents **no special camouflage/surprise range**. Use generic one-roll-per-side surprise if the encounter situation calls for it; no source-backed automatic surprise or extra bite on encounter start. No fixed surprise dice for CENT-T001 yet.  
CENT-E03 — attack versus ongoing world state | Poisonous bite affects the victim on a confirmed Hit plus failed Poison save, not merely by appearing near a centipede. Initial NAUSEATED application is Combat scope. Its ten-day cross-encounter illness, half movement and inability to perform other physical actions belong to generic state/timekeeper AIDM-DES-001.7.5 and future Bookkeeper, not to pre-combat surprise.  
  
## 3. Carrion Crawler — Encounter requirements

**Rules source:** Mentzer Basic DM Rulebook Carrion Crawler p.27; original Catalogue Q, Q1, R, R1, R2.

**ID** | **Special Encounter requirement**  
---|---  
CRAW-E01 — scene and appearing count | Deep-dungeon foul scavenger, capable of movement on floors, walls and ceilings. Mentzer **1–4 normal; 0 in lair**. CRAW-T001 is independently fixed at FOUR crawlers (1d4=4), HP 17,12,20,6 before Combat. Geometry is mocked; crawling across walls/ceilings is a scene fact and later movement capability, not an invented Hit modifier.  
CRAW-E02 — surprise | No source-backed special surprise threshold found in original species review. Use normal Mentzer two-side surprise 1–2 on d6 where eligible; do not invent a new crawler 1–4 camouflage rule. CRAW-T001 has no pre-rolled surprise dice.  
CRAW-E03 — prey, hostility, feeding | A crawler is attracted to helpless prey; if no enemies continue attacking it, it moves to feed on paralysed victims. If still threatened, it should prioritise remaining viable threats. Describe feeding narratively; do NOT invent automatic kill, unsupported bite damage or duration. Any eventual noncombat feeding/eating outcome needs later source/rulings review.  
CRAW-E04 — player escape branch | With four crawlers the party may reasonably choose “We flee!” rather than stand and fight. Recognise and validate FLEE; Combat passes a pending exit handoff (AIDM-DES-002.1 / DES-015.4). Encounter/Expedition will later decide chase, terrain, blocked exits and escape outcome. No automatic successful flee, teleport or forced combat; no unapproved chase system in first slice.  
  
## 4. Giant Crab Spider — camouflage, fire and surprise

**Rules source:** Mentzer Basic DM Rulebook Giant Spider (Crab Spider) p.37; original Monster Catalogue S, T, T1, T2; standard surprise from Players Manual.

**ID** | **Special Encounter requirement**  
---|---  
CRAB-E01 — source scene and count | Five-foot mottled carnivorous spider that clings to masonry and ceilings and can drop on prey. **NO webs**. Number appearing **1–4 normally/in lair**. CRAB-T001 fixed at FOUR from 1d4=4; individual HP 11,11,9,7 assigned before Combat.  
CRAB-E02 — camouflage surprise (special) | When plausible camouflage is present, victim party surprised on **1–4 on 1d6** instead of normal 1–2. Spiders' own vulnerability remains **1–2**. Use exactly ONE independent surprise d6 per side, not per spider. Camouflage must be supported by scene facts. After first spider attack, it becomes normally visible and attackable. Do NOT force camouflage in an open brightly lit area with no suitable hiding.  
CRAB-E03 — fixed surprise fixture | **CRAB-T001 party d6=5, spider group d6=2**. Party 5 is outside spider 1–4 ambush range: **party is NOT surprised**. Spider group 2 falls in normal 1–2: **spiders ARE surprised**. Party acts in the surprise round; spiders cannot act. No ordinary initiative in this round; only subsequent ordinary rounds use initiative. Preserve exactly these dice and result for repeatability; earlier provisional “no surprise rolled” note is superseded.  
CRAB-E04 — fire avoidance | Giant spiders often flee fire. This is **behavioural** Encounter guidance. No automatic Hit/AC/damage penalty, special fire-fear state, automatic morale check, or mandatory numerical morale adjustment from showing a torch. Any generic morale situational modifier requires an explicit source-backed/deliberate ruling logged at a normal morale-check trigger. Do not confuse being afraid of fire with normal physical fire/torch damage.  
CRAB-E05 — poison handoff | Once a normal combat bite hits, Combat owns its 1d8 damage plus victim Save versus Poison with +2 and POISONED assignment on failure. Actual 1d4-turn lethal effect and cross-encounter consequences belong to generic lifecycle Build .7.7; do not execute deferred death when constructing the Encounter. Spider art currently **DRAFT** , incorrectly shows webbing and party figures; cannot silently be approved.  
  
## 5. Troglodyte — rock-wall surprise and stench exposure (NEW)

**Rules source:** Mentzer Basic DM Rulebook Troglodyte p.38, verified directly against owner's PDF on 21 Nov 2026. **Owner naming:** RETCHING for the stench effect, distinct from giant-centipede NAUSEATED. Owner approved humanoid size D1=D2=5ft diameter, Z approximate 6ft; no published dimensions.

**ID** | **Special Encounter requirement**  
---|---  
**TROG-E01 — camouflage surprise (moved out of Combat by owner)** | Troglodytes change colour and hide by **rock walls**. In a compatible scene, the party's surprise threshold becomes **1–4 on 1d6** , with one roll per side. Troglodytes' own surprise vulnerability remains the normal **1–2** absent other source rules. This is Encounter responsibility; **do not add TROG-01 to Combat test acceptance**.  
TROG-E02 — fixed encounter size and HP | **TROG-T001: five Troglodytes** (1d8 number appearing roll = 5, valid within Mentzer 1–8 normal range). Each has AC5, 2\* HD with pre-combat 2d8 HP: TROG-1 \[7,8\]→15; TROG-2 \[7,5\]→12; TROG-3 \[3,6\]→9; TROG-4 \[5,8\]→13; TROG-5 \[6,5\]→11. The established Alho, Evro, Sho, Ralt party is unchanged. Lair source range 5–40 is not used in this wandering encounter.  
**TROG-E03 — fixed precombat surprise** | Environment: stone dungeon with viable camouflage along rough rock walls. Fixed independent surprise dice: **party d6=4** , **Troglodyte side d6=3**. The **party is surprised** because 4 is within the Troglodyte special 1–4 threshold. The **Troglodytes are NOT surprised** because 3 is outside normal 1–2 threshold. Troglodytes can act in the surprise round, party cannot. No ordinary initiative in surprise round. Do not pre-roll Troglodyte attacks or their outcomes here; subsequent ordinary rounds follow normal initiative.  
TROG-E04 — stench exposure contract | Mentzer says the oil/stench nauseates **humans and demi-humans** unless they make a Save vs Poison. For prototype, Encounter must **explicitly supply an exposure fact for each actor** based on known scene/visibility/proximity adjudication; Combat/Agent then performs the eligible save and, on failed save, assigns **RETCHING**. While affected, that victim suffers **−2 on Hit rolls in hand-to-hand combat with Troglodytes** , not against any monster and not on missiles/spells. **Do not invent** automatic exposure based solely on roster presence, a numerical stench radius, repeat-save interval, or expiry; the rulebook entry does not specify these. Track open decision for future Encounter/Rules design.  
TROG-E05 — hostile intelligence | Intelligent reptilian humanoids that hate most other creatures; often seek to kill those they meet. This informs approach, negotiation and tactics but **does not forbid the player 's parley, retreat or flee choice** or create surprise/combat initiative rolls beyond source rules.  
  
## 6. Open questions and later Encounter backlog

  1. **TROG stench:** source does not specify exact radius, exact first-exposure adjudication, whether/when further Poison saves occur, or duration/expiry of RETC HING. Keep RETCHING active only under a validated source/scene ruling; do not import the unrelated ten-day NAUSEATED timer. The Combat test can inject explicit exposure and a fixed pass/fail branch without resolving the future comprehensive model.
  2. **Surprise:** work through DES-020 to establish a generic species/scene-driven surprise profile (not hardcoded per monster), typed surprise-round output and handoff. CRAB and TROG must both exhibit special 1–4 victim-side rule when applicable, ordinary 1–2 on monster side, and opposite outcomes in their fixed cases.
  3. **Environment:** visibility, wall/ceiling use, daylight, fire, stench proximity, blocked exits, cover and movement are mocked today and ultimately belong to Encounter/Expedition/Geometry. No phantom modifiers from dramatic prose.
  4. **Tribes/ecology:** Orc chieftains, lairs, ogre contingent and conditional Expert troll are deferred; spider fire reaction and crawler feeding/escape downstream are deferred. No new tests accepted without approved mechanics.
  5. **Separation:** Master SQL species definitions in Git/PEQUOD, combat test fixtures in the separate Tests OneNote, and this page for Encounter requirements. AIDM-DES-001.7 stays open; planned future Encounter review is owner-deferred to another day.



**Reference:** [Troglodyte species insert on bonnie](https://github.com/glade90/aidm/blob/bonnie/Database/tables/inserts/Monster_Mentzer_Basic_Troglodyte_Insert.sql). No PEQUOD writes, Encounter implementation, Combat test execution or UAT have occurred in producing these notes.

## Source-of-truth change — 21 November 2026

**ARCHIVED REFERENCE — DO NOT EXTEND THIS PAGE AS THE PRIMARY RECORD.** Owner has selected structured PEQUOD SQL scripts instead of continuing unstructured OneNote. Canonical species rules now live in [Rules.Monster v0.4](https://github.com/glade90/aidm/blob/bonnie/Database/tables/Monster.sql), with **SpecialAttacksFeatures** (Combat), **SpecialEncounterFeatures** (Encounter including nontechnical parley/stand-off/behaviour), and GeneralDescription. Canonical fixture rosters, preset HP, surprise/scene facts and test cases now live in [Rules.MonsterTestScenario](https://github.com/glade90/aidm/blob/bonnie/Database/tables/MonsterTestScenario.sql), [six structured encounter inserts](https://github.com/glade90/aidm/blob/bonnie/Database/tables/inserts/MonsterTestScenario_Mentzer_Basic_Insert.sql) (ORC patrol and chieftain are two encounters). These OneNote pages remain historic source material and design citations, not the evolving database. Neither scripts nor tests have been executed on PEQUOD; source data all Specified/Inactive.

## Further canonical test-case update — 21 November 2026

Test definitions are now additionally NORMALIZED in PEQUOD as [Rules.MonsterTestCase](https://github.com/glade90/aidm/blob/bonnie/Database/tables/MonsterTestCase.sql), one row per case, linked to each [Rules.MonsterTestScenario](https://github.com/glade90/aidm/blob/bonnie/Database/tables/MonsterTestScenario.sql) encounter by foreign key. [The 35 source-controlled case inserts](https://github.com/glade90/aidm/blob/bonnie/Database/tables/inserts/MonsterTestCase_Mentzer_Basic_Insert.sql) include scenario/phase, Given, Expected, fixed dice, pending/deferred status, and optional Build story link. The old Scenario.TestCasesJson field is nullable, deprecated, and retained solely for read-only historical backwards compatibility; when upgrading a previously seeded PEQUOD database, use the [v0.2 normalization migration](https://github.com/glade90/aidm/blob/bonnie/Database/tables/migrations/MonsterTestCases_Normalize_v0_2_0.sql). No tests have been executed or independently UAT passed from these notes; do not use OneNote for ongoing structured case edits.
