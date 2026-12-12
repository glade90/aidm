/*
DES-001.6.4 bounded equipment reference — candidate v1.0.0.
Only the accepted existing combat slice; narrative Weapons remains unchanged.
One AttackDamage column. Flail damage exclusively from selected HR-002.
RuntimeAlias is the explicit legacy fixture identifier, not inferred from name.
Class grants reproduce the bounded reviewed prototype, not exhaustive Basic legality.
No execution without isolated verification and separate live authorization.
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
IF DB_NAME() NOT IN(N'DnD',N'DnD_00164_Test') OR DB_NAME()<>N'$(ApprovedTarget)'
 THROW 56700,'Wrong or unapproved target',1;
IF OBJECT_ID(N'Rules.Weapons',N'U') IS NULL OR OBJECT_ID(N'Rules.RuleDecision',N'U') IS NULL
 OR OBJECT_ID(N'Rules.AbilityModifier',N'U') IS NULL OR OBJECT_ID(N'Rules.CharacterHitRoll',N'U') IS NULL
 THROW 56701,'Missing predecessor reference',1;
DECLARE @v date='20261212',@r nvarchar(80)=N'MentzerBECMI';
DECLARE @e TABLE(
 EquipmentCode nvarchar(80) PRIMARY KEY,RuntimeAlias nvarchar(80) UNIQUE,Category nvarchar(20),
 AttackDamage nvarchar(20) NULL,MeleeAllowed bit,MissileAllowed bit,MissileType nvarchar(20) NULL,
 HandsRequired tinyint NULL,ShieldCompatible bit NULL,AmmoCode nvarchar(40) NULL,
 ShortRangeFeet smallint NULL,MediumRangeFeet smallint NULL,LongRangeFeet smallint NULL,
 BaseAC smallint NULL,ShieldAdjustment smallint NULL,MagicAdjustment smallint NULL,
 RequiredDecisionId nvarchar(80) NULL,RequiredDecisionRevision nvarchar(16) NULL,
 SourceReference nvarchar(300));
INSERT @e VALUES
(N'SWORD_NORMAL',N'longsword',N'WEAPON',N'1d8',1,0,NULL,1,1,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,N'Mentzer Basic PM60; DES-001.6.3 bounded weapon applicability'),
(N'AXE_HAND',N'handaxe',N'WEAPON',N'1d6',1,0,NULL,1,1,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,N'Mentzer Basic PM60; existing melee capability only'),
(N'SWORD_SHORT',N'shortsword',N'WEAPON',N'1d6',1,0,NULL,1,1,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,N'Mentzer Basic PM60; DES-001.6.3 bounded weapon applicability'),
(N'AXE_BATTLE',N'battleaxe',N'WEAPON',N'1d8',1,0,NULL,2,0,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,N'Mentzer Basic PM60; DES-001.6.3'),
(N'POLEARM_GENERAL',N'polearm',N'WEAPON',N'1d10',1,0,NULL,2,0,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,N'Mentzer Basic PM60; DES-001.6.3'),
(N'SWORD_TWO_HANDED',N'two-handed-sword',N'WEAPON',N'1d10',1,0,NULL,2,0,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,N'Mentzer Basic PM60; DES-001.6.3'),
(N'BOW_SHORT',N'shortbow',N'WEAPON',N'1d6',0,1,N'PROJECTILE',2,0,N'ARROW',50,100,150,NULL,NULL,NULL,NULL,NULL,N'Mentzer Basic PM59-60 arrow; DES-001.6.3'),
(N'BOW_LONG',N'longbow',N'WEAPON',N'1d6',0,1,N'PROJECTILE',2,0,N'ARROW',70,140,210,NULL,NULL,NULL,NULL,NULL,N'Mentzer Basic PM59-60 arrow; DES-001.6.3'),
(N'CROSSBOW_BASIC',N'crossbow',N'WEAPON',N'1d6',0,1,N'PROJECTILE',2,0,N'QUARREL',60,120,180,NULL,NULL,NULL,NULL,NULL,N'Mentzer Basic PM59-60 quarrel; no RC variant identity asserted'),
(N'DAGGER',N'dagger',N'WEAPON',N'1d4',1,1,N'THROWN',1,1,N'DAGGER',10,20,30,NULL,NULL,NULL,NULL,NULL,N'Mentzer Basic PM59-60'),
(N'FLAIL_GENERAL',N'flail',N'WEAPON',NULL,1,0,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,N'HR-002',N'v1.1',N'Owner HR-002 v1.1; damage and allowance only, no base weapon or extra properties'),
(N'ARMOUR_PLATE',N'plate',N'ARMOUR',NULL,0,0,NULL,NULL,NULL,NULL,NULL,NULL,NULL,3,NULL,NULL,NULL,NULL,N'Mentzer Basic PM51'),
(N'SHIELD_NORMAL',N'ordinary-shield',N'SHIELD',NULL,0,0,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,-1,0,NULL,NULL,N'Mentzer Basic PM51'),
(N'SHIELD_PLUS_ONE',N'plus-one-shield',N'SHIELD',NULL,0,0,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,-1,-1,NULL,NULL,N'Owner reviewed legacy fixture +1 shield; DES-001.6.3; not general magic item catalogue');
DECLARE @g TABLE(EquipmentCode nvarchar(80),ClassCode nvarchar(40),PRIMARY KEY(EquipmentCode,ClassCode));
INSERT @g SELECT EquipmentCode,ClassCode FROM (VALUES
(N'SWORD_NORMAL',N'fighter,elf,dwarf,thief'),
(N'AXE_HAND',N'fighter,elf,dwarf,halfling,thief'),
(N'SWORD_SHORT',N'fighter,elf,dwarf,halfling,thief'),
(N'AXE_BATTLE',N'fighter,elf'),
(N'POLEARM_GENERAL',N'fighter,elf'),
(N'SWORD_TWO_HANDED',N'fighter,elf'),
(N'BOW_SHORT',N'fighter,elf,dwarf,halfling,thief'),
(N'BOW_LONG',N'fighter,elf'),
(N'CROSSBOW_BASIC',N'fighter,elf,dwarf,thief'),
(N'DAGGER',N'fighter,elf,dwarf,halfling,thief,magic-user')) v(EquipmentCode,ClassList)
 CROSS APPLY(SELECT value AS ClassCode FROM STRING_SPLIT(v.ClassList,N',')) s;
BEGIN TRY
 BEGIN TRAN;
 DECLARE @lock int,@created bit=0;
 EXEC @lock=sys.sp_getapplock @Resource=N'AIDM-DES-001.6.4-equipment-v1',@LockMode='Exclusive',@LockOwner='Transaction',@LockTimeout=10000;
 IF @lock<0 THROW 56702,'Migration lock unavailable',1;
 IF EXISTS(SELECT EquipmentCode FROM @e WHERE Category=N'WEAPON' AND EquipmentCode<>N'CROSSBOW_BASIC'
 EXCEPT SELECT WeaponCode FROM Rules.Weapons WHERE RulesetCode=@r AND RecordDate='20261020' AND Active=1 AND NarrativeOnly=1)
 THROW 56703,'Expected narrative identities absent',1;
 IF NOT EXISTS(SELECT 1 FROM Rules.RuleDecision WHERE RulesetCode=@r AND RuleId=N'HR-002' AND Revision=N'v1.1' AND ApprovalStatus=N'APPROVED')
 THROW 56704,'Expected overlay missing',1;
 IF OBJECT_ID(N'Rules.EquipmentDefinition') IS NULL AND OBJECT_ID(N'Rules.EquipmentClassUse') IS NULL AND OBJECT_ID(N'Rules.CombatRuleParameter') IS NULL
 BEGIN
  CREATE TABLE Rules.EquipmentDefinition(
   RecordDate date NOT NULL,RulesetCode nvarchar(80) NOT NULL,EquipmentCode nvarchar(80) NOT NULL,RuntimeAlias nvarchar(80) NOT NULL,
   Category nvarchar(20) NOT NULL,AttackDamage nvarchar(20) NULL,MeleeAllowed bit NOT NULL,MissileAllowed bit NOT NULL,
   MissileType nvarchar(20) NULL,HandsRequired tinyint NULL,ShieldCompatible bit NULL,AmmoCode nvarchar(40) NULL,
   ShortRangeFeet smallint NULL,MediumRangeFeet smallint NULL,LongRangeFeet smallint NULL,
   BaseAC smallint NULL,ShieldAdjustment smallint NULL,MagicAdjustment smallint NULL,
   RequiredDecisionId nvarchar(80) NULL,RequiredDecisionRevision nvarchar(16) NULL,
   SourceReference nvarchar(300) NOT NULL,Active bit NOT NULL,SourceStatus nvarchar(30) NOT NULL,
   CONSTRAINT PK_EquipmentDefinition PRIMARY KEY(RecordDate,RulesetCode,EquipmentCode),
   CONSTRAINT UQ_EquipmentDefinition_AliasVersion UNIQUE(RecordDate,RulesetCode,RuntimeAlias),
   CONSTRAINT FK_EquipmentDefinition_Decision FOREIGN KEY(RulesetCode,RequiredDecisionId,RequiredDecisionRevision)
    REFERENCES Rules.RuleDecision(RulesetCode,RuleId,Revision),
   CONSTRAINT CK_EquipmentDefinition_Category CHECK(Category IN(N'WEAPON',N'ARMOUR',N'SHIELD')),
   CONSTRAINT CK_EquipmentDefinition_Decision CHECK((RequiredDecisionId IS NULL AND RequiredDecisionRevision IS NULL) OR (RequiredDecisionId IS NOT NULL AND RequiredDecisionRevision IS NOT NULL)),
   CONSTRAINT CK_EquipmentDefinition_Hands CHECK(HandsRequired IS NULL OR HandsRequired IN(1,2)),
   CONSTRAINT CK_EquipmentDefinition_Damage CHECK(
    (Category=N'WEAPON' AND ((AttackDamage IS NOT NULL AND RequiredDecisionId IS NULL AND AttackDamage LIKE N'1d[0-9]%' AND TRY_CONVERT(int,SUBSTRING(AttackDamage,3,20)) BETWEEN 2 AND 1000)
      OR (AttackDamage IS NULL AND RequiredDecisionId IS NOT NULL)) AND (MeleeAllowed=1 OR MissileAllowed=1))
    OR (Category<>N'WEAPON' AND AttackDamage IS NULL AND RequiredDecisionId IS NULL AND MeleeAllowed=0 AND MissileAllowed=0)),
   CONSTRAINT CK_EquipmentDefinition_Range CHECK(
    (MissileAllowed=0 AND MissileType IS NULL AND AmmoCode IS NULL AND ShortRangeFeet IS NULL AND MediumRangeFeet IS NULL AND LongRangeFeet IS NULL)
    OR (MissileAllowed=1 AND MissileType IS NOT NULL AND MissileType IN(N'THROWN',N'PROJECTILE') AND AmmoCode IS NOT NULL
        AND ShortRangeFeet IS NOT NULL AND MediumRangeFeet IS NOT NULL AND LongRangeFeet IS NOT NULL
        AND ShortRangeFeet>0 AND ShortRangeFeet<MediumRangeFeet AND MediumRangeFeet<LongRangeFeet)),
   CONSTRAINT CK_EquipmentDefinition_AC CHECK(
    (Category=N'WEAPON' AND BaseAC IS NULL AND ShieldAdjustment IS NULL AND MagicAdjustment IS NULL)
    OR (Category=N'ARMOUR' AND BaseAC IS NOT NULL AND BaseAC BETWEEN -6 AND 9 AND ShieldAdjustment IS NULL AND MagicAdjustment IS NULL)
    OR (Category=N'SHIELD' AND BaseAC IS NULL AND ShieldAdjustment IS NOT NULL AND MagicAdjustment IS NOT NULL AND ShieldAdjustment BETWEEN -9 AND 0 AND MagicAdjustment BETWEEN -9 AND 0)),
   CONSTRAINT CK_EquipmentDefinition_Status CHECK(SourceStatus IN(N'Approved',N'Superseded') AND (Active=0 OR SourceStatus=N'Approved')),
   CONSTRAINT CK_EquipmentDefinition_Source CHECK(LEN(LTRIM(RTRIM(SourceReference)))>0));
  CREATE UNIQUE INDEX UX_EquipmentDefinition_Active ON Rules.EquipmentDefinition(RulesetCode,EquipmentCode) WHERE Active=1;
  CREATE UNIQUE INDEX UX_EquipmentDefinition_ActiveAlias ON Rules.EquipmentDefinition(RulesetCode,RuntimeAlias) WHERE Active=1;
  CREATE TABLE Rules.EquipmentClassUse(
   RecordDate date NOT NULL,RulesetCode nvarchar(80) NOT NULL,EquipmentCode nvarchar(80) NOT NULL,ClassCode nvarchar(40) NOT NULL,
   CONSTRAINT PK_EquipmentClassUse PRIMARY KEY(RecordDate,RulesetCode,EquipmentCode,ClassCode),
   CONSTRAINT FK_EquipmentClassUse_Equipment FOREIGN KEY(RecordDate,RulesetCode,EquipmentCode) REFERENCES Rules.EquipmentDefinition(RecordDate,RulesetCode,EquipmentCode));
  CREATE TABLE Rules.CombatRuleParameter(
   RecordDate date NOT NULL,RulesetCode nvarchar(80) NOT NULL,StandardDamage nvarchar(20) NOT NULL,
   ShortRangeHit smallint NOT NULL,MediumRangeHit smallint NOT NULL,LongRangeHit smallint NOT NULL,
   CoverMin smallint NOT NULL,CoverMax smallint NOT NULL,ThrownMinimumFeet smallint NOT NULL,
   Active bit NOT NULL,SourceStatus nvarchar(30) NOT NULL,SourceReference nvarchar(300) NOT NULL,
   CONSTRAINT PK_CombatRuleParameter PRIMARY KEY(RecordDate,RulesetCode),
   CONSTRAINT CK_CombatRuleParameter_Bounds CHECK(CoverMin<=CoverMax AND CoverMax<=0 AND ThrownMinimumFeet>0),
   CONSTRAINT CK_CombatRuleParameter_Status CHECK(SourceStatus IN(N'Approved',N'Superseded') AND (Active=0 OR SourceStatus=N'Approved')));
  CREATE UNIQUE INDEX UX_CombatRuleParameter_Active ON Rules.CombatRuleParameter(RulesetCode) WHERE Active=1;
  INSERT Rules.EquipmentDefinition SELECT @v,@r,e.*,1,N'Approved' FROM @e e;
  INSERT Rules.EquipmentClassUse SELECT @v,@r,g.* FROM @g g;
  INSERT Rules.CombatRuleParameter VALUES(@v,@r,N'1d6',1,0,-1,-4,0,5,1,N'Approved',N'Mentzer Basic PM59-60; bounded existing missile mechanics');
  SET @created=1;
 END
 ELSE IF OBJECT_ID(N'Rules.EquipmentDefinition',N'U') IS NULL OR OBJECT_ID(N'Rules.EquipmentClassUse',N'U') IS NULL OR OBJECT_ID(N'Rules.CombatRuleParameter',N'U') IS NULL
  THROW 56705,'Partial/incompatible schema',1;
 IF EXISTS(SELECT 1 FROM sys.check_constraints WHERE parent_object_id IN(OBJECT_ID(N'Rules.EquipmentDefinition'),OBJECT_ID(N'Rules.EquipmentClassUse'),OBJECT_ID(N'Rules.CombatRuleParameter')) AND (is_disabled=1 OR is_not_trusted=1))
 OR EXISTS(SELECT 1 FROM sys.foreign_keys WHERE parent_object_id IN(OBJECT_ID(N'Rules.EquipmentDefinition'),OBJECT_ID(N'Rules.EquipmentClassUse')) AND (is_disabled=1 OR is_not_trusted=1))
 OR (SELECT COUNT(*) FROM sys.foreign_keys WHERE parent_object_id IN(OBJECT_ID(N'Rules.EquipmentDefinition'),OBJECT_ID(N'Rules.EquipmentClassUse')) AND name IN(N'FK_EquipmentDefinition_Decision',N'FK_EquipmentClassUse_Equipment'))<>2
 THROW 56706,'Untrusted or missing reference constraints',1;
 IF (SELECT COUNT(*) FROM Rules.EquipmentDefinition WHERE RecordDate=@v AND RulesetCode=@r)<>(SELECT COUNT(*) FROM @e)
 OR EXISTS(SELECT e.*,CONVERT(bit,1),N'Approved' FROM @e e EXCEPT
 SELECT EquipmentCode,RuntimeAlias,Category,AttackDamage,MeleeAllowed,MissileAllowed,MissileType,HandsRequired,ShieldCompatible,AmmoCode,
 ShortRangeFeet,MediumRangeFeet,LongRangeFeet,BaseAC,ShieldAdjustment,MagicAdjustment,RequiredDecisionId,RequiredDecisionRevision,SourceReference,Active,SourceStatus
 FROM Rules.EquipmentDefinition WHERE RecordDate=@v AND RulesetCode=@r)
 OR (SELECT COUNT(*) FROM Rules.EquipmentClassUse WHERE RecordDate=@v AND RulesetCode=@r)<>(SELECT COUNT(*) FROM @g)
 OR EXISTS(SELECT EquipmentCode,ClassCode FROM @g EXCEPT SELECT EquipmentCode,ClassCode FROM Rules.EquipmentClassUse WHERE RecordDate=@v AND RulesetCode=@r)
 OR NOT EXISTS(SELECT 1 FROM Rules.CombatRuleParameter WHERE RecordDate=@v AND RulesetCode=@r AND StandardDamage=N'1d6' AND ShortRangeHit=1 AND MediumRangeHit=0 AND LongRangeHit=-1 AND CoverMin=-4 AND CoverMax=0 AND ThrownMinimumFeet=5 AND Active=1 AND SourceStatus=N'Approved' AND SourceReference=N'Mentzer Basic PM59-60; bounded existing missile mechanics')
 THROW 56707,'Seed differs from approved candidate',1;
 COMMIT;
 SELECT 'DES-001.6.4-equipment-v1.0.0' MigrationId,DB_NAME() TargetDb,
 CASE WHEN @created=1 THEN 'CREATED' ELSE 'VERIFIED_NOOP' END Result,
 (SELECT COUNT(*) FROM @e) EquipmentRows,(SELECT COUNT(*) FROM @g) ClassGrants,1 ParameterRows,SYSUTCDATETIME() ReceiptUtc;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK;
 THROW;
END CATCH;
