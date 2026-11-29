/* BON actual reader phases and owner approval; append-only final evidence.
   Owner confirmed both reader phases exit 0; raw logs retained locally, not uploaded.
   Run 16,17,22 first (idempotent); no Rules writes, no branch merge. */
USE [DnD_Test];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
DECLARE @S nvarchar(128)=N'STORY:AIDM-DES-001.7.14',@Story nvarchar(80)=N'AIDM-DES-001.7.14';
DECLARE @SHA char(40)='61a697259bd6d5c0e6b701b23782e40985a1a76b';
DECLARE @Run nvarchar(120)=N'DES-001.7.14-20261129-BON-PEQUOD-LIVE-01';
DECLARE @Evidence nvarchar(max)=N'{"source_sha":"61a697259bd6d5c0e6b701b23782e40985a1a76b","reader":"PEQUOD\\AIDM_Reader","preapproval_exit":0,"approval_exit":0,"approved_exit":0,"confirmation":"owner supplied exit codes","chart_version":"2026-11-29","ruleset":"MentzerBECMI","cells":224,"approval_script_sha":"8889c0dd3d975279800da935f3288f9b3b9e01ff","local_logs":["bon-0714-preapproval.log","bon-0714-approved.log"],"raw_logs_uploaded":false}';
DECLARE @T TABLE(Suffix nvarchar(2) PRIMARY KEY,Observed nvarchar(max),Notes nvarchar(max));
INSERT @T VALUES
(N'01',N'Independent offline literal chart and actual live 224 cells/labels match, 14 bands and 16 ACs. Owner executed guarded approval with corrected May 1983 DMRB p49 provenance; approved-phase reader comparison passed.',N'Original approval attempt Msg1934 rolled back; rerun with -I succeeded. No numeric changes.'),
(N'02',N'Actual Windows and SQL reader identities matched; nonadmin/non-owner; SELECT allowed, INSERT/UPDATE/DELETE/ALTER/CONTROL denied on chart. Inactive source refused, approved exact version loaded once; no SQL during combat, wrong version rejected. Offline malformed-provider tests passed.',N'Both live phases used staged protected Runtime-61a6972; Python -I -B.'),
(N'04',N'Approved live chart drives actual deterministic melee thresholds and HP/dice: HD1-1, HD1+1, HD2, fraction, high HD and starred notation. Effective AC and chart journal provenance verified. Changed mock cell proves lookup; no LLM or subsequent SQL.',N'Independent harness ran exact corrected candidate, not later combined branch.'),
(N'06',N'Independent verification and explicit owner chart approval evidenced; corrected offline and both actual reader phases passed. Prior failures retained; all five substantive case receipts verified in this transaction. Ready for ALEK technical acceptance review, not merged.',N'Developer corrected CI 46283732430 succeeded; later combined integration CI 46294304107 succeeded on c2dff21588880807bee6db7074286105f7de7d30, not independent live candidate. Reconcile original seed provenance and isolate accepted scope before merge. No B1 activation inferred.');
BEGIN TRY
 BEGIN TRANSACTION;
 IF DB_NAME()<>N'DnD_Test' THROW 57071,'Wrong database.',1;
 IF (SELECT COUNT(*) FROM Test.UATTestCase WHERE ScenarioCode=@S AND TestRevision=1 AND LinkedStoryRef=@Story AND TestCaseCode IN(SELECT @Story+N'-UAT-'+Suffix FROM @T UNION ALL SELECT @Story+N'-UAT-03' UNION ALL SELECT @Story+N'-UAT-05'))<>6 THROW 57072,'Six seeded definitions required.',1;
 IF EXISTS(SELECT 1 FROM @T t JOIN Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) ON e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run WHERE e.TestRevision<>1 OR ISNULL(e.SourceSha,'')<>@SHA OR e.ResultStatus<>N'Pass' OR ISNULL(e.ObservedText,N'')<>t.Observed OR ISNULL(e.EvidenceJson,N'')<>@Evidence OR e.ExecutionMode<>N'MIXED') THROW 57073,'Conflicting receipt; preserve evidence.',1;
 INSERT Test.UATTestExecution(ScenarioCode,TestCaseCode,TestRevision,RunGroupCode,TestedBy,EnvironmentName,SourceSha,ExecutionMode,ResultStatus,ObservedText,EvidenceRef,EvidenceJson,Notes)
 SELECT @S,@Story+N'-UAT-'+Suffix,1,@Run,N'BON',N'PEQUOD dedicated reader and owner approval',@SHA,N'MIXED',N'Pass',Observed,N'https://github.com/glade90/aidm/blob/edfe1c7d40a418bdd7cace2d78e69fe88c2bd5d4/Database/migrations/uat_three_table/bon_des_001_7_14_verify.py',@Evidence,Notes+N' Owner confirmed exit 0; full logs not uploaded. ExecutedUtc is registration time.'
 FROM @T t WHERE Suffix<>N'06' AND NOT EXISTS(SELECT 1 FROM Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) WHERE e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run);
 IF (SELECT COUNT(*) FROM Test.UATTestCase c CROSS APPLY(SELECT TOP(1) ResultStatus,SourceSha FROM Test.UATTestExecution e WHERE e.ScenarioCode=c.ScenarioCode AND e.TestCaseCode=c.TestCaseCode AND e.TestRevision=c.TestRevision ORDER BY ExecutionId DESC)e WHERE c.ScenarioCode=@S AND c.TestRevision=1 AND c.TestCaseCode<>@Story+N'-UAT-06' AND e.ResultStatus=N'Pass' AND e.SourceSha=@SHA)<>5 THROW 57074,'Five substantive corrected-candidate passes required before governance receipt.',1;
 INSERT Test.UATTestExecution(ScenarioCode,TestCaseCode,TestRevision,RunGroupCode,TestedBy,EnvironmentName,SourceSha,ExecutionMode,ResultStatus,ObservedText,EvidenceRef,EvidenceJson,Notes)
 SELECT @S,@Story+N'-UAT-'+Suffix,1,@Run,N'BON',N'PEQUOD dedicated reader and owner approval',@SHA,N'MIXED',N'Pass',Observed,N'https://github.com/glade90/aidm/blob/edfe1c7d40a418bdd7cace2d78e69fe88c2bd5d4/Database/migrations/uat_three_table/bon_des_001_7_14_verify.py',@Evidence,Notes+N' Owner confirmed exit 0; full logs not uploaded. ExecutedUtc is registration time.'
 FROM @T t WHERE Suffix=N'06' AND NOT EXISTS(SELECT 1 FROM Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) WHERE e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run);
 COMMIT TRANSACTION;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK TRANSACTION;
 THROW;
END CATCH;
SELECT c.TestCaseCode,e.ExecutionId,COALESCE(e.ResultStatus,N'NotRun') LatestResult,e.SourceSha FROM Test.UATTestCase c OUTER APPLY(SELECT TOP(1) ExecutionId,ResultStatus,SourceSha FROM Test.UATTestExecution e WHERE e.ScenarioCode=c.ScenarioCode AND e.TestCaseCode=c.TestCaseCode AND e.TestRevision=c.TestRevision ORDER BY e.ExecutionId DESC)e WHERE c.ScenarioCode=@S AND c.TestRevision=1 ORDER BY c.SequenceNo;
GO
