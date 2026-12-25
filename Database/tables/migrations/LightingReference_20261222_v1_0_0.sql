/*
AIDM-DES-018.2.3 lighting and vision reference - candidate v1.0.0 (prepared 2026-12-22, NOT applied).
Owner-approved scope: 22 Dec 2026 DES-018.2.3 handoff (Q1-Q8 accepted, remaining assumptions delegated to BON).

What this migration does (all inside one transaction, idempotent, fail-closed):
 1. Extends the EXISTING Rules.EquipmentDefinition table (it owns torch, lantern and oil equipment):
    - two nullable gear columns CostCopperPieces and EncumbranceCoins (cost and encumbrance are NOT in the supplied
      excerpts, so every row leaves them NULL = source pending; nothing is invented);
    - two new categories LIGHT_SOURCE and FUEL (CK_EquipmentDefinition_Category and _AC are replaced with the same
      rules plus the new categories; every WEAPON/ARMOUR/SHIELD row is untouched and re-checked);
    - three gear rows TORCH, LANTERN, OIL_FLASK at RecordDate 20261222 (hands: torch 1, lantern 1, oil flask n/a).
 2. Creates Rules.LightSourceDefinition (radius, burn duration, fuel and equipment linkage, spell linkage, provenance).
 3. Creates Rules.LightVisionProfile (infravision range and heat signature per race/monster; every row is flagged
    HOUSE_ASSUMPTION until source-verified; unknown stays unknown).
 4. Creates Rules.LightingRuleParameter (interaction reach and hands available; provisional, flagged).
 5. Verifies the seed rows match this file exactly, or rolls everything back.

Supplied-excerpt facts (provenance: Mentzer Basic excerpts supplied by the owner; edition, page and spell class are
pending exact identification): torch 30 ft radius for 6 turns; lantern 30 ft radius, one flask of oil burns 24 turns;
Light spell 30 ft DIAMETER (15 ft radius), 12 turns, casting range 120 ft. One exploration turn is 600 seconds
(GameClock profile mentzer-basic-1983-v1), so 6, 24 and 12 turns are 3600, 14400 and 7200 seconds.

No execution without isolated verification and separate live authorisation. Run read-only first:
Database/tables/queries/Inspect_Lighting_Preflight.sql
Python never hardcodes these values: aidm/illumination/reference.py reads them (reviewed read-only SELECTs) or, for
offline tests and the UAT demo only, parses the seed block of THIS file.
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
IF DB_NAME() NOT IN(N'DnD',N'DnD_01823_Test') OR DB_NAME()<>N'$(ApprovedTarget)'
 THROW 58300,'Wrong or unapproved target',1;
IF OBJECT_ID(N'Rules.EquipmentDefinition',N'U') IS NULL OR OBJECT_ID(N'Rules.Spells',N'U') IS NULL
 THROW 58301,'Missing predecessor reference',1;
DECLARE @v date='20261222',@r nvarchar(80)=N'MentzerBECMI';
DECLARE @gear TABLE(
 EquipmentCode nvarchar(80) PRIMARY KEY,RuntimeAlias nvarchar(80) UNIQUE,Category nvarchar(20),
 HandsRequired tinyint NULL,SourceReference nvarchar(300));
INSERT @gear VALUES
(N'TORCH',N'torch',N'LIGHT_SOURCE',1,N'Supplied Mentzer Basic excerpt (edition/page pending): torch; one hand per DES-018.2.3 handoff; cost and encumbrance not in excerpt'),
(N'LANTERN',N'lantern',N'LIGHT_SOURCE',1,N'Supplied Mentzer Basic excerpt (edition/page pending): lantern; one hand per DES-018.2.3 handoff; cost and encumbrance not in excerpt'),
(N'OIL_FLASK',N'oil-flask',N'FUEL',NULL,N'Supplied Mentzer Basic excerpt (edition/page pending): flask of oil, lantern fuel; cost and encumbrance not in excerpt');
DECLARE @l TABLE(
 LightProfileCode nvarchar(60) PRIMARY KEY,SourceKind nvarchar(20),Emission nvarchar(20),
 RadiusFeet smallint,BurnTurns smallint,BurnSeconds int,
 EquipmentCode nvarchar(80) NULL,FuelEquipmentCode nvarchar(80) NULL,
 SpellClass nvarchar(40) NULL,SpellLevel tinyint NULL,SpellCode nvarchar(60) NULL,CastingRangeFeet smallint NULL,
 AttachableToObject bit,Extinguishable bit,RelightAfterExtinguish bit,SpentIsPermanent bit,Refuelable bit,
 BasisStatus nvarchar(30),BehaviourStatus nvarchar(40),SourceReference nvarchar(300),ProvenanceNote nvarchar(600));
INSERT @l VALUES
(N'TORCH',N'TORCH',N'PHYSICAL',30,6,3600,N'TORCH',NULL,NULL,NULL,NULL,NULL,0,1,1,1,0,N'SOURCE',N'OWNER_APPROVED_ASSUMPTION',N'Supplied Mentzer Basic excerpt (edition/page pending): torch 30 ft radius, 6 turns',N'Radius and duration from the supplied excerpt. Extinguishing pauses the burn budget and relighting resumes it; a spent torch cannot be relit (owner handoff 22 Dec 2026).'),
(N'LANTERN',N'LANTERN',N'PHYSICAL',30,24,14400,N'LANTERN',N'OIL_FLASK',NULL,NULL,NULL,NULL,0,1,1,0,1,N'SOURCE',N'OWNER_APPROVED_ASSUMPTION',N'Supplied Mentzer Basic excerpt (edition/page pending): lantern 30 ft radius, one flask of oil lasts 24 turns',N'Radius and duration from the supplied excerpt. A refill consumes one flask and restores the full per-flask budget without duplicating fuel; the lantern stays intact (breaking and spilling are later stories).'),
(N'LIGHT_SPELL_CLERIC',N'LIGHT_SPELL',N'MAGICAL',15,12,7200,NULL,NULL,N'Cleric',1,N'LIGHT',120,1,0,0,1,0,N'SOURCE',N'OWNER_APPROVED_ASSUMPTION',N'Supplied Mentzer Basic excerpt (edition/page/spell class pending): Light, 30 ft diameter volume, 12 turns, range 120 ft; Rules.Spells Cleric LIGHT row cross-checked',N'Radius 15 ft is half of the 30 ft diameter. Magical illumination is not full daylight. Casting, saving throws and blinding belong to later spell stories; this row supports an already-active or mock source only.');
DECLARE @vis TABLE(
 VisionProfileCode nvarchar(60) PRIMARY KEY,SubjectKind nvarchar(20),InfravisionKnown bit,InfravisionFeet smallint,
 HeatSignature nvarchar(10),BasisStatus nvarchar(30),SourceReference nvarchar(300),ProvenanceNote nvarchar(600));
INSERT @vis VALUES
(N'HUMAN',N'RACE',1,0,N'WARM',N'HOUSE_ASSUMPTION',N'Owner handoff 22 Dec 2026: humans have no infravision by default',N'Provisional house assumption pending source verification.'),
(N'HALFLING',N'RACE',1,0,N'WARM',N'HOUSE_ASSUMPTION',N'Owner handoff 22 Dec 2026: halflings have no infravision by default',N'Provisional house assumption pending source verification.'),
(N'DWARF',N'RACE',1,60,N'WARM',N'HOUSE_ASSUMPTION',N'Owner handoff 22 Dec 2026: provisional 60 ft; dbo.ClassLevel Dwarf notes record Infravision 60 feet',N'Provisional until source-verified; a source-backed override replaces this row.'),
(N'ELF',N'RACE',1,60,N'WARM',N'HOUSE_ASSUMPTION',N'Owner handoff 22 Dec 2026: provisional 60 ft; dbo.ClassLevel Elf notes record Infravision 60 feet',N'Provisional until source-verified; a source-backed override replaces this row.'),
(N'NONHUMAN_MONSTER',N'DEFAULT',1,60,N'UNKNOWN',N'HOUSE_ASSUMPTION',N'Owner handoff 22 Dec 2026: non-human monsters 60 ft unless a source-backed override exists',N'Heat signature is not established for the default, so a target of this profile is never revealed by infravision automatically.'),
(N'GOBLIN',N'MONSTER',1,60,N'WARM',N'HOUSE_ASSUMPTION',N'Default non-human monster range; no source-backed override supplied; warm-blooded humanoid assumed for UAT',N'Provisional house assumption. Daylight to-hit modifiers stay in the modifier layer and are not part of this row.');
DECLARE @par TABLE(
 ParameterCode nvarchar(60) PRIMARY KEY,IntegerValue int,BasisStatus nvarchar(30),SourceReference nvarchar(300));
INSERT @par VALUES
(N'INTERACTION_REACH_FEET',5,N'HOUSE_ASSUMPTION',N'Provisional arm reach between reference points for lighting, extinguishing, picking up or handing over a light source; owner or BON to confirm'),
(N'HANDS_AVAILABLE',2,N'HOUSE_ASSUMPTION',N'Owner handoff 22 Dec 2026: up to two one-handed items or one two-handed item; worn armour is not a held item');
BEGIN TRY
 BEGIN TRAN;
 DECLARE @lock int,@created bit=0;
 EXEC @lock=sys.sp_getapplock @Resource=N'AIDM-DES-018.2.3-lighting-v1',@LockMode='Exclusive',@LockOwner='Transaction',@LockTimeout=10000;
 IF @lock<0 THROW 58302,'Migration lock unavailable',1;
 IF NOT EXISTS(SELECT 1 FROM Rules.Spells WHERE RulesetCode=@r AND SpellClass=N'Cleric' AND SpellLevel=1 AND SpellCode=N'LIGHT'
  AND Active=1 AND RangeFeet=120 AND DurationTurns=12)
  THROW 58303,'Cleric LIGHT source row differs from the supplied excerpt',1;
 IF EXISTS(SELECT 1 FROM Rules.EquipmentDefinition WHERE RulesetCode=@r AND EquipmentCode IN(N'TORCH',N'LANTERN',N'OIL_FLASK') AND RecordDate<>@v)
  OR EXISTS(SELECT 1 FROM Rules.EquipmentDefinition WHERE RulesetCode=@r AND RuntimeAlias IN(N'torch',N'lantern',N'oil-flask') AND RecordDate<>@v)
  THROW 58304,'Gear identity already exists at another version; review required',1;
 -- 1a. Gear quantity columns (nullable, never defaulted, never invented).
 IF COL_LENGTH(N'Rules.EquipmentDefinition',N'CostCopperPieces') IS NULL AND COL_LENGTH(N'Rules.EquipmentDefinition',N'EncumbranceCoins') IS NULL
 BEGIN
  EXEC(N'ALTER TABLE Rules.EquipmentDefinition ADD CostCopperPieces int NULL,EncumbranceCoins smallint NULL;');
  EXEC(N'ALTER TABLE Rules.EquipmentDefinition WITH CHECK ADD CONSTRAINT CK_EquipmentDefinition_GearQuantity CHECK((CostCopperPieces IS NULL OR CostCopperPieces>=0) AND (EncumbranceCoins IS NULL OR EncumbranceCoins>=0));');
  SET @created=1;
 END
 ELSE IF COL_LENGTH(N'Rules.EquipmentDefinition',N'CostCopperPieces') IS NULL OR COL_LENGTH(N'Rules.EquipmentDefinition',N'EncumbranceCoins') IS NULL
  THROW 58305,'Partial/incompatible gear columns',1;
 -- 1b. Same Category and AC rules plus the two gear categories.
 IF NOT EXISTS(SELECT 1 FROM sys.check_constraints WHERE parent_object_id=OBJECT_ID(N'Rules.EquipmentDefinition')
  AND name=N'CK_EquipmentDefinition_Category' AND definition LIKE N'%LIGHT_SOURCE%')
 BEGIN
  ALTER TABLE Rules.EquipmentDefinition DROP CONSTRAINT CK_EquipmentDefinition_Category;
  ALTER TABLE Rules.EquipmentDefinition WITH CHECK ADD CONSTRAINT CK_EquipmentDefinition_Category
   CHECK(Category IN(N'WEAPON',N'ARMOUR',N'SHIELD',N'LIGHT_SOURCE',N'FUEL'));
  SET @created=1;
 END;
 IF NOT EXISTS(SELECT 1 FROM sys.check_constraints WHERE parent_object_id=OBJECT_ID(N'Rules.EquipmentDefinition')
  AND name=N'CK_EquipmentDefinition_AC' AND definition LIKE N'%LIGHT_SOURCE%')
 BEGIN
  ALTER TABLE Rules.EquipmentDefinition DROP CONSTRAINT CK_EquipmentDefinition_AC;
  ALTER TABLE Rules.EquipmentDefinition WITH CHECK ADD CONSTRAINT CK_EquipmentDefinition_AC CHECK(
   (Category=N'WEAPON' AND BaseAC IS NULL AND ShieldAdjustment IS NULL AND MagicAdjustment IS NULL)
   OR (Category=N'ARMOUR' AND BaseAC IS NOT NULL AND BaseAC BETWEEN -6 AND 9 AND ShieldAdjustment IS NULL AND MagicAdjustment IS NULL)
   OR (Category=N'SHIELD' AND BaseAC IS NULL AND ShieldAdjustment IS NOT NULL AND MagicAdjustment IS NOT NULL AND ShieldAdjustment BETWEEN -9 AND 0 AND MagicAdjustment BETWEEN -9 AND 0)
   OR (Category IN(N'LIGHT_SOURCE',N'FUEL') AND BaseAC IS NULL AND ShieldAdjustment IS NULL AND MagicAdjustment IS NULL));
  SET @created=1;
 END;
 -- 1c. Gear rows (existing combat columns keep their meaning; non-weapons carry no attack facts).
 IF NOT EXISTS(SELECT 1 FROM Rules.EquipmentDefinition WHERE RecordDate=@v AND RulesetCode=@r AND EquipmentCode IN(SELECT EquipmentCode FROM @gear))
 BEGIN
  INSERT Rules.EquipmentDefinition(RecordDate,RulesetCode,EquipmentCode,RuntimeAlias,Category,AttackDamage,MeleeAllowed,MissileAllowed,
   MissileType,HandsRequired,ShieldCompatible,AmmoCode,ShortRangeFeet,MediumRangeFeet,LongRangeFeet,BaseAC,ShieldAdjustment,MagicAdjustment,
   RequiredDecisionId,RequiredDecisionRevision,SourceReference,Active,SourceStatus)
  SELECT @v,@r,g.EquipmentCode,g.RuntimeAlias,g.Category,NULL,0,0,NULL,g.HandsRequired,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,
   g.SourceReference,1,N'Approved' FROM @gear g;
  SET @created=1;
 END;
 -- 2-4. Reference tables.
 IF OBJECT_ID(N'Rules.LightSourceDefinition') IS NULL AND OBJECT_ID(N'Rules.LightVisionProfile') IS NULL AND OBJECT_ID(N'Rules.LightingRuleParameter') IS NULL
 BEGIN
  CREATE TABLE Rules.LightSourceDefinition(
   RecordDate date NOT NULL,RulesetCode nvarchar(80) NOT NULL,LightProfileCode nvarchar(60) NOT NULL,
   SourceKind nvarchar(20) NOT NULL,Emission nvarchar(20) NOT NULL,
   RadiusFeet smallint NOT NULL,BurnTurns smallint NOT NULL,BurnSeconds int NOT NULL,
   EquipmentCode nvarchar(80) NULL,FuelEquipmentCode nvarchar(80) NULL,
   SpellClass nvarchar(40) NULL,SpellLevel tinyint NULL,SpellCode nvarchar(60) NULL,CastingRangeFeet smallint NULL,
   AttachableToObject bit NOT NULL,Extinguishable bit NOT NULL,RelightAfterExtinguish bit NOT NULL,
   SpentIsPermanent bit NOT NULL,Refuelable bit NOT NULL,
   BasisStatus nvarchar(30) NOT NULL,BehaviourStatus nvarchar(40) NOT NULL,
   SourceReference nvarchar(300) NOT NULL,ProvenanceNote nvarchar(600) NOT NULL,
   Active bit NOT NULL,SourceStatus nvarchar(30) NOT NULL,
   CONSTRAINT PK_LightSourceDefinition PRIMARY KEY(RecordDate,RulesetCode,LightProfileCode),
   CONSTRAINT FK_LightSourceDefinition_Equipment FOREIGN KEY(RecordDate,RulesetCode,EquipmentCode)
    REFERENCES Rules.EquipmentDefinition(RecordDate,RulesetCode,EquipmentCode),
   CONSTRAINT FK_LightSourceDefinition_Fuel FOREIGN KEY(RecordDate,RulesetCode,FuelEquipmentCode)
    REFERENCES Rules.EquipmentDefinition(RecordDate,RulesetCode,EquipmentCode),
   CONSTRAINT CK_LightSourceDefinition_Kind CHECK(
    (SourceKind IN(N'TORCH',N'LANTERN') AND Emission=N'PHYSICAL' AND EquipmentCode IS NOT NULL AND SpellCode IS NULL
      AND SpellClass IS NULL AND SpellLevel IS NULL AND CastingRangeFeet IS NULL)
    OR (SourceKind=N'LIGHT_SPELL' AND Emission=N'MAGICAL' AND EquipmentCode IS NULL AND FuelEquipmentCode IS NULL
      AND SpellClass IS NOT NULL AND SpellLevel IS NOT NULL AND SpellCode IS NOT NULL AND CastingRangeFeet IS NOT NULL
      AND CastingRangeFeet>0)),
   CONSTRAINT CK_LightSourceDefinition_Radius CHECK(RadiusFeet BETWEEN 1 AND 300),
   CONSTRAINT CK_LightSourceDefinition_Burn CHECK(BurnTurns>0 AND BurnSeconds=BurnTurns*600),
   CONSTRAINT CK_LightSourceDefinition_Behaviour CHECK((Refuelable=0 OR FuelEquipmentCode IS NOT NULL)
    AND (Extinguishable=1 OR RelightAfterExtinguish=0)),
   CONSTRAINT CK_LightSourceDefinition_Basis CHECK(BasisStatus IN(N'SOURCE',N'HOUSE_ASSUMPTION')
    AND BehaviourStatus IN(N'SOURCE',N'OWNER_APPROVED_ASSUMPTION')),
   CONSTRAINT CK_LightSourceDefinition_Status CHECK(SourceStatus IN(N'Approved',N'Superseded') AND (Active=0 OR SourceStatus=N'Approved')),
   CONSTRAINT CK_LightSourceDefinition_Source CHECK(LEN(LTRIM(RTRIM(SourceReference)))>0 AND LEN(LTRIM(RTRIM(ProvenanceNote)))>0));
  CREATE UNIQUE INDEX UX_LightSourceDefinition_Active ON Rules.LightSourceDefinition(RulesetCode,LightProfileCode) WHERE Active=1;
  CREATE TABLE Rules.LightVisionProfile(
   RecordDate date NOT NULL,RulesetCode nvarchar(80) NOT NULL,VisionProfileCode nvarchar(60) NOT NULL,
   SubjectKind nvarchar(20) NOT NULL,InfravisionKnown bit NOT NULL,InfravisionFeet smallint NOT NULL,
   HeatSignature nvarchar(10) NOT NULL,BasisStatus nvarchar(30) NOT NULL,
   SourceReference nvarchar(300) NOT NULL,ProvenanceNote nvarchar(600) NOT NULL,
   Active bit NOT NULL,SourceStatus nvarchar(30) NOT NULL,
   CONSTRAINT PK_LightVisionProfile PRIMARY KEY(RecordDate,RulesetCode,VisionProfileCode),
   CONSTRAINT CK_LightVisionProfile_Kind CHECK(SubjectKind IN(N'RACE',N'MONSTER',N'DEFAULT')),
   CONSTRAINT CK_LightVisionProfile_Heat CHECK(HeatSignature IN(N'WARM',N'COLD',N'UNKNOWN')),
   CONSTRAINT CK_LightVisionProfile_Range CHECK(InfravisionFeet BETWEEN 0 AND 300 AND (InfravisionKnown=1 OR InfravisionFeet=0)),
   CONSTRAINT CK_LightVisionProfile_Basis CHECK(BasisStatus IN(N'SOURCE',N'HOUSE_ASSUMPTION')),
   CONSTRAINT CK_LightVisionProfile_Status CHECK(SourceStatus IN(N'Approved',N'Superseded') AND (Active=0 OR SourceStatus=N'Approved')),
   CONSTRAINT CK_LightVisionProfile_Source CHECK(LEN(LTRIM(RTRIM(SourceReference)))>0 AND LEN(LTRIM(RTRIM(ProvenanceNote)))>0));
  CREATE UNIQUE INDEX UX_LightVisionProfile_Active ON Rules.LightVisionProfile(RulesetCode,VisionProfileCode) WHERE Active=1;
  CREATE TABLE Rules.LightingRuleParameter(
   RecordDate date NOT NULL,RulesetCode nvarchar(80) NOT NULL,ParameterCode nvarchar(60) NOT NULL,
   IntegerValue int NOT NULL,BasisStatus nvarchar(30) NOT NULL,SourceReference nvarchar(300) NOT NULL,
   Active bit NOT NULL,SourceStatus nvarchar(30) NOT NULL,
   CONSTRAINT PK_LightingRuleParameter PRIMARY KEY(RecordDate,RulesetCode,ParameterCode),
   CONSTRAINT CK_LightingRuleParameter_Value CHECK(IntegerValue BETWEEN 0 AND 1000),
   CONSTRAINT CK_LightingRuleParameter_Basis CHECK(BasisStatus IN(N'SOURCE',N'HOUSE_ASSUMPTION')),
   CONSTRAINT CK_LightingRuleParameter_Status CHECK(SourceStatus IN(N'Approved',N'Superseded') AND (Active=0 OR SourceStatus=N'Approved')),
   CONSTRAINT CK_LightingRuleParameter_Source CHECK(LEN(LTRIM(RTRIM(SourceReference)))>0));
  CREATE UNIQUE INDEX UX_LightingRuleParameter_Active ON Rules.LightingRuleParameter(RulesetCode,ParameterCode) WHERE Active=1;
  INSERT Rules.LightSourceDefinition SELECT @v,@r,l.LightProfileCode,l.SourceKind,l.Emission,l.RadiusFeet,l.BurnTurns,l.BurnSeconds,
   l.EquipmentCode,l.FuelEquipmentCode,l.SpellClass,l.SpellLevel,l.SpellCode,l.CastingRangeFeet,l.AttachableToObject,l.Extinguishable,
   l.RelightAfterExtinguish,l.SpentIsPermanent,l.Refuelable,l.BasisStatus,l.BehaviourStatus,l.SourceReference,l.ProvenanceNote,1,N'Approved' FROM @l l;
  INSERT Rules.LightVisionProfile SELECT @v,@r,x.VisionProfileCode,x.SubjectKind,x.InfravisionKnown,x.InfravisionFeet,x.HeatSignature,
   x.BasisStatus,x.SourceReference,x.ProvenanceNote,1,N'Approved' FROM @vis x;
  INSERT Rules.LightingRuleParameter SELECT @v,@r,p.ParameterCode,p.IntegerValue,p.BasisStatus,p.SourceReference,1,N'Approved' FROM @par p;
  SET @created=1;
 END
 ELSE IF OBJECT_ID(N'Rules.LightSourceDefinition',N'U') IS NULL OR OBJECT_ID(N'Rules.LightVisionProfile',N'U') IS NULL OR OBJECT_ID(N'Rules.LightingRuleParameter',N'U') IS NULL
  THROW 58306,'Partial/incompatible lighting schema',1;
 -- 5. Fail-closed verification: trusted constraints, exact seed rows, unchanged combat rows.
 IF EXISTS(SELECT 1 FROM sys.check_constraints WHERE parent_object_id IN(OBJECT_ID(N'Rules.EquipmentDefinition'),OBJECT_ID(N'Rules.LightSourceDefinition'),
  OBJECT_ID(N'Rules.LightVisionProfile'),OBJECT_ID(N'Rules.LightingRuleParameter')) AND (is_disabled=1 OR is_not_trusted=1))
  OR EXISTS(SELECT 1 FROM sys.foreign_keys WHERE parent_object_id=OBJECT_ID(N'Rules.LightSourceDefinition') AND (is_disabled=1 OR is_not_trusted=1))
  OR (SELECT COUNT(*) FROM sys.foreign_keys WHERE parent_object_id=OBJECT_ID(N'Rules.LightSourceDefinition')
   AND name IN(N'FK_LightSourceDefinition_Equipment',N'FK_LightSourceDefinition_Fuel'))<>2
  THROW 58307,'Untrusted or missing lighting constraints',1;
 IF (SELECT COUNT(*) FROM Rules.EquipmentDefinition WHERE RecordDate=@v AND RulesetCode=@r AND Category IN(N'LIGHT_SOURCE',N'FUEL'))<>(SELECT COUNT(*) FROM @gear)
  OR EXISTS(SELECT g.EquipmentCode,g.RuntimeAlias,g.Category,g.HandsRequired,g.SourceReference,CONVERT(bit,1),N'Approved' FROM @gear g EXCEPT
   SELECT EquipmentCode,RuntimeAlias,Category,HandsRequired,SourceReference,Active,SourceStatus
   FROM Rules.EquipmentDefinition WHERE RecordDate=@v AND RulesetCode=@r)
  THROW 58308,'Gear seed differs from approved candidate',1;
 IF EXISTS(SELECT 1 FROM Rules.EquipmentDefinition WHERE Category IN(N'WEAPON',N'ARMOUR',N'SHIELD') AND RulesetCode=@r AND Active=1
   AND EquipmentCode IN(N'TORCH',N'LANTERN',N'OIL_FLASK'))
  THROW 58309,'Gear identity collides with a combat equipment row',1;
 DECLARE @gearCheck nvarchar(max)=N'SELECT @bad=COUNT(*) FROM Rules.EquipmentDefinition WHERE RulesetCode=@r AND (CostCopperPieces IS NOT NULL OR EncumbranceCoins IS NOT NULL) AND RecordDate=@v AND Category IN(N''LIGHT_SOURCE'',N''FUEL'')';
 DECLARE @bad int=0;
 EXEC sys.sp_executesql @gearCheck,N'@r nvarchar(80),@v date,@bad int OUTPUT',@r=@r,@v=@v,@bad=@bad OUTPUT;
 IF @bad<>0 THROW 58310,'Cost or encumbrance was invented; source pending',1;
 IF (SELECT COUNT(*) FROM Rules.LightSourceDefinition WHERE RecordDate=@v AND RulesetCode=@r)<>(SELECT COUNT(*) FROM @l)
  OR EXISTS(SELECT l.LightProfileCode,l.SourceKind,l.Emission,l.RadiusFeet,l.BurnTurns,l.BurnSeconds,l.EquipmentCode,l.FuelEquipmentCode,
   l.SpellClass,l.SpellLevel,l.SpellCode,l.CastingRangeFeet,l.AttachableToObject,l.Extinguishable,l.RelightAfterExtinguish,l.SpentIsPermanent,
   l.Refuelable,l.BasisStatus,l.BehaviourStatus,l.SourceReference,l.ProvenanceNote,CONVERT(bit,1),N'Approved' FROM @l l EXCEPT
   SELECT LightProfileCode,SourceKind,Emission,RadiusFeet,BurnTurns,BurnSeconds,EquipmentCode,FuelEquipmentCode,SpellClass,SpellLevel,SpellCode,
   CastingRangeFeet,AttachableToObject,Extinguishable,RelightAfterExtinguish,SpentIsPermanent,Refuelable,BasisStatus,BehaviourStatus,
   SourceReference,ProvenanceNote,Active,SourceStatus FROM Rules.LightSourceDefinition WHERE RecordDate=@v AND RulesetCode=@r)
  THROW 58311,'Light source seed differs from approved candidate',1;
 IF (SELECT COUNT(*) FROM Rules.LightVisionProfile WHERE RecordDate=@v AND RulesetCode=@r)<>(SELECT COUNT(*) FROM @vis)
  OR EXISTS(SELECT x.VisionProfileCode,x.SubjectKind,x.InfravisionKnown,x.InfravisionFeet,x.HeatSignature,x.BasisStatus,x.SourceReference,
   x.ProvenanceNote,CONVERT(bit,1),N'Approved' FROM @vis x EXCEPT
   SELECT VisionProfileCode,SubjectKind,InfravisionKnown,InfravisionFeet,HeatSignature,BasisStatus,SourceReference,ProvenanceNote,Active,SourceStatus
   FROM Rules.LightVisionProfile WHERE RecordDate=@v AND RulesetCode=@r)
  THROW 58312,'Vision profile seed differs from approved candidate',1;
 IF (SELECT COUNT(*) FROM Rules.LightingRuleParameter WHERE RecordDate=@v AND RulesetCode=@r)<>(SELECT COUNT(*) FROM @par)
  OR EXISTS(SELECT p.ParameterCode,p.IntegerValue,p.BasisStatus,p.SourceReference,CONVERT(bit,1),N'Approved' FROM @par p EXCEPT
   SELECT ParameterCode,IntegerValue,BasisStatus,SourceReference,Active,SourceStatus
   FROM Rules.LightingRuleParameter WHERE RecordDate=@v AND RulesetCode=@r)
  THROW 58313,'Rule parameter seed differs from approved candidate',1;
 COMMIT;
 SELECT 'DES-018.2.3-lighting-v1.0.0' MigrationId,DB_NAME() TargetDb,
 CASE WHEN @created=1 THEN 'CREATED' ELSE 'VERIFIED_NOOP' END Result,
 (SELECT COUNT(*) FROM @gear) GearRows,(SELECT COUNT(*) FROM @l) LightSourceRows,(SELECT COUNT(*) FROM @vis) VisionRows,
 (SELECT COUNT(*) FROM @par) ParameterRows,SYSUTCDATETIME() ReceiptUtc;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK;
 THROW;
END CATCH;
