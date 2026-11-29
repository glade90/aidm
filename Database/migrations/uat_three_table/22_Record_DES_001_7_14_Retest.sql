/* BON corrected offline retest: owner-confirmed exit 0; original records retained. No live or approval claim. */
USE [DnD_Test];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
DECLARE @S nvarchar(128)=N'STORY:AIDM-DES-001.7.14',@Story nvarchar(80)=N'AIDM-DES-001.7.14';
DECLARE @SHA char(40)='61a697259bd6d5c0e6b701b23782e40985a1a76b';
DECLARE @Run nvarchar(120)=N'DES-001.7.14-20261129-BON-PEQUOD-OFFLINE-02';
DECLARE @T TABLE(Suffix nvarchar(2) PRIMARY KEY,Result nvarchar(20),Observed nvarchar(max),Evidence nvarchar(max),Notes nvarchar(max));
INSERT @T VALUES
(N'01',N'Blocked',N'224 printed cells and SQL seed match corrected offline lookup.',N'{"phase":"offline","raw_harness_result":"Pass","source_sha":"61a697259bd6d5c0e6b701b23782e40985a1a76b","confirmation":"owner exit code 0","local_log":"reports/bon-0714-retest.log","raw_log_uploaded":false}',N'Actual stored rows and approval pending.'),
(N'02',N'Blocked',N'Mock approved-only bootstrap and invalid data rejection passed.',N'{"phase":"offline","raw_harness_result":"Pass","source_sha":"61a697259bd6d5c0e6b701b23782e40985a1a76b","confirmation":"owner exit code 0","local_log":"reports/bon-0714-retest.log","raw_log_uploaded":false}',N'Actual dedicated reader and approved live bootstrap pending.'),
(N'03',N'Pass',N'Corrected harness passed representative HD forms, six starred forms across all 16 ACs, malformed stars and invalid AC rejection.',N'{"phase":"offline","raw_harness_result":"Pass","source_sha":"61a697259bd6d5c0e6b701b23782e40985a1a76b","confirmation":"owner exit code 0","local_log":"reports/bon-0714-retest.log","raw_log_uploaded":false}',N'Owner confirmed exit 0; full local log retained. Prior failed execution remains.'),
(N'04',N'Blocked',N'Deterministic chart lookup, effective AC, altered reference cell, starred attacks and unchanged actor HD notation passed offline.',N'{"phase":"offline","raw_harness_result":"Pass","source_sha":"61a697259bd6d5c0e6b701b23782e40985a1a76b","confirmation":"owner exit code 0","local_log":"reports/bon-0714-retest.log","raw_log_uploaded":false}',N'Actual approved live chart proof and combined modifier integration pending.'),
(N'05',N'Pass',N'Character AC0..9, deterministic 3v3 and HTTP bootstrap regression passed.',N'{"phase":"offline","raw_harness_result":"Pass","source_sha":"61a697259bd6d5c0e6b701b23782e40985a1a76b","confirmation":"owner exit code 0","local_log":"reports/bon-0714-retest.log","raw_log_uploaded":false}',N'Corrected candidate offline only; no combined main integration claim.');
BEGIN TRY
 BEGIN TRANSACTION;
 IF DB_NAME()<>N'DnD_Test' THROW 57071,'Wrong database.',1;
 IF (SELECT COUNT(*) FROM Test.UATTestCase WHERE ScenarioCode=@S AND TestRevision=1 AND LinkedStoryRef=@Story AND TestCaseCode IN(SELECT @Story+N'-UAT-'+Suffix FROM @T UNION ALL SELECT @Story+N'-UAT-06'))<>6 THROW 57072,'Six seeded story definitions required.',1;
 IF EXISTS(SELECT 1 FROM @T t JOIN Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) ON e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run WHERE e.TestRevision<>1 OR ISNULL(e.SourceSha,'')<>@SHA OR e.ResultStatus<>t.Result OR ISNULL(e.ObservedText,N'')<>t.Observed OR ISNULL(e.EvidenceJson,N'')<>t.Evidence OR e.ExecutionMode<>N'SYNTHETIC') THROW 57073,'Conflicting receipt; preserve evidence.',1;
 INSERT Test.UATTestExecution(ScenarioCode,TestCaseCode,TestRevision,RunGroupCode,TestedBy,EnvironmentName,SourceSha,ExecutionMode,ResultStatus,ObservedText,EvidenceRef,EvidenceJson,Notes)
 SELECT @S,@Story+N'-UAT-'+Suffix,1,@Run,N'BON',N'PEQUOD owner-operated independent offline verification',@SHA,N'SYNTHETIC',Result,Observed,N'https://github.com/glade90/aidm/blob/edfe1c7d40a418bdd7cace2d78e69fe88c2bd5d4/Database/migrations/uat_three_table/bon_des_001_7_14_verify.py',Evidence,Notes+N' Owner confirmed exit code 0; full local log not uploaded. ExecutedUtc is registration time.'
 FROM @T t WHERE NOT EXISTS(SELECT 1 FROM Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) WHERE e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run);
 COMMIT TRANSACTION;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK TRANSACTION;
 THROW;
END CATCH;
SELECT c.TestCaseCode,e.ExecutionId,COALESCE(e.ResultStatus,N'NotRun') LatestResult,e.SourceSha FROM Test.UATTestCase c OUTER APPLY(SELECT TOP(1) ExecutionId,ResultStatus,SourceSha FROM Test.UATTestExecution e WHERE e.ScenarioCode=c.ScenarioCode AND e.TestCaseCode=c.TestCaseCode AND e.TestRevision=c.TestRevision ORDER BY e.ExecutionId DESC)e WHERE c.ScenarioCode=@S AND c.TestRevision=1 ORDER BY c.SequenceNo;
GO
