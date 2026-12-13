/* Candidate: append six owner-approved decisions; no profile activation.
   DES-037: verify actual target, recovery, isolated run, review and readback before live.
   Never rerun old v1.0 migration after new legitimate rows.
   RI-003 embeds source-backed table as decision data; existing dedicated source table
   if present must be reconciled before runtime consumption, not duplicated as a second authority.
*/
SET NOCOUNT ON;
SET XACT_ABORT ON;
IF DB_NAME() NOT IN (N'DnD',N'DnD_0031_Test') OR DB_NAME() <> N'$(ApprovedTarget)'
 THROW 57930,'Wrong or unapproved database target.',1;
IF (SELECT compatibility_level FROM sys.databases WHERE database_id=DB_ID()) < 130
 THROW 57931,'JSON compatibility required.',1;
DECLARE @Decision TABLE (
 RulesetCode nvarchar(80), RuleId nvarchar(80), Revision nvarchar(16),
 RuleKind nvarchar(20), TargetCode nvarchar(80), PropertyCode nvarchar(80),
 BaseValueJson nvarchar(4000), SelectedValueJson nvarchar(4000),
 SourceReference nvarchar(600), ApprovalReference nvarchar(600),
 ApprovedOn date, RecordDate date, LegacyRef nvarchar(160), ApprovalStatus nvarchar(20),
 PRIMARY KEY(RulesetCode,RuleId,Revision)
);
INSERT @Decision VALUES
(N'MentzerBECMI',N'RI-003',N'v1.0',N'INTERPRETATION',N'CHARACTER_MOVEMENT',N'ENCUMBRANCE_RATE_SOURCE',N'{"pm56":"SIMPLIFIED_ARMOUR_EXAMPLE","pm61":"BASIC_ENCUMBRANCE_TABLE"}',N'{"source":"PM61_BASIC_ENCUMBRANCE","rate_unit":"FEET_PER_ROUND","encumbrance_unit":"COINS","bands":[{"max_cn":400,"feet":40},{"max_cn":800,"feet":30},{"max_cn":1200,"feet":20},{"max_cn":1600,"feet":10},{"max_cn":2400,"feet":5},{"max_cn":null,"feet":0}]}',N'Mentzer Basic PM pp56,61; selected basic encumbrance table',N'Owner 13 Dec 2026; BON DES-018.1/018.6; House Rules Register',N'20261213',N'20261213',N'RI-003',N'APPROVED'),
(N'MentzerBECMI',N'RI-004',N'v1.0',N'INTERPRETATION',N'CREATURE_LOS',N'SHORT_CREATURE_EXCEPTION',N'{"source":"PM54_MARCHING_ORDER"}',N'{"intervening_classes":["HALFLING","DWARF"],"requires_taller_observer":true,"allows":["SEE","CAST","SHOOT"]}',N'Mentzer Basic PM p54 Marching Order',N'Owner 13 Dec 2026; BON DES-018.1/018.6; House Rules Register',N'20261213',N'20261213',N'RI-004',N'APPROVED'),
(N'MentzerBECMI',N'HR-006',N'v1.0',N'HOUSE_RULE',N'COMBAT_MOVEMENT',N'MOVE_ATTACK_COMBINATION',N'{"source":"PM56_ONE_ACTION_DMRB3_PHASES"}',N'{"normal_move_then":["MELEE","MISSILE"],"additional_attack_allowance":false,"move_and_cast":false,"withdrawal":"SOURCE_RULE","retreat":"SOURCE_RULE"}',N'Mentzer Basic PM pp56,60-61; DMRB p3',N'Owner 13 Dec 2026; BON DES-018.1/018.6; House Rules Register',N'20261213',N'20261213',N'HR-006',N'APPROVED'),
(N'MentzerBECMI',N'HR-007',N'v1.0',N'HOUSE_RULE',N'COMBAT_MELEE',N'DEFEND_POSITION',N'{"source":"NO_EXPLICIT_RESERVED_DEFENCE_ALGORITHM"}',N'{"declare_before_initiative":true,"hold_ground":true,"reserve_normal_melee":true,"yield_initiative":true,"approaching_opponent_attacks_first":true,"requires_current_eligibility":true,"expires":"ROUND_END","extra_attacks":false}',N'Mentzer Basic DMRB p3; PM pp58,60',N'Owner 13 Dec 2026; BON DES-018.1/018.6; House Rules Register',N'20261213',N'20261213',N'HR-007',N'APPROVED'),
(N'MentzerBECMI',N'HR-008',N'v1.0',N'HOUSE_RULE',N'COMBAT_MOVEMENT',N'SIMULTANEOUS_CONTACT',N'{"source":"PM58_SIMULTANEOUS_INITIATIVE"}',N'{"priority":"NONE","moving_contact":"STOP_BOTH_AT_FIRST_CONTACT","overlap":false,"recheck_third_actors":true,"attack_positions":"RESULTING_POSITIONS"}',N'Mentzer Basic PM p58; no source collision algorithm',N'Owner 13 Dec 2026; BON DES-018.1/018.6; House Rules Register',N'20261213',N'20261213',N'HR-008',N'APPROVED'),
(N'MentzerBECMI',N'HR-009',N'v1.0',N'HOUSE_RULE',N'CREATURE_GEOMETRY',N'OCCUPANCY',N'{"source":"PM54_MARCHING_ORDER_PM60_WITHDRAWAL_SPACE"}',N'{"footprint_source":"APPROVED_DATABASE","block_movement":true,"block_los":true,"all_sides":true,"overlap":false,"solid_obstacles_block":true,"los_exception":"RI-004","source_ability_exceptions":true,"runtime_default":false}',N'Mentzer Basic PM pp54,60; AIDM spatial adjudication',N'Owner 13 Dec 2026; BON DES-018.1/018.6; House Rules Register',N'20261213',N'20261213',N'HR-009',N'APPROVED');
BEGIN TRY
 BEGIN TRAN;
 DECLARE @lock int;
 EXEC @lock=sys.sp_getapplock @Resource=N'AIDM-DES-003.1-v1.0.0',@LockMode=N'Exclusive',@LockOwner=N'Transaction',@LockTimeout=5000;
 IF @lock<0 THROW 57932,'Migration lock unavailable.',1;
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

 -- Reject any existing revision or alias collision, including conflicting same-key content.
 IF EXISTS(SELECT 1 FROM Rules.RuleDecision r WITH (UPDLOCK,HOLDLOCK)
 JOIN @Decision d ON r.RulesetCode=d.RulesetCode AND (r.RuleId=d.RuleId OR r.LegacyRef=d.LegacyRef)
 WHERE r.RuleId<>d.RuleId OR r.Revision<>d.Revision)
 THROW 57933,'Existing identifier/revision collision; review.',1;
 IF EXISTS(SELECT r.* FROM Rules.RuleDecision r JOIN @Decision d ON r.RulesetCode=d.RulesetCode AND r.RuleId=d.RuleId AND r.Revision=d.Revision EXCEPT SELECT * FROM @Decision)
 THROW 57934,'Existing decision differs; preserve and review.',1;
 DECLARE @before int=(SELECT COUNT(*) FROM Rules.RuleDecision);
 DECLARE @profiles int=(SELECT COUNT(*) FROM Rules.RuleProfile);
 DECLARE @members int=(SELECT COUNT(*) FROM Rules.RuleProfileDecision);
 INSERT Rules.RuleDecision (RulesetCode,RuleId,Revision,RuleKind,TargetCode,PropertyCode,BaseValueJson,SelectedValueJson,SourceReference,ApprovalReference,ApprovedOn,RecordDate,LegacyRef,ApprovalStatus)
 SELECT d.* FROM @Decision d WHERE NOT EXISTS(SELECT 1 FROM Rules.RuleDecision r WITH (UPDLOCK,HOLDLOCK) WHERE r.RulesetCode=d.RulesetCode AND r.RuleId=d.RuleId AND r.Revision=d.Revision);
 DECLARE @inserted int=@@ROWCOUNT;
 IF EXISTS(SELECT * FROM @Decision EXCEPT SELECT * FROM Rules.RuleDecision)
 OR (SELECT COUNT(*) FROM Rules.RuleDecision)<>@before+@inserted
 OR (SELECT COUNT(*) FROM Rules.RuleProfile)<>@profiles
 OR (SELECT COUNT(*) FROM Rules.RuleProfileDecision)<>@members
 THROW 57935,'Readback/count mismatch; rollback.',1;
 COMMIT;
 SELECT DB_NAME() TargetDb,@inserted Inserted,6 VerifiedDecisions,@profiles UnchangedProfiles,@members UnchangedMemberships,SYSUTCDATETIME() ReceiptUtc;
 SELECT r.* FROM Rules.RuleDecision r JOIN @Decision d ON r.RulesetCode=d.RulesetCode AND r.RuleId=d.RuleId AND r.Revision=d.Revision ORDER BY r.RuleId;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK;
 THROW;
END CATCH;
