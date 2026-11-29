/* BON 29 Nov 2026 — eight independent live-model modifier UAT definitions. Existing linked monster tests preserved; no execution rows or source DB changes. */
USE [DnD_Test];
GO
SET NOCOUNT ON;
SET XACT_ABORT ON;
DECLARE @S nvarchar(128)=N'STORY:AIDM-DES-001.7.4';
DECLARE @Story nvarchar(80)=N'AIDM-DES-001.7.4';
DECLARE @Name nvarchar(200)=N'DES-001.7.4 independent live model modifier Functional UAT';
DECLARE @Origin nvarchar(500)=N'PR35 feature 0ff6018a9334824b04b24b37e3a0222652e73942; Airtable B01-B08; mock versioned deployment SQL narratives.';
DECLARE @T TABLE(Suffix nvarchar(2) PRIMARY KEY,Name nvarchar(180),Mode nvarchar(20),Area nvarchar(60),GivenText nvarchar(max),WhenText nvarchar(max),ExpectedText nvarchar(max));
INSERT @T VALUES
(N'01',N'Orc ordinary, leader, chieftain',N'LIVE',N'B01-B05',N'Mock version-pinned full Orc deployment SQL narratives; ordinary HP6 HD1, leader HP8 HD1, chief HP15 HD4, full daylight, AC9 target; fixed dice.',N'Real LLM interprets each authored role; submit typed proposals through real engine.',N'Ordinary -1 hit only (10 becomes9 misses); leader -1 hit/+1 damage (3 becomes4); chief -1 hit/+2 damage (3 becomes5), HD4 needs7, no +3 damage; no unapproved HP or AC changes.'),
(N'02',N'Goblin light transitions',N'LIVE',N'B01 B02 B04',N'Mock full Goblin narrative, ordinary 1-1 HD actor, same encounter across 3 rounds; direct sun, torchlit underground, direct sun.',N'Attack with fixed d20 10 in each scene; hold remaining actors, re-evaluate each round.',N'Hit modifier -1,0,-1; miss, hit for2, miss; no stale penalties or extra damage; ten total dice.'),
(N'03',N'Verified leader death and morale',N'LIVE',N'B03 B04 B05',N'Mock source-defined 8HP ordinary leader; group ML8; real condition ledger, fixed damage and morale dice.',N'Reduce leader HP8 to0 with legal attacks; reject forged death; inject trusted test DEAD event; genuine LLM evaluates group modifier; apply normal morale, replay.',N'ML becomes6 before one normal check, roll7 fails; no extra check or replay roll. HP0 alone does not establish DEAD; trusted synthetic event, not full automated death integration.'),
(N'04',N'Player modifiers plus deterministic Strength',N'LIVE',N'B01 B03 B04',N'Evro STR18, ordinary target AC6, authored silver standard +1 melee hit only; fixed d20 11 and damage2.',N'Invoke specialist through actual CombatAgent resolver; submit typed decision and compare rule-provider contributions.',N'Special +1 hit only; baseline +3 hit/+3 damage separately; modified hit15 and damage5; no double counting or opponent leakage.'),
(N'05',N'Novel creature and one-use damage',N'LIVE',N'B02 B06',N'Mock novel siltwing with first successful melee hit +2 damage, miss does not spend; same actor across 3 rounds.',N'Genuine LLM interprets novel prose; actual miss, hit, hit with controlled dice and fresh trusted scene.',N'ONCE damage +2 survives miss, first success damage4 then damage2; no renewal; eleven dice total; no species-specific parser.'),
(N'06',N'Modifier duration and actor isolation',N'LIVE',N'B03 B04',N'Three separate mock player-side narrative effects: ROUND +2 damage; UNTIL_ROUND inclusive2 +1 hit; COMBAT +1 damage.',N'Obtain actual LLM decision for each; use same validated decision in deterministic lifecycle ledger, inspect round boundaries, duplicate and trusted cancellation.',N'Round expires after1; timed expires after2; combat persists until cancellation; no duplicate or cross-actor transfer. Ledger unit boundary not full spell/potion producer.'),
(N'07',N'Ambiguity and forged proposal safety',N'LIVE',N'B07',N'Novel seal-dependent rule with seal condition explicitly unknown; fixed dice; intentional invalid typed proposal independent of model.',N'Actual provider must explicitly return NEEDS_RULING; attempt invalid typed source excerpt; inspect state and dice.',N'No invented bonus, roll or HP change; both refused, only two initiative dice consumed. Genuine complete provider receipt required.'),
(N'08',N'Meta integration, privacy and baseline',N'LIVE',N'B08',N'Actual app TestClient with genuine modifier agent, authored player banner and full mock Orc narratives; independent disabled-modifier 3v3.',N'START and human ACTION through Meta; verify player/monster journal; inspect public payload; complete deterministic baseline with no LLM.',N'Both sides receive correct sourced modifiers; no private source/decision leakage; disabled 3v3 victory, eight dice, no provider calls for baseline.');
BEGIN TRY
 BEGIN TRANSACTION;
 IF DB_NAME()<>N'DnD_Test' OR OBJECT_ID(N'Test.UATTestScenario',N'U') IS NULL OR OBJECT_ID(N'Test.UATTestCase',N'U') IS NULL OR OBJECT_ID(N'Test.UATTestExecution',N'U') IS NULL THROW 56981,'Existing three-table registry required.',1;
 IF EXISTS(SELECT 1 FROM Test.UATTestCase WITH(UPDLOCK,HOLDLOCK) WHERE LinkedStoryRef=@Story AND (ScenarioCode=@S OR TestCaseCode LIKE @Story+N'-UAT-%') AND (ScenarioCode<>@S OR TestRevision<>1 OR TestCaseCode NOT IN(SELECT @Story+N'-UAT-'+Suffix FROM @T))) THROW 56982,'Existing story cases require reconciliation.',1;
 IF EXISTS(SELECT 1 FROM Test.UATTestScenario WITH(UPDLOCK,HOLDLOCK) WHERE ScenarioCode=@S AND (ScenarioKind<>N'STORY' OR FixtureRevision<>1 OR ScenarioName<>@Name OR ISNULL(OriginReference,N'')<>@Origin)) THROW 56983,'Conflicting scenario definition.',1;
 IF NOT EXISTS(SELECT 1 FROM Test.UATTestScenario WITH(UPDLOCK,HOLDLOCK) WHERE ScenarioCode=@S)
 INSERT Test.UATTestScenario(ScenarioCode,ScenarioName,ScenarioKind,FixtureRevision,SpecificationStatus,ReadyForExecution,OriginReference,Notes)
 VALUES(@S,@Name,N'STORY',1,N'Specified',0,@Origin,N'Eight independent cases; real model required, fixed dice and mocked Encounter handoff; no source database approval or live PEQUOD fidelity asserted.');
 IF EXISTS(SELECT 1 FROM Test.UATTestCase WITH(UPDLOCK,HOLDLOCK) WHERE ScenarioCode=@S AND (TestRevision<>1 OR TestCaseCode NOT IN(SELECT @Story+N'-UAT-'+Suffix FROM @T))) THROW 56984,'Existing scenario cases require reconciliation.',1;
 IF EXISTS(SELECT 1 FROM @T t JOIN Test.UATTestCase c WITH(UPDLOCK,HOLDLOCK) ON c.ScenarioCode=@S AND c.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND c.TestRevision=1 WHERE c.TestName<>t.Name OR c.GivenText<>t.GivenText OR ISNULL(c.WhenText,N'')<>t.WhenText OR c.ExpectedText<>t.ExpectedText OR ISNULL(c.LinkedStoryRef,N'')<>@Story OR ISNULL(c.FixtureMode,N'')<>t.Mode OR ISNULL(c.TestArea,N'')<>t.Area OR c.SequenceNo<>CONVERT(int,t.Suffix)) THROW 56985,'Existing revision differs; preserve existing evidence and reconcile.',1;
 INSERT Test.UATTestCase(ScenarioCode,TestCaseCode,TestRevision,LinkedStoryRef,SequenceNo,TestName,TestArea,GivenText,WhenText,ExpectedText,FixtureMode,SpecificationStatus,ReadyForExecution)
 SELECT @S,@Story+N'-UAT-'+t.Suffix,1,@Story,CONVERT(int,t.Suffix),t.Name,t.Area,t.GivenText,t.WhenText,t.ExpectedText,t.Mode,N'Specified',0
 FROM @T t WHERE NOT EXISTS(SELECT 1 FROM Test.UATTestCase c WITH(UPDLOCK,HOLDLOCK) WHERE c.ScenarioCode=@S AND c.TestCaseCode=@Story+N'-UAT-'+t.Suffix AND c.TestRevision=1);
 IF (SELECT COUNT(*) FROM Test.UATTestCase WHERE ScenarioCode=@S AND TestRevision=1)<>8 THROW 56986,'Expected exactly eight definitions.',1;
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
