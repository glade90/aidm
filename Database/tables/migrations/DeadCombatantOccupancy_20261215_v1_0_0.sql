/* Owner-approved HR-009 v1.1, 15 Dec 2026. Add decision only; no profile activation.
   Apply to verified restored DnD_0031_Test first; rerun for idempotence.
   Live DnD requires verified fresh backup and operator approval.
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
IF OBJECT_ID(N'Rules.RuleDecision',N'U') IS NULL
 OR OBJECT_ID(N'Rules.RuleProfile',N'U') IS NULL
 OR OBJECT_ID(N'Rules.RuleProfileDecision',N'U') IS NULL
 THROW 57943,'Existing rules schema required.',1;
DECLARE @Old nvarchar(4000)=N'{"footprint_source":"APPROVED_DATABASE","block_movement":true,"block_los":true,"all_sides":true,"overlap":false,"solid_obstacles_block":true,"los_exception":"RI-004","source_ability_exceptions":true,"runtime_default":false}';
DECLARE @New nvarchar(4000)=N'{"footprint_source":"APPROVED_DATABASE","block_movement":true,"block_los":true,"all_sides":true,"overlap":false,"solid_obstacles_block":true,"los_exception":"RI-004","source_ability_exceptions":true,"runtime_default":false,"dead_combatants":{"block_movement":false,"block_los":false,"melee_engagement":false,"targetable_in_combat":false,"retain_body_position":true}}';
DECLARE @Approval nvarchar(600)=N'Owner 15 Dec 2026; DES-018.7; dead combatants are not obstacles or combat targets; nearest means nearest living eligible opponent';
BEGIN TRY
 BEGIN TRAN;
 DECLARE @lock int;
 EXEC @lock=sys.sp_getapplock @Resource=N'AIDM-DES-003.1-v1.0.0',@LockMode=N'Exclusive',@LockOwner=N'Transaction',@LockTimeout=5000;
 IF @lock<0 THROW 57942,'Migration lock unavailable.',1;
 IF NOT EXISTS(SELECT 1 FROM Rules.RuleDecision WITH (UPDLOCK,HOLDLOCK)
 WHERE RulesetCode=N'MentzerBECMI' AND RuleId=N'HR-009' AND Revision=N'v1.0'
 AND RuleKind=N'HOUSE_RULE' AND TargetCode=N'CREATURE_GEOMETRY' AND PropertyCode=N'OCCUPANCY'
 AND SelectedValueJson=@Old AND ApprovalStatus=N'APPROVED'
 AND BaseValueJson=N'{"source":"PM54_MARCHING_ORDER_PM60_WITHDRAWAL_SPACE"}')
 THROW 57944,'Existing occupancy decision differs; review required.',1;
 IF EXISTS(SELECT 1 FROM sys.triggers WHERE parent_id=OBJECT_ID(N'Rules.RuleDecision') AND is_disabled=0)
 THROW 57913,'Unexpected RuleDecision trigger; review required.',1;
 DECLARE @D int=(SELECT COUNT(*) FROM Rules.RuleDecision);
 DECLARE @P int=(SELECT COUNT(*) FROM Rules.RuleProfile);
 DECLARE @S int=(SELECT COUNT(*) FROM Rules.RuleProfileDecision);
 DECLARE @Expected TABLE (RulesetCode nvarchar(80),RuleId nvarchar(80),Revision nvarchar(16),
 RuleKind nvarchar(20),TargetCode nvarchar(80),PropertyCode nvarchar(80),BaseValueJson nvarchar(4000),
 SelectedValueJson nvarchar(4000),SourceReference nvarchar(600),ApprovalReference nvarchar(600),
 ApprovedOn date,RecordDate date,LegacyRef nvarchar(160),ApprovalStatus nvarchar(20));
 INSERT @Expected SELECT RulesetCode,RuleId,N'v1.1',RuleKind,TargetCode,PropertyCode,BaseValueJson,
 @New,SourceReference,@Approval,'20261215','20261215',LegacyRef,ApprovalStatus
 FROM Rules.RuleDecision WHERE RulesetCode=N'MentzerBECMI' AND RuleId=N'HR-009' AND Revision=N'v1.0';
 IF EXISTS(SELECT RulesetCode,RuleId,Revision,RuleKind,TargetCode,PropertyCode,BaseValueJson,SelectedValueJson,
 SourceReference,ApprovalReference,ApprovedOn,RecordDate,LegacyRef,ApprovalStatus
 FROM Rules.RuleDecision WHERE RulesetCode=N'MentzerBECMI' AND RuleId=N'HR-009' AND Revision=N'v1.1'
 EXCEPT SELECT * FROM @Expected)
 THROW 57949,'Conflicting occupancy revision.',1;
 INSERT Rules.RuleDecision(RulesetCode,RuleId,Revision,RuleKind,TargetCode,PropertyCode,BaseValueJson,
 SelectedValueJson,SourceReference,ApprovalReference,ApprovedOn,RecordDate,LegacyRef,ApprovalStatus)
 SELECT * FROM @Expected WHERE NOT EXISTS(SELECT 1 FROM Rules.RuleDecision WITH (UPDLOCK,HOLDLOCK)
 WHERE RulesetCode=N'MentzerBECMI' AND RuleId=N'HR-009' AND Revision=N'v1.1');
 DECLARE @Added int=@@ROWCOUNT;
 IF EXISTS(SELECT * FROM @Expected EXCEPT SELECT RulesetCode,RuleId,Revision,RuleKind,TargetCode,PropertyCode,BaseValueJson,
 SelectedValueJson,SourceReference,ApprovalReference,ApprovedOn,RecordDate,LegacyRef,ApprovalStatus FROM Rules.RuleDecision)
 OR (SELECT COUNT(*) FROM Rules.RuleDecision)<>@D+@Added
 OR (SELECT COUNT(*) FROM Rules.RuleProfile)<>@P
 OR (SELECT COUNT(*) FROM Rules.RuleProfileDecision)<>@S
 THROW 57954,'Readback or preservation mismatch.',1;
 COMMIT;
 SELECT DB_NAME() TargetDb,@Added AddedDecision,@D+@Added TotalDecisions,@P TotalProfiles,@S TotalMemberships,SYSUTCDATETIME() ReceiptUtc;
 SELECT * FROM Rules.RuleDecision WHERE RulesetCode=N'MentzerBECMI' AND RuleId=N'HR-009' ORDER BY Revision;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK;
 THROW;
END CATCH;
