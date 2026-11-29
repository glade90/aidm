/* BON 29 Nov 2026 - observed exact SHA offline verification. Append only.
   Partial offline successes in mixed cases are not final UAT passes.
   U06 not executed; no execution row manufactured. No source approval. */
USE [DnD_Test];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
DECLARE @S nvarchar(128)=N'STORY:AIDM-DES-001.7.14',@Story nvarchar(80)=N'AIDM-DES-001.7.14';
DECLARE @SHA char(40)='54b83c6cad75b1fccdc5516f3a3f5cf633ebb779';
DECLARE @Run nvarchar(120)=N'DES-001.7.14-20261129-BON-PEQUOD-OFFLINE-01';
DECLARE @T TABLE(Suffix nvarchar(2) PRIMARY KEY,Result nvarchar(20),Observed nvarchar(max),Evidence nvarchar(max),Notes nvarchar(max));
INSERT @T VALUES
(N'01',N'Blocked',N'224 independent printed values, SQL seed labels and TEST_ONLY lookup match. Live source verification remains separate.',N'{"phase":"offline","raw_harness_result":"Pass","source_sha":"54b83c6cad75b1fccdc5516f3a3f5cf633ebb779"}',N'Offline portion passed; actual stored rows and owner source approval not verified.'),
(N'02',N'Blocked',N'Mock bootstrap rejects malformed, duplicate, incomplete, extra, inactive, unapproved, wrong version and unavailable chart; live proof pending.',N'{"phase":"offline","raw_harness_result":"Pass","source_sha":"54b83c6cad75b1fccdc5516f3a3f5cf633ebb779"}',N'Offline portion passed; dedicated reader and approved live bootstrap pending.'),
(N'03',N'Fail',N'Printed special-ability notation not normalized: 2*: rejected, 3+1*: rejected, 2**: rejected, 1/2*: rejected',N'{"phase":"offline","raw_harness_result":"Fail","source_sha":"54b83c6cad75b1fccdc5516f3a3f5cf633ebb779"}',N'27 other expressions, both AC endpoints and invalid cases passed. Source p24: stars indicate special ability/XP. Existing raw catalogue HD forwarded to lookup; DAVOS remediation required.'),
(N'04',N'Blocked',N'Actual melee threshold follows HD and effective AC, independent of identity; changed mock cell proves reference lookup. No model call.',N'{"phase":"offline","raw_harness_result":"Pass","source_sha":"54b83c6cad75b1fccdc5516f3a3f5cf633ebb779"}',N'Offline portion passed: AC2 HD1-1 needs17 miss on16; HD1+1 and 2 need16 hit; HD1/2 AC9 needs10; HD17+1 AC-6 needs12; changed mock HD2 AC2 needs18 miss on16. Live chart proof pending.'),
(N'05',N'Pass',N'Character AC0..9 unchanged, canonical 3v3 victory, app starts on one mock bootstrap read; invalid live injection rejected; no B1 activation.',N'{"phase":"offline","raw_harness_result":"Pass","source_sha":"54b83c6cad75b1fccdc5516f3a3f5cf633ebb779"}',N'Default fixture options empty; no combined unmerged COSTA feature integration inferred.');
BEGIN TRY
 BEGIN TRANSACTION;
 IF DB_NAME()<>N'DnD_Test' THROW 57071,'Wrong database.',1;
 IF (SELECT COUNT(*) FROM Test.UATTestCase WHERE ScenarioCode=@S AND TestRevision=1 AND LinkedStoryRef=@Story AND TestCaseCode IN(SELECT @Story+N'-UAT-'+Suffix FROM @T UNION ALL SELECT @Story+N'-UAT-06'))<>6 THROW 57072,'Six seeded story definitions required.',1;
 IF EXISTS(SELECT 1 FROM @T t JOIN Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) ON e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run WHERE e.TestRevision<>1 OR ISNULL(e.SourceSha,'')<>@SHA OR e.ResultStatus<>t.Result OR ISNULL(e.ObservedText,N'')<>t.Observed OR ISNULL(e.EvidenceJson,N'')<>t.Evidence OR e.ExecutionMode<>N'SYNTHETIC') THROW 57073,'Conflicting receipt; preserve evidence.',1;
 INSERT Test.UATTestExecution(ScenarioCode,TestCaseCode,TestRevision,RunGroupCode,TestedBy,EnvironmentName,SourceSha,ExecutionMode,ResultStatus,ObservedText,EvidenceRef,EvidenceJson,Notes)
 SELECT @S,@Story+N'-UAT-'+Suffix,1,@Run,N'BON',N'PEQUOD owner-operated independent offline verification',@SHA,N'SYNTHETIC',Result,Observed,N'https://github.com/glade90/aidm/blob/900b6c1a86b61d5f92cffbbb963eaf6b5d7c8781/Database/migrations/uat_three_table/bon_des_001_7_14_verify.py',Evidence,Notes+N' Owner BON_RECEIPT exact clean candidate. ExecutedUtc is registration time.'
 FROM @T t WHERE NOT EXISTS(SELECT 1 FROM Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) WHERE e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run);
 COMMIT TRANSACTION;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK TRANSACTION;
 THROW;
END CATCH;
SELECT c.TestCaseCode,e.ExecutionId,COALESCE(e.ResultStatus,N'NotRun') LatestResult,e.SourceSha FROM Test.UATTestCase c OUTER APPLY(SELECT TOP(1) ExecutionId,ResultStatus,SourceSha FROM Test.UATTestExecution e WHERE e.ScenarioCode=c.ScenarioCode AND e.TestCaseCode=c.TestCaseCode AND e.TestRevision=c.TestRevision ORDER BY e.ExecutionId DESC)e WHERE c.ScenarioCode=@S AND c.TestRevision=1 ORDER BY c.SequenceNo;
GO
