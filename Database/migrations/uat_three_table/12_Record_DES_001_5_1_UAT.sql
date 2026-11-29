/* BON independent PEQUOD Functional UAT receipt 29 Nov 2026. Append only; linked bat cases untouched. */
USE [DnD_Test];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
DECLARE @S nvarchar(128)=N'STORY:AIDM-DES-001.5.1', @Story nvarchar(80)=N'AIDM-DES-001.5.1';
DECLARE @SHA char(40)='36591313424f2fed5306fccb842bba0300f16f2b';
DECLARE @Run nvarchar(120)=N'DES-001.5.1-20261129-BON-PEQUOD-01';
DECLARE @T TABLE(Suffix nvarchar(2) PRIMARY KEY,Observed nvarchar(max),Notes nvarchar(max));
INSERT @T VALUES
(N'01',N'ML7 equality passes; quarter 3/12 fails on 8; endpoints no dice; replay exactly once.',N'First wound 3+4=7 at ML7; second 4+4=8 at HP3/12; two checks, endpoints no rolls.'),
(N'02',N'Standalone PC-only -2, simultaneous PC+monster -1, monster-only 0; engine verified DEAD seam and replay. DEAD supplied by trusted synthetic fixture, not auto-created by combat.',N'Raw 10 adjusted 8 PASS PC-only; 9 FAIL both; 10 FAIL monster-only. Actual engine bon-death 3+4=7 vs ML8 PASS; HP0 alone not death.'),
(N'03',N'1/4 below threshold; 2/4 unavailable includes ASLEEP; actual engine trusted sleep ledger with 2/3 threshold.',N'Four-member ML7 half check 4+4=8 FAIL; engine bon-sleep 4+5=9 vs ML8 FAIL.'),
(N'04',N'Danger MOCKED_FALSE, zero dice; quarter HP second check triggers; actual escaped retainer excluded from next targets.',N'Synthetic retainer HP3/12 ML7 4+4=8 FAIL; check number2; engine target exclusion.'),
(N'05',N'Engine failed group check; escape not death, HP unchanged for survivor, no action/replay or illegal withdrawal context.',N'Half group check 5+4=9 vs ML8 FAIL; withdrawal and escape, terminal victory, survivor HP3.'),
(N'06',N'Tied exchange committed before check; missing 2d6 pair safely pauses without fake morale; original 3v3 full deterministic victory without morale.',N'Tied commit before morale; missing die pauses, no fabricated result; baseline HP8/8/9, foes0, eight dice.');
BEGIN TRY
 BEGIN TRANSACTION;
 IF DB_NAME()<>N'DnD_Test' THROW 56971,'Wrong database.',1;
 IF (SELECT COUNT(*) FROM Test.UATTestCase WHERE ScenarioCode=@S AND TestRevision=1 AND LinkedStoryRef=@Story AND TestCaseCode IN(SELECT @Story+N'-UAT-'+Suffix FROM @T))<>6 THROW 56972,'Six seeded story definitions required.',1;
 IF EXISTS(SELECT 1 FROM @T t JOIN Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) ON e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run WHERE e.TestRevision<>1 OR ISNULL(e.SourceSha,'')<>@SHA OR e.ResultStatus<>N'Pass' OR ISNULL(e.ObservedText,N'')<>t.Observed OR e.ExecutionMode<>N'SYNTHETIC') THROW 56973,'Conflicting receipt; preserve history.',1;
 INSERT Test.UATTestExecution(ScenarioCode,TestCaseCode,TestRevision,RunGroupCode,TestedBy,EnvironmentName,SourceSha,ExecutionMode,ResultStatus,ObservedText,EvidenceRef,Notes)
 SELECT @S,@Story+N'-UAT-'+Suffix,1,@Run,N'BON',N'PEQUOD owner-operated independent fixed-dice harness',@SHA,N'SYNTHETIC',N'Pass',Observed,N'https://github.com/glade90/aidm/blob/894f48dda0f108191ee62f731a70064a4f2d9764/Database/migrations/uat_three_table/bon_des_001_5_1_uat.py',Notes+N' Owner BON_RECEIPT exact clean SHA; synthetic condition authority, no live SQL or LLM. ExecutedUtc is registration time. Bat-specific tests not executed.'
 FROM @T t WHERE NOT EXISTS(SELECT 1 FROM Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) WHERE e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=@Run);
 COMMIT TRANSACTION;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK TRANSACTION;
 THROW;
END CATCH;
SELECT c.TestCaseCode,e.ExecutionId,e.ResultStatus,e.SourceSha FROM Test.UATTestCase c OUTER APPLY(SELECT TOP(1) ExecutionId,ResultStatus,SourceSha FROM Test.UATTestExecution e WHERE e.ScenarioCode=c.ScenarioCode AND e.TestCaseCode=c.TestCaseCode AND e.TestRevision=c.TestRevision ORDER BY e.ExecutionId DESC)e WHERE c.ScenarioCode=@S AND c.TestRevision=1 ORDER BY c.SequenceNo;
GO
