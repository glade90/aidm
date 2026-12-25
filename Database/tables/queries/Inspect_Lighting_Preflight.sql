/*
AIDM-DES-018.2.3 - read-only PEQUOD preflight for the lighting reference migration (v0.1).
Ordinary integrated Windows identity. No DDL/DML, backup, restore, actor data or runtime activation.
A receipt is not migration approval. It answers three questions BEFORE the migration is reviewed or run:
 1. Does the live Rules.EquipmentDefinition match the committed schema the migration extends
    (columns, the two CHECK constraints it replaces, the active-code unique indexes)?
 2. Are torch, lantern or oil-flask identities already present (at any RecordDate) under any code or alias?
 3. Do the Cleric LIGHT spell row and the Dwarf/Elf infravision notes match what the lighting rows cite?
Send the full result set to COSTA/ALEK; do not edit it to make it pass.
*/
SET NOCOUNT ON;
IF DB_NAME() NOT IN(N'DnD',N'DnD_01823_Test') THROW 58390,'Preflight must target DnD or the isolated test database',1;
SELECT 'SERVER' AS Section, @@SERVERNAME AS ServerName, DB_NAME() AS DatabaseName,
       CONVERT(nvarchar(128),SERVERPROPERTY('ProductVersion')) AS Version,
       compatibility_level, collation_name, recovery_model_desc
FROM sys.databases WHERE database_id=DB_ID();
SELECT 'RIGHTS', HAS_PERMS_BY_NAME(DB_NAME(),'DATABASE','VIEW DEFINITION'),
       HAS_PERMS_BY_NAME(DB_NAME(),'DATABASE','CREATE TABLE'),
       HAS_PERMS_BY_NAME('Rules','SCHEMA','ALTER'),
       HAS_PERMS_BY_NAME('Rules','SCHEMA','SELECT');
SELECT 'PREDECESSOR', CASE WHEN OBJECT_ID(N'Rules.EquipmentDefinition',N'U') IS NULL THEN 'MISSING' ELSE 'PRESENT' END AS EquipmentDefinition,
       CASE WHEN OBJECT_ID(N'Rules.Spells',N'U') IS NULL THEN 'MISSING' ELSE 'PRESENT' END AS Spells;
SELECT 'LIGHTING_OBJECT', s.name AS SchemaName, o.name AS ObjectName, o.type_desc
FROM sys.objects o JOIN sys.schemas s ON s.schema_id=o.schema_id
WHERE o.name IN(N'LightSourceDefinition',N'LightVisionProfile',N'LightingRuleParameter');
SELECT 'EQUIPMENT_COLUMN', c.column_id, c.name, TYPE_NAME(c.user_type_id) AS TypeName, c.max_length, c.is_nullable
FROM sys.columns c WHERE c.object_id=OBJECT_ID(N'Rules.EquipmentDefinition') ORDER BY c.column_id;
SELECT 'EQUIPMENT_CHECK', cc.name, cc.is_disabled, cc.is_not_trusted, cc.definition
FROM sys.check_constraints cc WHERE cc.parent_object_id=OBJECT_ID(N'Rules.EquipmentDefinition') ORDER BY cc.name;
SELECT 'EQUIPMENT_KEY',i.name,i.is_primary_key,i.is_unique,i.is_disabled,i.filter_definition,
 STRING_AGG(CONVERT(nvarchar(max),c.name),N',') WITHIN GROUP (ORDER BY ic.key_ordinal)
FROM sys.indexes i
JOIN sys.index_columns ic ON ic.object_id=i.object_id AND ic.index_id=i.index_id AND ic.key_ordinal>0
JOIN sys.columns c ON c.object_id=ic.object_id AND c.column_id=ic.column_id
WHERE i.object_id=OBJECT_ID(N'Rules.EquipmentDefinition') AND (i.is_primary_key=1 OR i.is_unique=1)
GROUP BY i.name,i.is_primary_key,i.is_unique,i.is_disabled,i.filter_definition;
SELECT 'EQUIPMENT_FK', fk.name, fk.is_disabled, fk.is_not_trusted, OBJECT_NAME(fk.referenced_object_id) AS ReferencedTable
FROM sys.foreign_keys fk WHERE fk.parent_object_id=OBJECT_ID(N'Rules.EquipmentDefinition');
SELECT 'EQUIPMENT_ROWS', RulesetCode, RecordDate, Category, Active, SourceStatus, COUNT(*) AS Rows
FROM Rules.EquipmentDefinition GROUP BY RulesetCode, RecordDate, Category, Active, SourceStatus ORDER BY RecordDate, Category;
SELECT 'GEAR_IDENTITY_CLASH', RulesetCode, RecordDate, EquipmentCode, RuntimeAlias, Category, Active
FROM Rules.EquipmentDefinition
WHERE EquipmentCode IN(N'TORCH',N'LANTERN',N'OIL_FLASK') OR RuntimeAlias IN(N'torch',N'lantern',N'oil-flask');
SELECT 'EQUIPMENT_DEPENDENTS', OBJECT_NAME(fk.parent_object_id) AS DependentTable, fk.name
FROM sys.foreign_keys fk WHERE fk.referenced_object_id=OBJECT_ID(N'Rules.EquipmentDefinition');
SELECT 'SPELL_LIGHT', RulesetCode, RecordDate, SpellClass, SpellLevel, SpellCode, RangeFeet, DurationText, DurationTurns, Active
FROM Rules.Spells WHERE SpellCode=N'LIGHT';
IF OBJECT_ID(N'dbo.ClassLevel',N'U') IS NOT NULL
 SELECT 'INFRAVISION_NOTE', Class, MIN(Level) AS MinLevel, MAX(Level) AS MaxLevel, COUNT(*) AS Rows
 FROM dbo.ClassLevel WHERE Active=1 AND Class IN(N'Dwarf',N'Elf',N'Halfling')
  AND (CONVERT(nvarchar(max),ClassFeaturesMarkdown) LIKE N'%Infravision%'
       OR CONVERT(nvarchar(max),AdvancementNotesMarkdown) LIKE N'%Infravision%') GROUP BY Class;
SELECT 'UNTRUSTED',OBJECT_SCHEMA_NAME(parent_object_id),OBJECT_NAME(parent_object_id),name
FROM sys.check_constraints WHERE is_disabled=1 OR is_not_trusted=1
UNION ALL
SELECT 'UNTRUSTED',OBJECT_SCHEMA_NAME(parent_object_id),OBJECT_NAME(parent_object_id),name
FROM sys.foreign_keys WHERE is_disabled=1 OR is_not_trusted=1;
SELECT 'PREFLIGHT_ONLY', SYSUTCDATETIME();
