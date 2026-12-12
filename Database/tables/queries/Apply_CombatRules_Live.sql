:ON ERROR EXIT
-- PLAN-029 / DES-001.6.4. Execute ONLY after ALEK and owner authorize exact candidate.
-- One SQLCMD connection, one outer transaction for both additive migrations.
-- Nested migration COMMITs do not commit the outer transaction.
-- A failed batch exits SQLCMD; the connection rolls back any open transaction.
SET NOCOUNT ON;
SET XACT_ABORT ON;
IF DB_NAME()<>N'DnD' OR N'$(ApprovedTarget)'<>N'DnD'
 OR CONVERT(nvarchar(128),SERVERPROPERTY('MachineName'))<>N'PEQUOD'
 THROW 56900,'Live migration requires PEQUOD/DnD and explicit target',1;
IF DB_ID(N'DnD_00164_Test') IS NULL
 THROW 56901,'Isolated restore evidence database missing',1;
IF (SELECT COUNT(*) FROM DnD_00164_Test.sys.tables)<>27
 THROW 56902,'Isolated migration baseline not verified',1;
DECLARE @count int=(SELECT COUNT(*) FROM sys.tables);
IF @count NOT IN (22,27)
 THROW 56903,'Unexpected live table count; no migration attempted',1;
IF @count=22 AND (OBJECT_ID(N'Rules.AbilityModifier') IS NOT NULL
 OR OBJECT_ID(N'Rules.CharacterHitRoll') IS NOT NULL
 OR OBJECT_ID(N'Rules.EquipmentDefinition') IS NOT NULL
 OR OBJECT_ID(N'Rules.EquipmentClassUse') IS NOT NULL
 OR OBJECT_ID(N'Rules.CombatRuleParameter') IS NOT NULL)
 THROW 56904,'Unexpected live reference objects',1;
IF @count=27 AND (OBJECT_ID(N'Rules.AbilityModifier',N'U') IS NULL
 OR OBJECT_ID(N'Rules.CharacterHitRoll',N'U') IS NULL
 OR OBJECT_ID(N'Rules.EquipmentDefinition',N'U') IS NULL
 OR OBJECT_ID(N'Rules.EquipmentClassUse',N'U') IS NULL
 OR OBJECT_ID(N'Rules.CombatRuleParameter',N'U') IS NULL)
 THROW 56905,'Partial live migration; inspect before retry',1;
IF EXISTS(SELECT 1 FROM sys.foreign_keys WHERE is_disabled=1 OR is_not_trusted=1)
 OR EXISTS(SELECT 1 FROM sys.check_constraints WHERE is_disabled=1 OR is_not_trusted=1)
 THROW 56906,'Untrusted live constraints',1;
DECLARE @dir nvarchar(4000)=CONVERT(nvarchar(4000),SERVERPROPERTY('InstanceDefaultBackupPath'));
IF NULLIF(@dir,N'') IS NULL THROW 56907,'Backup directory unavailable',1;
DECLARE @bak nvarchar(4000)=@dir+CASE WHEN RIGHT(@dir,1)=N'\' THEN N'' ELSE N'\' END
 +N'DES00164_LIVE_'+REPLACE(CONVERT(nvarchar(36),NEWID()),N'-',N'')+N'.bak';
BACKUP DATABASE [DnD] TO DISK=@bak WITH COPY_ONLY,CHECKSUM,COMPRESSION;
RESTORE VERIFYONLY FROM DISK=@bak WITH CHECKSUM;
SELECT 'LIVE_BACKUP_VERIFIED',@bak AS BackupPath;
GO
BEGIN TRANSACTION;
DECLARE @lock int;
EXEC @lock=sys.sp_getapplock @Resource=N'AIDM-DES-001.6.4-live',@LockMode='Exclusive',@LockOwner='Transaction',@LockTimeout=10000;
IF @lock<0 THROW 56908,'Live migration lock unavailable',1;
GO
:r Database/tables/migrations/CombatAbilityHitReference_v1_0_0.sql
GO
:r Database/tables/migrations/CombatEquipmentReference_v1_0_0.sql
GO
:r Database/tables/migrations/CombatAbilityHitReference_v1_0_0.sql
GO
:r Database/tables/migrations/CombatEquipmentReference_v1_0_0.sql
GO
IF DB_NAME()<>N'DnD' OR @@TRANCOUNT<>1 OR XACT_STATE()<>1
 THROW 56909,'Unexpected live transaction state',1;
IF (SELECT COUNT(*) FROM sys.tables)<>27
 OR EXISTS(SELECT 1 FROM sys.foreign_keys WHERE is_disabled=1 OR is_not_trusted=1)
 OR EXISTS(SELECT 1 FROM sys.check_constraints WHERE is_disabled=1 OR is_not_trusted=1)
 THROW 56910,'Live schema verification failed',1;
IF (SELECT COUNT(*) FROM Rules.CharacterHitRoll WHERE RulesetCode=N'MentzerBECMI' AND RecordDate='20261212' AND DefenderAC=9 AND RequiredRoll=10 AND Active=1)<>21
 THROW 56911,'Character hit threshold verification failed',1;
COMMIT TRANSACTION;
SELECT 'LIVE_MIGRATIONS_PASS',DB_NAME(),SYSUTCDATETIME();
GO
