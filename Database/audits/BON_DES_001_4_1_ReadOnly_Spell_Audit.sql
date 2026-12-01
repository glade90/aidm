/* BON DES-001.4.1 — read-only pre-change schema audit. No database writes. */
USE [DnD];
GO
SET NOCOUNT ON;
IF DB_NAME() <> N'DnD' THROW 57300,'Wrong database',1;
SELECT @@SERVERNAME AS ServerName, DB_NAME() AS DatabaseName;
PRINT '=== ALL USER TABLES / ROW COUNTS ===';
SELECT s.name AS [Schema],t.name AS [Table], SUM(CASE WHEN p.index_id IN (0,1) THEN p.rows ELSE 0 END) AS ApproxRows
FROM sys.tables t JOIN sys.schemas s ON t.schema_id=s.schema_id
LEFT JOIN sys.partitions p ON p.object_id=t.object_id
GROUP BY s.name,t.name ORDER BY s.name,t.name;
PRINT '=== RELEVANT COLUMNS ===';
SELECT s.name AS [Schema],t.name AS [Table],c.column_id,c.name AS [Column],ty.name AS [Type],c.max_length,c.precision,c.scale,c.is_nullable,c.is_identity,dc.definition AS [Default],cc.definition AS [Computed]
FROM sys.tables t JOIN sys.schemas s ON s.schema_id=t.schema_id
JOIN sys.columns c ON c.object_id=t.object_id JOIN sys.types ty ON ty.user_type_id=c.user_type_id
LEFT JOIN sys.default_constraints dc ON dc.object_id=c.default_object_id
LEFT JOIN sys.computed_columns cc ON cc.object_id=c.object_id AND cc.column_id=c.column_id
WHERE t.name LIKE '%Spell%' OR t.name LIKE '%Character%' OR t.name LIKE '%RuleSet%' OR t.name LIKE '%HouseRule%' OR t.name LIKE '%Magic%'
ORDER BY s.name,t.name,c.column_id;
PRINT '=== RELEVANT KEYS / INDEXES ===';
SELECT s.name AS [Schema],t.name AS [Table],i.name AS [Index],i.is_primary_key,i.is_unique,i.type_desc,ic.key_ordinal,ic.is_included_column,c.name AS [Column],i.filter_definition
FROM sys.tables t JOIN sys.schemas s ON s.schema_id=t.schema_id JOIN sys.indexes i ON i.object_id=t.object_id
JOIN sys.index_columns ic ON ic.object_id=i.object_id AND ic.index_id=i.index_id JOIN sys.columns c ON c.object_id=ic.object_id AND c.column_id=ic.column_id
WHERE t.name LIKE '%Spell%' OR t.name LIKE '%Character%' OR t.name LIKE '%RuleSet%' OR t.name LIKE '%HouseRule%' OR t.name LIKE '%Magic%'
ORDER BY s.name,t.name,i.index_id,ic.key_ordinal,ic.index_column_id;
PRINT '=== FOREIGN KEYS IN / OUT OF RELEVANT TABLES ===';
SELECT fk.name,OBJECT_SCHEMA_NAME(fkc.parent_object_id) AS ParentSchema,pt.name AS ParentTable,pc.name AS ParentColumn,OBJECT_SCHEMA_NAME(fkc.referenced_object_id) AS RefSchema,rt.name AS RefTable,rc.name AS RefColumn,fkc.constraint_column_id,fk.delete_referential_action_desc,fk.update_referential_action_desc,fk.is_disabled,fk.is_not_trusted
FROM sys.foreign_key_columns fkc JOIN sys.foreign_keys fk ON fk.object_id=fkc.constraint_object_id
JOIN sys.tables pt ON pt.object_id=fkc.parent_object_id JOIN sys.tables rt ON rt.object_id=fkc.referenced_object_id
JOIN sys.columns pc ON pc.object_id=pt.object_id AND pc.column_id=fkc.parent_column_id
JOIN sys.columns rc ON rc.object_id=rt.object_id AND rc.column_id=fkc.referenced_column_id
WHERE pt.name LIKE '%Spell%' OR rt.name LIKE '%Spell%' OR pt.name LIKE '%Character%' OR rt.name LIKE '%Character%' OR pt.name LIKE '%RuleSet%' OR rt.name LIKE '%RuleSet%' OR pt.name LIKE '%HouseRule%' OR rt.name LIKE '%HouseRule%' OR pt.name LIKE '%Magic%' OR rt.name LIKE '%Magic%'
ORDER BY fk.name,fkc.constraint_column_id;
PRINT '=== RELEVANT CHECK CONSTRAINTS ===';
SELECT OBJECT_SCHEMA_NAME(k.parent_object_id) AS [Schema],t.name AS [Table],k.name,k.definition,k.is_disabled,k.is_not_trusted
FROM sys.check_constraints k JOIN sys.tables t ON t.object_id=k.parent_object_id
WHERE t.name LIKE '%Spell%' OR t.name LIKE '%Character%' OR t.name LIKE '%RuleSet%' OR t.name LIKE '%HouseRule%' OR t.name LIKE '%Magic%'
ORDER BY 1,2,3;
PRINT '=== EXISTING SPELL / SPELLBOOK / MAGIC DATA (up to 30 rows per table) ===';
DECLARE @schema sysname,@table sysname,@q nvarchar(max);
DECLARE spell_tables CURSOR LOCAL FAST_FORWARD FOR
SELECT s.name,t.name FROM sys.tables t JOIN sys.schemas s ON s.schema_id=t.schema_id
WHERE t.name LIKE '%Spell%' OR t.name LIKE '%Magic%' ORDER BY s.name,t.name;
OPEN spell_tables;
FETCH NEXT FROM spell_tables INTO @schema,@table;
WHILE @@FETCH_STATUS=0
BEGIN
 PRINT QUOTENAME(@schema)+N'.'+QUOTENAME(@table);
 SET @q=N'SELECT TOP (30) * FROM '+QUOTENAME(@schema)+N'.'+QUOTENAME(@table)+N';';
 EXEC sys.sp_executesql @q;
 FETCH NEXT FROM spell_tables INTO @schema,@table;
END
CLOSE spell_tables;
DEALLOCATE spell_tables;
PRINT 'BON SPELL AUDIT COMPLETE';
GO
