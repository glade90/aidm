---
title: "AIDM — House Rules Register v0.1"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-21T11:19:16Z"
updated: "2026-11-21T11:19:16Z"
---

# AIDM — House Rules Register

**Version:** 0.1 | **Established:** 21 November 2026 | **Status:** Working authoritative decision register pending SQL Server implementation | **Ruleset:** Mentzer Basic 1983 + independent AIDM house-rule overlay

**Purpose:** This is the central human-readable register of deviations from the base RPG rules. Never rewrite a Mentzer source rule to represent an AIDM modification. Each entry retains source rule, approved overlay, reason, scope, approval provenance and implementation story. Runtime persistence will eventually be in a versioned House Rules table on **PEQUOD SQL Server** , with schema designed under AIDM-DES-003 and database standards AIDM-DES-037. No database change has yet been made.

## HR-001 — Convert square or rectangular spell areas to equivalent-area circular effects

**Decision:** Owner-approved general AIDM design direction, 21 Nov 2026. For coordinate-based square or rectangular spell/effect footprints that are ambiguous or awkward to orient, prefer a **circle of approximately the same area** with an impact/focal point as centre. Do not convert every rule without checking its original description and reviewing any special targeting/shape consequences. Preserve each original source shape and use a separately selected, versioned house-rule overlay for the conversion.

**Conversion:** For a rectangle with width w and height h in feet, area A = w × h square feet; ideal equivalent radius r = √(A/π) feet. Use and record a practical owner-approved radius if rounded; record resulting area difference and exactly which spells are affected. Radius includes boundary unless a specific resolved rule states otherwise.

**First explicitly approved example — Sleep:** Mentzer first-level Magic-User Sleep has a 40ft × 40ft **square** footprint (1,600 sq ft). AIDM override **radius 22.5ft** (45ft diameter, area ~1,590.43 sq ft, ~0.60% smaller); this is approved and differs from Mentzer source. Sleep range 240ft, spell duration and other sourced effects unchanged. Use a temporary target-centre graph node with mocked authored distances to combatants; include eligible targets whose distance ≤22.5ft, in the AIDM selected overlay. No compass/grid alignment or square-membership rule is needed in this AIDM mode. Do not change the base-rule square metadata.

**Implementation and tests:** AIDM-DES-001.4 (design), AIDM-DES-001.4.1 (versioned spell definitions), AIDM-DES-001.4.2 (Sleep engine and UAT), AIDM-DES-018.2 (minimal impact-node graph). Future fireballs and other area effects should be assessed individually, not automatically changed merely because this general preference exists.

## HR-002 — Add Flail as a usable weapon

**Decision:** Owner confirmed 21 Nov 2026 that the **Flail** is a house-rule weapon introduced into AIDM's Mentzer Basic-based equipment/weapon vocabulary, and **Alho** uses a flail in the current world/party. Do not present the added weapon as a Mentzer Basic weapon-list entry. This is a general allowed weapon type, not an Alho-only special item.

**Mechanics:** Preserve the flail's previously specified game data or combat fixture if existing; **damage die, reach, cost, weight, handedness, restrictions and attack modifiers are not asserted in this register** until checked against the accepted existing AIDM flail fixture/design and confirmed. Do not invent extra properties or alter Alho's equipment. Implementation must associate flail weapon definition with the active house-rule overlay and use the accepted combat equipment/rules contract.

**Implementation:** Inventory/test fixture and weapon definition audit before schema migration; no code/database changes authorized by this document alone.

## Decision governance and future PEQUOD persistence

Every entry should ultimately provide house_rule_id, applicable base_ruleset/version, source reference, original/default value, overlay value, unit, scope/target predicate, provenance, owner approval/effective date, status, revision/version and change history. Mutable definitions, runtime rule resolution and per-session activated profile should be explicitly distinguished. These are **design candidates** , not a preapproved SQL table schema.

**Database Build requirement:** Create a separate future AIDM backlog task to inspect the existing PEQUOD SQL Server schemas, design the smallest versioned house-rules table/migration, seed only approved decisions, support provenance, source precedence and rule resolution, test reproducibly and update Engineering Standards. No implementation is scheduled yet. This OneNote page remains the human-facing decision register; SQL Server becomes the implemented runtime source once approved and built.

## Owner-approved weapon rulings and 5e narrative policy — 21 November 2026

### HR-002 REVISED — Flail is an allowed weapon, with 1d8 damage

**Approval:** Owner expressly updated the previously approved Flail house rule from an undefined/provisional damage die to **1d8** on 21 November 2026. The source for this deliberately imported numeric value is D&D Fifth Edition 2014 and 2024 equipment weapons tables: flail **1d8 bludgeoning**. See [D&D Beyond Basic Rules 2014 — Equipment](https://www.dndbeyond.com/sources/dnd/basic-rules-2014/equipment) and [2024 Basic Rules — Equipment](https://www.dndbeyond.com/sources/dnd/br-2024/equipment). This value is an **AIDM house-rule overlay on Mentzer Basic** , NOT a Mentzer source item. The 1d8 die is approved for deterministic combat, while the word 'bludgeoning' accurately describes 5e's source damage type but DOES NOT by itself activate a 5e resistance/vulnerability/damage-type engine. No other 5e weapon mastery, feats, proficiency, weight, cost, class access, reach, special properties, or combat modifiers are imported by this decision. **Implementation change required:** replace the current 1d6 hardcoded flail branch in aidm/combat/rules_reference.py PrototypeReferenceProvider with source- and overlay-labelled 1d8, update injected d8 and deterministic regression tests, and preserve the explicit house-rule activation requirement; never silently change a stable character's item/ownership. Govern through proposed first weapon mock/catalogue Build under Design AIDM-DES-001.6, not direct out-of-band code mutation. This section supersedes the preceding HR-002 statement that flail damage has not been approved.

### HR-003 NEW — Two-handed melee attackers act after ordinary melee attacks

**Owner-approved AIDM interpretation:** The 1983 Mentzer Basic Players Manual p.60 says two-handed weapons require both hands, prevent shield use and 'always lose initiative' but does not specify a full mixed-weapon, cross-side group-initiative execution algorithm. We retain Mentzer's side initiative dice and adopt this separate **house-rule scheduling algorithm** specifically for **combatants who ATTACK using a two-handed MELEE weapon** , not for the whole side and not merely because a two-handed item is carried.

  1. Resolve ordinary melee attackers from both sides in the usual side-initiative order (or source normal simultaneous resolution if tied).
  2. After all ordinary melee attackers from both sides, resolve the two-handed melee attackers from both sides.
  3. Among two-handed melee attackers belonging to OPPOSING sides, the ORIGINAL unmodified side-initiative result determines which opposing side's delayed attackers act first; tied results retain simultaneous resolution.
  4. Same-side attacker ordering remains governed by the normal supported declaration/decision order. Do not reroll initiative solely for two-handed users, penalise ordinary allies, or automatically delay other non-melee phases.
  5. Only a combatant actually wielding/attacking with a two-handed melee weapon falls into the delayed lane. Source Mentzer's no-shield restriction is mandatory and remains BASE RULE, not a new house rule. Confirm class/size eligibility before accepting the declaration. If actor is incapacitated before a later action, use source combat rules including tied/simultaneous resolution rather than fabricated guaranteed attacks.



**Evidence required:** one two-handed attacker on winning side vs opposing ordinary melee, one on losing side, two-handed users on both sides with unequal initiatives (each order), tie/simultaneous exchange, two-handed and ordinary same side, shield equipped but two-handed currently wielded must be rejected or legally unshipped, source weapon d10/d8 damage, classes prohibited from certain weapons, command retries. No bonus polearm reach or first-strike effect is invented. This is a deliberate AIDM house rule; source base and override remain distinct, with version and test provenance.

### HR-003 v1.1 — Shared delayed-initiative arbitration in attack phases (22 November 2026)

**Status:** Owner-approved extension to HR-003 following S18 Zombie discussion. This addendum supersedes the earlier MELEE-only limitation of HR-003, but preserves its original two-lane ordering, the normal 1d6-per-side initiative rolls, tied simultaneous resolution, and all other existing owner-approved house rules. It is a generic Combat initiative/weapon-rule change, NOT part of the Zombie species story.

**1983 Mentzer original rule versus AIDM overlay:** The Basic Players Manual p.60 Variable Weapon Damage table places an asterisk on Arrow (long or short bow) and Quarrel (crossbow), as well as battle axe, pole arm and two-handed sword. The asterisk means two hands, no shield use and an attacker who always loses initiative. For arrow/quarrel, apply this through the actual declared bow/crossbow shooting attack; ammunition possession alone never delays an actor. An ordinary thrown dagger, hand axe or other unstarred missile attack is NOT automatically classified as a delayed two-handed attack. A creature (for example a Zombie) may have its own separately source-backed 'always loses initiative' trait; do not call that trait a new AIDM house rule.

**General HR-003 v1.1 scheduling:** Before every ordinary round, validate actor intentions and roll ONE d6 for each side normally, even if an entire side has only always-last actors. Keep original rolled side scores for adjudication; do not add a separate reroll or per-character initiative roll. In EACH relevant attack phase (MISSILE and MELEE), resolve eligible NORMAL actors from both sides in original side-roll order, and then the DELAYED actors from both sides in the same original side-roll order. Equal side initiative scores mean simultaneous resolution inside each lane, retaining approved pending-action/casualty semantics. An 'always loses initiative' trait and a two-handed-weapon flag both put the acting character in the single delayed lane; they do not stack, cause another wait group or give an automatic win to either opposing delayed actor. Ordinary allies are never penalised for another actor's weapon or monster trait.

**Phase and surprise boundaries:** Apply these brackets inside the actor's APPROPRIATE declared attack phase; bows/crossbows still use MISSILE, and two-handed melee weapons and normal Zombie claws use MELEE. Do not postpone missile shots to melee, merge distinct attack phases into one global slow-attacker phase, move Magic/Movement arbitrarily, or introduce a new initiative roll. Reconcile the cross-side lane scheduler with existing Mentzer per-side phase contract in DES-001.1 and the missile design DES-001.3; where the source side-by-side algorithm does not fully specify simultaneous mixed-phase interleaving, HR-003 v1.1 is explicitly the governing AIDM house adjudication rather than a fabricated quotation from Mentzer. Surprise remains Encounter precombat; a legitimately surprising Zombie acts during the surprise opening, and its slow-initiative restriction applies to regular rounds.

**Examples:** Bow versus bow, both delay within MISSILE; side roll 5 acts before side roll 3, regardless of which side is the player. Bow versus thrown dagger, the ordinary thrown-dagger attacker takes the normal MISSILE lane before the bow's delayed lane. Two-handed sword versus Zombie claw, both are delayed in MELEE; higher original side d6 acts first, with ties simultaneous. Any one-handed melee actor uses ordinary MELEE lane, unaffected by an allied delayed attacker.

**Implementation and deterministic acceptance:** Reuse AIDM-DES-001.6.2 for the generic delayed-lane arbiter and shield restrictions, connected to AIDM-DES-001.3.1 for missile action and two-handed bow/crossbow profiles; no new Zombie-specific Build story. Test two sides with different side-roll winners and equal rolls; normal versus delayed within each phase; bow versus bow, bow versus thrown dagger, two-handed melee versus Zombie, same-side ordinary ally, shield and class legality, each actor's phase, one initiative roll per side, target eligibility, source/overlay provenance and simultaneous deaths. Existing completed Combat regression suites must remain valid; do not mark implementation or UAT completed merely because this document is updated. Future AIDM-DES-003.1 versioned persistence should reflect HR-003 v1.1.

### Standing governance policy — 5e narrative richness is NOT 5e combat rules

The DungeonMasterAgent may draw upon richer 5e-style fictional descriptions of weapons, damage and combat **for narration only** when narratively apt and licensing permits; such prose is NON-AUTHORITATIVE and MUST NOT create numeric combat advantages, damage types with mechanical consequences, conditions, mastery properties, saving throws, reactions, feats or extra attacks. Any new 5e-inspired mechanical interaction must be proposed **individually** , approved by the owner as a new separately versioned house rule, and implemented/tested through the deterministic engine before it becomes active. No wholesale 5e ruleset substitution. This is a general policy, not an approval for additional specific 5e combat mechanics.

## HR-004 v1.0 — Terminal partial combat round and normal battle settlement

**Approval:** Owner approved 29 November 2026, during AIDM-DES-006.5. This is an explicit AIDM timing adjudication overlay, not a claim that Mentzer specifies partial-round accounting. Base timing remains the accepted Mentzer Basic 1983 clock profile (printed Players Manual p.56; ADR-017.2-01/03): combat round 10 seconds, dungeon turn 600 seconds, normal combat minimum including recovery 600 seconds.

**Rule:** When a genuinely started combat round ends early because combat reaches a verified terminal outcome, count that terminal round once as a full 10-second round for elapsed-time accounting. This applies to the first round and later rounds, including tied initiative. Do not fabricate additional attacks, actions, or completed phases. Journal the terminal-round accounting explicitly and never count the same round twice. Then settle normal combat to max(total accounted round seconds, 600 seconds), adding only the remaining difference. Example: terminal round 1 = 10 seconds + 590 seconds recovery settlement; terminal round 2 = 20 seconds + 580 seconds settlement. A 61-round battle adds no recovery minimum beyond 610 seconds.

**Conditions:** Process each authentic GameClock advance receipt through the existing shared ConditionStateService in order. Conditions with verified deadlines expire at the first crossing, once only; indefinite conditions persist. Do not introduce another clock or invent condition duration, cure, or action. A replay, log view, or blocked/invalid action must not advance time. Exceptional closures retain their existing separate clock policy; a battle that never starts does not create a round.

**Implementation and acceptance:** DES-006.5, DES-017.2.1 integration; explicit rule provenance HR-004 v1.0, source/overlay kept separate. Verify first-round terminal closure, later partial round, tied initiative, exactly-once accounting, independent condition deadlines and subsequent expedition turn on same clock. BON independent Functional UAT; ALEK acceptance. No SQL migration or additional rules authorized.

## RI-001 v1.0 — Normal Man saving throw: Rods, Staves or Spells

**Classification:** Rules interpretation (not a new house-rule mechanic). Owner approved 29 November 2026 during AIDM-DES-001.7.3.

**Source conflict:** Mentzer Basic 1983 Players Manual p.36 is reported to give 17; Dungeon Masters Rulebook p.49, Dungeon Master Reference Charts, gives 18 (BON independently checked the latter). Preserve both source references; do not silently edit the printed-source transcription.

**Interpretation:** For this discrepancy, the Dungeon Masters Rulebook is authoritative. Normal Man (NM) saving throw versus Rods, Staves or Spells has unmodified target 18. A modified d20 total of 18 or greater succeeds; 17 fails absent applicable approved adjustments. The other Normal Man saves remain 14, 15, 16, 17 respectively. No general precedence across every future source conflict is implied by this specific ruling.

**Implementation:** COSTA shall resolve the previously blocked NM spell-save lookup under DES-001.7.3, retain explicit RI-001 source/interpretation provenance, test raw 17 failure and 18 success, signed adjustments and no regression. BON independently retests the corrected candidate; future DES-003.1 persistence must retain the interpretation classification. This approval is not a claim of implemented spell effects or completed UAT.

### Owner clarification — 30 November 2026 — source precedence

For conflicting rules within Mentzer Basic, the Dungeon Masters Rulebook takes precedence over the Players Manual. This supersedes RI-001's earlier restriction of the precedence decision to the Normal Man saving throw alone. Continue recording the conflicting printed references and any applicable approved house-rule overlays; do not infer precedence across different editions or unrelated sources. RI-001 v1.0 remains target 18 for Normal Man versus Rods, Staves or Spells. COSTA implemented the correction in [PR \#38](https://github.com/glade90/aidm/pull/38); independent BON retest remains required.

## 7 December 2026 — Reconciliation of existing approved decisions (DES-003)

This addendum records prior approvals, not new gameplay decisions. The baseline direction includes Mentzer Basic/Expert; existing implementation remains a bounded Basic subset. Source conflicts within Basic use the 30 Nov DMRB-over-PM decision. Magic Missile one-turn hovering duration (21 Nov, DES-001.4.1; selected interpretation ref DES-001.4.1:OWNER-2026-11-21:MISSILE-TURN-v1) is a source interpretation, not a house rule; preserve conflicting printed facts. HR-002 flail 1d8 supersedes provisional 1d6; runtime alias HR-WEAPON-FLAIL-001 v1.1. HR-003 v1.1 also carries the 2 Dec owner-approved DES-001.3.1 phase-order clarification: all sides' normal/delayed missile lanes before melee. Separate 2 Dec approved device close-range adjudication: under 5 ft versus mobile target rejected before attack/damage RNG or ammo; explicit immobile exception retained. Do not infer additional phase or thrown-weapon rules. DES-003.1 will map these existing approvals to stable versioned storage references, not silently change identifiers or source rows. See DES-003 rules profile and precedence v1.0 (design ready for acceptance) for proposed logical activation and conflict handling. No implementation or new rule approved by this addendum.

## 9 December 2026 — DES-003.1 candidate physical storage

DAVOS candidate [PR \#54](https://github.com/glade90/aidm/pull/54), source SHA 2cb1cae855d954b7a894dc5e7d7bd250380c68f2. Propose Rules.RuleDecision (versioned classification HOUSE_RULE/INTERPRETATION, approved status, target/property, bounded typed JSON original/selected values, approval/date/source and legacy alias), Rules.RuleProfile (exact base edition/precedence/damage choice, profile revision, selected count and approval) and Rules.RuleProfileDecision (exact profile/decision foreign keys). No equipment tables or base-source rewrites. Proposed explicit v1.0 profiles BASIC_SOURCE_ONLY (RI-001/RI-002) and AIDM_BASIC_APPROVED (same interpretations plus HR-001/002/003/004/005); review grouping before application, neither auto-activated. HR-005 and RI-002 are new storage identifiers ONLY for existing 2 Dec device close-range and 21 Nov Magic Missile rulings; legacy refs retained. No new rule. Bounded Python resolver, two reviewed SELECTs, no engine wiring or claim of switchable embedded rules. Full candidate details: [operator and acceptance document](https://github.com/glade90/aidm/blob/2cb1cae855d954b7a894dc5e7d7bd250380c68f2/docs/RULE_PROFILE_DES_003_1.md). BON/owner physical review, full live metadata preflight, exact-source regression, isolated backup/restore and SQL migration/re-run/readback, separately authorized DnD application remain mandatory. No physical DDL/DML executed or UAT claimed. Register remains authoritative until approved migration and later runtime integration.

## 9 December 2026 — BON physical design and seed approval

BON — PHYSICAL DESIGN AND SEED APPROVED, 9 DEC 2026, exact head 2cb1cae855d954b7a894dc5e7d7bd250380c68f2. Reviewed SQL migration, bounded profile resolver, DES-003 v1.0 and House Rules Register. Three tables accepted: RuleDecision PK (RulesetCode,RuleId,Revision), RuleProfile PK (RulesetCode,ProfileCode,ProfileRevision), RuleProfileDecision PK (RulesetCode,ProfileCode,ProfileRevision,RuleId) plus exact compound profile and decision FKs. One revision of each decision per profile, immutable revisions by governed migration, bounded validated JSON and separate base/selected values. Seven mappings accepted: HR-001 Sleep 40x40 -&gt; 22.5ft radius; HR-002 flail 1d8 damage only; HR-003 v1.1 + 2 Dec global missile-before-melee clarification; HR-004 started partial round once; HR-005 device-only under-5ft mobile rejection and immobile exception; RI-001 NM RSW target 18 (PM17/DMRB18); RI-002 one-turn Magic Missile with raw one-round conflict preserved. HR-005 and RI-002 are storage IDs, not new rules. Source and owner approval references/legacy aliases sufficient for these existing decisions, not fresh original-source transcription; exact base-record pins for equipment remain downstream. Approve BASIC_SOURCE_ONLY/v1.0 (RI-001/002) and AIDM_BASIC_APPROVED/v1.0 (same interpretations + five HRs), both selected variable damage, 9 memberships total; no auto activation or claim existing engine toggles embedded HR-003/004. No substantive physical-design/seed defects identified. No functional UAT required. This is scoped BON approval, NOT approval to merge, deploy, or apply DnD. DAVOS continues In Progress: owner-authorized backup/verified isolated restore, actual SQL migration/rerun/readback and constraint/negative tests, separate owner authorization for live migration and receipts under DES-037. No SQL execution, code changes or BON actual inferred. Retain exact candidate or review changed schema/seed before application.

## 13 December 2026 — Combat movement interpretations and house rules

13 December 2026 — Owner-approved combat movement decisions (DES-018.1/.6). 

RI-003 v1.0 — Basic encumbrance movement: select PM p61 basic encounter-speed table for characters (2400 0), rather than PM p56 simplified armored example. Preserve source distinction and existing DMRB precedence. Store source table in Rules DB; Bookkeeper owns effective movement using current encumbrance or pinned monster MovementRoundFeet. 

RI-004 v1.0 — PM p54 marching order: taller actors may see/cast/shoot over halflings and dwarves, not an automatic transparent creature or universal size exception. 

HR-006 v1.0 — Normal move plus one normal attack allowance (melee OR missile) permitted; PM p56 single-action language versus DMRB p3 phase sequence ambiguous, owner elects explicit overlay. No movement plus spellcasting, preserve source fighting withdrawal and retreat rules; no extra attacks. 

HR-007 v1.0 — DEFEND_POSITION declared before initiative, hold ground, reserve normal melee opportunity when opponent later enters reach, voluntarily surrender initiative advantage: approaching opponent attacks first, defender responds only if still eligible, no interrupt/bonus/carryover. Delayed weapon and tie interactions require reconciliation with HR-003 before activation. 

HR-008 v1.0 — Tied initiative movement resolves together, no arbitrary priority, both moving actors stop at first contact, no overlap, actual positions used for simultaneous attacks. Third-actor contacts must be re-evaluated as others stop; stationary blockers and obstacles apply. PM p58 supplies simultaneity but not collision algorithm. 

HR-009 v1.0 — Shared creature occupancy: DB-approved dimensions determine footprint; creatures of either side obstruct LOS and movement, subject to RI-004 LOS exception and explicit source-approved abilities. No runtime defaults, no crossing solid obstacles/creatures, no overlap. This is AIDM spatial adjudication rather than printed Mentzer collision mechanics. 

Monster LLM tactics, Skills/Tools separation, Bookkeeper ownership, footprint provenance and graph refresh are architecture requirements, not new game rules. All approved 13 Dec by owner in BON discussion; identifiers assigned here subject to collision check against existing DB IDs, not existing SQL rows. Preserve source and overlay separately, seed new versioned RuleDecision and explicitly approved profile revision through existing DES-003.1 governance; no automatic activation, no rewrite of current profile or SQL execution. Implementation DES-018.7/.8, dispatch DES-016.5; tests include three-actor cascading contact, no artificial priority, reserve attack ordering and no additional action. Exact noncircular algorithm, simultaneous contact time model and special lane conflicts remain technical/owner review items, not approved mechanics.

## Owner directive — 13 December 2026 — database is authoritative

House rules and rules interpretations belong in PEQUOD.DnD Rules database. Refer to Rules.RuleDecision, Rules.RuleProfile and Rules.RuleProfileDecision for authoritative versioned decisions and activation; this OneNote register is historical documentation and a navigation/reference aid, not a parallel authoritative rules store. New owner-approved decisions must be persisted through the existing governed database workflow, with original Mentzer facts preserved separately. Do not implement rules from this page alone, hardcode them, or maintain a second operative register. Owner requests immediate persistence of the 13 December decisions. Verify live schema, existing IDs, profile revisions and backup/recovery prerequisites; record actual application/readback status, not assumed completion. Pending application remains explicitly pending.

13 DEC — Owner directs immediate DB persistence and declares Rules DB authoritative, register historical/reference only. DES-003.1 prior live receipt confirmed 9 Dec, 7 decisions/2 profiles/9 memberships. Candidate additive seed for RI-003/004 and HR-006–009 prepared on draft PR \#72 <https://github.com/glade90/aidm/pull/72> exact head 8ec504a9aa5b3b883a8d04b39643a9797403a555; no existing profiles changed or activated, no SQL executed. DAVOS/ALEK review, live preflight, governed isolated test/rerun/readback and operator apply immediately as next priority; prior backup waiver not assumed for new migration. Resolve existing rate table ownership and typed resolver support before profile activation. No direct PEQUOD connection in BON session. Preserve completed DES-003.1 historical acceptance.

## 13 December 2026 — Live database migration receipt

13 DEC 2026 — LIVE DATABASE PERSISTENCE PASS. Owner operator receipt: PR \#72 merged main a632e3919d5a57eda363aa9c2c3fd3e430d726ed; isolated DnD_0031_Test inserted 6, verified 6, unchanged profiles 2/memberships 9 at 11:16:05.4745252 UTC; rerun inserted 0, verified 6, same counts at 11:16:40.7025922 UTC. Live DnD inserted 6, verified 6, unchanged profiles 2/memberships 9 at 11:17:22.5042517 UTC. All six exact approved rows returned: HR-006–009 and RI-003–004 v1.0. Prior live census seven; expected total now thirteen (nine HR/four RI). Database is authoritative; this register is historical/reference only. No profile activation or functional implementation; typed resolver and explicit profile revision selection remain downstream. Backup/restore evidence or fresh waiver not supplied in this session; do not infer. No additional SQL performed by BON. Developer must consume approved DB decisions and existing Skills/Tools architecture.

## 17 December 2026 — HR-010 v1.0 (proposed storage identifier) — Hostile aggressive chaotic monster attack mandate

Owner-approved gameplay direction recorded under AIDM-DES-004.3.10, iteration 4.6. This is an AIDM tactical house rule, not a claim of a printed Mentzer rule. Once combat has commenced, a hostile chaotic creature whose source-supported behaviour is aggressive defaults to attack mode. If no immediate legal attack is available, advance, reposition or use a supported alternative attack. Chaotic alignment alone does not establish hostility or aggression. Preserve specific source tactics, morale, surrender, retreat and disabling conditions as higher-priority constraints; stationary HOLD requires a specific present tactical advantage or mechanical constraint. CB-02 chooses tactics; deterministic rules and Geometry validate and execute. No forced attack, extra action, species/name branch or invented ability.

Registration is historical only; HR-010/v1.0 is a candidate storage ID, subject to BON's actual DB collision and schema check. Proposed AIDM_BASIC_APPROVED v1.3 adds precisely this decision to v1.2; do not mutate old profiles or activate automatically. SQL migration, isolated restore/re-run, operator approval and exact readback remain outstanding. Allied NPC standing orders belong to DES-004.3.9, not this house rule.

## 28 December 2026 — Owner-approved spellcasting reconciliation

**New owner-approved rule decisions, DES-001.4.11, 28 Dec 2026.** These are documentation receipts; PEQUOD Rules DB remains authoritative for runtime selection. Stable design aliases below are not claims of allocated DB IDs. BON/DAVOS must check live existing IDs and schema before assigning immutable storage IDs/revisions, preserve original rules, and use governed migration, isolated rerun/readback, profile review and separate operator approval. No migration, SQL write or active profile change performed in this design.

| Decision reference | Classification | Source and approved decision |
|---|---|---|
| DES-001.4.11:OWNER-2026-12-28:SPELL-DESTINATION-VISIBILITY-v1 (R3) | HOUSE_RULE | PM p39 range/target guidance and spell-specific visibility; explicit owner adjudication: caster personally has both LOS and visibility to external destination (actor, object or selected origin), checked at declaration/resolution. Area membership does not require seeing each recipient or every point. Self-target no external LOS. Geometry validates actual distance/LOS/visibility; no automatic obstacle propagation or hidden-information disclosure. |
| DES-001.4.11:OWNER-2026-12-28:MISSILE-RELEASE-ACTION-v1 (R6) | INTERPRETATION (source gap adjudicated by owner) | PM pp38,40: hovering missile and later release described, action cost unspecified; DMR p3 magic phase. Immediate cast and release is one magic action; subsequent release occupies caster's combat action for that round in magic phase, cannot also attack with dagger or take another combat action. No additional spell-memory spend. Pending resource expires/releases once. This is independent of RI-002. |
| RI-002 v1.0 / DES-001.4.1:OWNER-2026-11-21:MISSILE-TURN-v1 | Existing INTERPRETATION, reaffirmed | PM p38 one turn vs PM p40 one round. Select one exploration turn (600s), retain source conflict. Not a new revision or second decision. |
| HR-001 v1.0 | Existing HOUSE_RULE, reaffirmed | Sleep base square 40×40 ft, selected circular radius 22.5 ft; range 240 ft unchanged. No blanket conversion of other spells. |
| HR-003 v1.1 / DES-018.7 | Existing scheduling, reaffirmed | DMR p3 acting side morale, movement, missiles, magic, melee; approved delayed-attack lanes apply to physical missile/melee, not spell name; documented narrow precedence conflict remains guarded. |
| R1/R4/R5/R7/R8 | Source interpretation/adjudication guidance, not new house-rule mechanics | PM p38 and DMR p3 spell capability/interruptions interpreted against module/environment/state criteria; DMR p14 Charm eligibility/repeat saves; PM p40 and DMR p24 Light/blindness; PM p40 Protection barrier change; DMR p21 Sleep budget/allocation. Use source text and existing DMR precedence. No exhaustive spell/condition branch, no optional blindness variant enabled. Exact calendar month remains deferred; contextual placement/ties are not fabricated printed rules. |

The complete controlling [spell-phase requirements](../requirements/des-001-4-spell-phase.md) specify source evidence, owner decisions, mechanics and tests. Record new rules/interpretations separately from unmodified catalogue entries. No new numerical HR/RI DB key invented and no claim of SQL persistence or completed functional implementation.

## 28 December 2026 — Combat decisions recorded from their Stories (DES-029.1)

These owner decisions are implemented but were missing from this register. They are documentation receipts: no storage ID is assigned and no database change is made. Classification as house rule or interpretation is for BON.

HR-010 above: playable battles now require profile v1.3, which contains it ([DES-018.7.4](../MANDATORY_MOVEMENT_DES_018_7_4.md)). The live database was not inspected for this note.

| Decision | Source | Implementation |
|---|---|---|
| A combatant engaged in melee cannot make a missile attack, whoever the target is. Checked at declaration and again at the moment of the shot; a shot lost that way uses no ammunition. | Owner, 27 December 2026, DES-001.3.2 (COMBAT-013) | [Missile UAT recovery](../MISSILE_UAT_RECOVERY_DES_001_3_2.md) |
| A player character may change to a carried, eligible weapon before initiative at no cost in time, action or movement. It gives no free attack and no change during the round. | Owner, 26 to 27 December 2026, DES-004.3.14 | [Conversation guide](../READ_ONLY_COMBAT_QUERIES_DES_015_5.md#des-004314--immediate-equipment-changes) |
| Provisional light assumptions, including 60 ft infravision for dwarves, elves and non-human monsters, and none for humans and halflings. | Owner, 22 December 2026, DES-018.2.3 | [Illumination](../ILLUMINATION_018_2_3.md) |
| A sleeping or controlled carrier keeps its light for now; a fallen carrier's light drops at its last position and keeps its burn time. | Owner, 24 December 2026, DES-018.2.3 | [Illumination](../ILLUMINATION_018_2_3.md) |

**R3 and R6 in the game (DES-001.4.2, 28 December 2026).** Python checks R3 for every spell aimed beyond the caster, at the declaration and again in the magic phase. R6 is part of the referee guidance for CB-11, which waits for the owner's approval. HR-001 and RI-002 come from the selected rules profile. R3 and R6 are not in PEQUOD: storing and selecting them needs its own database Story ([implementation](../requirements/des-001-4-spell-phase.md#implementation--des-00142-28-december-2026)).

## 29 and 30 December 2026 — Owner's rulings on spellcasting (DES-001.4.2)

The 1983 rulebooks leave these points open. Each ruling is a text that the model reads (CB-11 referee guidance), not a rule written in code. The guidance takes effect in the normal game when the owner approves CB-11. No storage ID is assigned and no database change is made; the classification is for BON to confirm.

| Decision reference | Classification | Source and approved decision |
|---|---|---|
| DES-001.4.2:OWNER-2026-12-29:CASTING-INTERRUPTION-v1 | HOUSE_RULE | PM p38 and DMR p3 require concentration and name no events. Any attack on the caster before the magic phase, hit or miss, interrupts the casting and the spell is lost. Other things that take away speech, gestures or attention can also prevent casting. |
| DES-001.4.2:OWNER-2026-12-30:CASTING-IN-MELEE-v1 | HOUSE_RULE | The sources do not say whether a caster in melee can begin a spell. He cannot: the DM tells the player so before the round, and the spell is kept. |
| DES-001.4.2:OWNER-2026-12-29:CASTING-HANDS-v1 | INTERPRETATION | PM p38 requires gestures. One free hand is enough; with both hands full the caster cannot cast. |
| DES-001.4.2:OWNER-2026-12-30:LIGHT-IN-THE-EYES-v1 | INTERPRETATION | PM p40 lets Light blind a creature and does not say whether it still gives light. It does: it is a magical light source, so light with a radius of 15 ft shines from the blinded creature's eyes until the spell ends. |
| DES-001.4.2:OWNER-2026-12-30:MISSILE-IS-MAGICAL-v1 | INTERPRETATION | PM p40 does not say whether Magic Missile harms a creature that only magical weapons can hurt. It does, because the missile is magical. |
| DES-001.4.2:OWNER-2026-12-30:SLEEP-HIT-DICE-v1 | HOUSE_RULE | PM p41 and DMR p21 limit Sleep to 4+1 Hit Dice and also leave out very large creatures such as dragons, without saying how large. Hit Dice decide, not size: a living creature of 4+1 Hit Dice or less can be affected. Undead and magical or fantastic creatures stay excluded. |
