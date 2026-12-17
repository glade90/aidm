/* Candidate HR-010 v1.0 and exact successor movement profile v1.3.
   Owner-directed DES-004.3.10; ID and physical data require BON review.
   No automatic execution. Verify schema, fresh backup and isolated restore;
   apply/rerun on approved isolated copy first; separate live approval required.
   Does not activate the profile in any runtime review configuration.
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
DECLARE @Ruleset nvarchar(80)=N'MentzerBECMI',@Profile nvarchar(80)=N'AIDM_BASIC_APPROVED';
DECLARE @Old nvarchar(16)=N'v1.2',@New nvarchar(16)=N'v1.3';
DECLARE @Approval nvarchar(600)=N'Owner 17 Dec 2026; DES-004.3.10; explicit hostile aggressive chaotic monster attack mandate';
DECLARE @Pins TABLE(RuleId nvarchar(80) PRIMARY KEY,Revision nvarchar(16));
INSERT @Pins VALUES (N'HR-001',N'v1.0'),(N'HR-002',N'v1.1'),(N'HR-003',N'v1.1'),
 (N'HR-004',N'v1.0'),(N'HR-005',N'v1.0'),(N'HR-006',N'v1.0'),(N'HR-007',N'v1.1'),
 (N'HR-008',N'v1.0'),(N'HR-009',N'v1.1'),(N'RI-001',N'v1.0'),(N'RI-002',N'v1.0'),
 (N'RI-003',N'v1.0'),(N'RI-004',N'v1.0');
DECLARE @Expected TABLE (RulesetCode nvarchar(80),RuleId nvarchar(80),Revision nvarchar(16),
 RuleKind nvarchar(20),TargetCode nvarchar(80),PropertyCode nvarchar(80),BaseValueJson nvarchar(4000),
 SelectedValueJson nvarchar(4000),SourceReference nvarchar(600),ApprovalReference nvarchar(600),
 ApprovedOn date,RecordDate date,LegacyRef nvarchar(160),ApprovalStatus nvarchar(20));
INSERT @Expected VALUES
(N'MentzerBECMI',N'HR-010',N'v1.0',N'HOUSE_RULE',N'HOSTILE_MONSTER_TACTICS',N'DEFAULT_ATTACK_MODE',N'{"source":"OWNER_DIRECTED_AI_TACTICAL_DOCTRINE_NOT_PRINTED_RULE"}',N'{"active_combat":true,"hostile":true,"alignment":"CHAOTIC","requires_source_supported_aggression":true,"default_mode":"ATTACK","when_out_of_reach":["ADVANCE","REPOSITION","SUPPORTED_ALTERNATIVE_ATTACK"],"stationary_hold":"SPECIFIC_TACTICAL_ADVANTAGE_OR_MECHANICAL_CONSTRAINT","higher_priority":["SOURCE_TACTICS","MORALE","SURRENDER","RETREAT","CONDITIONS"],"force_attack_or_move":false}',N'AIDM tactical house adjudication; not a printed Mentzer rule',N'Owner 17 Dec 2026; DES-004.3.10; explicit hostile aggressive chaotic monster attack mandate',N'20261217',N'20261217',N'HR-010',N'APPROVED');
BEGIN TRY
 BEGIN TRAN;
 DECLARE @Lock int;
 EXEC @Lock=sys.sp_getapplock @Resource=N'AIDM-DES-003.1-v1.0.0',@LockMode=N'Exclusive',@LockOwner=N'Transaction',@LockTimeout=5000;
 IF @Lock<0 THROW 57942,'Migration lock unavailable.',1;
 IF EXISTS(SELECT 1 FROM sys.triggers WHERE parent_id IN(OBJECT_ID(N'Rules.RuleDecision'),OBJECT_ID(N'Rules.RuleProfile'),OBJECT_ID(N'Rules.RuleProfileDecision')) AND is_disabled=0)
 THROW 57913,'Unexpected rules trigger.',1;
 IF NOT EXISTS(SELECT 1 FROM Rules.RuleProfile WITH(UPDLOCK,HOLDLOCK)
 WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile AND ProfileRevision=@Old
 AND BaseEditionCode=N'MENTZER_BASIC_1983' AND SourcePrecedenceCode=N'BASIC_DMRB_OVER_PM'
 AND DamageMode=N'VARIABLE_DAMAGE' AND SelectedCount=13 AND ApprovalStatus=N'APPROVED')
 THROW 57944,'Missing exact approved v1.2 profile.',1;
 IF EXISTS(SELECT RuleId,Revision FROM @Pins EXCEPT SELECT RuleId,Revision FROM Rules.RuleProfileDecision
 WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile AND ProfileRevision=@Old)
 OR EXISTS(SELECT RuleId,Revision FROM Rules.RuleProfileDecision WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile AND ProfileRevision=@Old EXCEPT SELECT RuleId,Revision FROM @Pins)
 THROW 57944,'Historical pins differ.',1;
 IF EXISTS(SELECT 1 FROM @Pins p WHERE NOT EXISTS(SELECT 1 FROM Rules.RuleDecision d
 WHERE d.RulesetCode=@Ruleset AND d.RuleId=p.RuleId AND d.Revision=p.Revision AND d.ApprovalStatus=N'APPROVED'))
 THROW 57944,'Missing approved selected decision.',1;
 IF EXISTS(SELECT RulesetCode,RuleId,Revision,RuleKind,TargetCode,PropertyCode,BaseValueJson,SelectedValueJson,
 SourceReference,ApprovalReference,ApprovedOn,RecordDate,LegacyRef,ApprovalStatus FROM Rules.RuleDecision WITH(UPDLOCK,HOLDLOCK)
 WHERE RulesetCode=@Ruleset AND (RuleId=N'HR-010' OR (TargetCode=N'HOSTILE_MONSTER_TACTICS' AND PropertyCode=N'DEFAULT_ATTACK_MODE'))
 EXCEPT SELECT * FROM @Expected)
 THROW 57949,'Existing decision ID or scope conflicts; review required.',1;
 DECLARE @D int=(SELECT COUNT(*) FROM Rules.RuleDecision),@P int=(SELECT COUNT(*) FROM Rules.RuleProfile),@S int=(SELECT COUNT(*) FROM Rules.RuleProfileDecision);
 INSERT Rules.RuleDecision(RulesetCode,RuleId,Revision,RuleKind,TargetCode,PropertyCode,BaseValueJson,
 SelectedValueJson,SourceReference,ApprovalReference,ApprovedOn,RecordDate,LegacyRef,ApprovalStatus)
 SELECT * FROM @Expected WHERE NOT EXISTS(SELECT 1 FROM Rules.RuleDecision WITH(UPDLOCK,HOLDLOCK)
 WHERE RulesetCode=@Ruleset AND RuleId=N'HR-010' AND Revision=N'v1.0');
 DECLARE @AddedDecision int=@@ROWCOUNT,@AddedProfile int=0,@AddedPins int=0;
 INSERT @Pins VALUES(N'HR-010',N'v1.0');
 IF EXISTS(SELECT 1 FROM Rules.RuleProfile WITH(UPDLOCK,HOLDLOCK) WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile AND ProfileRevision=@New)
 BEGIN
 IF NOT EXISTS(SELECT 1 FROM Rules.RuleProfile WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile AND ProfileRevision=@New
 AND BaseEditionCode=N'MENTZER_BASIC_1983' AND SourcePrecedenceCode=N'BASIC_DMRB_OVER_PM'
 AND DamageMode=N'VARIABLE_DAMAGE' AND SelectedCount=14 AND ApprovalReference=@Approval AND ApprovalStatus=N'APPROVED')
 THROW 57949,'Conflicting new profile.',1;
 END
 ELSE BEGIN
 INSERT Rules.RuleProfile(RulesetCode,ProfileCode,ProfileRevision,BaseEditionCode,SourcePrecedenceCode,DamageMode,SelectedCount,ApprovalReference,ApprovalStatus)
 VALUES(@Ruleset,@Profile,@New,N'MENTZER_BASIC_1983',N'BASIC_DMRB_OVER_PM',N'VARIABLE_DAMAGE',14,@Approval,N'APPROVED');
 SET @AddedProfile=@@ROWCOUNT;
 INSERT Rules.RuleProfileDecision(RulesetCode,ProfileCode,ProfileRevision,RuleId,Revision)
 SELECT @Ruleset,@Profile,@New,RuleId,Revision FROM @Pins;
 SET @AddedPins=@@ROWCOUNT;
 END;
 IF EXISTS(SELECT * FROM @Expected EXCEPT SELECT RulesetCode,RuleId,Revision,RuleKind,TargetCode,PropertyCode,BaseValueJson,
 SelectedValueJson,SourceReference,ApprovalReference,ApprovedOn,RecordDate,LegacyRef,ApprovalStatus FROM Rules.RuleDecision)
 OR EXISTS(SELECT RuleId,Revision FROM @Pins EXCEPT SELECT RuleId,Revision FROM Rules.RuleProfileDecision WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile AND ProfileRevision=@New)
 OR EXISTS(SELECT RuleId,Revision FROM Rules.RuleProfileDecision WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile AND ProfileRevision=@New EXCEPT SELECT RuleId,Revision FROM @Pins)
 OR (SELECT COUNT(*) FROM Rules.RuleDecision)<>@D+@AddedDecision OR (SELECT COUNT(*) FROM Rules.RuleProfile)<>@P+@AddedProfile
 OR (SELECT COUNT(*) FROM Rules.RuleProfileDecision)<>@S+@AddedPins
 THROW 57954,'Profile readback/preservation mismatch.',1;
 COMMIT;
 SELECT DB_NAME() TargetDb,@AddedDecision AddedDecisions,@AddedProfile AddedProfiles,@AddedPins AddedMemberships,SYSUTCDATETIME() ReceiptUtc;
 SELECT * FROM Rules.RuleDecision WHERE RulesetCode=@Ruleset AND RuleId=N'HR-010';
 SELECT * FROM Rules.RuleProfileDecision WHERE RulesetCode=@Ruleset AND ProfileCode=@Profile AND ProfileRevision IN(@Old,@New) ORDER BY ProfileRevision,RuleId;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK;
 THROW;
END CATCH;
