/* PROPOSED additive profile selection; review/owner approval required.
   Apply only after BON's exact DeadCombatantOccupancy migration, fresh
   verified backup, isolated test/rerun, and explicit operator approval.
   No existing profile or decision is updated. Runtime opt-in is separate.
   sqlcmd -S PEQUOD -E -I -b -d DnD_0031_Test -v ApprovedTarget=DnD_0031_Test -i <file>
*/
SET NOCOUNT ON;
SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
SET ANSI_NULLS ON;
SET ANSI_PADDING ON;
SET ANSI_WARNINGS ON;
SET CONCAT_NULL_YIELDS_NULL ON;
SET ARITHABORT ON;
SET NUMERIC_ROUNDABORT OFF;
IF DB_NAME() NOT IN (N'DnD',N'DnD_0031_Test') OR DB_NAME()<>N'$(ApprovedTarget)'
 THROW 57940,'Wrong or unapproved target.',1;
DECLARE @Ruleset nvarchar(80)=N'MentzerBECMI',@Profile nvarchar(80)=N'AIDM_BASIC_APPROVED';
DECLARE @Old nvarchar(16)=N'v1.1',@New nvarchar(16)=N'v1.2';
DECLARE @Approval nvarchar(600)=N'Owner approved HR-009 v1.1 15 Dec 2026; DES-018.7; explicit profile selection review required before execution';
DECLARE @Pins TABLE(RuleId nvarchar(80) PRIMARY KEY,Revision nvarchar(16));
INSERT @Pins VALUES (N'HR-001',N'v1.0'),(N'HR-002',N'v1.1'),(N'HR-003',N'v1.1'),
 (N'HR-004',N'v1.0'),(N'HR-005',N'v1.0'),(N'HR-006',N'v1.0'),(N'HR-007',N'v1.1'),
 (N'HR-008',N'v1.0'),(N'HR-009',N'v1.0'),(N'RI-001',N'v1.0'),(N'RI-002',N'v1.0'),
 (N'RI-003',N'v1.0'),(N'RI-004',N'v1.0');
BEGIN TRY
 BEGIN TRAN;
 DECLARE @Lock int;
 EXEC @Lock=sys.sp_getapplock @Resource=N'AIDM-DES-003.1-v1.0.0',@LockMode=N'Exclusive',@LockOwner=N'Transaction',@LockTimeout=5000;
 IF @Lock<0 THROW 57942,'Migration lock unavailable.',1;
 IF NOT EXISTS(SELECT 1 FROM Rules.RuleProfile WITH(UPDLOCK,HOLDLOCK)
 WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile AND ProfileRevision=@Old
 AND BaseEditionCode=N'MENTZER_BASIC_1983' AND SourcePrecedenceCode=N'BASIC_DMRB_OVER_PM'
 AND DamageMode=N'VARIABLE_DAMAGE' AND SelectedCount=13 AND ApprovalStatus=N'APPROVED')
 THROW 57944,'Missing exact approved v1.1 profile.',1;
 IF EXISTS(SELECT RuleId,Revision FROM @Pins EXCEPT SELECT RuleId,Revision FROM Rules.RuleProfileDecision
 WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile AND ProfileRevision=@Old)
 OR EXISTS(SELECT RuleId,Revision FROM Rules.RuleProfileDecision WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile AND ProfileRevision=@Old EXCEPT SELECT RuleId,Revision FROM @Pins)
 THROW 57944,'Historical pins differ.',1;
 UPDATE @Pins SET Revision=N'v1.1' WHERE RuleId=N'HR-009';
 IF NOT EXISTS(SELECT 1 FROM Rules.RuleDecision WITH(UPDLOCK,HOLDLOCK)
 WHERE RulesetCode=@Ruleset AND RuleId=N'HR-009' AND Revision=N'v1.1'
 AND ApprovalStatus=N'APPROVED' AND RuleKind=N'HOUSE_RULE' AND TargetCode=N'CREATURE_GEOMETRY'
 AND PropertyCode=N'OCCUPANCY'
 AND SelectedValueJson=N'{"footprint_source":"APPROVED_DATABASE","block_movement":true,"block_los":true,"all_sides":true,"overlap":false,"solid_obstacles_block":true,"los_exception":"RI-004","source_ability_exceptions":true,"runtime_default":false,"dead_combatants":{"block_movement":false,"block_los":false,"melee_engagement":false,"targetable_in_combat":false,"retain_body_position":true}}')
 THROW 57944,'BON decision absent or differs.',1;
 IF EXISTS(SELECT 1 FROM @Pins p WHERE NOT EXISTS(SELECT 1 FROM Rules.RuleDecision d
 WHERE d.RulesetCode=@Ruleset AND d.RuleId=p.RuleId AND d.Revision=p.Revision AND d.ApprovalStatus=N'APPROVED'))
 THROW 57944,'Missing approved selected decision.',1;
 IF EXISTS(SELECT 1 FROM sys.triggers WHERE parent_id IN(OBJECT_ID(N'Rules.RuleProfile'),OBJECT_ID(N'Rules.RuleProfileDecision')) AND is_disabled=0)
 THROW 57913,'Unexpected profile trigger.',1;
 DECLARE @D int=(SELECT COUNT(*) FROM Rules.RuleDecision),@P int=(SELECT COUNT(*) FROM Rules.RuleProfile),@S int=(SELECT COUNT(*) FROM Rules.RuleProfileDecision);
 DECLARE @AddedProfile int=0,@AddedPins int=0;
 IF EXISTS(SELECT 1 FROM Rules.RuleProfile WITH(UPDLOCK,HOLDLOCK) WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile AND ProfileRevision=@New)
 BEGIN
 IF NOT EXISTS(SELECT 1 FROM Rules.RuleProfile WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile AND ProfileRevision=@New
 AND BaseEditionCode=N'MENTZER_BASIC_1983' AND SourcePrecedenceCode=N'BASIC_DMRB_OVER_PM'
 AND DamageMode=N'VARIABLE_DAMAGE' AND SelectedCount=13 AND ApprovalReference=@Approval AND ApprovalStatus=N'APPROVED')
 THROW 57949,'Conflicting new profile.',1;
 END
 ELSE BEGIN
 INSERT Rules.RuleProfile(RulesetCode,ProfileCode,ProfileRevision,BaseEditionCode,SourcePrecedenceCode,DamageMode,SelectedCount,ApprovalReference,ApprovalStatus)
 VALUES(@Ruleset,@Profile,@New,N'MENTZER_BASIC_1983',N'BASIC_DMRB_OVER_PM',N'VARIABLE_DAMAGE',13,@Approval,N'APPROVED');
 SET @AddedProfile=@@ROWCOUNT;
 INSERT Rules.RuleProfileDecision(RulesetCode,ProfileCode,ProfileRevision,RuleId,Revision)
 SELECT @Ruleset,@Profile,@New,RuleId,Revision FROM @Pins;
 SET @AddedPins=@@ROWCOUNT;
 END;
 IF EXISTS(SELECT RuleId,Revision FROM @Pins EXCEPT SELECT RuleId,Revision FROM Rules.RuleProfileDecision WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile AND ProfileRevision=@New)
 OR EXISTS(SELECT RuleId,Revision FROM Rules.RuleProfileDecision WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile AND ProfileRevision=@New EXCEPT SELECT RuleId,Revision FROM @Pins)
 OR (SELECT COUNT(*) FROM Rules.RuleDecision)<>@D OR (SELECT COUNT(*) FROM Rules.RuleProfile)<>@P+@AddedProfile
 OR (SELECT COUNT(*) FROM Rules.RuleProfileDecision)<>@S+@AddedPins
 THROW 57954,'Profile readback/preservation mismatch.',1;
 COMMIT;
 SELECT DB_NAME() TargetDb,@AddedProfile AddedProfiles,@AddedPins AddedMemberships,SYSUTCDATETIME() ReceiptUtc;
 SELECT * FROM Rules.RuleProfile WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile ORDER BY ProfileRevision;
 SELECT * FROM Rules.RuleProfileDecision WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile AND ProfileRevision IN(@Old,@New) ORDER BY ProfileRevision,RuleId;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK;
 THROW;
END CATCH;
