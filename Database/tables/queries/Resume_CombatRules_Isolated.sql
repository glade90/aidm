:ON ERROR EXIT
-- Resume after a verified backup/restore and rolled-back first migration.
-- Never restore over, modify or drop the live DnD database.
IF DB_NAME()<>N'master' OR N'$(ApprovedTarget)'<>N'DnD_00164_Test' OR DB_ID(N'DnD_00164_Test') IS NULL
 THROW 56808,'Exact isolated restore target required',1;
GO
USE [DnD_00164_Test];
GO
IF (SELECT COUNT(*) FROM sys.tables)<>22 THROW 56804,'Restored baseline not 22 tables',1;
GO
:r Database/tables/migrations/CombatAbilityHitReference_v1_0_0.sql
GO
:r Database/tables/migrations/CombatEquipmentReference_v1_0_0.sql
GO
:r Database/tables/migrations/CombatAbilityHitReference_v1_0_0.sql
GO
:r Database/tables/migrations/CombatEquipmentReference_v1_0_0.sql
GO
IF DB_NAME()<>N'DnD_00164_Test' THROW 56805,'Wrong verification target',1;
IF (SELECT COUNT(*) FROM sys.tables)<>27 THROW 56806,'Unexpected table count',1;
IF EXISTS(SELECT 1 FROM sys.foreign_keys WHERE is_disabled=1 OR is_not_trusted=1)
 OR EXISTS(SELECT 1 FROM sys.check_constraints WHERE is_disabled=1 OR is_not_trusted=1)
 THROW 56807,'Untrusted constraints',1;
SELECT 'HIT_AC9',COUNT(*),MIN(RequiredRoll),MAX(RequiredRoll) FROM Rules.CharacterHitRoll WHERE DefenderAC=9 AND Active=1;
SELECT 'DEX_AC',Score,Amount FROM Rules.AbilityModifier WHERE Operation=N'ARMOR_CLASS' AND Score IN(3,12,16,18) AND Active=1 ORDER BY Score;
SELECT 'EQUIPMENT',COUNT(*) FROM Rules.EquipmentDefinition WHERE Active=1;
SELECT 'LIVE_BASELINE_TABLES',COUNT(*) FROM DnD.sys.tables;
SELECT 'ISOLATED_MIGRATIONS_PASS',DB_NAME(),SYSUTCDATETIME();
GO
