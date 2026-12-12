:ON ERROR EXIT
-- DES-001.6.4 isolated migration proof. Run from the repository root.
-- SQLCMD -S PEQUOD -E -d master -b -v ApprovedTarget=DnD_00164_Test -i this file.
-- No DDL/DML in DnD. COPY_ONLY backup preserves the normal backup chain.
-- Refuse to overwrite an existing test database. Retain backup and test copy.
SET NOCOUNT ON;
IF DB_NAME()<>N'master' OR N'$(ApprovedTarget)'<>N'DnD_00164_Test'
 THROW 56800,'Isolated proof requires master and exact test target',1;
IF DB_ID(N'DnD') IS NULL OR DB_ID(N'DnD_00164_Test') IS NOT NULL
 THROW 56801,'Source absent or test database already exists; no overwrite',1;
IF (SELECT COUNT(*) FROM sys.master_files WHERE database_id=DB_ID(N'DnD'))<>2
 OR (SELECT COUNT(*) FROM sys.master_files WHERE database_id=DB_ID(N'DnD') AND type=0)<>1
 OR (SELECT COUNT(*) FROM sys.master_files WHERE database_id=DB_ID(N'DnD') AND type=1)<>1
 THROW 56802,'Expected one data and one log file; inspect source layout',1;
DECLARE @backup nvarchar(4000)=CONVERT(nvarchar(4000),SERVERPROPERTY('InstanceDefaultBackupPath')),
 @data nvarchar(4000)=CONVERT(nvarchar(4000),SERVERPROPERTY('InstanceDefaultDataPath')),
 @log nvarchar(4000)=CONVERT(nvarchar(4000),SERVERPROPERTY('InstanceDefaultLogPath'));
IF NULLIF(@backup,N'') IS NULL OR NULLIF(@data,N'') IS NULL OR NULLIF(@log,N'') IS NULL
 THROW 56803,'SQL instance default directories unavailable',1;
DECLARE @tag nvarchar(100)=N'DES00164_'+REPLACE(CONVERT(nvarchar(36),NEWID()),N'-',N'');
DECLARE @bak nvarchar(4000)=@backup+CASE WHEN RIGHT(@backup,1)=N'\' THEN N'' ELSE N'\' END+@tag+N'.bak',
 @mdf nvarchar(4000)=@data+CASE WHEN RIGHT(@data,1)=N'\' THEN N'' ELSE N'\' END+@tag+N'.mdf',
 @ldf nvarchar(4000)=@log+CASE WHEN RIGHT(@log,1)=N'\' THEN N'' ELSE N'\' END+@tag+N'.ldf';
DECLARE @logicaldata sysname=(SELECT name FROM sys.master_files WHERE database_id=DB_ID(N'DnD') AND type=0),
 @logicallog sysname=(SELECT name FROM sys.master_files WHERE database_id=DB_ID(N'DnD') AND type=1);
BACKUP DATABASE [DnD] TO DISK=@bak WITH COPY_ONLY,CHECKSUM,COMPRESSION;
RESTORE VERIFYONLY FROM DISK=@bak WITH CHECKSUM;
DECLARE @restore nvarchar(max)=N'RESTORE DATABASE [DnD_00164_Test] FROM DISK=N'''+REPLACE(@bak,N'''',N'''''')+
 N''' WITH MOVE N'''+REPLACE(@logicaldata,N'''',N'''''')+N''' TO N'''+REPLACE(@mdf,N'''',N'''''')+
 N''', MOVE N'''+REPLACE(@logicallog,N'''',N'''''')+N''' TO N'''+REPLACE(@ldf,N'''',N'''''')+N''', RECOVERY, CHECKSUM;';
EXEC sys.sp_executesql @restore;
SELECT 'BACKUP_RESTORE_PASS',@bak AS BackupPath,DB_NAME(DB_ID(N'DnD_00164_Test')) AS RestoredDb;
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
