/* BON independent owner-confirmed offline/live receipts; no actual spell integration pass. */
USE [DnD_Test];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
SET QUOTED_IDENTIFIER ON;
DECLARE @S nvarchar(128)=N'STORY:AIDM-DES-001.7.3',@Story nvarchar(80)=N'AIDM-DES-001.7.3';
DECLARE @Name nvarchar(200)=N'DES-001.7.3 independent saving throw verification';
DECLARE @Origin nvarchar(500)=N'Airtable U01-U07; Mentzer Basic DMRB p49; RI-001 v1.0; PR38';
DECLARE @T TABLE(Suffix nvarchar(2) PRIMARY KEY,Name nvarchar(180),Mode nvarchar(20),Area nvarchar(60),GivenText nvarchar(max),WhenText nvarchar(max),ExpectedText nvarchar(max));
INSERT @T VALUES
(N'01',N'Source thresholds and signed boundary rolls',N'SYNTHETIC',N'Rules fidelity',N'Mentzer Basic DMRB p49; RI-001; fixed d20 and reviewed aliases.',N'Compare all printed supported class/level/category combinations; resolve boundary saves including NM spells 17/18 and signed modifiers.',N'Source-correct thresholds, success/failure and RI-001 provenance; no extra roll.'),
(N'02',N'Combat Agent actor and conditional modifiers',N'MIXED',N'Agent interpretation',N'Synthetic Alho exposure; Evro unaffected; protected/vulnerable/neutral guidance.',N'Execute scripted and configured live model decisions with fixed d20.',N'Correct actor/profile/category/source and +2/-2/0 adjustments; deterministic outcomes.'),
(N'03',N'Current facts and re-evaluation',N'MIXED',N'State context',N'Distinct exposure events and changing ward state.',N'Resolve each event and replay; attempt conflicting replay.',N'Current facts and version; no stale adjustment or repeated provider call/die.'),
(N'04',N'Receipt and journal authority',N'MIXED',N'Audit',N'Fixed dice, current context, approved rule guidance.',N'Check exact receipt, raw face, threshold, modifier, total, outcome, correlation and journal.',N'All values match, no HP/state mutation, replay idempotent.'),
(N'05',N'Invalid and uncertain input',N'SYNTHETIC',N'Fail closed',N'Unsupported profiles, invalid category/actor/source/modifiers and NEEDS_RULING.',N'Invoke independently scripted invalid decisions, replay uncertain request.',N'Reject without dice or result, no repeated invocation.'),
(N'06',N'Spell compatibility and golden regression',N'MIXED',N'Integration',N'Prospective Charm Person, targeted Light, Sleep; canonical 3v3; actual spell runtime DES-001.4.2.',N'Exercise prospective save decisions and golden combat; verify actual spell call sites once implemented.',N'Correct prospective decisions and golden regression; actual spell integration required unless explicitly deferred.'),
(N'07',N'Standalone noncombat tool',N'SYNTHETIC',N'Architecture',N'Fresh process importing shared tool before combat; synthetic noncombat trap.',N'Import and resolve independently; replay and conflicting request.',N'Standalone import and resolution succeed; exact receipt and one die; conflicting replay refused.');
BEGIN TRY
 BEGIN TRANSACTION;
 IF DB_NAME()<>N'DnD_Test' OR OBJECT_ID(N'Test.UATTestScenario',N'U') IS NULL OR OBJECT_ID(N'Test.UATTestCase',N'U') IS NULL OR OBJECT_ID(N'Test.UATTestExecution',N'U') IS NULL THROW 57161,'Existing three-table registry required.',1;
 IF EXISTS(SELECT 1 FROM Test.UATTestCase WITH(UPDLOCK,HOLDLOCK) WHERE LinkedStoryRef=@Story AND (ScenarioCode=@S OR TestCaseCode LIKE @Story+N'-UAT-%') AND (ScenarioCode<>@S OR TestRevision<>1 OR TestCaseCode NOT IN(SELECT @Story+N'-UAT-'+Suffix FROM @T))) THROW 57162,'Existing story cases require reconciliation.',1;
 IF EXISTS(SELECT 1 FROM Test.UATTestScenario WITH(UPDLOCK,HOLDLOCK) WHERE ScenarioCode=@S AND (ScenarioKind<>N'STORY' OR FixtureRevision<>1 OR ScenarioName<>@Name OR ISNULL(OriginReference,N'')<>@Origin)) THROW 57163,'Conflicting scenario definition.',1;
 IF NOT EXISTS(SELECT 1 FROM Test.UATTestScenario WITH(UPDLOCK,HOLDLOCK) WHERE ScenarioCode=@S)
 INSERT Test.UATTestScenario(ScenarioCode,ScenarioName,ScenarioKind,FixtureRevision,SpecificationStatus,ReadyForExecution,OriginReference,Notes)
 VALUES(@S,@Name,N'STORY',1,N'Specified',0,@Origin,N'Seven BON cases; U06 includes actual spell integration, not yet available. Preserve original import failure.');
 IF EXISTS(SELECT 1 FROM Test.UATTestCase WITH(UPDLOCK,HOLDLOCK) WHERE ScenarioCode=@S AND (TestRevision<>1 OR TestCaseCode NOT IN(SELECT @Story+N'-UAT-'+Suffix FROM @T))) THROW 57164,'Existing scenario cases require reconciliation.',1;
 IF EXISTS(SELECT 1 FROM @T t JOIN Test.UATTestCase c WITH(UPDLOCK,HOLDLOCK) ON c.ScenarioCode=@S AND c.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND c.TestRevision=1 WHERE c.TestName<>t.Name OR c.GivenText<>t.GivenText OR ISNULL(c.WhenText,N'')<>t.WhenText OR c.ExpectedText<>t.ExpectedText OR ISNULL(c.LinkedStoryRef,N'')<>@Story OR ISNULL(c.FixtureMode,N'')<>t.Mode OR ISNULL(c.TestArea,N'')<>t.Area OR c.SequenceNo<>CONVERT(int,t.Suffix)) THROW 57165,'Existing revision differs; preserve existing evidence and reconcile.',1;
 INSERT Test.UATTestCase(ScenarioCode,TestCaseCode,TestRevision,LinkedStoryRef,SequenceNo,TestName,TestArea,GivenText,WhenText,ExpectedText,FixtureMode,SpecificationStatus,ReadyForExecution)
 SELECT @S,@Story+N'-UAT-'+t.Suffix,1,@Story,CONVERT(int,t.Suffix),t.Name,t.Area,t.GivenText,t.WhenText,t.ExpectedText,t.Mode,N'Specified',0
 FROM @T t WHERE NOT EXISTS(SELECT 1 FROM Test.UATTestCase c WITH(UPDLOCK,HOLDLOCK) WHERE c.ScenarioCode=@S AND c.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND c.TestRevision=1);
 IF (SELECT COUNT(*) FROM Test.UATTestCase WHERE ScenarioCode=@S AND TestRevision=1)<>7 THROW 57166,'Expected exactly seven definitions.',1;

 DECLARE @E TABLE(Suffix nvarchar(2),RunCode nvarchar(120),Sha char(40),Mode nvarchar(20),Status nvarchar(20),Observed nvarchar(max),Evidence nvarchar(max),Defect nvarchar(120),PRIMARY KEY(Suffix,RunCode));
 DECLARE @Old char(40)='9a810535374030ca5749c2497b69535b0781086c',@New char(40)='c3885446d6bad769f0f1b6e8ab435a41c6dbee53';
 DECLARE @Fail nvarchar(max)=N'{"exit":1,"log":"reports/bon-0713-offline.log","confirmation":"owner supplied traceback","harness":"54fb130bb2160ff886cad8a72b3a030cd921e253"}';
 DECLARE @Offline nvarchar(max)=N'{"exit":0,"log":"reports/bon-0713-retest.log","confirmation":"owner exit code","raw_log_uploaded":false,"harness":"f8b5178d34911dfeb2a26410d64cc76f5cde36b4"}';
 DECLARE @Mixed nvarchar(max)=N'{"offline_exit":0,"live_exit":0,"live_requests":6,"logs":["reports/bon-0713-retest.log","reports/bon-0713-live.log"],"confirmation":"owner exit codes","raw_logs_uploaded":false,"harness":"f8b5178d34911dfeb2a26410d64cc76f5cde36b4","actual_spell_integration":false}';
 INSERT @E VALUES
 (N'07',N'DES-001.7.3-20261129-BON-IMPORT-01',@Old,N'SYNTHETIC',N'Fail',N'Fresh import aidm.saving_throws failed with circular dependency through combat package and engine; U01-U06 not executed.',@Fail,N'DES-001.7.3-U07-CIRCULAR-IMPORT'),
 (N'01',N'DES-001.7.3-20261130-BON-RETEST',@New,N'SYNTHETIC',N'Pass',N'All reviewed class-level/category thresholds and aliases, boundaries, NM spells target18 with RI-001 references, signed adjustments and replay passed.',@Offline,NULL),
 (N'02',N'DES-001.7.3-20261130-BON-RETEST',@New,N'MIXED',N'Pass',N'Offline and real model selected Alho, poison category, correct source and +2/-2/0 modifiers; fixed raw10/13/12 yielded success/failure/success.',@Mixed,NULL),
 (N'03',N'DES-001.7.3-20261130-BON-RETEST',@New,N'MIXED',N'Pass',N'Current protected/vulnerable/neutral context and version verified; same-request replay and conflicting replay checked.',@Mixed,NULL),
 (N'04',N'DES-001.7.3-20261130-BON-RETEST',@New,N'MIXED',N'Pass',N'Exact receipt, source/profile, selected die, raw roll, total, result and journal verified; no HP/version mutation; no repeat die.',@Mixed,NULL),
 (N'05',N'DES-001.7.3-20261130-BON-RETEST',@New,N'SYNTHETIC',N'Pass',N'Invalid profile/category/target/source/modifiers and NEEDS_RULING rejected without dice or duplicate invocation.',@Offline,NULL),
 (N'06',N'DES-001.7.3-20261130-BON-RETEST',@New,N'MIXED',N'Blocked',N'Prospective Charm Person and targeted Light saves, Sleep NO_SAVE and offline golden 3v3 passed. Actual Charm/Light call-site integration blocked by unimplemented DES-001.4.2; requires explicit scope disposition.',@Mixed,NULL),
 (N'07',N'DES-001.7.3-20261130-BON-RETEST',@New,N'SYNTHETIC',N'Pass',N'Original independent import order retained; shared standalone tool resolved noncombat trap, exact receipt, one roll, replay and conflict rejection.',@Offline,NULL);
 IF EXISTS(SELECT 1 FROM @E t JOIN Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) ON e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=t.RunCode WHERE e.TestRevision<>1 OR ISNULL(e.SourceSha,'')<>t.Sha OR e.ResultStatus<>t.Status OR ISNULL(e.ObservedText,N'')<>t.Observed OR ISNULL(e.EvidenceJson,N'')<>t.Evidence OR e.ExecutionMode<>t.Mode OR ISNULL(e.DefectRef,N'')<>ISNULL(t.Defect,N'')) THROW 57167,'Conflicting receipt; preserve evidence.',1;
 INSERT Test.UATTestExecution(ScenarioCode,TestCaseCode,TestRevision,RunGroupCode,TestedBy,EnvironmentName,SourceSha,ExecutionMode,ResultStatus,ObservedText,EvidenceRef,EvidenceJson,DefectRef,Notes)
 SELECT @S,@Story+N'-UAT-'+Suffix,1,RunCode,N'BON',N'PEQUOD owner-run independent harness',Sha,Mode,Status,Observed,
 CASE WHEN Sha=@Old THEN N'https://github.com/glade90/aidm/blob/54fb130bb2160ff886cad8a72b3a030cd921e253/Database/migrations/uat_three_table/bon_des_001_7_3_verify.py' ELSE N'https://github.com/glade90/aidm/blob/f8b5178d34911dfeb2a26410d64cc76f5cde36b4/Database/migrations/uat_three_table/bon_des_001_7_3_verify.py' END,
 Evidence,Defect,N'ExecutedUtc is registration time. Owner confirmed exit codes; full local logs not uploaded. No actual spell integration or merge claimed.'
 FROM @E t WHERE NOT EXISTS(SELECT 1 FROM Test.UATTestExecution e WITH(UPDLOCK,HOLDLOCK) WHERE e.ScenarioCode=@S AND e.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND e.RunGroupCode=t.RunCode);
 COMMIT TRANSACTION;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK TRANSACTION;
 THROW;
END CATCH;
SELECT c.TestCaseCode,e.ExecutionId,COALESCE(e.ResultStatus,N'NotRun') LatestResult,e.SourceSha FROM Test.UATTestCase c OUTER APPLY(SELECT TOP(1) ExecutionId,ResultStatus,SourceSha FROM Test.UATTestExecution e WHERE e.ScenarioCode=c.ScenarioCode AND e.TestCaseCode=c.TestCaseCode AND e.TestRevision=c.TestRevision ORDER BY ExecutionId DESC)e WHERE c.ScenarioCode=@S AND c.TestRevision=1 ORDER BY c.SequenceNo;
GO
