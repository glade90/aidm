/* BON 29 Nov 2026 — DES-001.7.14 independent verification definitions only. No source approval or executions. Preserve linked monster cases. */
USE [DnD_Test];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
DECLARE @S nvarchar(128)=N'STORY:AIDM-DES-001.7.14';
DECLARE @Story nvarchar(80)=N'AIDM-DES-001.7.14';
DECLARE @Name nvarchar(200)=N'DES-001.7.14 independent hit chart verification';
DECLARE @Origin nvarchar(500)=N'Mentzer Basic DMRB first printing May 1983 p49 (inside back cover); Airtable AC01-09; davos 54b83c6cad75b1fccdc5516f3a3f5cf633ebb779';
DECLARE @T TABLE(Suffix nvarchar(2) PRIMARY KEY,Name nvarchar(180),Mode nvarchar(20),Area nvarchar(60),GivenText nvarchar(max),WhenText nvarchar(max),ExpectedText nvarchar(max));
INSERT @T VALUES
(N'01',N'Published chart and live stored values',N'MIXED',N'Source fidelity',N'Mentzer Basic DMRB first printing May 1983 p49; independent BON literal chart; exact candidate SQL seed and PEQUOD pinned record date 2026-11-29.',N'Compare all 224 cells and labels, unique keys, range and metadata; compare deployed version under dedicated reader; confirm original cropped image identity or owner accepts full source.',N'224/224 values, zero missing/duplicate; 14 bands, AC -6..9, exact ruleset/date; source provenance established and approved by owner before activation.'),
(N'02',N'Read-only approved bootstrap and failure gates',N'MIXED',N'Reference integration',N'PEQUOD dedicated reader account; versioned source initially inactive; approved transition only by explicit owner decision. Independently authored malformed mock rows.',N'Verify OS/SQL identity, effective object permissions, exact approved load before/after owner approval; inject incomplete, duplicate, wrong metadata, inactive, unapproved and failed provider. Count calls through subsequent combat.',N'No write/schema privileges, inactive source refused; approved complete version loaded once, 224 values match; no runtime SQL or silent fallback; all corrupt inputs refused.'),
(N'03',N'Generic HD notation and AC boundaries',N'SYNTHETIC',N'Normalization',N'Printed bands and DMRB p22/p24; integer endpoints, positive/negative pips, proper fractions, special ability markers in actual catalogue text, invalid HD and AC.',N'Compare actual normalization and lookup to explicit expected band cases; exercise both AC endpoints and malformed inputs. Check 2*, 3+1* and related source notation separately.',N'Correct bands and rolls; stars represent special ability/XP, not changes to HD; documented valid encounter HD either normalized generically or explicitly handled at trusted handoff. Invalid inputs fail closed.'),
(N'04',N'Deterministic engine hit table authority',N'MIXED',N'Combat authority',N'Actual engine with independent chart and fixed dice; identical species labels with differing HD and different labels with same HD; effective AC from equipped armour as well as source AC.',N'Execute melee attacks at exact thresholds; compare hit/miss, consumed dice and journal to independent source. Inject one changed mock cell to prove lookup rather than arithmetic. Review no LLM/SQL in combat lookup.',N'RequiredRoll comes from selected chart and encounter HD/effective AC; identity irrelevant; journal records exact chart provenance; no extra rolls, LLM or SQL.'),
(N'05',N'Character and baseline regression, no activation',N'SYNTHETIC',N'Regression',N'Exact source-matched CI; canonical synthetic 3v3 and browser app. No approved B1 fixture or COSTA feature merge assumed.',N'Compare unchanged character attack tables, execute 3v3 fixed dice, inspect app default fixture options and failure on invalid live bootstrap; check modifier separation.',N'PC table unchanged; synthetic battle passes with TEST_ONLY label; B1 remains unavailable absent approved fixture/chart; no claims about unmerged COSTA integration.'),
(N'06',N'Evidence and handoff',N'MIXED',N'Governance',N'Pinned candidate SHA and actual PEQUOD source/approval receipts, independent harness, OneNote requirements/standards and CI.',N'Review recorded independent case outcomes, source provenance, owner authorization, execution records and exact revision. Refer only if all required gates satisfied.',N'No fabricated result, no merge, no unrelated approval; ALEK technical acceptance handoff only after actual successful verification.');
BEGIN TRY
 BEGIN TRANSACTION;
 IF DB_NAME()<>N'DnD_Test' OR OBJECT_ID(N'Test.UATTestScenario',N'U') IS NULL OR OBJECT_ID(N'Test.UATTestCase',N'U') IS NULL OR OBJECT_ID(N'Test.UATTestExecution',N'U') IS NULL THROW 57061,'Existing three-table registry required.',1;
 IF EXISTS(SELECT 1 FROM Test.UATTestCase WITH(UPDLOCK,HOLDLOCK) WHERE LinkedStoryRef=@Story AND (ScenarioCode=@S OR TestCaseCode LIKE @Story+N'-UAT-%') AND (ScenarioCode<>@S OR TestRevision<>1 OR TestCaseCode NOT IN(SELECT @Story+N'-UAT-'+Suffix FROM @T))) THROW 57062,'Existing story cases require reconciliation.',1;
 IF EXISTS(SELECT 1 FROM Test.UATTestScenario WITH(UPDLOCK,HOLDLOCK) WHERE ScenarioCode=@S AND (ScenarioKind<>N'STORY' OR FixtureRevision<>1 OR ScenarioName<>@Name OR ISNULL(OriginReference,N'')<>@Origin)) THROW 57063,'Conflicting scenario definition.',1;
 IF NOT EXISTS(SELECT 1 FROM Test.UATTestScenario WITH(UPDLOCK,HOLDLOCK) WHERE ScenarioCode=@S)
 INSERT Test.UATTestScenario(ScenarioCode,ScenarioName,ScenarioKind,FixtureRevision,SpecificationStatus,ReadyForExecution,OriginReference,Notes)
 VALUES(@S,@Name,N'STORY',1,N'Specified',0,@Origin,N'Six independent verification cases; initial repository source comparison distinct from live PEQUOD verification and explicit owner approval; no execution inferred from CI.');
 IF EXISTS(SELECT 1 FROM Test.UATTestCase WITH(UPDLOCK,HOLDLOCK) WHERE ScenarioCode=@S AND (TestRevision<>1 OR TestCaseCode NOT IN(SELECT @Story+N'-UAT-'+Suffix FROM @T))) THROW 57064,'Existing scenario cases require reconciliation.',1;
 IF EXISTS(SELECT 1 FROM @T t JOIN Test.UATTestCase c WITH(UPDLOCK,HOLDLOCK) ON c.ScenarioCode=@S AND c.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND c.TestRevision=1 WHERE c.TestName<>t.Name OR c.GivenText<>t.GivenText OR ISNULL(c.WhenText,N'')<>t.WhenText OR c.ExpectedText<>t.ExpectedText OR ISNULL(c.LinkedStoryRef,N'')<>@Story OR ISNULL(c.FixtureMode,N'')<>t.Mode OR ISNULL(c.TestArea,N'')<>t.Area OR c.SequenceNo<>CONVERT(int,t.Suffix)) THROW 57065,'Existing revision differs; preserve existing evidence and reconcile.',1;
 INSERT Test.UATTestCase(ScenarioCode,TestCaseCode,TestRevision,LinkedStoryRef,SequenceNo,TestName,TestArea,GivenText,WhenText,ExpectedText,FixtureMode,SpecificationStatus,ReadyForExecution)
 SELECT @S,@Story+N'-UAT-'+t.Suffix,1,@Story,CONVERT(int,t.Suffix),t.Name,t.Area,t.GivenText,t.WhenText,t.ExpectedText,t.Mode,N'Specified',0
 FROM @T t WHERE NOT EXISTS(SELECT 1 FROM Test.UATTestCase c WITH(UPDLOCK,HOLDLOCK) WHERE c.ScenarioCode=@S AND c.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND c.TestRevision=1);
 IF (SELECT COUNT(*) FROM Test.UATTestCase WHERE ScenarioCode=@S AND TestRevision=1)<>6 THROW 57066,'Expected exactly six definitions.',1;
 COMMIT TRANSACTION;
END TRY
BEGIN CATCH
 IF @@TRANCOUNT>0 ROLLBACK TRANSACTION;
 THROW;
END CATCH;
SELECT c.TestCaseCode,c.SpecificationStatus,c.ReadyForExecution,COALESCE(e.ResultStatus,N'NotRun') LatestResult
FROM Test.UATTestCase c OUTER APPLY(SELECT TOP(1) ResultStatus FROM Test.UATTestExecution e WHERE e.ScenarioCode=c.ScenarioCode AND e.TestCaseCode=c.TestCaseCode AND e.TestRevision=c.TestRevision ORDER BY e.ExecutionId DESC)e
WHERE c.ScenarioCode=@S AND c.TestRevision=1 ORDER BY c.SequenceNo;
SELECT COUNT(*) ExecutionRows FROM Test.UATTestExecution WHERE ScenarioCode=@S;
GO
