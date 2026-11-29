/* BON 29 Nov 2026: independent DES-001.5.1 UAT definitions only.
   Existing linked monster cases (e.g. NORMAL_BAT-T001 BAT-C10/11/12) are independent and preserved.
   Existing PEQUOD DnD_Test registry; no migration, execution results or source data changes. */
USE [DnD_Test];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
DECLARE @S nvarchar(128)=N'STORY:AIDM-DES-001.5.1';
DECLARE @Story nvarchar(80)=N'AIDM-DES-001.5.1';
DECLARE @Name nvarchar(200)=N'DES-001.5.1 independent morale Functional UAT';
DECLARE @Origin nvarchar(500)=N'Mentzer Basic 1983 DMRB p19; Airtable DES-001.5.1 acceptance; main 36591313424f2fed5306fccb842bba0300f16f2b';
DECLARE @T TABLE(Suffix nvarchar(2) PRIMARY KEY,Name nvarchar(180),Mode nvarchar(20),Area nvarchar(60),GivenText nvarchar(max),WhenText nvarchar(max),ExpectedText nvarchar(max));
INSERT @T VALUES
(N'01',N'Single monster thresholds and endpoints',N'SYNTHETIC',N'Single creature',N'Synthetic solo 12 HP, ML7; fixed d6 faces 3,4,4,4. ML2 and ML12 independent cases.',N'Observe unwounded, first wound 11HP, replay, 4HP, quarter 3HP. Exercise endpoint ratings without supplied dice.',N'First check total7 passes at equality, no reroll; no check at4; second total8 fails at3; exactly two checks, withdrawal event pair; ML2 no fight and ML12 steadfast with zero dice.'),
(N'02',N'Group first verified death and adjustments',N'SYNTHETIC',N'Group first check',N'Four 12HP monsters, ML8; 5+5 morale faces per independent case. Actual CombatEngine fixture with approved synthetic DEAD condition ledger.',N'Supply HP0 without DEAD then verified PC only, PC and monster, monster only in fresh processors. In real engine resolve first HP0 then publish explicit trusted DEAD; reject forged event and replay.',N'No first check on HP0 alone; 10-2=8 passes PC-only, 10-1=9 fails both, 10 fails monster-only; exactly-once. Engine accepts only verified ledger and consumes 2d6 once. Synthetic DEAD event not autonomous death integration.'),
(N'03',N'Half group unavailable and ASLEEP',N'SYNTHETIC',N'Group second check',N'Four monsters ML7, fixed 2+5 then4+4; actual three-member fixture with trusted ASLEEP condition ledger.',N'One verified death, one of four unavailable, then second ASLEEP; engine independently reaches two of three with HP0 plus ASLEEP.',N'First death check passes; below-half no dice; half trigger uses original group size and fails on8. Trusted engine ASLEEP leads to one second check and mocked terminal withdrawal.'),
(N'04',N'Retainer mocked danger and second check',N'SYNTHETIC',N'Retainer',N'Synthetic retainer 12 HP ML7 and separate engine NPC 8 HP; fixed 4+4 or 4+5 morale dice.',N'Inspect danger and replay; 4 then3HP; actual combat first opponent hits retainer to2HP, then inspect next eligible targets.',N'Danger MOCKED_FALSE and no first check/dice; quarter HP check number2 independently fails, retainer escapes; no further target eligibility.'),
(N'05',N'Mocked withdrawal and replay safety',N'SYNTHETIC',N'Outcome and safety',N'Engine three foes starting HP1,1,3, ML8; selected 6,2,19,2,14,2,5,4 faces.',N'Actual two attacks incapacitate first two; observe morale, terminal result and player view, attempt duplicate and invalid escape contexts.',N'One half-group check total9 fails; WITHDRAWAL_INTENT then ESCAPED, terminal victory, surviving opponent stays at3HP, no hidden HP/ML in public actor, no next action or new dice on replay. No pursuit/blocked-route shortcut.'),
(N'06',N'Tied initiative, exhaustion and baseline regression',N'SYNTHETIC',N'Combat integration',N'Fixed tied initiative and two incapacitations; separately missing one morale die; morale-disabled canonical 3v3 fixed faces.',N'Stage tied attacks and remaining holds, commit exchange; separately exhaust morale pair after damage; complete real 3v3 to outcome with morale disabled.',N'No morale before aggregate commit; one check after; exhaustion pauses with committed HP and no invented result; baseline 3v3 deterministic victory, party HP8/8/9, foes0, eight dice consumed, no morale checks.');
BEGIN TRY
 BEGIN TRANSACTION;
 IF DB_NAME()<>N'DnD_Test' OR OBJECT_ID(N'Test.UATTestScenario',N'U') IS NULL OR OBJECT_ID(N'Test.UATTestCase',N'U') IS NULL OR OBJECT_ID(N'Test.UATTestExecution',N'U') IS NULL THROW 56961,'Existing three-table registry required.',1;
 IF EXISTS(SELECT 1 FROM Test.UATTestCase WITH(UPDLOCK,HOLDLOCK) WHERE LinkedStoryRef=@Story AND (ScenarioCode=@S OR TestCaseCode LIKE @Story+N'-UAT-%') AND (ScenarioCode<>@S OR TestRevision<>1 OR TestCaseCode NOT IN(SELECT @Story+N'-UAT-'+Suffix FROM @T))) THROW 56962,'Existing story cases require reconciliation.',1;
 IF EXISTS(SELECT 1 FROM Test.UATTestScenario WITH(UPDLOCK,HOLDLOCK) WHERE ScenarioCode=@S AND (ScenarioKind<>N'STORY' OR FixtureRevision<>1 OR ScenarioName<>@Name OR ISNULL(OriginReference,N'')<>@Origin)) THROW 56963,'Conflicting scenario definition.',1;
 IF NOT EXISTS(SELECT 1 FROM Test.UATTestScenario WITH(UPDLOCK,HOLDLOCK) WHERE ScenarioCode=@S)
 INSERT Test.UATTestScenario(ScenarioCode,ScenarioName,ScenarioKind,FixtureRevision,SpecificationStatus,ReadyForExecution,OriginReference,Notes)
 VALUES(@S,@Name,N'STORY',1,N'Specified',0,@Origin,N'Six independent fixed-dice functional cases; trusted synthetic status fixture does not prove live death/condition production. No browser morale activation or pursuit in scope. No execution inferred from merge.');
 IF EXISTS(SELECT 1 FROM Test.UATTestCase WITH(UPDLOCK,HOLDLOCK) WHERE ScenarioCode=@S AND (TestRevision<>1 OR TestCaseCode NOT IN(SELECT @Story+N'-UAT-'+Suffix FROM @T))) THROW 56964,'Existing scenario cases require reconciliation.',1;
 IF EXISTS(SELECT 1 FROM @T t JOIN Test.UATTestCase c WITH(UPDLOCK,HOLDLOCK) ON c.ScenarioCode=@S AND c.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND c.TestRevision=1 WHERE c.TestName<>t.Name OR c.GivenText<>t.GivenText OR ISNULL(c.WhenText,N'')<>t.WhenText OR c.ExpectedText<>t.ExpectedText OR ISNULL(c.LinkedStoryRef,N'')<>@Story OR ISNULL(c.FixtureMode,N'')<>t.Mode OR ISNULL(c.TestArea,N'')<>t.Area OR c.SequenceNo<>CONVERT(int,t.Suffix)) THROW 56965,'Existing revision differs; preserve existing evidence and reconcile.',1;
 INSERT Test.UATTestCase(ScenarioCode,TestCaseCode,TestRevision,LinkedStoryRef,SequenceNo,TestName,TestArea,GivenText,WhenText,ExpectedText,FixtureMode,SpecificationStatus,ReadyForExecution)
 SELECT @S,@Story+N'-UAT-'+t.Suffix,1,@Story,CONVERT(int,t.Suffix),t.Name,t.Area,t.GivenText,t.WhenText,t.ExpectedText,t.Mode,N'Specified',0
 FROM @T t WHERE NOT EXISTS(SELECT 1 FROM Test.UATTestCase c WITH(UPDLOCK,HOLDLOCK) WHERE c.ScenarioCode=@S AND c.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND c.TestRevision=1);
 IF (SELECT COUNT(*) FROM Test.UATTestCase WHERE ScenarioCode=@S AND TestRevision=1)<>6 THROW 56966,'Expected exactly six definitions.',1;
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
