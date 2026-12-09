/*
DES-003.1 read-only preflight. Execute under ordinary integrated Windows identity.
No dynamic DDL/DML, permission changes, source edits, backup or restore.
Save private output for review; metadata/rights only, no actor data.
*/
SET NOCOUNT ON;
SELECT @@SERVERNAME AS ServerName, DB_NAME() AS DatabaseName,
       CONVERT(nvarchar(128),SERVERPROPERTY('ProductVersion')) AS ProductVersion,
       compatibility_level AS CompatibilityLevel, collation_name AS CollationName,
       recovery_model_desc AS RecoveryModel, SUSER_SNAME() AS OperatorIdentity
FROM sys.databases WHERE database_id=DB_ID();
SELECT s.name AS SchemaName,t.name AS TableName,
       SUM(CASE WHEN p.index_id IN (0,1) THEN p.rows ELSE 0 END) AS ApproxRows
FROM sys.tables t JOIN sys.schemas s ON s.schema_id=t.schema_id
LEFT JOIN sys.partitions p ON p.object_id=t.object_id
GROUP BY s.name,t.name ORDER BY s.name,t.name;
SELECT s.name AS SchemaName,o.name AS ObjectName,o.type_desc
FROM sys.objects o JOIN sys.schemas s ON s.schema_id=o.schema_id
WHERE o.name LIKE N'%HouseRule%' OR o.name LIKE N'%RuleProfile%'
   OR o.name LIKE N'%RuleDecision%' OR o.name LIKE N'%Interpretation%'
   OR o.name LIKE N'%Migration%' OR o.name LIKE N'%EquipmentDefinition%'
ORDER BY s.name,o.name;
SELECT s.name AS SchemaName,t.name AS TableName,c.column_id,c.name AS ColumnName,
       TYPE_NAME(c.user_type_id) AS TypeName,c.max_length,c.precision,c.scale,
       c.is_nullable,c.is_identity,c.is_computed,dc.definition AS DefaultDefinition
FROM sys.tables t JOIN sys.schemas s ON s.schema_id=t.schema_id
JOIN sys.columns c ON c.object_id=t.object_id
LEFT JOIN sys.default_constraints dc ON dc.object_id=c.default_object_id
WHERE s.name IN(N'Rules',N'dbo',N'characters')
ORDER BY s.name,t.name,c.column_id;
SELECT s.name AS SchemaName,t.name AS TableName,i.name AS IndexName,
       i.is_primary_key,i.is_unique,i.is_disabled,i.has_filter,i.filter_definition,
       ic.key_ordinal,ic.is_included_column,c.name AS ColumnName
FROM sys.tables t JOIN sys.schemas s ON s.schema_id=t.schema_id
JOIN sys.indexes i ON i.object_id=t.object_id
JOIN sys.index_columns ic ON ic.object_id=i.object_id AND ic.index_id=i.index_id
JOIN sys.columns c ON c.object_id=ic.object_id AND c.column_id=ic.column_id
WHERE s.name IN(N'Rules',N'dbo',N'characters')
ORDER BY s.name,t.name,i.name,ic.key_ordinal,ic.index_column_id;
SELECT OBJECT_SCHEMA_NAME(fk.parent_object_id) AS ChildSchema,
       OBJECT_NAME(fk.parent_object_id) AS ChildTable,fk.name AS FKName,
       fkc.constraint_column_id,COL_NAME(fkc.parent_object_id,fkc.parent_column_id) AS ChildColumn,
       OBJECT_SCHEMA_NAME(fk.referenced_object_id) AS ParentSchema,
       OBJECT_NAME(fk.referenced_object_id) AS ParentTable,
       COL_NAME(fkc.referenced_object_id,fkc.referenced_column_id) AS ParentColumn,
       fk.is_disabled,fk.is_not_trusted,fk.delete_referential_action_desc,fk.update_referential_action_desc
FROM sys.foreign_keys fk JOIN sys.foreign_key_columns fkc ON fkc.constraint_object_id=fk.object_id
ORDER BY ChildSchema,ChildTable,FKName,fkc.constraint_column_id;
SELECT OBJECT_SCHEMA_NAME(parent_object_id) AS SchemaName,OBJECT_NAME(parent_object_id) AS TableName,
       name AS CheckName,definition,is_disabled,is_not_trusted
FROM sys.check_constraints ORDER BY SchemaName,TableName,CheckName;
SELECT OBJECT_SCHEMA_NAME(referencing_id) AS ReferencingSchema,
       OBJECT_NAME(referencing_id) AS ReferencingObject,referenced_schema_name,referenced_entity_name
FROM sys.sql_expression_dependencies ORDER BY ReferencingSchema,ReferencingObject;
SELECT HAS_PERMS_BY_NAME(DB_NAME(),'DATABASE','VIEW DEFINITION') AS ViewDefinition,
       HAS_PERMS_BY_NAME(DB_NAME(),'DATABASE','CREATE TABLE') AS CreateTable,
       HAS_PERMS_BY_NAME('Rules','SCHEMA','ALTER') AS RulesAlter,
       HAS_PERMS_BY_NAME('Rules','SCHEMA','SELECT') AS RulesSelect;
-- Only bounded reference identities, not rules prose or character details.
IF OBJECT_ID(N'Rules.Spells',N'U') IS NOT NULL
 SELECT RulesetCode,SpellClass,SpellLevel,SpellCode,RecordDate,Active
 FROM Rules.Spells WHERE RulesetCode=N'MentzerBECMI' AND SpellClass=N'Magic-User'
 AND SpellLevel=1 AND SpellCode IN(N'SLEEP',N'MAGIC_MISSILE') ORDER BY SpellCode,RecordDate;
IF OBJECT_ID(N'Rules.Weapons',N'U') IS NOT NULL
 SELECT RulesetCode,WeaponCode,RecordDate,NarrativeOnly,Active
 FROM Rules.Weapons WHERE WeaponCode=N'FLAIL_GENERAL' ORDER BY RecordDate;
SELECT N'PREFLIGHT_ONLY' AS Result, SYSUTCDATETIME() AS ReceiptUtc;
