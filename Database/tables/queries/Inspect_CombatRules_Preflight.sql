/*
AIDM-DES-001.6.4 — read-only PEQUOD preflight (v0.1).
Ordinary integrated Windows identity. No DDL/DML, backup, restore,
actor data or runtime activation. A receipt is not migration approval.
*/
SET NOCOUNT ON;
IF DB_NAME() <> N'DnD' THROW 56500,'Preflight must target DnD',1;
SELECT 'SERVER' AS Section, @@SERVERNAME AS ServerName, DB_NAME() AS DatabaseName,
       CONVERT(nvarchar(128),SERVERPROPERTY('ProductVersion')) AS Version,
       compatibility_level, collation_name, recovery_model_desc
FROM sys.databases WHERE database_id=DB_ID();
SELECT 'RIGHTS', HAS_PERMS_BY_NAME(DB_NAME(),'DATABASE','VIEW DEFINITION'),
       HAS_PERMS_BY_NAME(DB_NAME(),'DATABASE','CREATE TABLE'),
       HAS_PERMS_BY_NAME('Rules','SCHEMA','ALTER'),
       HAS_PERMS_BY_NAME('Rules','SCHEMA','SELECT');
SELECT 'TABLE_COUNT',COUNT(*) FROM sys.tables;
SELECT 'CANDIDATE_OBJECT',s.name,o.name,o.type_desc
FROM sys.objects o JOIN sys.schemas s ON s.schema_id=o.schema_id
WHERE o.name IN(N'EquipmentDefinition',N'EquipmentAlias',N'EquipmentClassUse',
 N'EquipmentAttackProfile',N'CharacterHitRoll',N'AbilityModifier',N'CombatRuleParameter')
ORDER BY s.name,o.name;
IF OBJECT_ID(N'Rules.Weapons',N'U') IS NULL OR OBJECT_ID(N'dbo.ClassLevel',N'U') IS NULL
 OR OBJECT_ID(N'Rules.MonsterHitRoll',N'U') IS NULL
 OR OBJECT_ID(N'Rules.RuleProfile',N'U') IS NULL
 OR OBJECT_ID(N'Rules.RuleProfileDecision',N'U') IS NULL
 OR OBJECT_ID(N'Rules.RuleDecision',N'U') IS NULL
 THROW 56501,'Missing required predecessor tables',1;
SELECT 'KEY',OBJECT_SCHEMA_NAME(i.object_id),OBJECT_NAME(i.object_id),i.name,
 i.is_primary_key,i.is_unique,i.is_disabled,i.filter_definition,
 STRING_AGG(CONVERT(nvarchar(max),c.name),N',') WITHIN GROUP (ORDER BY ic.key_ordinal)
FROM sys.indexes i
JOIN sys.index_columns ic ON ic.object_id=i.object_id AND ic.index_id=i.index_id AND ic.key_ordinal>0
JOIN sys.columns c ON c.object_id=ic.object_id AND c.column_id=ic.column_id
WHERE i.object_id IN(OBJECT_ID('Rules.Weapons'),OBJECT_ID('dbo.ClassLevel'),
 OBJECT_ID('Rules.MonsterHitRoll'),OBJECT_ID('Rules.RuleProfile'),OBJECT_ID('Rules.RuleProfileDecision'),
 OBJECT_ID('Rules.RuleDecision')) AND (i.is_primary_key=1 OR i.is_unique=1)
GROUP BY i.object_id,i.name,i.is_primary_key,i.is_unique,i.is_disabled,i.filter_definition;
SELECT 'UNTRUSTED',OBJECT_SCHEMA_NAME(parent_object_id),OBJECT_NAME(parent_object_id),name
FROM sys.check_constraints WHERE is_disabled=1 OR is_not_trusted=1
UNION ALL
SELECT 'UNTRUSTED',OBJECT_SCHEMA_NAME(parent_object_id),OBJECT_NAME(parent_object_id),name
FROM sys.foreign_keys WHERE is_disabled=1 OR is_not_trusted=1;
SELECT 'WEAPONS',RulesetCode,RecordDate,NarrativeOnly,SourceStatus,COUNT(*)
FROM Rules.Weapons WHERE Active=1 GROUP BY RulesetCode,RecordDate,NarrativeOnly,SourceStatus;
SELECT 'ALIAS_CANDIDATE',WeaponCode,PrimaryUse,RecordDate
FROM Rules.Weapons WHERE Active=1 AND RulesetCode=N'MentzerBECMI'
AND (WeaponCode IN(N'SWORD_NORMAL',N'AXE_HAND',N'SWORD_SHORT',N'AXE_BATTLE',
 N'POLEARM_GENERAL',N'SWORD_TWO_HANDED',N'BOW_SHORT',N'BOW_LONG',N'DAGGER',N'FLAIL_GENERAL')
 OR WeaponCode LIKE N'%CROSSBOW%') ORDER BY WeaponCode;
SELECT 'CLASSLEVEL',RulesetCode,RecordDate,Class,MIN(Level),MAX(Level),COUNT(*)
FROM dbo.ClassLevel WHERE Active=1 GROUP BY RulesetCode,RecordDate,Class ORDER BY Class;
SELECT 'MONSTERHIT',RulesetCode,RecordDate,SourceStatus,COUNT(*),MIN(DefenderAC),MAX(DefenderAC)
FROM Rules.MonsterHitRoll WHERE Active=1 GROUP BY RulesetCode,RecordDate,SourceStatus;
SELECT 'PROFILE',RulesetCode,ProfileCode,ProfileRevision,DamageMode,SelectedCount,ApprovalStatus
FROM Rules.RuleProfile ORDER BY ProfileCode,ProfileRevision;
SELECT 'MEMBERSHIP',ProfileCode,ProfileRevision,RuleId,Revision
FROM Rules.RuleProfileDecision ORDER BY ProfileCode,ProfileRevision,RuleId;
SELECT 'DECISION',RuleId,Revision,ApprovalStatus
FROM Rules.RuleDecision ORDER BY RuleId,Revision;
SELECT 'PREFLIGHT_ONLY', SYSUTCDATETIME();
