---
title: "AIDM-DES-001.7 — Monster Combat Test Requirements & Scenarios"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-21T17:50:26Z"
updated: "2026-11-21T17:50:26Z"
---

> **Migration note (20 December 2026):** Imported from OneNote without changing its original approval status. Use Airtable for live Story status and accepted GitHub code/tests for implemented behaviour.

# AIDM-DES-001.7 — Monster Combat Test Requirements & Scenarios

**Version:** 1.0 working baseline | **21 November 2026** | **Owner:** BON | **Status:** SPECIFIED, not built, executed, or UAT passed.

**This page contains TESTS AND FIXTURES ONLY.** Authoritative species statistics, general narrative and natural-language SpecialAttacksFeatures are stored in PEQUOD **DnD.Rules.Monster** via Git **glade90/aidm** branch **bonnie**. Special encounter/surprise/environment requirements are in the separate OneNote page “AIDM-DES-001.7 — Special Encounter Requirements by Monster”. Original sprawling Monster Catalogue remains a historical source, but not the ongoing work register.

**Sources:** Original Monster Catalogue; Original ORC-T001 Detailed Regression; 1983 Mentzer Basic Dungeon Masters Rulebook pp.27, 28, 35, 37, 38, and generic rules in Basic manuals. B1 is species-selection provenance ONLY, not source of HP, stats, count or equipment.

## A. Shared combat test contract

  1. All actors arrive in Combat from Encounter/explicit test fixture with names/IDs, role, source/version, full encounter HP and AC, equipment, approved rule/house-rule overlays, flags and initial conditions. **Combat must not roll or fetch starting HP, choose monster count, or query PEQUOD.**
  2. Combat Agent receives source-tagged natural-language monster rules, chooses relevant actor/roll/target/condition and makes typed requests. Generic deterministic engine owns attack table, independent rolls, arithmetic, validated state mutation and journals. No monster-specific engine branches.
  3. Use reproducible injected dice faces and reset between branches. Record expected raw roll, modifiers, saving throw target, source and actor/state transition. Unless explicitly shown below, exact combat d20/damage/save dice are **NOT YET FIXED** and will be specified for execution; this page does not claim test PASS.
  4. Movement and geometry mocked; long-lived state duration, recovery and persistence are separate generic Build Stories. All monster effects should support player and monster victims where eligible.
  5. **Encounter owns special surprise, camouflage and initial scene exposure.** Capture its pre-combat outcome on the roster, but do not test camouflage surprise inside Combat's ordinary round rules. Existing 3-vs-3 golden regression remains unchanged.
  6. Player-facing DM and HTML continue to use original Meta→DM→Combat path. Image presentation is AIDM-DES-001.7.8; PEQUOD catalogue loader is .7.9; LLM interpretation is .7.4; general saving throws .7.3; species fixture selector .7.1.



## B. Fixed encounter roster inventory

**ID** | **Combatants / precombat state** | **Monster HP already rolled** | **Special scope**  
---|---|---|---  
ORC-T001-A | ORC-A and ORC-B ordinary, ORC-L group leader; PC-T synthetic test opponent HP20/AC5. Orc AC6; ORC-L HP8; other Orc HP set by encounter fixture, not documented yet. Test shortsword d6, initial daylight, ML8. | ORC-L 8; ORC-A/B HP pending | LLM modifiers, leader death  
ORC-T001-B | Separate chieftain ORC-C and ordinary ORC-D versus PC-T, daylight; distinct from patrol fixture. | ORC-C 15; ORC-D pending | 4-HD hit table, +2 damage not stacked  
CENT-T001 | Alho, Evro, Sho, Ralt versus SIX giant centipedes; normal count 2d4=\[3,3\]→6; AC9, bite/no damage, ML7; damp dungeon. | CEN-1..6: 4, 3, 4, 3, 1, 4 | Hit→Save Poison→NAUSEATED assignment only  
CRAW-T001 | Same four PCs versus FOUR Carrion Crawlers; number appearing 1d4=4; AC7, 8 tentacles per actor, ML9; potentially dangerous, no balancing interventions. | CRAW-1..4: 17, 12, 20, 6 | Up to 32 separate tentacle Hit rolls per round if all can legally act; Save Paralysis→PARALYZED; player FLEE alternative  
CRAB-T001 | Same four PCs versus FOUR Giant Crab Spiders; 1d4=4; AC7, 2\* HD; precombat surprise: party d6=5, spider group d6=2 → spiders surprised. | CRAB-1..4: 11, 11, 9, 7; original individual 2d8 faces \[3,8\], \[4,7\], \[8,1\], \[2,5\] | 1d8 bite; Poison save +2; POISONED assignment only; surprise itself tested by Encounter.  
**TROG-T001** | **NEW, 21 Nov:** Alho, Evro, Sho, Ralt versus FIVE Troglodytes; Mentzer 1d8 number appearing roll = **5** ; AC5, HD2\*, 2 claws + bite (each 1d4), ML9. Rock-wall camouflage scene. Precombat surprise party d6=**4** , trog d6=**3** → **party surprised; Troglodytes not surprised**. Precombat surprise resolution and scene exposure owned by Encounter, not Combat tests. | **TROG-1..5: 15, 12, 9, 13, 11.** Raw 2d8 faces \[7,8\], \[7,5\], \[3,6\], \[5,8\], \[6,5\]. HP rolled before combat and fixed for replay. | Three independent natural attacks, Poison save from stench exposure, distinct **RETCHING** state and conditional −2 melee Hit only against Troglodytes.  
  
**Fixture party:** Reuse the four existing character records and their actual current canonical combat attributes; do not invent replacement characters or silently alter their statistics. Orc isolated PC-T is intentionally a synthetic adversarial rule test, not a replacement for the four-character party.

## C. Orc regression — ORC-T001

**Case** | **Given / injected dice** | **Required outcome**  
---|---|---  
ORC-T01 daylight | Patrol, daylight TRUE; ordinary ORC-A d20=12 | Hit total 11 from −1 daylight; damage unchanged.  
ORC-T02 no daylight | Reset; daylight FALSE; ORC-A d20=12 | Hit total 12; no stale daylight penalty.  
ORC-T03 leader damage | Reset; ORC-L d20=18, shortsword d6=4; daylight | Hit roll 17; if hit, weapon 4 + leader 1 = 5 damage; ordinary Orc only 4.  
ORC-T04 leader death | Reset; ORC-L confirmed dead; next normally scheduled morale 2d6=4+3=7 | Survivors ML8→6; 7 fails versus 6, passes versus 8 with leader alive. NO new unscheduled check.  
ORC-T05 chieftain | Chieftain variant; d20=18, d6=4, daylight | Uses 4-HD attack profile, Hit adjusted to 17, damage 6 if hit (+2), NOT 7 (+3).  
ORC-T06 unsourced fear | Night; narration says feared larger enemy | No invented fear penalty, extra save or daylight penalty.  
  
Existing original **ORC-T001** test page remains the detailed source for fixtures and 6-step controlled dice. The five-Orc illustration is artwork, not proof of an identical roster size. Actual runnable tests and BON UAT pending.

## D. Giant Centipede regression — CENT-T001

**Case** | **Expected Combat result**  
---|---  
CENT-C01 miss | Bite misses → zero HP damage, NO saving throw, no NAUSEATED.  
CENT-C02 hit + saved | Hit → zero damage; actual bitten victim saves vs Poison; pass → no condition.  
CENT-C03 hit + failed save | Hit → zero damage; failed Poison save → correct victim gets **NAUSEATED** , provenance journaled.  
CENT-C04 role and actor isolation | Victim's save profile used, NOT attacking centipede's Save As Normal Man; unaffected actors remain unchanged.  
CENT-C05 no unsupported effects | No immediate death, repeated save or extra poison damage, and no invented automatic combat-interval expiry.  
  
**Deliberately excluded from this Combat test:** movement at half speed, other physical action prohibition, ten-day tick, persistence and recovery. Those are defined by generic state lifecycle **AIDM-DES-001.7.5**.

## E. Carrion Crawler regression — CRAW-T001

**Case** | **Expected Combat result**  
---|---  
CRAW-C01 attack batch | Up to 8 independently journalled tentacle Hit rolls per active crawler; maximum 4×8=32 only if all legal actions/targets exist.  
CRAW-C02 miss | No damage, saving throw or PARALYZED for missed tentacle.  
CRAW-C03 hit + save | Each tentacle hit: 0 HP damage and a separate saving throw versus Paralysis by actual struck actor. Pass → no condition.  
CRAW-C04 failed save | Correct victim marked **PARALYZED** ; attribution and each attack/save recorded. No automatic attack damage.  
CRAW-C05 tactical targeting | LLM tends to prefer still-unparalysed viable targets, not waste blows on helpless prey; after no attackers threaten it, may narrate feeding, with no invented bite damage/instant death.  
CRAW-C06 player FLEE | Player “We run away!” produces validated party flee intent, journal and **pending exit handoff** , not forced combat, not automatic successful escape/chase. Separate Build **AIDM-DES-002.1**.  
  
**Deliberately excluded here:** full PARALYZED duration (2d4 turns), action prohibitions, automatic-hit-on-paralysed, cure, world clock, expiry; generic **AIDM-DES-001.7.6** owns those. CRAW-T001 is an unbalanced stress fixture; no fudging results.

## F. Giant Crab Spider regression — CRAB-T001

**Case** | **Expected Combat result**  
---|---  
CRAB-C01 miss | One bite misses → no 1d8 HP damage, no Poison save, no POISONED.  
CRAB-C02 hit + save passed | Bite hit → 1d8 HP damage; victim makes Poison save with **+2 to the saving throw** , pass → no POISONED.  
CRAB-C03 hit + save failed | 1d8 HP bite damage; failed **+2** Poison save → **POISONED** assigned to correct victim with source spider, NO immediate additional damage/death.  
CRAB-C04 multiple actors | Multiple spiders/victims tracked separately; no misattributed states or double consumption of dice.  
CRAB-C05 negative mechanics | +2 is NOT a Hit/damage bonus; no unsourced fire fear penalty, extra morale check, instant fatal poison, webs, movement or surprise inside Combat regression.  
  
**Encounter-only:** CRAB surprise party d6=5 and spiders d6=2 (spiders surprised) and fire avoidance. **Deferred state lifecycle:** delayed poison death in 1d4 dungeon turns and recovery are AIDM-DES-001.7.7. The Crab Spider image is DRAFT, shows webs and adventurers, not approved.

## G. Troglodyte regression — TROG-T001 (NEW)

**Source:** Mentzer Basic Dungeon Masters Rulebook, Troglodyte, printed p.38. **Owner-approved:** distinct condition name **RETCHING** ; baseline humanoid full footprint diameters D1=D2=5 ft, approximate Z=6 ft. Species data is in [Troglodyte SQL insert](https://github.com/glade90/aidm/blob/bonnie/Database/tables/inserts/Monster_Mentzer_Basic_Troglodyte_Insert.sql). Scenario has five fully prepared Troglodyte actors and four existing PCs. The party is surprised in the pre-combat Encounter phase (documented in the Encounter page) and cannot act in that surprise round; Combat tests can reset/start at the next lawful combat decision point.

**Case** | **Given / expected**  
---|---  
TROG-C02 multiattack | One eligible Troglodyte attacks: 2 claws and 1 bite, **three separate Hit rolls** , each successful attack deals independent 1d4 damage. No aggregate single d4 or invented bite poison.  
TROG-C03 Poison save passes | Encounter/scene explicitly reports a particular eligible human or demi-human as exposed to Troglodyte stench; that actor saves vs Poison successfully → NO RETCHING or −2 penalty.  
TROG-C04 Poison save fails | Same exposure, failed Save vs Poison → set **RETCHING** on correct victim. That victim attacking a Troglodyte in hand-to-hand combat receives **−2 on Hit rolls** ; HP, AC and damage unchanged.  
TROG-C05 non-melee case | RETCHING actor fires missile or casts spell, or attacks a non-Troglodyte target → no special Troglodyte stench −2 Hit penalty. No penalty to Poison save itself.  
TROG-C06 separate state semantics | RETCHING is NOT Centipede NAUSEATED. Do not assign ten-day duration, half speed, physical action block or poison HP loss. Condition source is the Troglodyte stench.  
TROG-C07 actor isolation and no fabricated cadence | Multiple human/demi-human PCs with explicit per-actor exposure/save results do not share statuses incorrectly; no guessed range, repeated-save timing, or condition expiry. Unspecified rules create a tracked clarification/decision for Encounter/Rules, not silent assumptions.  
  
**TROG-01 camouflage surprise has been REMOVED FROM COMBAT ACCEPTANCE** per owner instruction. It lives in the distinct Special Encounter Requirements page as TROG-E01. Combat receives the already-adjudicated surprise/scene/exposure state. Combat test dice and exact stench exposure facts beyond fixed scenario setup remain injectable and not yet executed.

## H. Regression/test ownership

Keep combined monster test suite here, not in per-species Airtable stories. **AIDM-DES-001.7.4** covers generic LLM natural-language monster guidance; **.7.3** generic saves; **.7.5/.7.6/.7.7** lifecycle effects; **.7.8** illustrations in HTML; **.7.9** PEQUOD loader; **DES-020** Encounter and surprise; **DES-002.1** flee handoff. Developer implementation and BON independent UAT happen during normal iterations, not release END. Status remains design/fixture only.

## Source-of-truth change — 21 November 2026

**ARCHIVED REFERENCE — DO NOT EXTEND THIS PAGE AS THE PRIMARY RECORD.** Owner has selected structured PEQUOD SQL scripts instead of continuing unstructured OneNote. Canonical species rules now live in [Rules.Monster v0.4](https://github.com/glade90/aidm/blob/bonnie/Database/tables/Monster.sql), with **SpecialAttacksFeatures** (Combat), **SpecialEncounterFeatures** (Encounter including nontechnical parley/stand-off/behaviour), and GeneralDescription. Canonical fixture rosters, preset HP, surprise/scene facts and test cases now live in [Rules.MonsterTestScenario](https://github.com/glade90/aidm/blob/bonnie/Database/tables/MonsterTestScenario.sql), [six structured encounter inserts](https://github.com/glade90/aidm/blob/bonnie/Database/tables/inserts/MonsterTestScenario_Mentzer_Basic_Insert.sql) (ORC patrol and chieftain are two encounters). These OneNote pages remain historic source material and design citations, not the evolving database. Neither scripts nor tests have been executed on PEQUOD; source data all Specified/Inactive.

## Further canonical test-case update — 21 November 2026

Test definitions are now additionally NORMALIZED in PEQUOD as [Rules.MonsterTestCase](https://github.com/glade90/aidm/blob/bonnie/Database/tables/MonsterTestCase.sql), one row per case, linked to each [Rules.MonsterTestScenario](https://github.com/glade90/aidm/blob/bonnie/Database/tables/MonsterTestScenario.sql) encounter by foreign key. [The 35 source-controlled case inserts](https://github.com/glade90/aidm/blob/bonnie/Database/tables/inserts/MonsterTestCase_Mentzer_Basic_Insert.sql) include scenario/phase, Given, Expected, fixed dice, pending/deferred status, and optional Build story link. The old Scenario.TestCasesJson field is nullable, deprecated, and retained solely for read-only historical backwards compatibility; when upgrading a previously seeded PEQUOD database, use the [v0.2 normalization migration](https://github.com/glade90/aidm/blob/bonnie/Database/tables/migrations/MonsterTestCases_Normalize_v0_2_0.sql). No tests have been executed or independently UAT passed from these notes; do not use OneNote for ongoing structured case edits.
