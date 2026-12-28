# DES-018.7.1 — Movement occupancy and approved profile migration

## Status and scope
Merged; the Story is Complete. Playable battles now require profile v1.3 ([DES-018.7.4](MANDATORY_MOVEMENT_DES_018_7_4.md)); the procedure below records how v1.1 was introduced. Uses existing CharacterAppearance, Monster, RuleDecision, RuleProfile and RuleProfileDecision tables. No new persistent tables. At the time, live B1 fixtures stayed on v1.0. No automatic activation, SQL writer or runtime database connection.

Migration: `Database/tables/migrations/MovementOccupancy_Profile_20261213_v1_0_0.sql`.
- Preserve old B1 appearance versions (18 Oct 2026); insert new 13 Dec versions copying prose, make only the new versions active. Approved full occupied dimensions Alho 5/5/5.5, Evro 5/5/6.5, Sho-Rembo 5/5/3 ft. Historical occupied dimensions remain unknown.
- Existing active exact 22 Nov monster rows retain all stats/dimensions/size basis; add distinct occupancy approval and verified nonqualifying short-exception flag. BANDIT 5/5/6, GNOLL 5/5/7, GOBLIN 5/5/4, HOBGOBLIN 5/5/6.5 ft, each 30 ft/round.
- Exact historical seven decisions + six approved movement decisions verified, HR007 v1.1 appended (old v1.0 retained). Add v1.1 profile selecting thirteen decisions. Historical 7- and 2-pin profiles unchanged. First successful apply expects +3 appearances, +1 decision, +1 profile, +13 memberships; rerun all zero. No invented residual reach, inventory, equipment or encumbrance calculation.
- Existing least-privilege reader allowlist adds bound CharacterAppearance and Monster occupancy selects plus exact character/level fact selects from parent. No dynamic SQL supplied by runtime or model.

## Required isolated test and readback
Use existing DES-037 procedure. Before execution confirm clean candidate checkout, exact source/script hash, independently verified schema/readback, stopped writers, fresh backup and verified restoration into **DnD_0031_Test** (do not reuse a stale test database). The operator must confirm that the restore is isolated and not overwrite an existing valuable test database. No automatic backup/restore/overwrite here. Commands from repository root on PEQUOD, ordinary authorized Windows identity with sqlcmd:

```bat
sqlcmd -S PEQUOD -E -d DnD_0031_Test -b -v ApprovedTarget=DnD_0031_Test -i Database\tables\migrations\MovementOccupancy_Profile_20261213_v1_0_0.sql
sqlcmd -S PEQUOD -E -d DnD_0031_Test -b -v ApprovedTarget=DnD_0031_Test -i Database\tables\migrations\MovementOccupancy_Profile_20261213_v1_0_0.sql
python -m aidm.movement_occupancy_readback --database DnD_0031_Test
```

First run must show +3/+1/+1/+13; second must show zero additions; exact typed readback PASS. Preserve output, backup/restore verification, pre/post counts, old prose and profile membership. Test conflicting source/version on disposable restored copy only (transaction fails and rolls back); do not introduce conflicts into production. Verify actual schema constraints/keys and read privileges. If required SELECT is missing, stop and use reviewed DES-037 narrow read-only grant procedure; no blanket permissions, no elevated runtime identity. SQL code uses XACT_ABORT, explicit transaction, migration lock, source/target gates and rollback on exception. No SQL execution is claimed by offline tests.

## Live application gate
Only after successful isolated evidence and explicit ALEK/owner approval, with verified fresh recovery point, run exact reviewed script on DnD:

```bat
sqlcmd -S PEQUOD -E -d DnD -b -v ApprovedTarget=DnD -i Database\tables\migrations\MovementOccupancy_Profile_20261213_v1_0_0.sql
python -m aidm.movement_occupancy_readback --database DnD
```

Record exact source SHA, script hash, actual UTC/operator, target, backup verification, before/after counts, both test receipts, live readback receipt and reviewed reader permissions. Do not run old migrations after the new revision. Code rollback can continue to use v1.0 and ignore additive occupancy columns; never automatically drop columns or restore over active DnD. If recovery is required, stop and arrange owner-approved restoration from verified backup.

## Runtime contract
`aidm.catalogue.read_character_occupancy(reader,name,adventure,record_date=...)` and `read_monster_occupancy(reader,ruleset,code,record_date=...)` return immutable typed facts from exact active approved rows. `RuleProfileRepository.load("AIDM_BASIC_APPROVED","v1.1")` validates exact thirteen pins and policy shapes. Parent bootstrap independently compares supplied scene facts with these rows and exact source stats. No caller-supplied approval can substitute for persisted occupancy. Character mock encumbrance remains separately labelled and evaluated through RI003; no calculated inventory. Positive live selection, explicit reviewed scene/party and BON full live UAT are parent gates.
