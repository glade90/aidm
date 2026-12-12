/*
DES-001.6.4 reference foundation, candidate v1.0.0.
DES-001.6.4.2 authorizes PM51 PC chart correction. DES-001.6.4.1
consumes ARMOR_CLASS adjustments. Not a runtime deployment.
Run only after reviewed approval, isolated restore/verification and separate
live authorization. No changes to existing reference rows.
*/
-- Required session options for filtered indexes, independent of SQLCMD defaults.
SET ANSI_NULLS ON;
SET ANSI_PADDING ON;
SET ANSI_WARNINGS ON;
SET ARITHABORT ON;
SET CONCAT_NULL_YIELDS_NULL ON;
SET QUOTED_IDENTIFIER ON;
SET NUMERIC_ROUNDABORT OFF;
SET NOCOUNT ON;
SET XACT_ABORT ON;
IF DB_NAME() NOT IN (N'DnD',N'DnD_00164_Test') OR DB_NAME()<>N'$(ApprovedTarget)'
 THROW 56600,'Wrong or unapproved target database',1;
IF SCHEMA_ID(N'Rules') IS NULL OR OBJECT_ID(N'dbo.ClassLevel',N'U') IS NULL
 OR OBJECT_ID(N'Rules.RuleProfile',N'U') IS NULL
 THROW 56601,'Missing required predecessor schema',1;
DECLARE @r nvarchar(80)=N'MentzerBECMI', @v date='20261212', @classdate date='20261018';
DECLARE @classes TABLE (Class nvarchar(40), Level smallint, PRIMARY KEY(Class,Level));
INSERT @classes SELECT c.Class,l.Level FROM
 (VALUES(N'Cleric'),(N'Dwarf'),(N'Elf'),(N'Fighter'),(N'Halfling'),(N'Magic-User'),(N'Thief')) c(Class)
 CROSS JOIN (VALUES(1),(2),(3)) l(Level);
DECLARE @hits TABLE (DefenderAC smallint PRIMARY KEY,RequiredRoll tinyint);
INSERT @hits VALUES(9,10),(8,11),(7,12),(6,13),(5,14),(4,15),(3,16),(2,17),(1,18),(0,19),(-1,20);
DECLARE @bands TABLE (Score tinyint PRIMARY KEY,Amount smallint);
INSERT @bands VALUES(3,-3),(4,-2),(5,-2),(6,-1),(7,-1),(8,-1),(9,0),(10,0),(11,0),(12,0),
 (13,1),(14,1),(15,1),(16,2),(17,2),(18,3);
DECLARE @ops TABLE (Operation nvarchar(30) PRIMARY KEY,AbilityCode nvarchar(3),SourceReference nvarchar(300));
INSERT @ops VALUES
 (N'MELEE_TO_HIT',N'STR',N'Mentzer Basic Players Manual 1983 pp50-51'),
 (N'MELEE_DAMAGE',N'STR',N'Mentzer Basic Players Manual 1983 pp50-51, melee damage'),
 (N'MISSILE_TO_HIT',N'DEX',N'Mentzer Basic Players Manual 1983 pp50,60'),
 (N'ARMOR_CLASS',N'DEX',N'Mentzer Basic Players Manual 1983 pp50-51');
BEGIN TRY
 BEGIN TRAN;
 DECLARE @lock int;
 EXEC @lock=sys.sp_getapplock @Resource=N'AIDM-DES-001.6.4-ability-hit-v1',@LockMode='Exclusive',@LockOwner='Transaction',@LockTimeout=10000;
 IF @lock<0 THROW 56602,'Migration lock unavailable',1;
 IF EXISTS(SELECT Class,Level FROM @classes EXCEPT
 SELECT Class,Level FROM dbo.ClassLevel WHERE RulesetCode=@r AND RecordDate=@classdate AND Active=1)
 THROW 56603,'Required class-level source version absent',1;
 DECLARE @created bit=0;
 IF OBJECT_ID(N'Rules.AbilityModifier') IS NULL AND OBJECT_ID(N'Rules.CharacterHitRoll') IS NULL
 BEGIN
  CREATE TABLE Rules.AbilityModifier(
   RecordDate date NOT NULL,RulesetCode nvarchar(80) NOT NULL,Operation nvarchar(30) NOT NULL,
   AbilityCode nvarchar(3) NOT NULL,Score tinyint NOT NULL,Amount smallint NOT NULL,
   Active bit NOT NULL,SourceStatus nvarchar(30) NOT NULL,SourceReference nvarchar(300) NOT NULL,
   CONSTRAINT PK_AbilityModifier PRIMARY KEY(RecordDate,RulesetCode,Operation,Score),
   CONSTRAINT CK_AbilityModifier_Score CHECK(Score BETWEEN 3 AND 18),
   CONSTRAINT CK_AbilityModifier_Amount CHECK(Amount BETWEEN -3 AND 3),
   CONSTRAINT CK_AbilityModifier_Operation CHECK(
    (Operation IN(N'MELEE_TO_HIT',N'MELEE_DAMAGE') AND AbilityCode=N'STR')
    OR (Operation IN(N'MISSILE_TO_HIT',N'ARMOR_CLASS') AND AbilityCode=N'DEX')),
   CONSTRAINT CK_AbilityModifier_Status CHECK(SourceStatus IN(N'Approved',N'Superseded') AND (Active=0 OR SourceStatus=N'Approved')),
   CONSTRAINT CK_AbilityModifier_Source CHECK(LEN(LTRIM(RTRIM(SourceReference)))>0));
  CREATE UNIQUE INDEX UX_AbilityModifier_OneActive ON Rules.AbilityModifier(RulesetCode,Operation,Score) WHERE Active=1;
  CREATE TABLE Rules.CharacterHitRoll(
   RecordDate date NOT NULL,RulesetCode nvarchar(80) NOT NULL,ClassLevelRecordDate date NOT NULL,
   Class nvarchar(40) NOT NULL,Level smallint NOT NULL,DefenderAC smallint NOT NULL,
   RequiredRoll tinyint NOT NULL,Active bit NOT NULL,SourceStatus nvarchar(30) NOT NULL,SourceReference nvarchar(300) NOT NULL,
   CONSTRAINT PK_CharacterHitRoll PRIMARY KEY(RecordDate,RulesetCode,ClassLevelRecordDate,Class,Level,DefenderAC),
   CONSTRAINT FK_CharacterHitRoll_ClassLevel FOREIGN KEY(ClassLevelRecordDate,RulesetCode,Class,Level)
    REFERENCES dbo.ClassLevel(RecordDate,RulesetCode,Class,Level),
   CONSTRAINT CK_CharacterHitRoll_AC CHECK(DefenderAC BETWEEN -1 AND 9),
   CONSTRAINT CK_CharacterHitRoll_Roll CHECK(RequiredRoll BETWEEN 2 AND 20),
   CONSTRAINT CK_CharacterHitRoll_Status CHECK(SourceStatus IN(N'Approved',N'Superseded') AND (Active=0 OR SourceStatus=N'Approved')),
   CONSTRAINT CK_CharacterHitRoll_Source CHECK(LEN(LTRIM(RTRIM(SourceReference)))>0));
  CREATE UNIQUE INDEX UX_CharacterHitRoll_OneActive ON Rules.CharacterHitRoll(RulesetCode,ClassLevelRecordDate,Class,Level,DefenderAC) WHERE Active=1;
  INSERT Rules.AbilityModifier(RecordDate,RulesetCode,Operation,AbilityCode,Score,Amount,Active,SourceStatus,SourceReference)
   SELECT @v,@r,o.Operation,o.AbilityCode,b.Score,b.Amount,1,N'Approved',o.SourceReference FROM @ops o CROSS JOIN @bands b;
  INSERT Rules.CharacterHitRoll(RecordDate,RulesetCode,ClassLevelRecordDate,Class,Level,DefenderAC,RequiredRoll,Active,SourceStatus,SourceReference)
   SELECT @v,@r,@classdate,c.Class,c.Level,h.DefenderAC,h.RequiredRoll,1,N'Approved',N'Mentzer Basic Players Manual 1983 p51; owner correction DES-001.6.4.2'
   FROM @classes c CROSS JOIN @hits h;
  SET @created=1;
 END
 ELSE IF OBJECT_ID(N'Rules.AbilityModifier',N'U') IS NULL OR OBJECT_ID(N'Rules.CharacterHitRoll',N'U') IS NULL
  THROW 56604,'Partial or incompatible schema; no repair attempted',1;
 IF EXISTS(SELECT 1 FROM sys.check_constraints WHERE parent_object_id IN(OBJECT_ID(N'Rules.AbilityModifier'),OBJECT_ID(N'Rules.CharacterHitRoll')) AND (is_disabled=1 OR is_not_trusted=1))
 OR (SELECT COUNT(*) FROM sys.check_constraints WHERE parent_object_id IN(OBJECT_ID(N'Rules.AbilityModifier'),OBJECT_ID(N'Rules.CharacterHitRoll')))<>9
 OR NOT EXISTS(SELECT 1 FROM sys.foreign_keys WHERE name=N'FK_CharacterHitRoll_ClassLevel' AND parent_object_id=OBJECT_ID(N'Rules.CharacterHitRoll') AND referenced_object_id=OBJECT_ID(N'dbo.ClassLevel') AND is_disabled=0 AND is_not_trusted=0)
 OR (SELECT COUNT(*) FROM sys.indexes WHERE object_id IN(OBJECT_ID(N'Rules.AbilityModifier'),OBJECT_ID(N'Rules.CharacterHitRoll')) AND is_primary_key=1 AND is_disabled=0)<>2
 OR (SELECT COUNT(*) FROM sys.indexes WHERE object_id IN(OBJECT_ID(N'Rules.AbilityModifier'),OBJECT_ID(N'Rules.CharacterHitRoll')) AND name IN(N'UX_AbilityModifier_OneActive',N'UX_CharacterHitRoll_OneActive') AND is_unique=1 AND has_filter=1 AND is_disabled=0)<>2
 OR EXISTS(SELECT 1 FROM sys.triggers WHERE parent_id IN(OBJECT_ID(N'Rules.AbilityModifier'),OBJECT_ID(N'Rules.CharacterHitRoll')))
 THROW 56605,'Reference constraints/indexes not as expected',1;
 IF (SELECT COUNT(*) FROM Rules.AbilityModifier WHERE RulesetCode=@r AND RecordDate=@v)<>64
 OR EXISTS(SELECT o.Operation,o.AbilityCode,b.Score,b.Amount,CONVERT(bit,1),N'Approved',o.SourceReference FROM @ops o CROSS JOIN @bands b
 EXCEPT SELECT Operation,AbilityCode,Score,Amount,Active,SourceStatus,SourceReference FROM Rules.AbilityModifier WHERE RulesetCode=@r AND RecordDate=@v)
 THROW 56606,'Ability reference differs from initial seed',1;
 IF (SELECT COUNT(*) FROM Rules.CharacterHitRoll WHERE RulesetCode=@r AND RecordDate=@v)<>231
 OR EXISTS(SELECT @classdate,c.Class,c.Level,h.DefenderAC,h.RequiredRoll,CONVERT(bit,1),N'Approved',N'Mentzer Basic Players Manual 1983 p51; owner correction DES-001.6.4.2' FROM @classes c CROSS JOIN @hits h
 EXCEPT SELECT ClassLevelRecordDate,Class,Level,DefenderAC,RequiredRoll,Active,SourceStatus,SourceReference FROM Rules.CharacterHitRoll WHERE RulesetCode=@r AND RecordDate=@v)
 THROW 56607,'Character hit reference differs from initial seed',1;
 COMMIT;
 SELECT N'DES-001.6.4-ability-hit-v1.0.0' AS MigrationId,DB_NAME() AS TargetDb,
  CASE WHEN @created=1 THEN N'CREATED' ELSE N'VERIFIED_NOOP' END AS Result,64 AS AbilityRows,231 AS CharacterHitRows,SYSUTCDATETIME() AS ReceiptUtc;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK;
 THROW;
END CATCH;
