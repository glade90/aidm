/* DES-018.7.1: approved movement data; additive, transactional, no activation.
   Run with sqlcmd -b -v ApprovedTarget=DnD_0031_Test first, on verified restored backup.
   Require explicit operator approval and verified fresh backup before ApprovedTarget=DnD.
   Never rerun old historical migrations after this. Do not run while application/writers active.
*/
SET NOCOUNT ON;
SET XACT_ABORT ON;
IF DB_NAME() NOT IN (N'DnD',N'DnD_0031_Test') OR DB_NAME()<>N'$(ApprovedTarget)'
 THROW 57940,'Wrong or unapproved target.',1;
IF (SELECT compatibility_level FROM sys.databases WHERE database_id=DB_ID())<130
 THROW 57941,'JSON compatibility required.',1;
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


INSERT @Decision VALUES
(N'MentzerBECMI',N'RI-003',N'v1.0',N'INTERPRETATION',N'CHARACTER_MOVEMENT',N'ENCUMBRANCE_RATE_SOURCE',N'{"pm56":"SIMPLIFIED_ARMOUR_EXAMPLE","pm61":"BASIC_ENCUMBRANCE_TABLE"}',N'{"source":"PM61_BASIC_ENCUMBRANCE","rate_unit":"FEET_PER_ROUND","encumbrance_unit":"COINS","bands":[{"max_cn":400,"feet":40},{"max_cn":800,"feet":30},{"max_cn":1200,"feet":20},{"max_cn":1600,"feet":10},{"max_cn":2400,"feet":5},{"max_cn":null,"feet":0}]}',N'Mentzer Basic PM pp56,61; selected basic encumbrance table',N'Owner 13 Dec 2026; BON DES-018.1/018.6; House Rules Register',N'20261213',N'20261213',N'RI-003',N'APPROVED'),
(N'MentzerBECMI',N'RI-004',N'v1.0',N'INTERPRETATION',N'CREATURE_LOS',N'SHORT_CREATURE_EXCEPTION',N'{"source":"PM54_MARCHING_ORDER"}',N'{"intervening_classes":["HALFLING","DWARF"],"requires_taller_observer":true,"allows":["SEE","CAST","SHOOT"]}',N'Mentzer Basic PM p54 Marching Order',N'Owner 13 Dec 2026; BON DES-018.1/018.6; House Rules Register',N'20261213',N'20261213',N'RI-004',N'APPROVED'),
(N'MentzerBECMI',N'HR-006',N'v1.0',N'HOUSE_RULE',N'COMBAT_MOVEMENT',N'MOVE_ATTACK_COMBINATION',N'{"source":"PM56_ONE_ACTION_DMRB3_PHASES"}',N'{"normal_move_then":["MELEE","MISSILE"],"additional_attack_allowance":false,"move_and_cast":false,"withdrawal":"SOURCE_RULE","retreat":"SOURCE_RULE"}',N'Mentzer Basic PM pp56,60-61; DMRB p3',N'Owner 13 Dec 2026; BON DES-018.1/018.6; House Rules Register',N'20261213',N'20261213',N'HR-006',N'APPROVED'),
(N'MentzerBECMI',N'HR-007',N'v1.0',N'HOUSE_RULE',N'COMBAT_MELEE',N'DEFEND_POSITION',N'{"source":"NO_EXPLICIT_RESERVED_DEFENCE_ALGORITHM"}',N'{"declare_before_initiative":true,"hold_ground":true,"reserve_normal_melee":true,"yield_initiative":true,"approaching_opponent_attacks_first":true,"requires_current_eligibility":true,"expires":"ROUND_END","extra_attacks":false}',N'Mentzer Basic DMRB p3; PM pp58,60',N'Owner 13 Dec 2026; BON DES-018.1/018.6; House Rules Register',N'20261213',N'20261213',N'HR-007',N'APPROVED'),
(N'MentzerBECMI',N'HR-008',N'v1.0',N'HOUSE_RULE',N'COMBAT_MOVEMENT',N'SIMULTANEOUS_CONTACT',N'{"source":"PM58_SIMULTANEOUS_INITIATIVE"}',N'{"priority":"NONE","moving_contact":"STOP_BOTH_AT_FIRST_CONTACT","overlap":false,"recheck_third_actors":true,"attack_positions":"RESULTING_POSITIONS"}',N'Mentzer Basic PM p58; no source collision algorithm',N'Owner 13 Dec 2026; BON DES-018.1/018.6; House Rules Register',N'20261213',N'20261213',N'HR-008',N'APPROVED'),
(N'MentzerBECMI',N'HR-009',N'v1.0',N'HOUSE_RULE',N'CREATURE_GEOMETRY',N'OCCUPANCY',N'{"source":"PM54_MARCHING_ORDER_PM60_WITHDRAWAL_SPACE"}',N'{"footprint_source":"APPROVED_DATABASE","block_movement":true,"block_los":true,"all_sides":true,"overlap":false,"solid_obstacles_block":true,"los_exception":"RI-004","source_ability_exceptions":true,"runtime_default":false}',N'Mentzer Basic PM pp54,60; AIDM spatial adjudication',N'Owner 13 Dec 2026; BON DES-018.1/018.6; House Rules Register',N'20261213',N'20261213',N'HR-009',N'APPROVED');

INSERT @Decision VALUES
(N'MentzerBECMI',N'HR-007',N'v1.1',N'HOUSE_RULE',N'COMBAT_MELEE',N'DEFEND_POSITION',N'{"source":"NO_EXPLICIT_RESERVED_DEFENCE_ALGORITHM"}',N'{"declare_before_initiative":true,"hold_ground":true,"reserve_normal_melee":true,"yield_initiative":true,"approaching_opponent_attacks_first":true,"requires_current_eligibility":true,"expires":"ROUND_END","extra_attacks":false,"delayed_approacher_first":true,"tied_approacher_first":true,"ordinary_lanes":"UNCHANGED"}',N'Mentzer Basic DMRB p3; PM pp58,60',N'Owner 13 Dec 2026; delayed/tied reserved defence clarification; DES-018.7',N'20261213',N'20261213',N'HR-007',N'APPROVED');
INSERT @Profile VALUES
(N'MentzerBECMI',N'AIDM_BASIC_APPROVED',N'v1.1',N'MENTZER_BASIC_1983',N'BASIC_DMRB_OVER_PM',N'VARIABLE_DAMAGE',13,N'Owner 13 Dec 2026; DES-018.7.1 approved movement profile',N'APPROVED');
INSERT @Selection
SELECT N'MentzerBECMI',N'AIDM_BASIC_APPROVED',N'v1.1',RuleId,Revision
FROM @Decision WHERE NOT (RuleId=N'HR-007' AND Revision=N'v1.0');

BEGIN TRY
 BEGIN TRAN;
 DECLARE @lock int;
 EXEC @lock=sys.sp_getapplock @Resource=N'AIDM-DES-003.1-v1.0.0',@LockMode=N'Exclusive',@LockOwner=N'Transaction',@LockTimeout=5000;
 IF @lock<0 THROW 57942,'Migration lock unavailable.',1;
 IF OBJECT_ID(N'characters.CharacterAppearance',N'U') IS NULL OR OBJECT_ID(N'characters.Character',N'U') IS NULL
 OR OBJECT_ID(N'Rules.Monster',N'U') IS NULL OR OBJECT_ID(N'Rules.RuleDecision',N'U') IS NULL
 OR OBJECT_ID(N'Rules.RuleProfile',N'U') IS NULL OR OBJECT_ID(N'Rules.RuleProfileDecision',N'U') IS NULL
 THROW 57943,'Required existing schema missing.',1;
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

 IF NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'characters.CharacterAppearance')
 AND name=N'UX_CharacterAppearance_ActiveCharacterAdventure' AND is_unique=1 AND has_filter=1 AND is_disabled=0)
 OR NOT EXISTS(SELECT 1 FROM sys.indexes WHERE object_id=OBJECT_ID(N'characters.Character')
 AND name=N'UX_Character_OneActivePerName' AND is_unique=1 AND has_filter=1 AND is_disabled=0)
 OR EXISTS(SELECT 1 FROM sys.triggers WHERE parent_id IN(OBJECT_ID(N'characters.CharacterAppearance'),OBJECT_ID(N'Rules.Monster')))
 THROW 57955,'Occupancy source schema constraints or triggers require review.',1;
 -- Verify prior rows and profiles exactly; no rewriting old approved records.
 IF EXISTS(SELECT * FROM @Decision WHERE NOT(RuleId=N'HR-007' AND Revision=N'v1.1')
           EXCEPT SELECT * FROM Rules.RuleDecision)
 OR EXISTS(SELECT r.* FROM Rules.RuleDecision r JOIN @Decision d ON r.RulesetCode=d.RulesetCode AND r.RuleId=d.RuleId AND r.Revision=d.Revision EXCEPT SELECT * FROM @Decision)
 OR EXISTS(SELECT * FROM @Profile WHERE ProfileRevision=N'v1.0' EXCEPT SELECT * FROM Rules.RuleProfile)
 OR EXISTS(SELECT p.* FROM Rules.RuleProfile p JOIN @Profile d ON p.RulesetCode=d.RulesetCode AND p.ProfileCode=d.ProfileCode AND p.ProfileRevision=d.ProfileRevision EXCEPT SELECT * FROM @Profile)
 OR EXISTS(SELECT * FROM @Selection WHERE ProfileRevision=N'v1.0' EXCEPT SELECT * FROM Rules.RuleProfileDecision)
 OR EXISTS(SELECT p.* FROM Rules.RuleProfileDecision p JOIN @Profile d ON p.RulesetCode=d.RulesetCode AND p.ProfileCode=d.ProfileCode AND p.ProfileRevision=d.ProfileRevision EXCEPT SELECT * FROM @Selection)
 THROW 57944,'Historical rules/profile drift; review required.',1;
 IF (SELECT COUNT(*) FROM @Selection WHERE ProfileRevision=N'v1.1')<>13
 THROW 57945,'Expected thirteen exact pins.',1;
 -- No destructive table changes; reject partial installations.
 DECLARE @appearance_columns int=(SELECT COUNT(*) FROM sys.columns WHERE object_id=OBJECT_ID(N'characters.CharacterAppearance')
 AND name IN(N'OccupiedD1Feet',N'OccupiedD2Feet',N'OccupiedZFeet',N'OccupancyApprovalReference'));
 IF @appearance_columns NOT IN(0,4) THROW 57946,'Partial appearance schema.',1;
 IF @appearance_columns=0
 BEGIN
  ALTER TABLE characters.CharacterAppearance ADD OccupiedD1Feet decimal(9,2) NULL, OccupiedD2Feet decimal(9,2) NULL,
    OccupiedZFeet decimal(9,2) NULL, OccupancyApprovalReference nvarchar(600) NULL;
  EXEC(N'ALTER TABLE characters.CharacterAppearance WITH CHECK ADD CONSTRAINT CK_CharacterAppearance_Occupancy
   CHECK ((OccupiedD1Feet IS NULL AND OccupiedD2Feet IS NULL AND OccupiedZFeet IS NULL AND OccupancyApprovalReference IS NULL)
   OR (OccupiedD1Feet IS NOT NULL AND OccupiedD2Feet IS NOT NULL AND OccupiedZFeet IS NOT NULL AND OccupancyApprovalReference IS NOT NULL
   AND OccupiedD1Feet>=OccupiedD2Feet AND OccupiedD2Feet>0 AND OccupiedZFeet>0 AND LEN(LTRIM(RTRIM(OccupancyApprovalReference)))>0))');
 END;
 DECLARE @monster_columns int=(SELECT COUNT(*) FROM sys.columns WHERE object_id=OBJECT_ID(N'Rules.Monster')
 AND name IN(N'OccupancyApprovalReference',N'OccupancyShortException'));
 IF @monster_columns NOT IN(0,2) THROW 57946,'Partial monster occupancy schema.',1;
 IF @monster_columns=0
 BEGIN
  ALTER TABLE Rules.Monster ADD OccupancyApprovalReference nvarchar(600) NULL, OccupancyShortException bit NULL;
  EXEC(N'ALTER TABLE Rules.Monster WITH CHECK ADD CONSTRAINT CK_Monster_OccupancyApproval
   CHECK ((OccupancyApprovalReference IS NULL AND OccupancyShortException IS NULL) OR (OccupancyApprovalReference IS NOT NULL AND OccupancyShortException IS NOT NULL AND D1Feet IS NOT NULL AND D2Feet IS NOT NULL AND ZFeet IS NOT NULL
   AND D1Feet>=D2Feet AND D2Feet>0 AND ZFeet>0 AND LEN(LTRIM(RTRIM(OccupancyApprovalReference)))>0))');
 END;
 IF (SELECT COUNT(*) FROM sys.columns WHERE object_id=OBJECT_ID(N'characters.CharacterAppearance')
 AND name IN(N'OccupiedD1Feet',N'OccupiedD2Feet',N'OccupiedZFeet') AND TYPE_NAME(user_type_id)=N'decimal' AND precision=9 AND scale=2 AND is_nullable=1)<>3
 OR (SELECT COUNT(*) FROM sys.columns WHERE object_id IN(OBJECT_ID(N'characters.CharacterAppearance'),OBJECT_ID(N'Rules.Monster'))
 AND name=N'OccupancyApprovalReference' AND TYPE_NAME(user_type_id)=N'nvarchar' AND max_length=1200 AND is_nullable=1)<>2
 OR NOT EXISTS(SELECT 1 FROM sys.columns WHERE object_id=OBJECT_ID(N'Rules.Monster') AND name=N'OccupancyShortException'
 AND TYPE_NAME(user_type_id)=N'bit' AND is_nullable=1)
 OR (SELECT COUNT(*) FROM sys.check_constraints WHERE name IN(N'CK_CharacterAppearance_Occupancy',N'CK_Monster_OccupancyApproval')
 AND parent_object_id IN(OBJECT_ID(N'characters.CharacterAppearance'),OBJECT_ID(N'Rules.Monster')) AND is_disabled=0 AND is_not_trusted=0)<>2
 THROW 57947,'Occupancy schema drift.',1;
 DECLARE @beforeA int=(SELECT COUNT(*) FROM characters.CharacterAppearance);
 DECLARE @beforeM int=(SELECT COUNT(*) FROM Rules.Monster);
 DECLARE @beforeD int=(SELECT COUNT(*) FROM Rules.RuleDecision);
 DECLARE @beforeP int=(SELECT COUNT(*) FROM Rules.RuleProfile);
 DECLARE @beforeS int=(SELECT COUNT(*) FROM Rules.RuleProfileDecision);
 DECLARE @addedA int=0;
 -- SQL compiled after additive columns exist. Exact readback dated B1 rows, preserve old prose.
 EXEC sys.sp_executesql N'
 DECLARE @pc TABLE (CharacterName nvarchar(60) PRIMARY KEY, Race nvarchar(40), D1 decimal(9,2), D2 decimal(9,2), Z decimal(9,2));
 INSERT @pc VALUES (N''Alho'',N''Human'',5,5,5.5),(N''Evro'',N''Human'',5,5,6.5),(N''Sho-Rembo'',N''Halfling'',5,5,3);
 DECLARE @ref nvarchar(600)=N''Owner 13 Dec 2026; DES-018.7.1 approved combat occupancy, not published anatomy'';
 IF EXISTS(SELECT 1 FROM @pc p WHERE NOT EXISTS(SELECT 1 FROM characters.Character c WHERE c.CharacterName=p.CharacterName
 AND c.RecordDate=''20261018'' AND c.Active=1 AND c.Race=p.Race))
 OR EXISTS(SELECT 1 FROM @pc p WHERE NOT EXISTS(SELECT 1 FROM characters.CharacterAppearance a
 WHERE a.CharacterName=p.CharacterName AND a.Adventure=N''B1'' AND a.RecordDate=''20261018''
 AND a.OccupiedD1Feet IS NULL AND a.OccupiedD2Feet IS NULL AND a.OccupiedZFeet IS NULL AND a.OccupancyApprovalReference IS NULL))
 OR EXISTS(SELECT 1 FROM characters.CharacterAppearance a JOIN @pc p ON a.CharacterName=p.CharacterName
 WHERE a.Adventure=N''B1'' AND a.Active=1 AND a.RecordDate NOT IN(''20261018'',''20261213''))
 THROW 57948,''Character/appearance source changed.'',1;
 IF EXISTS(SELECT 1 FROM characters.CharacterAppearance a JOIN @pc p ON a.CharacterName=p.CharacterName
 WHERE a.Adventure=N''B1'' AND a.RecordDate=''20261213'' AND
 (a.Active<>1 OR a.OccupiedD1Feet IS NULL OR a.OccupiedD1Feet<>p.D1 OR a.OccupiedD2Feet IS NULL OR a.OccupiedD2Feet<>p.D2
 OR a.OccupiedZFeet IS NULL OR a.OccupiedZFeet<>p.Z OR a.OccupancyApprovalReference IS NULL OR a.OccupancyApprovalReference<>@ref))
 THROW 57949,''Conflicting existing appearance revision.'',1;
 IF EXISTS(SELECT 1 FROM @pc p WHERE NOT EXISTS(SELECT 1 FROM characters.CharacterAppearance a
 WHERE a.CharacterName=p.CharacterName AND a.Adventure=N''B1'' AND a.Active=1 AND a.RecordDate IN(''20261018'',''20261213'')))
 THROW 57950,''Missing active appearance.'',1;
 UPDATE a SET Active=0 FROM characters.CharacterAppearance a JOIN @pc p ON a.CharacterName=p.CharacterName
 WHERE a.Adventure=N''B1'' AND a.RecordDate=''20261018'' AND a.Active=1;
 INSERT characters.CharacterAppearance (RecordDate,CharacterName,Adventure,Active,HeightDescription,BuildDescription,HairColor,HairDescription,
 FacialHair,EyeColor,FaceDescription,Scars,OverallImpression,AppearanceNotes,OccupiedD1Feet,OccupiedD2Feet,OccupiedZFeet,OccupancyApprovalReference)
 SELECT ''20261213'',a.CharacterName,a.Adventure,1,a.HeightDescription,a.BuildDescription,a.HairColor,a.HairDescription,
 a.FacialHair,a.EyeColor,a.FaceDescription,a.Scars,a.OverallImpression,a.AppearanceNotes,p.D1,p.D2,p.Z,@ref
 FROM characters.CharacterAppearance a JOIN @pc p ON a.CharacterName=p.CharacterName
 WHERE a.Adventure=N''B1'' AND a.RecordDate=''20261018'' AND NOT EXISTS(SELECT 1 FROM characters.CharacterAppearance n
 WHERE n.CharacterName=a.CharacterName AND n.Adventure=a.Adventure AND n.RecordDate=''20261213'');
 SET @added=@@ROWCOUNT;
 IF (SELECT COUNT(*) FROM characters.CharacterAppearance a JOIN @pc p ON a.CharacterName=p.CharacterName
 WHERE a.RecordDate=''20261213'' AND a.Adventure=N''B1'' AND a.Active=1 AND a.OccupiedD1Feet=p.D1 AND a.OccupiedD2Feet=p.D2
 AND a.OccupiedZFeet=p.Z AND a.OccupancyApprovalReference=@ref)<>3
 OR EXISTS(SELECT a.CharacterName,a.HeightDescription,a.BuildDescription,a.HairColor,a.HairDescription,a.FacialHair,a.EyeColor,a.FaceDescription,a.Scars,a.OverallImpression,a.AppearanceNotes
 FROM characters.CharacterAppearance a JOIN @pc p ON a.CharacterName=p.CharacterName WHERE a.Adventure=N''B1'' AND a.RecordDate=''20261018''
 EXCEPT SELECT a.CharacterName,a.HeightDescription,a.BuildDescription,a.HairColor,a.HairDescription,a.FacialHair,a.EyeColor,a.FaceDescription,a.Scars,a.OverallImpression,a.AppearanceNotes
 FROM characters.CharacterAppearance a JOIN @pc p ON a.CharacterName=p.CharacterName WHERE a.Adventure=N''B1'' AND a.RecordDate=''20261213'')
 THROW 57951,''Appearance readback/prose mismatch.'',1;
 DECLARE @mon TABLE (MonsterCode nvarchar(80) PRIMARY KEY,Z decimal(9,2));
 INSERT @mon VALUES (N''BANDIT'',6),(N''GNOLL'',7),(N''GOBLIN'',4),(N''HOBGOBLIN'',6.5);
 IF (SELECT COUNT(*) FROM Rules.Monster m JOIN @mon p ON m.MonsterCode=p.MonsterCode
 WHERE m.RulesetCode=N''MentzerBECMI'' AND m.RecordDate=''20261122'' AND m.Active=1 AND m.SourceStatus=N''Approved''
 AND m.D1Feet=5 AND m.D2Feet=5 AND m.ZFeet=p.Z AND m.MovementRoundFeet=30
 AND ((m.OccupancyApprovalReference IS NULL AND m.OccupancyShortException IS NULL) OR (m.OccupancyApprovalReference=@ref AND m.OccupancyShortException=0)))<>4
 THROW 57952,''Exact monster facts changed.'',1;
 UPDATE m SET OccupancyApprovalReference=@ref, OccupancyShortException=0 FROM Rules.Monster m JOIN @mon p ON m.MonsterCode=p.MonsterCode
 WHERE m.RulesetCode=N''MentzerBECMI'' AND m.RecordDate=''20261122'' AND m.Active=1 AND m.OccupancyApprovalReference IS NULL;
 IF (SELECT COUNT(*) FROM Rules.Monster m JOIN @mon p ON m.MonsterCode=p.MonsterCode
 WHERE m.RulesetCode=N''MentzerBECMI'' AND m.RecordDate=''20261122'' AND m.Active=1 AND m.OccupancyApprovalReference=@ref AND m.OccupancyShortException=0)<>4
 THROW 57953,''Monster occupancy readback mismatch.'',1;
 ',N'@added int OUTPUT',@addedA OUTPUT;
 INSERT Rules.RuleDecision SELECT d.* FROM @Decision d WHERE NOT EXISTS(SELECT 1 FROM Rules.RuleDecision r WHERE r.RulesetCode=d.RulesetCode AND r.RuleId=d.RuleId AND r.Revision=d.Revision);
 DECLARE @addedD int=@@ROWCOUNT;
 INSERT Rules.RuleProfile SELECT p.* FROM @Profile p WHERE NOT EXISTS(SELECT 1 FROM Rules.RuleProfile r WHERE r.RulesetCode=p.RulesetCode AND r.ProfileCode=p.ProfileCode AND r.ProfileRevision=p.ProfileRevision);
 DECLARE @addedP int=@@ROWCOUNT;
 INSERT Rules.RuleProfileDecision SELECT p.* FROM @Selection p WHERE NOT EXISTS(SELECT 1 FROM Rules.RuleProfileDecision r WHERE r.RulesetCode=p.RulesetCode AND r.ProfileCode=p.ProfileCode AND r.ProfileRevision=p.ProfileRevision AND r.RuleId=p.RuleId);
 DECLARE @addedS int=@@ROWCOUNT;
 IF EXISTS(SELECT * FROM @Decision EXCEPT SELECT * FROM Rules.RuleDecision)
 OR EXISTS(SELECT * FROM @Profile EXCEPT SELECT * FROM Rules.RuleProfile)
 OR EXISTS(SELECT * FROM @Selection EXCEPT SELECT * FROM Rules.RuleProfileDecision)
 OR (SELECT COUNT(*) FROM characters.CharacterAppearance)<>@beforeA+@addedA
 OR (SELECT COUNT(*) FROM Rules.Monster)<>@beforeM
 OR (SELECT COUNT(*) FROM Rules.RuleDecision)<>@beforeD+@addedD
 OR (SELECT COUNT(*) FROM Rules.RuleProfile)<>@beforeP+@addedP
 OR (SELECT COUNT(*) FROM Rules.RuleProfileDecision)<>@beforeS+@addedS
 THROW 57954,'Preservation/readback mismatch.',1;
 COMMIT;
 SELECT DB_NAME() TargetDb, @addedA AddedAppearance, @addedD AddedDecision, @addedP AddedProfile, @addedS AddedMemberships, SYSUTCDATETIME() ReceiptUtc;
 EXEC(N'SELECT RecordDate,CharacterName,Adventure,Active,OccupiedD1Feet,OccupiedD2Feet,OccupiedZFeet,OccupancyApprovalReference
 FROM characters.CharacterAppearance WHERE Adventure=N''B1'' AND RecordDate IN(''20261018'',''20261213'') AND CharacterName IN(N''Alho'',N''Evro'',N''Sho-Rembo'');
 SELECT RecordDate,RulesetCode,MonsterCode,Active,SourceStatus,D1Feet,D2Feet,ZFeet,MovementRoundFeet,OccupancyApprovalReference,OccupancyShortException
 FROM Rules.Monster WHERE RulesetCode=N''MentzerBECMI'' AND RecordDate=''20261122'' AND MonsterCode IN(N''BANDIT'',N''GNOLL'',N''GOBLIN'',N''HOBGOBLIN'');');
 SELECT * FROM Rules.RuleProfile WHERE RulesetCode=N'MentzerBECMI' AND ProfileCode IN(N'AIDM_BASIC_APPROVED',N'BASIC_SOURCE_ONLY');
 SELECT p.*,d.SelectedValueJson,d.ApprovalReference FROM Rules.RuleProfileDecision p JOIN Rules.RuleDecision d
 ON p.RulesetCode=d.RulesetCode AND p.RuleId=d.RuleId AND p.Revision=d.Revision WHERE p.RulesetCode=N'MentzerBECMI' AND p.ProfileCode=N'AIDM_BASIC_APPROVED' AND p.ProfileRevision=N'v1.1' ORDER BY p.RuleId;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK;
 THROW;
END CATCH;
