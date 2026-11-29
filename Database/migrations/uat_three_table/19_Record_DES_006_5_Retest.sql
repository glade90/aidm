/* BON DES-006.5 targeted offline retest, 29 Nov 2026. Append only. */
USE [DnD_Test];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
DECLARE @S nvarchar(128)=N'STORY:AIDM-DES-006.5',@Story nvarchar(80)=N'AIDM-DES-006.5';
DECLARE @SHA char(40)='29efd6a7051c4da6f3afba9e26e273a6fe26843d';
DECLARE @Run nvarchar(120)=N'DES-006.5-20261129-BON-PEQUOD-OFFLINE-02';
DECLARE @T TABLE(Suffix nvarchar(2) PRIMARY KEY,Result nvarchar(20),Observed nvarchar(max),Evidence nvarchar(max),Notes nvarchar(max));
INSERT @T VALUES
(N'01',N'Pass',N'Orc2 verified hit on Evro HP8->7 at event23; POISONED applied seq24, visible in party_status at 10s, expired seq57 at 20s.',N'{"phase":"offline-retest","raw_harness_result":"Pass","receipt_file":"Pasted text(20261129-171752).txt","encounter_id":"enc-9b0987d4f6454fc4aae48ac56916ae62","clock_id":"clock-517d98dc3bbc4709ba4786a416b931aa","clock_deltas":[10,10],"transition_sequences":[11,24],"expiry_sequences":[29,57],"source_events":[10,23],"detail":"Orc2 verified hit on Evro HP8->7 at event23; POISONED applied seq24, visible in party_status at 10s, expired seq57 at 20s."}',N'Shared corrected HTTP battle; exactly two transitions and two expiries; fixed dice and HP checked; previous blocked rows retained.'),
(N'02',N'Pass',N'Alho verified hit on Orc1 HP6->5 at event10; ASLEEP applied seq11, skipped attack, expired seq29 at 10s, resumed attack round2.',N'{"phase":"offline-retest","raw_harness_result":"Pass","receipt_file":"Pasted text(20261129-171752).txt","encounter_id":"enc-9b0987d4f6454fc4aae48ac56916ae62","clock_id":"clock-517d98dc3bbc4709ba4786a416b931aa","clock_deltas":[10,10],"transition_sequences":[11,24],"expiry_sequences":[29,57],"source_events":[10,23],"detail":"Alho verified hit on Orc1 HP6->5 at event10; ASLEEP applied seq11, skipped attack, expired seq29 at 10s, resumed attack round2."}',N'Shared corrected HTTP battle; exactly two transitions and two expiries; fixed dice and HP checked; previous blocked rows retained.');
BEGIN TRY
 BEGIN TRANSACTION;
 IF DB_NAME()<>N'DnD_Test' THROW 57071,'Wrong database.',1;
 IF (SELECT COUNT(*) FROM Test.UATTestCase WHERE ScenarioCode=@S AND TestRevision=1 AND LinkedStoryRef=@Story AND TestCaseCode IN(@Story+N'-UAT-01',@Story+N'-UAT-02',@Story+N'-UAT-03',@Story+N'-UAT-04',@Story+N'-UAT-05',@Story+N'-UAT-06',@Story+N'-UAT-07',@Story+N'-UAT-08',@Story+N'-UAT-09'))<>9 THROW 57072,'Nine seeded story definitions required.',1;
 IF EXISTS(SELECT 1 FROM @T t JOIN Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) ON e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run WHERE e.TestRevision<>1 OR ISNULL(e.SourceSha,'')<>@SHA OR e.ResultStatus<>t.Result OR ISNULL(e.ObservedText,N'')<>t.Observed OR ISNULL(e.EvidenceJson,N'')<>t.Evidence OR e.ExecutionMode<>N'SYNTHETIC') THROW 57073,'Conflicting receipt; preserve evidence.',1;
 INSERT Test.UATTestExecution(ScenarioCode,TestCaseCode,TestRevision,RunGroupCode,TestedBy,EnvironmentName,SourceSha,ExecutionMode,ResultStatus,ObservedText,EvidenceRef,EvidenceJson,Notes)
 SELECT @S,@Story+N'-UAT-'+Suffix,1,@Run,N'BON',N'PEQUOD owner-operated independent offline verification',@SHA,N'SYNTHETIC',Result,Observed,N'https://github.com/glade90/aidm/blob/4a60c6969988c49c9e011e78eb2a37218de94323/Database/migrations/uat_three_table/bon_des_006_5_uat.py',Evidence,Notes+N' Owner BON_RECEIPT exact clean candidate. ExecutedUtc is registration time.'
 FROM @T t WHERE NOT EXISTS(SELECT 1 FROM Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) WHERE e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run);
 COMMIT TRANSACTION;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK TRANSACTION;
 THROW;
END CATCH;
SELECT c.TestCaseCode,e.ExecutionId,COALESCE(e.ResultStatus,N'NotRun') LatestResult,e.SourceSha FROM Test.UATTestCase c OUTER APPLY(SELECT TOP(1) ExecutionId,ResultStatus,SourceSha FROM Test.UATTestExecution e WHERE e.ScenarioCode=c.ScenarioCode AND e.TestCaseCode=c.TestCaseCode AND e.TestRevision=c.TestRevision ORDER BY e.ExecutionId DESC)e WHERE c.ScenarioCode=@S AND c.TestRevision=1 ORDER BY c.SequenceNo;
GO
