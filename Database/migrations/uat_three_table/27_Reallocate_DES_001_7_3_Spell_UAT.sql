/* BON scope correction, owner approved 30 Nov 2026.
   Execute after 26_Register_DES_001_7_3_UAT.sql. No delete/overwrite of execution history.
   U06 rev2 = golden regression only. Spell integration belongs to DES-001.4.2.
*/
USE [DnD_Test];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
DECLARE @S nvarchar(128)=N'STORY:AIDM-DES-001.7.3',@C nvarchar(80)=N'AIDM-DES-001.7.3-UAT-06',@Story nvarchar(80)=N'AIDM-DES-001.7.3';
DECLARE @SpellS nvarchar(128)=N'STORY:AIDM-DES-001.4.2',@SpellStory nvarchar(80)=N'AIDM-DES-001.4.2',@SpellC nvarchar(80)=N'AIDM-DES-001.4.2-UAT-SAVE-INTEGRATION';
DECLARE @Sha char(40)='c3885446d6bad769f0f1b6e8ab435a41c6dbee53',@Run nvarchar(120)=N'DES-001.7.3-20261130-BON-SCOPE-CORRECTION';
DECLARE @Given nvarchar(max)=N'Canonical synthetic 3v3, fixed dice, exact corrected resolver candidate.';
DECLARE @When nvarchar(max)=N'Execute original golden melee combat regression through terminal victory.';
DECLARE @Expected nvarchar(max)=N'Party victory, correct dice consumption, no regression from shared resolver.';
DECLARE @Observed nvarchar(max)=N'Owner-confirmed offline harness exit0; U06 golden 3v3 returned party victory with exactly eight consumed dice. Actual spell integration reallocated by owner to DES-001.4.2.';
DECLARE @Evidence nvarchar(max)=N'{"offline_exit":0,"log":"reports/bon-0713-retest.log","confirmation":"owner exit code and explicit scope correction","raw_log_uploaded":false,"harness":"f8b5178d34911dfeb2a26410d64cc76f5cde36b4","supersedes_revision":1,"transferred_to":"AIDM-DES-001.4.2"}';
DECLARE @SG nvarchar(max)=N'Existing Ralt U01 Charm Person, U02 Light, U06 Sleep suites. Shared resolver approved generic contract; actual spell runtime required.';
DECLARE @SW nvarchar(max)=N'Within existing suites, verify Charm Person and targeted Light use correct target/profile/category and source, fixed success/failure save receipts and resulting effects; Sleep requests no saving throw and consumes no saving die. Reuse suite execution evidence, do not repeat cases.';
DECLARE @SE nvarchar(max)=N'Actual spell invocation and effects follow approved spell requirements; shared resolver used for applicable saves; no save for Sleep. Prospective interface tests are not runtime UAT.';
BEGIN TRY
 BEGIN TRANSACTION;
 IF DB_NAME()<>N'DnD_Test' THROW 57180,'Wrong database.',1;
 IF NOT EXISTS(SELECT 1 FROM Test.UATTestCase WITH(UPDLOCK,HOLDLOCK) WHERE ScenarioCode=@S AND TestCaseCode=@C AND TestRevision=1 AND LinkedStoryRef=@Story AND SpecificationStatus IN(N'Specified',N'Superseded')) THROW 57181,'Original U06 definition missing or unexpected.',1;
 IF NOT EXISTS(SELECT 1 FROM Test.UATTestExecution WHERE ScenarioCode=@S AND TestCaseCode=@C AND TestRevision=1 AND SourceSha=@Sha AND RunGroupCode=N'DES-001.7.3-20261130-BON-RETEST' AND ResultStatus=N'Blocked') THROW 57182,'Original partial U06 receipt required.',1;
 IF (SELECT COUNT(*) FROM Test.UATTestCase c CROSS APPLY(SELECT TOP(1) e.ResultStatus,e.SourceSha FROM Test.UATTestExecution e WHERE e.ScenarioCode=c.ScenarioCode AND e.TestCaseCode=c.TestCaseCode AND e.TestRevision=c.TestRevision ORDER BY e.ExecutionId DESC) r WHERE c.ScenarioCode=@S AND c.TestRevision=1 AND c.TestCaseCode<>@C AND r.ResultStatus=N'Pass' AND r.SourceSha=@Sha)<>6 THROW 57183,'Six other passing cases required.',1;
 IF EXISTS(SELECT 1 FROM Test.UATTestCase WHERE ScenarioCode=@S AND TestCaseCode=@C AND TestRevision>2) THROW 57184,'Unexpected newer U06 revision.',1;
 IF EXISTS(SELECT 1 FROM Test.UATTestCase WHERE ScenarioCode=@S AND TestCaseCode=@C AND TestRevision=2 AND (TestName<>N'Golden combat regression' OR GivenText<>@Given OR ISNULL(WhenText,N'')<>@When OR ExpectedText<>@Expected OR ISNULL(LinkedStoryRef,N'')<>@Story OR ISNULL(FixtureMode,N'')<>N'SYNTHETIC')) THROW 57185,'Conflicting revised case.',1;
 IF NOT EXISTS(SELECT 1 FROM Test.UATTestCase WHERE ScenarioCode=@S AND TestCaseCode=@C AND TestRevision=2)
 INSERT Test.UATTestCase(ScenarioCode,TestCaseCode,TestRevision,LinkedStoryRef,SequenceNo,TestName,TestArea,GivenText,WhenText,ExpectedText,FixtureMode,SpecificationStatus,ReadyForExecution,Notes)
 VALUES(@S,@C,2,@Story,6,N'Golden combat regression',N'Regression',@Given,@When,@Expected,N'SYNTHETIC',N'Specified',0,N'Owner scope correction: spell-specific integration transferred to DES-001.4.2.');
 UPDATE Test.UATTestCase SET SpecificationStatus=N'Superseded',ReadyForExecution=0,UpdatedUtc=SYSUTCDATETIME() WHERE ScenarioCode=@S AND TestCaseCode=@C AND TestRevision=1 AND SpecificationStatus<>N'Superseded';
 IF EXISTS(SELECT 1 FROM Test.UATTestExecution WHERE ScenarioCode=@S AND TestCaseCode=@C AND TestRevision=2 AND RunGroupCode=@Run AND (ResultStatus<>N'Pass' OR ISNULL(SourceSha,'')<>@Sha OR ISNULL(ObservedText,N'')<>@Observed OR ISNULL(EvidenceJson,N'')<>@Evidence OR ExecutionMode<>N'SYNTHETIC')) THROW 57186,'Conflicting revised receipt.',1;
 IF NOT EXISTS(SELECT 1 FROM Test.UATTestExecution WHERE ScenarioCode=@S AND TestCaseCode=@C AND TestRevision=2 AND RunGroupCode=@Run)
 INSERT Test.UATTestExecution(ScenarioCode,TestCaseCode,TestRevision,RunGroupCode,TestedBy,EnvironmentName,SourceSha,ExecutionMode,ResultStatus,ObservedText,EvidenceRef,EvidenceJson,Notes)
 VALUES(@S,@C,2,@Run,N'BON',N'PEQUOD owner-run independent harness',@Sha,N'SYNTHETIC',N'Pass',@Observed,N'https://github.com/glade90/aidm/blob/f8b5178d34911dfeb2a26410d64cc76f5cde36b4/Database/migrations/uat_three_table/bon_des_001_7_3_verify.py',@Evidence,N'Existing verified offline result, not a new run. ExecutedUtc is registration time.');
 IF EXISTS(SELECT 1 FROM Test.UATTestScenario WITH(UPDLOCK,HOLDLOCK) WHERE ScenarioCode=@SpellS AND ScenarioKind<>N'STORY') THROW 57187,'Conflicting spell scenario.',1;
 IF NOT EXISTS(SELECT 1 FROM Test.UATTestScenario WHERE ScenarioCode=@SpellS)
 INSERT Test.UATTestScenario(ScenarioCode,ScenarioName,ScenarioKind,FixtureRevision,SpecificationStatus,ReadyForExecution,OriginReference,Notes)
 VALUES(@SpellS,N'DES-001.4.2 six first-level Magic-User spells',N'STORY',1,N'Specified',0,N'Airtable DES-001.4.2 existing six Ralt suites; owner scope reallocation 30 Nov 2026',N'Transferred saving throw integration coverage; remaining spell suite definitions to be registered by BON at UAT planning.');
 IF EXISTS(SELECT 1 FROM Test.UATTestCase WHERE TestCaseCode=@SpellC AND (ScenarioCode<>@SpellS OR TestRevision<>1 OR ISNULL(LinkedStoryRef,N'')<>@SpellStory OR GivenText<>@SG OR ISNULL(WhenText,N'')<>@SW OR ExpectedText<>@SE)) THROW 57188,'Conflicting transferred definition.',1;
 IF NOT EXISTS(SELECT 1 FROM Test.UATTestCase WHERE ScenarioCode=@SpellS AND TestCaseCode=@SpellC AND TestRevision=1)
 INSERT Test.UATTestCase(ScenarioCode,TestCaseCode,TestRevision,LinkedStoryRef,SequenceNo,TestName,TestArea,GivenText,WhenText,ExpectedText,FixtureMode,SpecificationStatus,ReadyForExecution,Notes)
 VALUES(@SpellS,@SpellC,1,@SpellStory,7,N'Shared save integration coverage in existing spell suites',N'Integration',@SG,@SW,@SE,N'MIXED',N'Specified',0,N'Transferred from DES-001.7.3 U06 revision1. Cross-suite evidence mapping only; not a seventh spell or separate redundant execution. Actual runtime NotRun.');
 IF (SELECT COUNT(*) FROM Test.UATTestCase c CROSS APPLY(SELECT TOP(1) ResultStatus,SourceSha FROM Test.UATTestExecution e WHERE e.ScenarioCode=c.ScenarioCode AND e.TestCaseCode=c.TestCaseCode AND e.TestRevision=c.TestRevision ORDER BY e.ExecutionId DESC)e WHERE c.ScenarioCode=@S AND c.SpecificationStatus<>N'Superseded' AND e.ResultStatus=N'Pass' AND e.SourceSha=@Sha)<>7 THROW 57189,'Expected seven current passing cases.',1;
 COMMIT TRANSACTION;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK TRANSACTION;
 THROW;
END CATCH;
SELECT c.TestCaseCode,c.TestRevision,c.SpecificationStatus,COALESCE(e.ResultStatus,N'NotRun') LatestResult,e.SourceSha FROM Test.UATTestCase c OUTER APPLY(SELECT TOP(1) ResultStatus,SourceSha FROM Test.UATTestExecution e WHERE e.ScenarioCode=c.ScenarioCode AND e.TestCaseCode=c.TestCaseCode AND e.TestRevision=c.TestRevision ORDER BY e.ExecutionId DESC)e WHERE (c.ScenarioCode=@S AND c.SpecificationStatus<>N'Superseded') OR (c.ScenarioCode=@SpellS AND c.TestCaseCode=@SpellC) ORDER BY c.ScenarioCode,c.SequenceNo;
GO
