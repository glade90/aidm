/*
DES-003.1 / candidate migration 1.0.0 / immutable after application.
Target: PEQUOD DnD, or isolated restored DnD_0031_Test.
No execution by AIDM runtime. Owner/operator must first approve physical design,
live preflight, backup + restore evidence, source/seed mapping and target.
SQLCMD -b -S PEQUOD -E -d DnD_0031_Test -v ApprovedTarget=DnD_0031_Test -i <this file>
Production requires separate authorization after disposable test evidence.
Existing base tables and historical data are untouched.
*/
SET NOCOUNT ON;
SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
IF DB_NAME() NOT IN (N'DnD',N'DnD_0031_Test')
   OR DB_NAME() <> N'$(ApprovedTarget)'
    THROW 57901, 'Wrong or unapproved database target.', 1;
IF SCHEMA_ID(N'Rules') IS NULL OR OBJECT_ID(N'Rules.Spells',N'U') IS NULL
   OR OBJECT_ID(N'Rules.Weapons',N'U') IS NULL OR OBJECT_ID(N'Rules.MonsterHitRoll',N'U') IS NULL
    THROW 57902, 'Required existing source schema absent.', 1;
IF (SELECT compatibility_level FROM sys.databases WHERE database_id=DB_ID()) < 130
    THROW 57903, 'SQL compatibility must support JSON checks.', 1;

DECLARE @Decision TABLE (
 RulesetCode nvarchar(80), RuleId nvarchar(80), Revision nvarchar(16),
 RuleKind nvarchar(20), TargetCode nvarchar(80), PropertyCode nvarchar(80),
 BaseValueJson nvarchar(4000), SelectedValueJson nvarchar(4000),
 SourceReference nvarchar(600), ApprovalReference nvarchar(600),
 ApprovedOn date, RecordDate date, LegacyRef nvarchar(160), ApprovalStatus nvarchar(20),
 PRIMARY KEY(RulesetCode,RuleId,Revision)
);
INSERT @Decision VALUES
(N'MentzerBECMI', N'HR-001', N'v1.0', N'HOUSE_RULE', N'SPELL_MU_L1_SLEEP', N'AREA_SHAPE', N'{"shape":"SQUARE","width_ft":40,"height_ft":40}', N'{"shape":"CIRCLE","radius_ft":22.5}', N'Mentzer Basic 1983 Sleep, original square; House Rules Register HR-001', N'Owner 21 Nov 2026; HR-001; DES-001.4.1', N'20261121', N'20261209', N'HR-001', N'APPROVED'),
(N'MentzerBECMI', N'HR-002', N'v1.1', N'HOUSE_RULE', N'FLAIL_GENERAL', N'ADDED_WEAPON', N'{"availability":"NOT_IN_BASE_LIST"}', N'{"allowed":true,"attack_damage":"1d8"}', N'Mentzer Basic weapon list; D&D 5e 2014/2024 equipment table, damage only', N'Owner 21 Nov 2026; HR-002 revised; DES-001.6.1', N'20261121', N'20261209', N'HR-WEAPON-FLAIL-001', N'APPROVED'),
(N'MentzerBECMI', N'HR-003', N'v1.1', N'HOUSE_RULE', N'COMBAT_ATTACK_PHASES', N'DELAYED_LANES', N'{"trait":"ALWAYS_LOSES_INITIATIVE"}', N'{"phase_order":["MISSILE","MELEE"],"lane_order":["NORMAL","DELAYED"],"side_order":"ORIGINAL_D6","tie":"SIMULTANEOUS"}', N'Mentzer Basic PM p60; source-backed inherent delay; original group dice', N'Owner 22 Nov 2026; 2 Dec phase-order clarification; DES-001.6.2/001.3.1', N'20261202', N'20261209', N'HR-003', N'APPROVED'),
(N'MentzerBECMI', N'HR-004', N'v1.0', N'HOUSE_RULE', N'NORMAL_COMBAT', N'TERMINAL_ROUND', N'{"round_seconds":10,"minimum_combat_seconds":600}', N'{"round_seconds":10,"minimum_combat_seconds":600,"count_started_partial_once":true}', N'Mentzer Basic PM p56; ADR-017.2-01/03', N'Owner 29 Nov 2026; HR-004; DES-006.5', N'20261129', N'20261209', N'HR-004', N'APPROVED'),
(N'MentzerBECMI', N'HR-005', N'v1.0', N'HOUSE_RULE', N'MISSILE_DEVICE_SHOT', N'DEVICE_CLOSE_RANGE', N'{"rule":"SOURCE_CLOSE_RANGE"}', N'{"minimum_ft":5,"mobile_action":"REJECT_BEFORE_DRAW_OR_AMMO","immobile_exception":true}', N'Mentzer Basic PM pp59-60; existing device close-range adjudication; no thrown-weapon extension', N'Owner 2 Dec 2026; DES-001.3.1; DES-003 reconciliation', N'20261202', N'20261209', N'DES-001.3.1:DEVICE-CLOSE-RANGE', N'APPROVED'),
(N'MentzerBECMI', N'RI-001', N'v1.0', N'INTERPRETATION', N'NORMAL_MAN_RSW', N'SAVE_TARGET', N'{"pm_target":17,"dmrb_target":18}', N'{"target":18}', N'Mentzer Basic PM p36 (reported 17); DMRB p49 (verified 18)', N'Owner 29 Nov 2026; 30 Nov Basic source precedence; DES-001.7.3', N'20261130', N'20261209', N'RI-001', N'APPROVED'),
(N'MentzerBECMI', N'RI-002', N'v1.0', N'INTERPRETATION', N'SPELL_MU_L1_MAGIC_MISSILE', N'DURATION', N'{"raw_rounds":1,"conflicting_turns":1}', N'{"turns":1}', N'Mentzer Basic Magic Missile; raw catalogue one-round value and conflicting one-turn reference', N'Owner 21 Nov 2026; DES-001.4.1; DES-003 reconciliation', N'20261121', N'20261209', N'DES-001.4.1:OWNER-2026-11-21:MISSILE-TURN-v1', N'APPROVED');

DECLARE @Profile TABLE (
 RulesetCode nvarchar(80), ProfileCode nvarchar(80), ProfileRevision nvarchar(16),
 BaseEditionCode nvarchar(80), SourcePrecedenceCode nvarchar(80), DamageMode nvarchar(40),
 SelectedCount int, ApprovalReference nvarchar(600), ApprovalStatus nvarchar(20),
 PRIMARY KEY(RulesetCode,ProfileCode,ProfileRevision)
);
-- Explicit profile selections, never auto-activated by the runtime.
-- Composition reviewed before application; no claim of complete Basic/Expert implementation.
INSERT @Profile VALUES
(N'MentzerBECMI',N'BASIC_SOURCE_ONLY',N'v1.0',N'MENTZER_BASIC_1983',N'BASIC_DMRB_OVER_PM',N'VARIABLE_DAMAGE',2,N'DES-003 accepted source precedence; DES-003.1 reviewed profile selection', N'APPROVED'),
(N'MentzerBECMI',N'AIDM_BASIC_APPROVED',N'v1.0',N'MENTZER_BASIC_1983',N'BASIC_DMRB_OVER_PM',N'VARIABLE_DAMAGE',7,N'DES-003 accepted decision register; DES-003.1 reviewed profile selection', N'APPROVED');
DECLARE @Selection TABLE (
 RulesetCode nvarchar(80), ProfileCode nvarchar(80), ProfileRevision nvarchar(16),
 RuleId nvarchar(80), Revision nvarchar(16),
 PRIMARY KEY(RulesetCode,ProfileCode,ProfileRevision,RuleId)
);
INSERT @Selection SELECT p.RulesetCode,p.ProfileCode,p.ProfileRevision,d.RuleId,d.Revision
FROM @Profile p JOIN @Decision d ON d.RulesetCode=p.RulesetCode
WHERE p.ProfileCode=N'AIDM_BASIC_APPROVED' OR d.RuleKind=N'INTERPRETATION';

BEGIN TRY
 BEGIN TRAN;
 -- Serialize this migration. Do not run it while other catalogue writers are active.
 DECLARE @lock int;
 EXEC @lock=sys.sp_getapplock @Resource=N'AIDM-DES-003.1-v1.0.0',@LockMode=N'Exclusive',
      @LockOwner=N'Transaction',@LockTimeout=5000;
 IF @lock<0 THROW 57904,'Migration lock unavailable.',1;
 DECLARE @existing int=(SELECT COUNT(*) FROM sys.objects
 WHERE schema_id=SCHEMA_ID(N'Rules') AND name IN(N'RuleDecision',N'RuleProfile',N'RuleProfileDecision'));
 IF @existing NOT IN(0,3) THROW 57905,'Partial existing profile schema; review required.',1;
 IF @existing=0
 BEGIN
  CREATE TABLE Rules.RuleDecision (
   RulesetCode nvarchar(80) NOT NULL, RuleId nvarchar(80) NOT NULL, Revision nvarchar(16) NOT NULL,
   RuleKind nvarchar(20) NOT NULL, TargetCode nvarchar(80) NOT NULL, PropertyCode nvarchar(80) NOT NULL,
   BaseValueJson nvarchar(4000) NOT NULL, SelectedValueJson nvarchar(4000) NOT NULL,
   SourceReference nvarchar(600) NOT NULL, ApprovalReference nvarchar(600) NOT NULL,
   ApprovedOn date NOT NULL, RecordDate date NOT NULL, LegacyRef nvarchar(160) NOT NULL, ApprovalStatus nvarchar(20) NOT NULL,
   CONSTRAINT PK_RuleDecision PRIMARY KEY(RulesetCode,RuleId,Revision),
   CONSTRAINT CK_RuleDecision_ApprovalStatus CHECK(ApprovalStatus=N'APPROVED'),
   CONSTRAINT CK_RuleDecision_Kind CHECK(RuleKind IN(N'HOUSE_RULE',N'INTERPRETATION')),
   CONSTRAINT CK_RuleDecision_Json CHECK(ISJSON(BaseValueJson)=1 AND ISJSON(SelectedValueJson)=1),
   CONSTRAINT CK_RuleDecision_Date CHECK(ApprovedOn<=RecordDate),
   CONSTRAINT CK_RuleDecision_Provenance CHECK(LEN(SourceReference)>0 AND LEN(ApprovalReference)>0 AND LEN(LegacyRef)>0)
  );
  CREATE TABLE Rules.RuleProfile (
   RulesetCode nvarchar(80) NOT NULL, ProfileCode nvarchar(80) NOT NULL, ProfileRevision nvarchar(16) NOT NULL,
   BaseEditionCode nvarchar(80) NOT NULL, SourcePrecedenceCode nvarchar(80) NOT NULL, DamageMode nvarchar(40) NOT NULL,
   SelectedCount int NOT NULL, ApprovalReference nvarchar(600) NOT NULL, ApprovalStatus nvarchar(20) NOT NULL,
   CONSTRAINT PK_RuleProfile PRIMARY KEY(RulesetCode,ProfileCode,ProfileRevision),
   CONSTRAINT CK_RuleProfile_ApprovalStatus CHECK(ApprovalStatus=N'APPROVED'),
   CONSTRAINT CK_RuleProfile_Mode CHECK(DamageMode IN(N'STANDARD_DAMAGE',N'VARIABLE_DAMAGE')),
   CONSTRAINT CK_RuleProfile_Count CHECK(SelectedCount BETWEEN 0 AND 100),
   CONSTRAINT CK_RuleProfile_Approval CHECK(LEN(ApprovalReference)>0)
  );
  CREATE TABLE Rules.RuleProfileDecision (
   RulesetCode nvarchar(80) NOT NULL, ProfileCode nvarchar(80) NOT NULL, ProfileRevision nvarchar(16) NOT NULL,
   RuleId nvarchar(80) NOT NULL, Revision nvarchar(16) NOT NULL,
   CONSTRAINT PK_RuleProfileDecision PRIMARY KEY(RulesetCode,ProfileCode,ProfileRevision,RuleId),
   CONSTRAINT FK_RuleProfileDecision_Profile FOREIGN KEY(RulesetCode,ProfileCode,ProfileRevision)
     REFERENCES Rules.RuleProfile(RulesetCode,ProfileCode,ProfileRevision),
   CONSTRAINT FK_RuleProfileDecision_Decision FOREIGN KEY(RulesetCode,RuleId,Revision)
     REFERENCES Rules.RuleDecision(RulesetCode,RuleId,Revision)
  );
  INSERT Rules.RuleDecision SELECT * FROM @Decision;
  INSERT Rules.RuleProfile SELECT * FROM @Profile;
  INSERT Rules.RuleProfileDecision SELECT * FROM @Selection;
 END;
 -- Rerun is a verification-only transaction. Never backfill a partial schema,
 -- replace a prior revision, or delete rows. New revisions require a new migration.
 IF OBJECT_ID(N'Rules.RuleDecision',N'U') IS NULL OR OBJECT_ID(N'Rules.RuleProfile',N'U') IS NULL
    OR OBJECT_ID(N'Rules.RuleProfileDecision',N'U') IS NULL
   THROW 57906,'Unexpected object type.',1;
 DECLARE @ExpectedColumns TABLE (TableName sysname, ColName sysname, TypeName sysname, MaxLength smallint, Ordinal int);
 INSERT @ExpectedColumns VALUES
(N'RuleDecision',N'RulesetCode',N'nvarchar',160,1),
(N'RuleDecision',N'RuleId',N'nvarchar',160,2),
(N'RuleDecision',N'Revision',N'nvarchar',32,3),
(N'RuleDecision',N'RuleKind',N'nvarchar',40,4),
(N'RuleDecision',N'TargetCode',N'nvarchar',160,5),
(N'RuleDecision',N'PropertyCode',N'nvarchar',160,6),
(N'RuleDecision',N'BaseValueJson',N'nvarchar',8000,7),
(N'RuleDecision',N'SelectedValueJson',N'nvarchar',8000,8),
(N'RuleDecision',N'SourceReference',N'nvarchar',1200,9),
(N'RuleDecision',N'ApprovalReference',N'nvarchar',1200,10),
(N'RuleDecision',N'ApprovedOn',N'date',3,11),
(N'RuleDecision',N'RecordDate',N'date',3,12),
(N'RuleDecision',N'LegacyRef',N'nvarchar',320,13),
(N'RuleDecision',N'ApprovalStatus',N'nvarchar',40,14),
(N'RuleProfile',N'RulesetCode',N'nvarchar',160,1),
(N'RuleProfile',N'ProfileCode',N'nvarchar',160,2),
(N'RuleProfile',N'ProfileRevision',N'nvarchar',32,3),
(N'RuleProfile',N'BaseEditionCode',N'nvarchar',160,4),
(N'RuleProfile',N'SourcePrecedenceCode',N'nvarchar',160,5),
(N'RuleProfile',N'DamageMode',N'nvarchar',80,6),
(N'RuleProfile',N'SelectedCount',N'int',4,7),
(N'RuleProfile',N'ApprovalReference',N'nvarchar',1200,8),
(N'RuleProfile',N'ApprovalStatus',N'nvarchar',40,9),
(N'RuleProfileDecision',N'RulesetCode',N'nvarchar',160,1),
(N'RuleProfileDecision',N'ProfileCode',N'nvarchar',160,2),
(N'RuleProfileDecision',N'ProfileRevision',N'nvarchar',32,3),
(N'RuleProfileDecision',N'RuleId',N'nvarchar',160,4),
(N'RuleProfileDecision',N'Revision',N'nvarchar',32,5);
 IF EXISTS(SELECT * FROM @ExpectedColumns EXCEPT SELECT o.name,c.name,TYPE_NAME(c.user_type_id),c.max_length,c.column_id
  FROM sys.columns c JOIN sys.objects o ON o.object_id=c.object_id
  WHERE o.schema_id=SCHEMA_ID(N'Rules') AND o.name IN(N'RuleDecision',N'RuleProfile',N'RuleProfileDecision') AND c.is_nullable=0 AND c.is_computed=0)
 OR EXISTS(SELECT o.name,c.name,TYPE_NAME(c.user_type_id),c.max_length,c.column_id
  FROM sys.columns c JOIN sys.objects o ON o.object_id=c.object_id
  WHERE o.schema_id=SCHEMA_ID(N'Rules') AND o.name IN(N'RuleDecision',N'RuleProfile',N'RuleProfileDecision') EXCEPT SELECT * FROM @ExpectedColumns)
  THROW 57907,'Profile schema drift; do not apply.',1;
 IF (SELECT COUNT(*) FROM sys.key_constraints WHERE parent_object_id IN(OBJECT_ID(N'Rules.RuleDecision'),OBJECT_ID(N'Rules.RuleProfile'),OBJECT_ID(N'Rules.RuleProfileDecision')) AND type=N'PK')<>3
 OR (SELECT COUNT(*) FROM sys.foreign_keys WHERE parent_object_id=OBJECT_ID(N'Rules.RuleProfileDecision') AND is_disabled=0 AND is_not_trusted=0)<>2
 OR (SELECT COUNT(*) FROM sys.check_constraints WHERE parent_object_id IN(OBJECT_ID(N'Rules.RuleDecision'),OBJECT_ID(N'Rules.RuleProfile')) AND is_disabled=0 AND is_not_trusted=0)<>9
  THROW 57908,'Expected trusted constraints not present.',1;
 DECLARE @ExpectedPK TABLE(TableName sysname, KeyOrdinal int, ColName sysname);
 INSERT @ExpectedPK VALUES
 (N'RuleDecision',1,N'RulesetCode'),(N'RuleDecision',2,N'RuleId'),(N'RuleDecision',3,N'Revision'),
 (N'RuleProfile',1,N'RulesetCode'),(N'RuleProfile',2,N'ProfileCode'),(N'RuleProfile',3,N'ProfileRevision'),
 (N'RuleProfileDecision',1,N'RulesetCode'),(N'RuleProfileDecision',2,N'ProfileCode'),
 (N'RuleProfileDecision',3,N'ProfileRevision'),(N'RuleProfileDecision',4,N'RuleId');
 DECLARE @ActualPK TABLE(TableName sysname, KeyOrdinal int, ColName sysname);
 INSERT @ActualPK SELECT OBJECT_NAME(i.object_id),ic.key_ordinal,c.name
 FROM sys.indexes i JOIN sys.index_columns ic ON ic.object_id=i.object_id AND ic.index_id=i.index_id
 JOIN sys.columns c ON c.object_id=ic.object_id AND c.column_id=ic.column_id
 WHERE i.object_id IN(OBJECT_ID(N'Rules.RuleDecision'),OBJECT_ID(N'Rules.RuleProfile'),OBJECT_ID(N'Rules.RuleProfileDecision'))
 AND i.is_primary_key=1 AND i.is_disabled=0 AND ic.key_ordinal>0;
 IF EXISTS(SELECT * FROM @ExpectedPK EXCEPT SELECT * FROM @ActualPK)
 OR EXISTS(SELECT * FROM @ActualPK EXCEPT SELECT * FROM @ExpectedPK)
  THROW 57911,'Profile primary key drift.',1;
 DECLARE @ExpectedFK TABLE(ParentTable sysname, Ordinal int, ChildColumn sysname, ParentColumn sysname);
 INSERT @ExpectedFK VALUES
 (N'RuleProfile',1,N'RulesetCode',N'RulesetCode'),(N'RuleProfile',2,N'ProfileCode',N'ProfileCode'),
 (N'RuleProfile',3,N'ProfileRevision',N'ProfileRevision'),
 (N'RuleDecision',1,N'RulesetCode',N'RulesetCode'),(N'RuleDecision',2,N'RuleId',N'RuleId'),
 (N'RuleDecision',3,N'Revision',N'Revision');
 DECLARE @ActualFK TABLE(ParentTable sysname, Ordinal int, ChildColumn sysname, ParentColumn sysname);
 INSERT @ActualFK SELECT OBJECT_NAME(fk.referenced_object_id),fkc.constraint_column_id,
 COL_NAME(fkc.parent_object_id,fkc.parent_column_id),COL_NAME(fkc.referenced_object_id,fkc.referenced_column_id)
 FROM sys.foreign_keys fk JOIN sys.foreign_key_columns fkc ON fkc.constraint_object_id=fk.object_id
 WHERE fk.parent_object_id=OBJECT_ID(N'Rules.RuleProfileDecision')
 AND fk.referenced_object_id IN(OBJECT_ID(N'Rules.RuleDecision'),OBJECT_ID(N'Rules.RuleProfile'))
 AND fk.is_disabled=0 AND fk.is_not_trusted=0 AND fk.delete_referential_action=0 AND fk.update_referential_action=0;
 IF EXISTS(SELECT * FROM @ExpectedFK EXCEPT SELECT * FROM @ActualFK)
 OR EXISTS(SELECT * FROM @ActualFK EXCEPT SELECT * FROM @ExpectedFK)
  THROW 57912,'Profile foreign key drift.',1;
 DECLARE @ExpectedChecks TABLE(CheckName sysname);
 INSERT @ExpectedChecks VALUES(N'CK_RuleDecision_ApprovalStatus'),(N'CK_RuleDecision_Kind'),
 (N'CK_RuleDecision_Json'),(N'CK_RuleDecision_Date'),(N'CK_RuleDecision_Provenance'),
 (N'CK_RuleProfile_ApprovalStatus'),(N'CK_RuleProfile_Mode'),(N'CK_RuleProfile_Count'),(N'CK_RuleProfile_Approval');
 IF EXISTS(SELECT * FROM @ExpectedChecks EXCEPT SELECT name FROM sys.check_constraints
 WHERE parent_object_id IN(OBJECT_ID(N'Rules.RuleDecision'),OBJECT_ID(N'Rules.RuleProfile')) AND is_disabled=0 AND is_not_trusted=0)
 OR EXISTS(SELECT 1 FROM sys.triggers WHERE parent_id IN(OBJECT_ID(N'Rules.RuleDecision'),OBJECT_ID(N'Rules.RuleProfile'),OBJECT_ID(N'Rules.RuleProfileDecision')))
  THROW 57913,'Profile check or trigger drift; review definitions.',1;
 -- Compare exact reviewed rows both directions for initial contract. Any later
 -- revision or unexpected content makes this old migration fail safely.
 IF EXISTS(SELECT * FROM @Decision EXCEPT SELECT * FROM Rules.RuleDecision)
 OR EXISTS(SELECT * FROM Rules.RuleDecision EXCEPT SELECT * FROM @Decision)
 OR EXISTS(SELECT * FROM @Profile EXCEPT SELECT * FROM Rules.RuleProfile)
 OR EXISTS(SELECT * FROM Rules.RuleProfile EXCEPT SELECT * FROM @Profile)
 OR EXISTS(SELECT * FROM @Selection EXCEPT SELECT * FROM Rules.RuleProfileDecision)
 OR EXISTS(SELECT * FROM Rules.RuleProfileDecision EXCEPT SELECT * FROM @Selection)
  THROW 57909,'Existing decision/profile data differs; preserve and review.',1;
 IF (SELECT COUNT(*) FROM Rules.RuleDecision)<>7 OR (SELECT COUNT(*) FROM Rules.RuleProfile)<>2
 OR (SELECT COUNT(*) FROM Rules.RuleProfileDecision)<>9
  THROW 57910,'Unexpected initial counts.',1;
 COMMIT;
 SELECT N'DES-003.1-v1.0.0' AS MigrationId,DB_NAME() AS TargetDb,
        CASE WHEN @existing=0 THEN N'CREATED' ELSE N'VERIFIED_NOOP' END AS Result,
        7 AS Decisions,2 AS Profiles,9 AS Selections,SYSUTCDATETIME() AS ReceiptUtc;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK;
 THROW;
END CATCH;
