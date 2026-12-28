# DES-001.6.4 — Strategic combat reference
**Now:** merged; the Story is Complete. The preflight, WIP and "not yet run" statements below are history.

12 Dec 2026. DAVOS. Base 84baf4212703ec787c42814c3bb6bc3ce351b821.
Approved design: BON DES-001.6.3, 9 Dec addendum; DES-003.1 PR #54.
Parent technical refactor, 75m; child DES-001.6.4.1 functional DEX AC correction, provisional 15m. Joint delivery permitted, separate evidence and acceptance. No migration or runtime code yet.

## Source and schema gate
Prior live operator receipts (9 Dec): 19 original tables, narrative-only Weapons 49 active rows, ClassLevel 21 active rows, MonsterHitRoll 224 approved active rows. DES-003.1 live migration adds three tables, 22 total, 7 decisions/2 profiles/9 memberships and Python readback PASS. These are historical receipts, not a fresh census.
Execute Database/tables/queries/Inspect_CombatRules_Preflight.sql against live DnD using ordinary integrated identity; this is read-only and does not activate anything. Compare candidate object conflicts, source aliases, class/version coverage, trusted constraints, existing PK/unique keys and profile membership with accepted design. Prior full FK/check/column audit remains historical evidence; inspect changed/relevant definitions in detail before DDL. No source data inferred from narrative descriptions. Actual current preflight pending.

## Primary source cross-check
Owner-provided 1983 Mentzer Basic boxed set PDF, Players Manual printed pp50–51, 59–60 (PDF pp52–53, 61–62). Printed PM51 character hit table visually verified: AC9 through -1 thresholds 10 through 20. Current prototype only supports AC0..9 and uses 11+(9-AC), one higher at each overlap. DM Rulebook pp4,23,49 (PDF pp74,93,119) gives separate monster chart; does not override PC table in those sections. Do not republish prototype thresholds as canonical source facts or silently change fixture oracles. Owner/BON decision required on separate correction scope and exact approved domain; fail closed for unsupported AC until source-backed support agreed.
PM50 ability adjustment bands: 3=-3, 4–5=-2, 6–8=-1, 9–12=0, 13–15=+1, 16–17=+2, 18=+3. PM51 armour/DEX: descending AC uses minus signed DEX adjustment; final supplied AC must not be adjusted again. Child .4.1 implements this separately via ARMOR_CLASS operation and BON UAT. Existing STR melee attack and damage contributions and DEX missile contributions retained.
PM59 ranges and range modifiers match current four missile weapon ranges; crossbow printed light, retain explicit Basic alias rather than automatic RC variant equivalence. PM60 variable dice source checked against bounded weapon list; two-handed and missile ammunition distinctions, shield legality, class/size applicability, magic shield provenance and special rules must be verified against accepted design and source before seeding. Existing flail HR-002 selected decision supplies damage/permission only; do not invent unapproved properties. HR-005 close-range decision and HR-003 initiative policy retain approved semantics. No automatic hand-axe/spear missile expansion just because printed rules permit them. Wider applicability, damage-mode/attack chart edge behavior and any other differences are explicit review items, not implicit changes.
## Implementation/acceptance gates
Single EquipmentDefinition.AttackDamage; no EquipmentAttackProfile. Explicit versioned data/alias/class use and typed ability/attack chart/parameters only as needed. Retain narrative Weapons and versioned ClassLevel and existing monster chart, reuse DES-003.1. No new inventory tables. Bounded trusted bootstrap read-only access, immutable roster-scoped rules shared with engine and Combat Agent, no implicit synthetic default or runtime SQL. Preserve original baseline first, then separately test approved behavior deltas. No hardcoded production authoritative reference values. No direct main changes.
DES-030.6 is currently COSTA In Progress. ALEK coordination and restored five-battle baseline required before live activation; reconcile concurrent changes and rerun source-matched regression. Prior backup/restore waiver is story-specific, not inherited. Reviewed migration, backup/restore proof or new explicit owner waiver, isolated create/rerun/constraints/readback, separate live authorization. Technical acceptance via ALEK, child functional BON UAT. No test or delivery PASS claimed.


## PLAN-029 handback — 12 Dec 2026
The earlier preflight/WIP status above is historical and superseded by this receipt.
Owner approved both child rule corrections. Actual PEQUOD preflight 22 tables;
copy-only backup, verified restore to DnD_00164_Test, both migrations and rerun
passed 16:05:01 UTC, 27 test tables, no live DDL. Initial filtered-index SET
failure corrected explicitly. Actual read-only repository loaded all five
reviewed scenarios with no blockers. Integrated head 453e73cf67911a7367422d60531581c2bd4d0844
CI 48995048729 PASS, 1790 JUnit outcomes, 90.54% coverage, 29 browser tests.
Main 3d80d88c7b866c3b25082dc37306b633db34cd4f (COSTA telemetry) merged
without changing any accepted telemetry file. Latest candidate CI must pass.

Functional handback to BON:
* .4.1 PM50–51: plate plus ordinary shield base AC2, test DEX 3/11/16/18,
  expected AC5/2/0/-1, final explicit AC2 unchanged, missing DEX rejects.
  Same effective AC used before melee and missile threshold lookup.
* .4.2 PM51: PC AC9/6/3/0/-1 needs 10/13/16/19/20; original prototype
  11/14/17/20/unsupported; monster chart unchanged, STR and DEX operations
  retained. Exact fixed-dice engine test uses corrected threshold and altered
  flail overlay d10; no unrelated natural-roll change.
* Existing canonical regression and actual isolated readback are developer
  evidence; BON must independently review/accept or owner disposition.
  No independent acceptance inferred.

Operator procedure (only after ALEK approves exact source and owner authorizes):
from the clean candidate worktree, run
`python scripts/verify_combat_rules.py --database DnD_00164_Test` then
`sqlcmd -S PEQUOD -E -d DnD -I -b -W -w 300 -v ApprovedTarget=DnD -i Database/tables/queries/Apply_CombatRules_Live.sql`
then `python scripts/verify_combat_rules.py --database DnD`, using && to
stop on failure. Live SQL takes a fresh COPY_ONLY CHECKSUM backup and VERIFYONLY,
applies both reviewed migrations and reruns within one outer transaction,
checks expected schema, and commits only on successful verification. The
previous restored backup provides actual restore evidence. The new wrapper
itself has not yet been executed on PEQUOD. On SQL failure do not deploy;
open transaction rolls back on connection exit. If post-commit readback
fails keep the old app active and report to ALEK; no automatic restore over
live data. Any rollback of additive tables or full restore requires review
and explicit approval. No credentials, grants or existing records changed.

Original owner B1 review remains at existing path, unchanged bytes; candidate
pins mechanical reference versions in memory. Review-mode admits five exact
named B1 fixtures; intentional nonproduction synthetic mode retained separately.
Legacy synthetic options excluded from reviewed mode: ALEK explicitly
disposition continuity before release. No live changes or merge claimed.
